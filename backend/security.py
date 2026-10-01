"""Authentication, bounded requests and process-local abuse protection."""
import asyncio
import base64
import binascii
import logging
import time
from collections import OrderedDict
from threading import Lock
from fastapi import HTTPException, Request
from firebase_admin import auth
from starlette.responses import JSONResponse

MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_BODY_BYTES = 3 * 1024 * 1024
AUDIO_TYPES = {'audio/webm': '.webm', 'audio/ogg': '.ogg', 'audio/mp4': '.mp4',
               'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/x-wav': '.wav'}
logger = logging.getLogger('pronunciemos.security')

class WindowLimiter:
    """Bounded fixed-window counter. Use a shared gateway limit across workers."""
    def __init__(self, capacity=10000):
        self.entries = OrderedDict()
        self.lock = Lock()
        self.capacity = capacity

    def allow(self, key, limit, seconds=60):
        now = time.monotonic()
        with self.lock:
            for expired in list(self.entries):
                if self.entries[expired][0] <= now:
                    del self.entries[expired]
            deadline, count = self.entries.get(key, (now + seconds, 0))
            if key not in self.entries and len(self.entries) >= self.capacity:
                return False
            if count >= limit:
                return False
            self.entries[key] = (deadline, count + 1)
            return True

ip_limiter = WindowLimiter()
user_limiter = WindowLimiter()

async def require_user(request: Request):
    if request.url.path.rstrip('/') in ('', '/pronunciemos'):
        return None
    values = request.headers.getlist('authorization')
    if len(values) != 1:
        raise HTTPException(401, 'Please sign in.', headers={'WWW-Authenticate': 'Bearer'})
    scheme, _, token = values[0].partition(' ')
    if scheme.lower() != 'bearer' or not token or len(token) > 8192:
        raise HTTPException(401, 'Please sign in.', headers={'WWW-Authenticate': 'Bearer'})
    try:
        claims = await asyncio.to_thread(auth.verify_id_token, token, check_revoked=True)
    except (auth.InvalidIdTokenError, auth.RevokedIdTokenError, auth.UserDisabledError, ValueError):
        raise HTTPException(401, 'Your session expired. Please sign in again.',
                            headers={'WWW-Authenticate': 'Bearer'}) from None
    except Exception:
        logger.warning('Identity verification service unavailable')
        raise HTTPException(503, 'Sign-in verification is temporarily unavailable.') from None
    uid = claims.get('uid')
    if not isinstance(uid, str) or not uid:
        raise HTTPException(401, 'Please sign in.')
    # Reject every supplied value, including duplicate query parameters.
    if any(value != uid for value in request.query_params.getlist('uid')):
        raise HTTPException(403, 'You cannot access another account.')
    if request.url.path.rstrip('/').endswith('/setUserStatistics'):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(400, 'Invalid request.') from None
        if not isinstance(body, dict) or body.get('id') != uid:
            raise HTTPException(403, 'You cannot access another account.')
    if not user_limiter.allow(('all', uid), 180):
        raise HTTPException(429, 'Too many requests. Try again in a minute.', headers={'Retry-After': '60'})
    endpoint = request.url.path.rstrip('/').rsplit('/', 1)[-1]
    if endpoint in {'sendVoiceNote', 'checkPronunciation', 'get-coaching'}:
        if not user_limiter.allow(('audio', uid), 20):
            raise HTTPException(429, 'Please wait before submitting more audio.', headers={'Retry-After': '60'})
    request.state.uid = uid
    return claims

def decode_audio(value):
    if not isinstance(value, str) or not value:
        raise HTTPException(400, 'An audio recording is required.')
    if value.startswith('data:'):
        prefix, sep, value = value.partition(',')
        if not sep or ';base64' not in prefix:
            raise HTTPException(400, 'Invalid audio encoding.')
    if len(value) > 4 * ((MAX_AUDIO_BYTES + 2) // 3):
        raise HTTPException(413, 'Audio must be no larger than 2 MiB.')
    try:
        audio = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, 'Invalid audio encoding.') from None
    if not audio or len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413 if audio else 400, 'Invalid audio size.')
    return audio

def audio_extension(mime_type):
    mime = (mime_type or 'audio/webm').split(';')[0].lower().strip()
    if mime not in AUDIO_TYPES:
        raise HTTPException(415, 'Unsupported audio format.')
    return AUDIO_TYPES[mime]

class RequestGuard:
    """Enforce limits before FastAPI parses JSON, including chunked uploads."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        async def secured_send(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                headers += [(b'x-content-type-options', b'nosniff'),
                            (b'cache-control', b'no-store'),
                            (b'referrer-policy', b'no-referrer')]
                message = {**message, 'headers': headers}
            await send(message)
        async def reject(status, detail):
            await JSONResponse({'detail': detail}, status_code=status,
                               headers={'Retry-After': '60'} if status == 429 else None)(scope, receive, secured_send)
        if scope['method'] != 'OPTIONS':
            # Do not trust caller-provided X-Forwarded-For. Configure the trusted
            # proxy in Uvicorn; scope.client then contains its validated address.
            address = (scope.get('client') or ('unknown',))[0]
            if not ip_limiter.allow(address, 600):
                return await reject(429, 'Too many requests. Try again in a minute.')
        length = next((v for k, v in scope['headers'] if k == b'content-length'), None)
        if length is not None:
            try:
                size = int(length)
                if size < 0: raise ValueError()
            except ValueError:
                return await reject(400, 'Invalid request size.')
            if size > MAX_BODY_BYTES:
                return await reject(413, 'Request is too large.')
        chunks = []
        size = 0
        deadline = time.monotonic() + 15
        while True:
            try:
                message = await asyncio.wait_for(receive(), timeout=max(0.01, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                return await reject(408, 'Upload timed out.')
            if message['type'] == 'http.disconnect':
                return
            chunk = message.get('body', b'')
            size += len(chunk)
            if size > MAX_BODY_BYTES:
                return await reject(413, 'Request is too large.')
            chunks.append(chunk)
            if not message.get('more_body', False): break
        sent = False
        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {'type': 'http.request', 'body': b''.join(chunks), 'more_body': False}
            return await receive()
        return await self.app(scope, replay, secured_send)
