"""Offline audio tests: no model downloads or remote speech/AI calls."""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException
import audio_security as audio


def wav_bytes(seconds=1):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(audio.PCM_SAMPLE_RATE)
        wav.writeframes(b"\x00\x00" * int(seconds * audio.PCM_SAMPLE_RATE))
    return buffer.getvalue()


class Base64ValidationTests(unittest.TestCase):
    def assert_status(self, code, function, *args):
        with self.assertRaises(HTTPException) as raised:
            function(*args)
        self.assertEqual(raised.exception.status_code, code)

    def test_plain_base64_and_browser_data_urls(self):
        encoded = base64.b64encode(b"recorded bytes").decode()
        self.assertEqual(audio.decode_audio(encoded, "audio/webm;codecs=opus"), b"recorded bytes")
        self.assertEqual(audio.decode_audio("data:audio/webm;codecs=opus;base64," + encoded, "audio/webm"), b"recorded bytes")

    def test_empty_malformed_and_noncanonical_base64(self):
        for encoded in (None, 4, "", "!!!!", "YWJj\n", "YW Jj", "YWJj====", "Zh==", "áááá", "data:audio/webm;base64,", "data:audio/webm,AAAA"):
            with self.subTest(encoded=encoded):
                self.assert_status(400, audio.decode_audio, encoded, "audio/webm")

    def test_mime_restriction_and_conflicting_data_url(self):
        for mime_type in (None, "", "video/mp4", "text/html", "audio/flac"):
            self.assert_status(415, audio.decode_audio, "AAAA", mime_type)
        self.assert_status(415, audio.decode_audio, "data:audio/ogg;base64,AAAA", "audio/webm")

    def test_two_mib_exact_limit_and_oversize(self):
        limit = b"x" * audio.MAX_AUDIO_BYTES
        self.assertEqual(audio.decode_audio(base64.b64encode(limit).decode(), "audio/wav"), limit)
        self.assert_status(413, audio.decode_audio, base64.b64encode(limit + b"x").decode(), "audio/wav")
        self.assert_status(413, audio.decode_audio, "A" * (audio.MAX_ENCODED_AUDIO_LENGTH + 129), "audio/wav")


class IsolatedAudioTests(unittest.TestCase):
    def setUp(self):
        self.paths = []
        self.metadata = {"format": {"format_name": "wav", "duration": "1"}, "streams": [{"codec_type": "audio"}]}
        self.output = wav_bytes()
        self.which = patch.object(audio.shutil, "which", side_effect=lambda command: command).start()
        self.run = patch.object(audio.subprocess, "run", side_effect=self.fake_run).start()
        self.addCleanup(patch.stopall)

    def fake_run(self, command, **kwargs):
        self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
        self.assertTrue(kwargs["check"])
        self.assertLessEqual(kwargs["timeout"], 15)
        self.assertIn("-protocol_whitelist", command)
        self.assertIn("-format_whitelist", command)
        if command[0] == "ffprobe":
            self.paths.append(Path(command[-1]).parent)
            return SimpleNamespace(stdout=json.dumps(self.metadata).encode())
        Path(command[-1]).write_bytes(self.output)
        return SimpleNamespace(stdout=b"")

    def assert_cleaned(self):
        self.assertTrue(self.paths)
        self.assertTrue(all(not path.exists() for path in self.paths))

    def test_unique_files_and_cleanup_after_success(self):
        with audio.validated_audio(b"mock audio", "audio/wav") as (original_a, wav_a):
            with audio.validated_audio(b"mock audio", "audio/wav") as (original_b, wav_b):
                self.assertNotEqual(Path(original_a).parent, Path(original_b).parent)
                self.assertEqual(Path(original_a).read_bytes(), b"mock audio")
                self.assertEqual(Path(wav_a).read_bytes(), self.output)
                self.assertTrue(Path(wav_b).exists())
            self.assertTrue(Path(wav_a).exists())
        self.assert_cleaned()

    def test_cleanup_after_speech_worker_failure(self):
        with self.assertRaisesRegex(RuntimeError, "mock speech failed"):
            with audio.validated_audio(b"mock audio", "audio/wav"):
                raise RuntimeError("mock speech failed")
        self.assert_cleaned()

    def test_rejects_actual_unsupported_container_and_missing_audio(self):
        for metadata in (
            {"format": {"format_name": "hls"}, "streams": [{"codec_type": "audio"}]},
            {"format": {"format_name": "wav"}, "streams": []},
            {"format": {"format_name": "mp4"}, "streams": [{"codec_type": "video"}]},
        ):
            self.metadata = metadata
            with self.assertRaises(HTTPException) as raised:
                with audio.validated_audio(b"mock audio", "audio/webm"):
                    self.fail("Invalid audio must not reach a speech service")
            self.assertEqual(raised.exception.status_code, 415)
        self.assert_cleaned()

    def test_duration_metadata_rejected_before_decode(self):
        self.metadata["format"]["duration"] = "30.1"
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(b"mock audio", "audio/wav"):
                pass
        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(self.run.call_count, 1)
        self.assert_cleaned()

    def test_decode_duration_checked_even_without_metadata(self):
        self.metadata["format"] = {"format_name": "matroska,webm"}
        self.output = wav_bytes(30.05)
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(b"mock audio", "audio/webm"):
                pass
        self.assertEqual(raised.exception.status_code, 422)
        self.assert_cleaned()

    def test_browser_webm_without_duration_is_accepted_after_decode(self):
        self.metadata["format"] = {"format_name": "matroska,webm"}
        with audio.validated_audio(b"mock audio", "audio/webm") as (_, wav):
            self.assertTrue(Path(wav).exists())
        self.assert_cleaned()

    def test_invalid_or_truncated_decoded_wav_rejected(self):
        for output in (b"not a WAV", wav_bytes()[:-20], wav_bytes(0)):
            self.output = output
            with self.assertRaises(HTTPException) as raised:
                with audio.validated_audio(b"mock audio", "audio/wav"):
                    pass
            self.assertEqual(raised.exception.status_code, 415)
        self.assert_cleaned()

    def test_decoder_failure_and_timeout_cleanup_and_safe_errors(self):
        for failure, status in (
            (subprocess.CalledProcessError(1, ["private-file"], stderr=b"sensitive transcript"), 415),
            (subprocess.TimeoutExpired(["private-file"], 5, output=b"sensitive transcript"), 422),
        ):
            def fail_after_probe(command, **kwargs):
                if command[0] == "ffprobe":
                    return self.fake_run(command, **kwargs)
                raise failure
            self.run.side_effect = fail_after_probe
            with self.assertRaises(HTTPException) as raised:
                with audio.validated_audio(b"mock audio", "audio/wav"):
                    pass
            self.assertEqual(raised.exception.status_code, status)
            self.assertNotIn("sensitive", raised.exception.detail)
            self.assertNotIn("private-file", raised.exception.detail)
        self.assert_cleaned()

    def test_missing_decoder_returns_503(self):
        self.which.side_effect = lambda command: None
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(b"mock audio", "audio/wav"):
                pass
        self.assertEqual(raised.exception.status_code, 503)

    def test_byte_input_limit_checked_before_decoder(self):
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(b"x" * (audio.MAX_AUDIO_BYTES + 1), "audio/wav"):
                pass
        self.assertEqual(raised.exception.status_code, 413)
        self.run.assert_not_called()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg/ffprobe unavailable on this test host")
class RealDecoderTests(unittest.TestCase):
    def test_real_wav_decode_and_long_audio_rejection(self):
        with audio.validated_audio(wav_bytes(0.25), "audio/wav") as (original, converted):
            directory = Path(original).parent
            with wave.open(converted, "rb") as wav:
                self.assertEqual(wav.getnframes(), 4000)
        self.assertFalse(directory.exists())
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(wav_bytes(31), "audio/wav"):
                pass
        self.assertEqual(raised.exception.status_code, 422)

    def test_actual_invalid_audio_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            with audio.validated_audio(b"not actually WAV", "audio/wav"):
                pass
        self.assertEqual(raised.exception.status_code, 415)


class WhisperSafetyTests(unittest.TestCase):
    def test_concurrent_sync_model_calls_are_serialized(self):
        import whisperIPAtranscription as whisper
        counter = {"active": 0, "peak": 0}

        def generate(features):
            counter["active"] += 1
            counter["peak"] = max(counter["peak"], counter["active"])
            time.sleep(0.02)
            counter["active"] -= 1
            return [1]

        processor = MagicMock(return_value=SimpleNamespace(input_features=[1]))
        processor.batch_decode.return_value = ["español"]
        with patch.object(whisper, "_ensure_model_loaded"), patch.object(whisper, "processor", processor), patch.object(whisper, "model", SimpleNamespace(generate=generate)), patch.object(whisper, "_load_and_resample", return_value=[0]):
            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(whisper.transcribe, ["mock.wav"] * 4))
        self.assertEqual(counter["peak"], 1)
        self.assertEqual(results, ["español"] * 4)


class WhisperCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_async_wrapper_waits_for_file_worker(self):
        import whisperIPAtranscription as whisper
        entered = threading.Event()
        finish = threading.Event()

        def worker(path):
            entered.set()
            finish.wait(2)
            return "español"

        with patch.object(whisper, "transcribe", side_effect=worker):
            task = asyncio.create_task(whisper.transcribe_async("isolated.wav"))
            await asyncio.to_thread(entered.wait, 1)
            task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            finish.set()
            with self.assertRaises(asyncio.CancelledError):
                await task


class AzureDeadlineTests(unittest.TestCase):
    def test_timed_out_worker_retains_capacity_until_it_finishes(self):
        import azureIPAtranscription as azure
        finish = threading.Event()
        slots = threading.BoundedSemaphore(1)
        recognizer = SimpleNamespace(recognize_once=lambda: finish.wait(2))
        try:
            with patch.object(azure, "_speech_slots", slots):
                with self.assertRaises(HTTPException) as raised:
                    azure._recognize_with_deadline(recognizer, (), time.monotonic() + 0.02)
                self.assertEqual(raised.exception.status_code, 503)
                with self.assertRaises(HTTPException):
                    azure._recognize_with_deadline(recognizer, (), time.monotonic() + 0.02)
                self.assertFalse(slots.acquire(blocking=False))
                finish.set()
                self.assertTrue(slots.acquire(timeout=1))
                slots.release()
        finally:
            finish.set()

    def test_sdk_gets_memory_audio_no_logs_and_escaped_reference_json(self):
        import azureIPAtranscription as azure
        speech_config = MagicMock()
        stream = MagicMock()
        assessment = SimpleNamespace(words=[SimpleNamespace(phonemes=[SimpleNamespace(accuracy_score=90), SimpleNamespace(accuracy_score=20)])])
        sdk = SimpleNamespace(
            SpeechConfig=MagicMock(return_value=speech_config),
            PropertyId=SimpleNamespace(SpeechServiceConnection_InitialSilenceTimeoutMs=1, SpeechServiceConnection_EndSilenceTimeoutMs=2, SpeechServiceConnection_EnableAudioLogging=3),
            audio=SimpleNamespace(AudioStreamFormat=MagicMock(), PushAudioInputStream=MagicMock(return_value=stream), AudioConfig=MagicMock()),
            SpeechRecognizer=MagicMock(return_value=SimpleNamespace(recognize_once=lambda: SimpleNamespace(reason="recognized"))),
            PronunciationAssessmentConfig=MagicMock(), PronunciationAssessmentResult=MagicMock(return_value=assessment),
            ResultReason=SimpleNamespace(Canceled="canceled"),
        )
        sentence = 'La niña dice "sí".'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "validated.wav"
            path.write_bytes(wav_bytes(0.1))
            with patch.object(azure, "speechsdk", sdk):
                self.assertEqual(azure.azure_transcribe(str(path), sentence, "latam"), [True, False])
        stream.write.assert_called_once()
        sdk.audio.AudioConfig.assert_called_once_with(stream=stream)
        config_json = sdk.PronunciationAssessmentConfig.call_args.kwargs["json_string"]
        self.assertEqual(json.loads(config_json)["referenceText"], sentence)
        speech_config.set_property.assert_any_call(3, "false")


if __name__ == "__main__":
    unittest.main()
