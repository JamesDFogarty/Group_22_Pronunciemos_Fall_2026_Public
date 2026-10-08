"""Offline API regressions: no Firebase/database/AI/speech network calls."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi import HTTPException
from fastapi.testclient import TestClient
from firebase_admin import auth
import main
import security

AUTH = {"Authorization": "Bearer valid-token"}
ORIGIN = {"Origin": "https://chdr.cs.ucf.edu"}
PRIVATE = [(method, route.path) for route in main.app.routes
           if hasattr(route, "methods") and route.path != "/"
           for method in route.methods]


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def test_every_private_route_rejects_anonymous(self):
        for method, path in PRIVATE:
            with self.subTest(path=path):
                response = self.client.request(method, path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_malformed_authorization(self):
        for value in ["", "Basic abc", "Bearer", "Bearer ", "Bearer one two", "Bearer null\t"]:
            with self.subTest(value=value), patch("security.verify_token") as verify:
                self.assertEqual(self.client.get("/getUserStatistics", headers={"Authorization": value}).status_code, 401)
                verify.assert_not_called()

    def test_duplicate_authorization(self):
        self.assertEqual(self.client.get("/getUserStatistics", headers=[("Authorization", "Bearer a"), ("Authorization", "Bearer b")]).status_code, 401)

    def test_invalid_expired_revoked_disabled_and_deleted(self):
        for exception in [auth.InvalidIdTokenError, auth.ExpiredIdTokenError,
                          auth.RevokedIdTokenError, auth.UserDisabledError, auth.UserNotFoundError]:
            error = exception("sensitive token detail", None) if exception is auth.ExpiredIdTokenError else exception("sensitive token detail")
            with self.subTest(exception=exception.__name__), patch("security.firebase_app", return_value="mock-app"), patch("firebase_admin.auth.verify_id_token", side_effect=error) as verify:
                response = self.client.get("/getUserStatistics?uid=owner", headers=AUTH)
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("sensitive", response.text)
                verify.assert_called_once_with("valid-token", app="mock-app", check_revoked=True)

    def test_authentication_infrastructure_error_is_safe_503_with_cors(self):
        for exception in [auth.CertificateFetchError("sensitive", None), ConnectionError("secret"), ValueError("credential problem")]:
            with self.subTest(exception=type(exception).__name__), patch("security.firebase_app", return_value="mock-app"), patch("firebase_admin.auth.verify_id_token", side_effect=exception):
                response = self.client.get("/getUserStatistics?uid=owner", headers={**AUTH, **ORIGIN})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json(), {"detail": "Authentication service unavailable."})
                self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN["Origin"])

    def test_valid_token_checked_off_event_loop(self):
        thread_ids = []
        def verify(*args, **kwargs):
            thread_ids.append(threading.get_ident())
            with self.assertRaises(RuntimeError):
                asyncio.get_running_loop()
            return {"uid": "owner"}
        with patch("security.firebase_app", return_value="mock-app"), patch("firebase_admin.auth.verify_id_token", side_effect=verify), patch("main.stats_document", return_value=SimpleNamespace(to_dict=lambda: {"id": "owner"})):
            response = self.client.get("/getUserStatistics?uid=owner", headers=AUTH)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(thread_ids)
        self.assertNotEqual(thread_ids[0], threading.get_ident())

    def test_public_health_audio_and_closed_legacy(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        audio = next(path for path in (main.BASE_DIR / "audio").rglob("*") if path.is_file())
        self.assertEqual(self.client.get("/audio/" + audio.relative_to(main.BASE_DIR / "audio").as_posix()).status_code, 200)
        import pronunciemos_backend_question_bank as legacy
        self.assertIs(legacy.app, main.app)
        self.assertIs(legacy.root, main.root)
        for path in ["/testAI", "/docs", "/redoc", "/openapi.json"]:
            self.assertNotIn(path, [route.path for route in main.app.routes])


class OwnerAndValidationTests(unittest.TestCase):
    def setUp(self):
        self.patcher = patch("security.verify_token", return_value="owner")
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def test_cross_user_every_data_read_write(self):
        for method, path in PRIVATE:
            if path.startswith(("/getUser", "/update")):
                with self.subTest(path=path), patch("main.database") as db:
                    self.assertEqual(self.client.request(method, path + "?uid=other", headers=AUTH).status_code, 403)
                    db.assert_not_called()
        self.assertEqual(self.client.post("/setUserStatistics", json={"id": "other"}, headers=AUTH).status_code, 403)

    def test_duplicate_conflicting_alias_and_encoded_query_ids(self):
        for query in ["uid=owner&uid=other", "uid=owner&uid=owner", "uid=owner&user_id=other", "u%69d=other", "uid="]:
            with self.subTest(query=query):
                self.assertIn(self.client.get("/getUserStatistics?" + query, headers=AUTH).status_code, [400, 403])

    def test_duplicate_json_alias_nested_and_missing_content_type(self):
        for body, status in [(' {"id":"owner", "id":"other"}', 400),
                             ('{"id":"owner", "uid":"other"}', 400),
                             ('{"id":"other"}', 403),
                             ('{"id":"owner", "extra":{"userId":"other"}}', 403)]:
            for headers in [AUTH, {**AUTH, "Content-Type": "application/json"},
                            {**AUTH, "Content-Type": "application/problem+json"},
                            {**AUTH, "Content-Type": "application/vnd.api+json"}]:
                with self.subTest(body=body, headers=headers):
                    self.assertEqual(self.client.post("/setUserStatistics", content=body, headers=headers).status_code, status)

    def test_valid_owner_read_and_updates(self):
        document = SimpleNamespace(id="existing-random-doc", to_dict=lambda: {"id": "owner"})
        database = MagicMock()
        with patch("main.stats_document", return_value=document), patch("main.database", return_value=database):
            self.assertEqual(self.client.get("/getUserStatistics?uid=owner", headers=AUTH).json(), {"user_stats": {"id": "owner"}})
            response = self.client.patch("/updateAccuracy?uid=owner&new_accuracy=83", headers=AUTH)
            self.assertEqual(response.status_code, 201)
            database.collection.return_value.document.assert_called_with("existing-random-doc")
            database.collection.return_value.document.return_value.update.assert_called_once_with({"accuracy_rate": 83}, timeout=10)

    def test_missing_statistics_404_and_conflict_409_preserved(self):
        database = MagicMock()
        query = database.collection.return_value.where.return_value.limit.return_value
        query.get.return_value = []
        with patch("main.database", return_value=database):
            self.assertEqual(self.client.get("/getUserStatistics?uid=owner", headers=AUTH).status_code, 404)
            self.assertEqual(self.client.post("/setUserStatistics", json={"id": "owner"}, headers=AUTH).status_code, 201)
            database.collection.return_value.document.assert_called_with("owner")
            query.get.return_value = [object()]
            self.assertEqual(self.client.post("/setUserStatistics", json={"id": "owner"}, headers=AUTH).status_code, 409)

    def test_database_failure_safe_503_has_cors(self):
        with patch("main.database", side_effect=RuntimeError("secret database information")):
            response = self.client.get("/getUserStatistics?uid=owner", headers={**AUTH, **ORIGIN})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.text)
        self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN["Origin"])

    def test_invalid_query_types_ranges_identifiers(self):
        cases = ["updateAccuracy?new_accuracy=-1", "updateAccuracy?new_accuracy=101", "updateAccuracy?new_accuracy=true",
                 "updatePracticeSessions?new_session_value=-1", "updateComboCount?new_combo_count=1000001",
                 "updateStudyStreak?new_streak=no", "updateAchievements?achievement=7", "updateAchievements?achievement=unexpected.field",
                 "updateTopicProgress?topic=-1", "updateTopicProgress?topic=6",
                 "updateCompletedCombos?lesson=unexpected&topic=0&level=words",
                 "updateCompletedCombos?lesson=a&topic=1&level=words",
                 "updateActivityHistory?activity=" + "x" * 501]
        for path in cases:
            with self.subTest(path=path), patch("main.database") as database:
                response = self.client.patch("/" + path + "&uid=owner", headers=AUTH)
                self.assertEqual(response.status_code, 422)
                database.assert_not_called()

    def test_invalid_body_types_and_no_validation_echo(self):
        cases = [('/setUserStatistics', {"id": 123}),
                 ('/checkPronunciation', {"sentence": "x" * 1001, "dialect": "latam", "base64_data": "private-audio"}),
                 ('/checkPronunciation', {"sentence": "hola", "dialect": "unknown", "base64_data": "private-audio"}),
                 ('/get-coaching', {"sentence": "hola", "failed_letters": "not a list"}),
                 ('/get-coaching', {"sentence": "hola", "azure_results": [["a", True, "True", "a"]]})]
        for path, data in cases:
            with self.subTest(path=path):
                response = self.client.post(path, json=data, headers=AUTH)
                self.assertIn(response.status_code, [403, 422])
                self.assertNotIn("private-audio", response.text)
                self.assertNotIn("input", response.json())

    def test_question_bank_contract_and_spanish_combo(self):
        key = next(iter(main.QUESTION_BANK))
        response = self.client.post("/generateSentence", params=dict(zip(["chunk", "lesson", "difficulty"], key)), headers=AUTH)
        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(response.json(), str)
        self.assertIn("ñ", main.COMBO_LESSONS[2])
        self.assertEqual(self.client.post("/generateSentence?chunk=missing&lesson=a&difficulty=words", headers=AUTH).status_code, 404)

    def test_audio_and_coaching_contracts_with_mocked_workers(self):
        with patch("main.transcribe_worker", return_value={"transcript": "¡Hola, España!"}):
            response = self.client.post("/sendVoiceNote", json={"base64_data": "YQ==", "mime_type": "audio/ogg"}, headers=AUTH)
            self.assertEqual(response.json(), {"transcript": "¡Hola, España!"})
        with patch("main.coaching_worker", return_value={"coach_tip": "Prueba otra vez"}) as worker:
            response = self.client.post("/get-coaching", json={"sentence": "hola", "azure_results": [["h", "False", "True", "", None]]}, headers=AUTH)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(worker.call_args.args[0].azure_results[0][0], "h")

    def test_cors_allowed_disallowed_preflight_and_error(self):
        response = self.client.options("/checkPronunciation", headers={**ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "Authorization,Content-Type"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("access-control-allow-credentials", response.headers)
        denied = self.client.options("/checkPronunciation", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertEqual(denied.status_code, 400)
        self.assertNotIn("access-control-allow-origin", denied.headers)
        response = self.client.patch("/updateAccuracy?uid=owner&new_accuracy=101", headers={**AUTH, **ORIGIN})
        self.assertEqual(response.headers["access-control-allow-origin"], ORIGIN["Origin"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_mounted_application_has_same_boundary(self):
        client = TestClient(main.root)
        self.assertEqual(client.get("/pronunciemos/").status_code, 200)
        audio = next(path for path in (main.BASE_DIR / "audio").rglob("*") if path.is_file())
        self.assertEqual(client.get("/pronunciemos/audio/" + audio.relative_to(main.BASE_DIR / "audio").as_posix()).status_code, 200)
        with patch("security.verify_token", side_effect=HTTPException(401, "Invalid authentication.")):
            self.assertEqual(client.get("/pronunciemos/getUserStatistics?uid=owner", headers=AUTH).status_code, 401)


class BoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, chunks, headers=(), path="/sendVoiceNote", method="POST", middleware_options=None, delay=0):
        called, responses = [], []
        async def app(scope, receive, send):
            called.append(await receive())
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})
        messages = iter(chunks)
        async def receive():
            if delay:
                await asyncio.sleep(delay)
            return next(messages)
        async def send(message):
            responses.append(message)
        scope = {"type": "http", "path": path, "method": method, "query_string": b"", "headers": [(b"authorization", b"Bearer valid-token"), *headers], "client": ("127.0.0.1", 1)}
        with patch("security.verify_token", return_value="owner"):
            await security.SecurityMiddleware(app, **(middleware_options or {}))(scope, receive, send)
        return responses[0]["status"], called, responses

    async def test_declared_body_limit_before_parsing(self):
        for length in [str(security.MAX_BODY_BYTES + 1).encode(), b"9" * 5000]:
            status, called, _ = await self.invoke([], headers=[(b"content-length", length)])
            self.assertEqual(status, 413)
            self.assertFalse(called)

    async def test_streamed_limit_and_lying_length(self):
        for headers in [[], [(b"content-length", b"1")]]:
            status, called, _ = await self.invoke([
                {"type": "http.request", "body": b"x" * 6, "more_body": True},
                {"type": "http.request", "body": b"x" * 5, "more_body": False},
            ], headers=headers, middleware_options={"max_body": 10})
            self.assertEqual(status, 413)
            self.assertFalse(called)

    async def test_upload_timeout_and_invalid_lengths(self):
        status, called, _ = await self.invoke([{ "type": "http.request", "body": b"{}"}], delay=.05, middleware_options={"upload_timeout": .001})
        self.assertEqual(status, 408)
        self.assertFalse(called)
        for lengths in [[(b"content-length", b"-1")], [(b"content-length", b"5"), (b"content-length", b"6")]]:
            self.assertEqual((await self.invoke([], headers=lengths))[0], 400)

    async def test_body_exact_limit_replayed(self):
        status, called, _ = await self.invoke([{ "type": "http.request", "body": b'"12345678"'}], middleware_options={"max_body": 10})
        self.assertEqual(status, 200)
        self.assertEqual(called[0]["body"], b'"12345678"')

    async def test_cancelled_worker_finishes_before_return(self):
        finished = threading.Event()
        started = threading.Event()
        def work():
            started.set()
            time.sleep(.04)
            finished.set()
        task = asyncio.create_task(security.finish_thread(work))
        await asyncio.to_thread(started.wait)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(finished.is_set())


class RateLimiterTests(unittest.TestCase):
    def test_capacity_expiry_and_concurrent_counts(self):
        now = [0]
        limiter = security.WindowLimiter(20, max_entries=2, clock=lambda: now[0])
        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: limiter.allow("one"), range(100)))
        self.assertEqual(sum(results), 20)
        self.assertTrue(limiter.allow("two"))
        self.assertFalse(limiter.allow("three"))
        self.assertEqual(len(limiter.entries), 2)
        now[0] = 61
        self.assertTrue(limiter.allow("three"))
        self.assertEqual(len(limiter.entries), 1)

    def test_ip_limit_precedes_auth_and_ignores_forwarded_header(self):
        from fastapi import FastAPI
        app = FastAPI()
        app.add_middleware(security.SecurityMiddleware, ip_limit=1)
        with patch("security.verify_token", return_value="owner") as verify:
            client = TestClient(app)
            client.get("/private", headers={**AUTH, "X-Forwarded-For": "1.2.3.4"})
            response = client.get("/private", headers={**AUTH, "X-Forwarded-For": "5.6.7.8"})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(verify.call_count, 1)

    def test_per_user_and_combined_audio_limit(self):
        from fastapi import FastAPI
        for options, paths in [({"user_limit": 1}, ["/a", "/b"]),
                               ({"audio_limit": 1}, ["/sendVoiceNote", "/get-coaching"])]:
            app = FastAPI()
            app.add_middleware(security.SecurityMiddleware, **options)
            with patch("security.verify_token", return_value="owner"):
                client = TestClient(app)
                self.assertEqual(client.post(paths[0], headers=AUTH).status_code, 404)
                self.assertEqual(client.post(paths[1], headers=AUTH).status_code, 429)

    def test_options_exempt_from_auth_and_limits(self):
        from fastapi import FastAPI
        app = FastAPI()
        app.add_middleware(security.SecurityMiddleware, ip_limit=1)
        client = TestClient(app)
        with patch("security.verify_token") as verify:
            for _ in range(3):
                self.assertEqual(client.options("/private").status_code, 404)
            verify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
