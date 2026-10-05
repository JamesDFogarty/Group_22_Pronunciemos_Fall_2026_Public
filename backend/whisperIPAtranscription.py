"""
whisperIPAtranscription.py

Transcribes audio directly into IPA phonemes (no reference text needed)
using the neurlang/ipa-whisper-base model. Used to see what the student
actually said, as opposed to Azure's pronunciation-assessment score which
only measures how well they matched the REFERENCE phonemes.

IMPORTANT: the model/processor are loaded ONCE, here, at import time (i.e.
once when the backend starts up) - NOT inside transcribe(). Loading a
Whisper model from HuggingFace takes many seconds; doing that on every
single request (the original behavior) is what made this lesson's grading
extremely slow. Preloading means every request after startup only pays for
inference time, not load time.

CONCURRENCY: transcribe_async() is meant to run alongside Azure's call via
asyncio.gather() so the two overlap instead of running back-to-back. File
I/O/resampling has no shared state and runs unlocked; the actual model
call is serialized through `whisper_lock` because calling .generate() on
one shared model instance from multiple threads at the same time is not
something PyTorch/HF guarantee is safe. This does NOT block Azure's call -
Azure builds its own isolated SDK objects per call and has no shared
mutable state to protect.
"""

import asyncio

from transformers import WhisperProcessor, WhisperForConditionalGeneration
import scipy.io.wavfile
import scipy.signal
import numpy as np
import os
MODEL_PATH = os.environ.get("IPA_MODEL_PATH", "neurlang/ipa-whisper-base")

WHISPER_SAMPLING_RATE = 16000

print("Loading IPA Whisper model (neurlang/ipa-whisper-base) - one-time startup cost...")
processor = WhisperProcessor.from_pretrained(MODEL_PATH)
model = WhisperForConditionalGeneration.from_pretrained(MODEL_PATH)
model.config.forced_decoder_ids = None
model.config.suppress_tokens = []
model.generation_config.forced_decoder_ids = None
model.generation_config.language = "es"
model.generation_config._from_model_config = True
print("IPA Whisper model loaded.")

# Serializes calls to model.generate() across concurrent requests. Does NOT
# gate Azure's call - only Whisper inference on the shared model instance.
whisper_lock = asyncio.Lock()


def pcm2float(sig, dtype='float32'):
	"""Convert PCM signal to floating point with a range from -1 to 1.
	Use dtype='float32' for single precision."""
	sig = np.asarray(sig)
	if sig.dtype.kind not in 'iu':
		raise TypeError("'sig' must be an array of integers")
	dtype = np.dtype(dtype)
	if dtype.kind != 'f':
		raise TypeError("'dtype' must be a floating point type")

	i = np.iinfo(sig.dtype)
	abs_max = 2 ** (i.bits - 1)
	offset = i.min + abs_max
	return (sig.astype(dtype) - offset) / abs_max


def _load_and_resample(filepath):
	"""File I/O + resampling only. No shared/global state touched, so this
	is safe to run unlocked and concurrently with anything else."""
	rate, arr = scipy.io.wavfile.read(filepath)
	if arr.dtype != np.float32:
		arr = pcm2float(arr)
	if rate != WHISPER_SAMPLING_RATE:
		arr = scipy.signal.resample(arr, int(len(arr) * WHISPER_SAMPLING_RATE / rate))
	return arr


def _run_inference(arr):
	"""The actual blocking model call. Only ever called while holding
	whisper_lock (see transcribe_async) - not safe to call concurrently
	from multiple threads on its own."""
	input_features = processor(arr, sampling_rate=WHISPER_SAMPLING_RATE, return_tensors="pt").input_features
	predicted_ids = model.generate(input_features)
	transcription = processor.batch_decode(predicted_ids, skip_special_tokens=False)
	return transcription[0]


async def transcribe_async(filepath):
	"""Preferred entry point. Runs file loading unlocked (in a thread, so
	it doesn't block the event loop), then acquires whisper_lock only for
	the actual model call, and runs THAT in a thread too so it doesn't
	block the event loop while Azure's call is also in flight."""
	arr = await asyncio.to_thread(_load_and_resample, filepath)
	async with whisper_lock:
		return await asyncio.to_thread(_run_inference, arr)


def transcribe(filepath):
	"""Synchronous entry point, kept for any existing callers that aren't
	in an async context. NOT concurrency-safe on its own if called from
	multiple threads simultaneously - prefer transcribe_async() from async
	code (e.g. inside FastAPI endpoints)."""
	arr = _load_and_resample(filepath)
	return _run_inference(arr)