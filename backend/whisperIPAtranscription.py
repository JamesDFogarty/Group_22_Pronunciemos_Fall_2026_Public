"""
whisperIPAtranscription.py

Transcribes audio directly into IPA phonemes (no reference text needed)
using the neurlang/ipa-whisper-base model. Used to see what the student
actually said, as opposed to Azure's pronunciation-assessment score which
only measures how well they matched the REFERENCE phonemes.

The model/processor are initialized once, on the first actual inference.
Importing the application or running offline tests never downloads a model.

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
import threading

import scipy.io.wavfile
import scipy.signal
import numpy as np
import os
MODEL_PATH = os.environ.get("IPA_MODEL_PATH", "neurlang/ipa-whisper-base")

WHISPER_SAMPLING_RATE = 16000

processor = None
model = None
# A thread lock also protects synchronous callers and independent event loops.
# It stays held inside the worker until inference actually finishes, including
# when the originating request is cancelled.
whisper_lock = threading.RLock()


def _ensure_model_loaded():
	global processor, model
	if model is None:
		from transformers import WhisperProcessor, WhisperForConditionalGeneration
		loaded_processor = WhisperProcessor.from_pretrained(MODEL_PATH)
		loaded_model = WhisperForConditionalGeneration.from_pretrained(MODEL_PATH)
		loaded_model.config.forced_decoder_ids = None
		loaded_model.config.suppress_tokens = []
		loaded_model.generation_config.forced_decoder_ids = None
		loaded_model.generation_config.language = "es"
		loaded_model.generation_config._from_model_config = True
		processor, model = loaded_processor, loaded_model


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
	with whisper_lock:
		_ensure_model_loaded()
		input_features = processor(arr, sampling_rate=WHISPER_SAMPLING_RATE, return_tensors="pt").input_features
		predicted_ids = model.generate(input_features)
		transcription = processor.batch_decode(predicted_ids, skip_special_tokens=False)
		return transcription[0]


async def transcribe_async(filepath):
	"""Run off-loop and finish file/model work before honoring cancellation."""
	worker = asyncio.create_task(asyncio.to_thread(transcribe, filepath))
	try:
		return await asyncio.shield(worker)
	except asyncio.CancelledError:
		# Repeated cancellation must not release the caller's temporary files
		# while this worker is still reading them.
		while not worker.done():
			try:
				await asyncio.shield(worker)
			except asyncio.CancelledError:
				continue
			except Exception:
				break
		if worker.done() and not worker.cancelled():
			worker.exception()
		raise


def transcribe(filepath):
	"""Concurrency-safe synchronous entry point for the API's speech worker."""
	arr = _load_and_resample(filepath)
	return _run_inference(arr)
