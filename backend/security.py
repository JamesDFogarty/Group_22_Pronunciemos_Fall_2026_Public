"""Shared HTTP security boundary. Counters are bounded and process-local."""
import asyncio
import functools
import json
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path

from fastapi import HTTPException
from starlette.responses import JSONResponse

logger = logging.getLogger("pronunciemos.security")
MAX_BODY_BYTES = 3 * 1024 * 1024
UPLOAD_TIMEOUT = 15
USER_KEYS = {"uid", "id", "user_id", "userId"}
AUDIO_ROUTES = {"/sendVoiceNote", "/checkPronunciation", "/get-coaching"}
_firebase_lock = threading.Lock()


EXPECTED_FIREBASE_PROJECT = os.environ.get("EXPECTED_FIREBASE_PROJECT", "pronunciemos-local")
KEY_FILE = Path(__file__).resolve().parent / "spanish-pronunciation-pro-firebase-adminsdk-fbsvc-c91263f812.json"


def _load_service_account():
    """Return (source, info) from the key file, else FIREBASE_CREDENTIALS. No ADC fallback."""
    candidates = []
    if KEY_FILE.exists():
        candidates.append(("key file", json.loads(KEY_FILE.read_text(encoding="utf-8"))))
    raw = os.environ.get("FIREBASE_CREDENTIALS")
    if raw:
        candidates.append((".env FIREBASE_CREDENTIALS", json.loads(raw)))
    if not candidates:
        raise RuntimeError("No Firebase credentials: key file missing and FIREBASE_CREDENTIALS unset.")
    projects = {name: info.get("project_id") for name, info in candidates}
    if len(set(projects.values())) > 1:
        # Project IDs are not secret; key material is never logged.
        logger.warning("Firebase credential sources disagree: %s", projects)
    return candidates[0]


def firebase_app():
    import firebase_admin
    from firebase_admin import credentials
    with _firebase_lock:
        try:
            return firebase_admin.get_app()
        except ValueError:
            pass
        source, info = _load_service_account()
        project = info.get("project_id")
        if project != EXPECTED_FIREBASE_PROJECT:
            msg = f"Firebase credential from {source} is for '{project}', expected '{EXPECTED_FIREBASE_PROJECT}'."
            logger.error(msg)
            raise RuntimeError(msg)
        app = firebase_admin.initialize_app(
            credentials.Certificate(info),
            {"projectId": project, "httpTimeout": 10},
        )
        logger.info("Firebase initialized: project=%s source=%s", project, source)
        return app


def verify_token(token):
    from firebase_admin import auth
    try:
        claims = auth.verify_id_token(token, app=firebase_app(), check_revoked=True)
        uid = claims.get("uid")
        if not isinstance(uid, str) or not uid or len(uid) > 128:
            raise HTTPException(401, "Invalid authentication.")
        return uid
    except HTTPException:
        raise
    except (auth.InvalidIdTokenError, auth.ExpiredIdTokenError,
            auth.RevokedIdTokenError, auth.UserDisabledError, auth.UserNotFoundError):
        raise HTTPException(401, "Invalid authentication.") from None
    except Exception as exc:
        # Exception messages can contain credentials or service response bodies.
        logger.warning("Authentication unavailable (%s)", type(exc).__name__)
        raise HTTPException(503, "Authentication service unavailable.") from None


async def finish_thread(function, *args, **kwargs):
    """Do not release files/locks while a cancelled thread is still using them."""
    task = asyncio.create_task(asyncio.to_thread(functools.partial(function, *args, **kwargs)))
    cancelled = False
    while True:
        try:
            result = await asyncio.shield(task)
            break
        except asyncio.CancelledError:
            cancelled = True
            if task.done():
                break
        except BaseException:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
    if cancelled:
        # Retrieve a worker exception so it cannot become an unhandled log.
        if task.done() and not task.cancelled():
            task.exception()
        raise asyncio.CancelledError
    return result


class WindowLimiter:
    def __init__(self, limit, window=60, max_entries=10000, clock=time.monotonic):
        self.limit, self.window, self.max_entries = limit, window, max_entries
        self.clock = clock
        self.entries = OrderedDict()
        self.lock = threading.Lock()

    def allow(self, key):
        now = self.clock()
        with self.lock:
            while self.entries:
                oldest = next(iter(self.entries))
                if self.entries[oldest][0] > now:
                    break
                self.entries.popitem(last=False)
            entry = self.entries.get(key)
            if entry is None:
                # Fail closed at capacity rather than evicting active counters.
                if len(self.entries) >= self.max_entries:
                    return False
                self.entries[key] = [now + self.window, 1]
                return True
            if entry[1] >= self.limit:
                return False
            entry[1] += 1
            return True


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise HTTPException(400, "Duplicate JSON fields are not allowed.")
        result[key] = value
    return result


def check_owner(scope, body, uid):
    from urllib.parse import parse_qsl
    pairs = parse_qsl(scope.get("query_string", b"").decode("utf-8"), keep_blank_values=True)
    requested = [value for key, value in pairs if key in USER_KEYS]
    if len(requested) > 1:
        raise HTTPException(400, "Duplicate user identifiers are not allowed.")
    if any(value != uid for value in requested):
        raise HTTPException(403, "User access denied.")
    if body:
        content_types = [v.decode("latin1") for k, v in scope["headers"] if k.lower() == b"content-type"]
        media_type = content_types[0].split(";")[0].strip().lower() if content_types else "application/json"
        if media_type == "application/json" or (media_type.startswith("application/") and media_type.endswith("+json")):
            try:
                payload = json.loads(body, object_pairs_hook=unique_object)
            except (ValueError, UnicodeError, RecursionError):
                raise HTTPException(400, "Invalid JSON request.") from None

            def inspect(value):
                if isinstance(value, dict):
                    ids = [v for k, v in value.items() if k in USER_KEYS]
                    if len(ids) > 1:
                        raise HTTPException(400, "Duplicate user identifiers are not allowed.")
                    if any(v != uid for v in ids):
                        raise HTTPException(403, "User access denied.")
                    for child in value.values():
                        inspect(child)
                elif isinstance(value, list):
                    for child in value:
                        inspect(child)
            try:
                inspect(payload)
            except RecursionError:
                raise HTTPException(400, "JSON nesting is too deep.") from None


class SecurityMiddleware:
    def __init__(self, app, ip_limit=600, user_limit=180, audio_limit=20,
                 max_body=MAX_BODY_BYTES, upload_timeout=UPLOAD_TIMEOUT):
        self.app = app
        self.ip = WindowLimiter(ip_limit)
        self.users = WindowLimiter(user_limit)
        self.audio = WindowLimiter(audio_limit)
        self.max_body, self.upload_timeout = max_body, upload_timeout

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        root_path = scope.get("root_path", "").rstrip("/")
        if root_path and path.startswith(root_path + "/"):
            path = path[len(root_path):]
        public = path == "/" or path.startswith("/audio/")
        if os.environ.get("APP_ENV", "production") == "development":
            public = public or path in {"/docs", "/redoc", "/openapi.json"}
        response_started = False

        async def secured_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = list(message.get("headers", []))
                headers.extend([(b"x-content-type-options", b"nosniff"),
                                (b"referrer-policy", b"no-referrer")])
                if not public:
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            # Use the connection peer only. Configure trusted proxies explicitly
            # in the real reverse proxy / Uvicorn, never trust arbitrary XFF.
            peer = (scope.get("client") or ("unknown", 0))[0]
            if scope["method"] != "OPTIONS" and not self.ip.allow(peer):
                raise HTTPException(429, "Request limit exceeded.")
            uid = None
            if not public and scope["method"] != "OPTIONS":
                if os.environ.get("DEMO_SKIP_AUTH") == "1":
                    # TEMPORARY DEMO MODE: no token verification. Remove after the demo.
                    key = "demo:" + peer
                    if not self.users.allow(key) or (path in AUDIO_ROUTES and not self.audio.allow(key)):
                        raise HTTPException(429, "Request limit exceeded.")
                else:
                    auth_headers = [v for k, v in scope["headers"] if k.lower() == b"authorization"]
                    if len(auth_headers) != 1:
                        raise HTTPException(401, "Authentication required.")
                    value = auth_headers[0].decode("latin1")
                    match = re.fullmatch(r"Bearer ([A-Za-z0-9_.-]{1,8192})", value, flags=re.IGNORECASE)
                    if not match:
                        raise HTTPException(401, "Invalid authentication.")
                    uid = await finish_thread(verify_token, match.group(1))
                    if not self.users.allow(uid) or (path in AUDIO_ROUTES and not self.audio.allow(uid)):
                        raise HTTPException(429, "Request limit exceeded.")
                    scope.setdefault("state", {})["uid"] = uid
            lengths = [v for k, v in scope["headers"] if k.lower() == b"content-length"]
            if lengths:
                if len(lengths) != 1 or not re.fullmatch(rb"[0-9]+", lengths[0]):
                    raise HTTPException(400, "Invalid Content-Length.")
                normalized_length = lengths[0].lstrip(b"0") or b"0"
                if len(normalized_length) > 10 or int(normalized_length) > self.max_body:
                    raise HTTPException(413, "Request body too large.")

            async def read_body():
                result = bytearray()
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        raise HTTPException(400, "Upload interrupted.")
                    chunk = message.get("body", b"")
                    if len(result) + len(chunk) > self.max_body:
                        raise HTTPException(413, "Request body too large.")
                    result.extend(chunk)
                    if not message.get("more_body", False):
                        return bytes(result)
            try:
                body = await asyncio.wait_for(read_body(), timeout=self.upload_timeout)
            except asyncio.TimeoutError:
                raise HTTPException(408, "Request upload timed out.") from None
            if uid:
                check_owner(scope, body, uid)
            delivered = False

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()
            await self.app(scope, replay, secured_send)
        except HTTPException as exc:
            headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else {}
            if exc.status_code == 429:
                headers["Retry-After"] = "60"
            await JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                               headers=headers)(scope, receive, secured_send)
        except Exception as exc:
            if response_started:
                raise
            logger.error("Request processing unavailable (%s)", type(exc).__name__)
            await JSONResponse({"detail": "Service temporarily unavailable."}, status_code=503)(
                scope, receive, secured_send)
