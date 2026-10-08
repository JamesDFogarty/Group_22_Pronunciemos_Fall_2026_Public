"""Bounded audio validation and per-request files.

Keep ``validated_audio`` open for the complete synchronous speech worker. It
never uses shared filenames, and its directory is removed on every exit path.
Both ffprobe and ffmpeg must be installed by the backend's normal deployment.
"""

import base64
import binascii
from contextlib import contextmanager
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

from fastapi import HTTPException


MAX_AUDIO_BYTES = 2 * 1024 * 1024
MAX_ENCODED_AUDIO_LENGTH = 4 * ((MAX_AUDIO_BYTES + 2) // 3)
MAX_AUDIO_SECONDS = 30
PCM_SAMPLE_RATE = 16000
PROBE_TIMEOUT_SECONDS = 5
DECODE_TIMEOUT_SECONDS = 15

MIME_EXTENSIONS = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".mp4",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
}
ALLOWED_FORMATS = {"matroska", "webm", "ogg", "mov", "mp4", "m4a", "3gp", "3g2", "mj2", "mp3", "wav"}
FORMAT_WHITELIST = ",".join(sorted(ALLOWED_FORMATS))


def normalize_mime_type(mime_type):
    if not isinstance(mime_type, str) or len(mime_type) > 100:
        raise HTTPException(415, "Unsupported recording format.")
    normalized = mime_type.split(";", 1)[0].strip().lower()
    if normalized not in MIME_EXTENSIONS:
        raise HTTPException(415, "Unsupported recording format.")
    return normalized


def decode_audio(base64_data, mime_type="audio/webm"):
    """Decode strict base64 without accepting whitespace, junk or empty audio."""
    mime_type = normalize_mime_type(mime_type)
    if not isinstance(base64_data, str) or not base64_data:
        raise HTTPException(400, "Recording is empty or malformed.")
    # Bound the full string before any split or base64 allocation. A data URL
    # header is small and cannot be used to evade the decoded byte limit.
    if len(base64_data) > MAX_ENCODED_AUDIO_LENGTH + 128:
        raise HTTPException(413, "Recording exceeds the 2 MiB limit.")
    if base64_data.startswith("data:"):
        header, separator, base64_data = base64_data.partition(",")
        if not separator or len(header) > 120 or not header.endswith(";base64"):
            raise HTTPException(400, "Recording is empty or malformed.")
        if normalize_mime_type(header[5:-7]) != mime_type:
            raise HTTPException(415, "Recording format does not match its data URL.")
    if not base64_data:
        raise HTTPException(400, "Recording is empty or malformed.")
    if len(base64_data) > MAX_ENCODED_AUDIO_LENGTH:
        raise HTTPException(413, "Recording exceeds the 2 MiB limit.")
    try:
        decoded = base64.b64decode(base64_data, validate=True)
    except (binascii.Error, ValueError, UnicodeEncodeError):
        raise HTTPException(400, "Recording is empty or malformed.") from None
    if not decoded:
        raise HTTPException(400, "Recording is empty or malformed.")
    if len(decoded) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording exceeds the 2 MiB limit.")
    if base64.b64encode(decoded).decode("ascii") != base64_data:
        raise HTTPException(400, "Recording is empty or malformed.")
    return decoded


def _run_decoder(command, timeout):
    try:
        return subprocess.run(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, check=True, timeout=timeout,
        )
    except FileNotFoundError:
        raise HTTPException(503, "Audio processing is temporarily unavailable.") from None
    except subprocess.TimeoutExpired:
        # subprocess.run kills and waits for its child before raising; directory
        # cleanup therefore cannot race an active decoder.
        raise HTTPException(422, "Recording could not be decoded within the time limit.") from None
    except subprocess.CalledProcessError:
        raise HTTPException(415, "Recording is not valid supported audio.") from None


def _probe_audio(path, executable):
    result = _run_decoder([
        executable, "-v", "error", "-max_alloc", "33554432",
        "-protocol_whitelist", "file,pipe", "-format_whitelist", FORMAT_WHITELIST,
        "-probesize", str(MAX_AUDIO_BYTES), "-analyzeduration", "5000000",
        "-select_streams", "a:0", "-show_entries",
        "format=format_name,duration:stream=codec_type,duration", "-of", "json", str(path),
    ], PROBE_TIMEOUT_SECONDS)
    try:
        metadata = json.loads(result.stdout)
        media_format = metadata["format"]
        streams = metadata["streams"]
        names = set(media_format["format_name"].split(","))
        if not names or not names <= ALLOWED_FORMATS or not streams:
            raise ValueError
        if streams[0].get("codec_type") != "audio":
            raise ValueError
        for source in (media_format, streams[0]):
            duration = source.get("duration")
            if duration in (None, "N/A"):
                continue  # Browser WebM commonly has no duration metadata.
            duration = float(duration)
            if not math.isfinite(duration) or duration <= 0:
                raise ValueError
            if duration > MAX_AUDIO_SECONDS:
                raise HTTPException(422, "Recording must be 30 seconds or shorter.")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(415, "Recording is not valid supported audio.") from None


@contextmanager
def validated_audio(data, mime_type="audio/webm"):
    """Yield isolated original/WAV paths after real, bounded audio decoding.

    Decoding a fraction beyond the limit detects long audio even when container
    duration metadata is missing or dishonest. Fixed mono PCM output, decoder
    timeouts, a file-size cap and single-threaded decoding bound the work.
    """
    mime_type = normalize_mime_type(mime_type)
    audio = decode_audio(data, mime_type) if isinstance(data, str) else data
    if not isinstance(audio, bytes) or not audio:
        raise HTTPException(400, "Recording is empty or malformed.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording exceeds the 2 MiB limit.")
    ffprobe, ffmpeg = shutil.which("ffprobe"), shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise HTTPException(503, "Audio processing is temporarily unavailable.")
    with tempfile.TemporaryDirectory(prefix="pronunciemos-audio-") as directory:
        input_path = Path(directory) / ("recording" + MIME_EXTENSIONS[mime_type])
        wav_path = Path(directory) / "validated.wav"
        input_path.write_bytes(audio)
        _probe_audio(input_path, ffprobe)
        _run_decoder([
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
            "-max_alloc", "33554432", "-threads", "1", "-filter_threads", "1",
            "-protocol_whitelist", "file,pipe", "-format_whitelist", FORMAT_WHITELIST,
            "-probesize", str(MAX_AUDIO_BYTES), "-analyzeduration", "5000000",
            "-i", str(input_path), "-map", "0:a:0", "-vn", "-sn", "-dn",
            "-t", str(MAX_AUDIO_SECONDS + 0.05), "-ac", "1", "-ar", str(PCM_SAMPLE_RATE),
            "-c:a", "pcm_s16le", "-threads", "1", "-fs", "1000000", "-y", str(wav_path),
        ], DECODE_TIMEOUT_SECONDS)
        try:
            with wave.open(str(wav_path), "rb") as wav:
                frames = wav.getnframes()
                if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != PCM_SAMPLE_RATE:
                    raise ValueError
                if frames <= 0:
                    raise ValueError
                if frames > MAX_AUDIO_SECONDS * PCM_SAMPLE_RATE:
                    raise HTTPException(422, "Recording must be 30 seconds or shorter.")
                if len(wav.readframes(frames)) != frames * 2:
                    raise ValueError
        except (wave.Error, EOFError, ValueError, OSError):
            raise HTTPException(415, "Recording is not valid supported audio.") from None
        yield str(input_path), str(wav_path)
