"""Exercise the real route workers with offline speech-service stand-ins."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main
from models import AudioData, TranscriptionData


class AudioWorkerLifetimeTests(unittest.TestCase):
    def make_audio_context(self):
        self.path = None
        self.closed = threading.Event()

        @contextmanager
        def isolated_audio(*args):
            with tempfile.TemporaryDirectory(prefix="test-speech-") as directory:
                self.path = Path(directory) / "validated.wav"
                self.path.write_bytes(b"validated test audio")
                try:
                    yield str(self.path), str(self.path)
                finally:
                    self.closed.set()

        return isolated_audio

    def test_parallel_failure_waits_for_other_worker_before_cleanup(self):
        azure_failed, whisper_entered = threading.Event(), threading.Event()
        allow_read, whisper_finished = threading.Event(), threading.Event()

        def azure(*args):
            azure_failed.set()
            raise RuntimeError("mock assessment failed")

        def whisper(path):
            whisper_entered.set()
            self.assertTrue(allow_read.wait(2))
            self.assertFalse(self.closed.is_set())
            self.assertEqual(Path(path).read_bytes(), b"validated test audio")
            whisper_finished.set()
            return "hola"

        modules = {
            "pronunciationChecking": SimpleNamespace(correct_pronunciation_azure=azure),
            "whisperIPAtranscription": SimpleNamespace(transcribe=whisper),
        }
        data = TranscriptionData(base64_data="YQ==", sentence="hola", dialect="latam")
        with patch("audio_security.validated_audio", side_effect=self.make_audio_context()), patch.dict(sys.modules, modules):
            with ThreadPoolExecutor(max_workers=1) as executor:
                result = executor.submit(main.assessment_worker, data)
                try:
                    self.assertTrue(azure_failed.wait(1))
                    self.assertTrue(whisper_entered.wait(1))
                    self.assertFalse(result.done())
                    self.assertFalse(self.closed.is_set())
                    self.assertTrue(self.path.exists())
                finally:
                    allow_read.set()
                with self.assertRaisesRegex(RuntimeError, "mock assessment failed"):
                    result.result(timeout=2)
        self.assertTrue(whisper_finished.is_set())
        self.assertTrue(self.closed.is_set())
        self.assertFalse(self.path.exists())

    def test_parallel_success_preserves_result_and_cleans_directory(self):
        azure_done, whisper_done = threading.Event(), threading.Event()

        def azure(sentence, path, dialect):
            self.assertEqual(Path(path).read_bytes(), b"validated test audio")
            azure_done.set()
            return [["h", "True", "True", ""]]

        def whisper(path):
            self.assertEqual(Path(path).read_bytes(), b"validated test audio")
            whisper_done.set()
            return "ola"

        def attach(sentence, dialect, output, heard):
            self.assertTrue(azure_done.is_set() and whisper_done.is_set())
            self.assertTrue(self.path.exists())
            self.assertEqual(heard, "ola")
            return [row + [None] for row in output]

        modules = {
            "pronunciationChecking": SimpleNamespace(correct_pronunciation_azure=azure, attach_heard_phonemes=attach),
            "whisperIPAtranscription": SimpleNamespace(transcribe=whisper),
        }
        with patch("audio_security.validated_audio", side_effect=self.make_audio_context()), patch.dict(sys.modules, modules):
            data = TranscriptionData(base64_data="YQ==", sentence="hola", dialect="latam")
            self.assertEqual(main.assessment_worker(data), [["h", "True", "True", "", None]])
        self.assertTrue(self.closed.is_set())
        self.assertFalse(self.path.exists())

    def test_transcription_worker_returns_json_and_closes_upload(self):
        observed_files = []

        def transcribe(**kwargs):
            observed_files.append(kwargs["file"])
            self.assertEqual(kwargs["file"].read(), b"validated test audio")
            self.assertFalse(self.closed.is_set())
            return "¡Hola, España!"

        client = MagicMock()
        client.audio.transcriptions.create.side_effect = transcribe
        factory = MagicMock()
        factory.return_value.__enter__.return_value = client
        with patch("audio_security.validated_audio", side_effect=self.make_audio_context()), patch.dict(sys.modules, {"openai": SimpleNamespace(OpenAI=factory)}):
            self.assertEqual(main.transcribe_worker(AudioData(base64_data="YQ==")), {"transcript": "¡Hola, España!"})
        self.assertEqual(factory.call_args.kwargs["timeout"], 30)
        self.assertEqual(factory.call_args.kwargs["max_retries"], 0)
        self.assertTrue(observed_files[0].closed)
        self.assertFalse(self.path.exists())


class CancelledAssessmentLifetimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_route_cancellation_waits_for_both_workers_and_cleanup(self):
        azure_entered, whisper_entered = threading.Event(), threading.Event()
        azure_finished, whisper_finished = threading.Event(), threading.Event()
        finish = threading.Event()
        closed = threading.Event()
        paths = []

        @contextmanager
        def isolated_audio(*args):
            with tempfile.TemporaryDirectory(prefix="test-cancelled-speech-") as directory:
                path = Path(directory) / "validated.wav"
                paths.append(path)
                path.write_bytes(b"validated test audio")
                try:
                    yield str(path), str(path)
                finally:
                    self.assertTrue(azure_finished.is_set() and whisper_finished.is_set())
                    closed.set()

        def azure(sentence, path, dialect):
            azure_entered.set()
            self.assertTrue(finish.wait(2))
            self.assertEqual(Path(path).read_bytes(), b"validated test audio")
            azure_finished.set()
            return [["h", "True", "True", ""]]

        def whisper(path):
            whisper_entered.set()
            self.assertTrue(finish.wait(2))
            self.assertEqual(Path(path).read_bytes(), b"validated test audio")
            whisper_finished.set()
            return "ola"

        modules = {
            "pronunciationChecking": SimpleNamespace(correct_pronunciation_azure=azure, attach_heard_phonemes=lambda sentence, dialect, output, heard: output),
            "whisperIPAtranscription": SimpleNamespace(transcribe=whisper),
        }
        with patch("audio_security.validated_audio", side_effect=isolated_audio), patch.dict(sys.modules, modules):
            data = TranscriptionData(base64_data="YQ==", sentence="hola", dialect="latam")
            task = asyncio.create_task(main.checkPronunciation(data))
            try:
                self.assertTrue(await asyncio.to_thread(azure_entered.wait, 1))
                self.assertTrue(await asyncio.to_thread(whisper_entered.wait, 1))
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
                await asyncio.sleep(0)
                self.assertFalse(task.done())
                self.assertFalse(closed.is_set())
                self.assertTrue(paths[0].exists())
            finally:
                finish.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertTrue(closed.is_set())
        self.assertFalse(paths[0].exists())


if __name__ == "__main__":
    unittest.main()
