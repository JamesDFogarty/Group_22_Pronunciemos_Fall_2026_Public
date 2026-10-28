import os 
import azure.cognitiveservices.speech as speechsdk
import re
import json
import threading
import time
import wave

from fastapi import HTTPException


SPEECH_TIMEOUT_SECONDS = 40
_speech_slots = threading.BoundedSemaphore(4)
DEFAULT_ACCURACY_THRESHOLD = 75


def _recognize_with_deadline(recognizer, resources, deadline):
	"""Bound SDK waiting without leaving a timed-out SDK reading temp files.

	The SDK receives already-read PCM in memory. A timed-out daemon retains its
	capacity slot and audio resources until it exits, bounding lingering calls.
	"""
	if not _speech_slots.acquire(blocking=False):
		raise HTTPException(503, "Speech assessment is temporarily unavailable.")
	finished = threading.Event()
	state = {}

	def recognize():
		try:
			# Keep the SDK stream/config alive through the native call.
			state["result"] = recognizer.recognize_once()
		except Exception:
			state["failed"] = True
		finally:
			_ = resources
			_speech_slots.release()
			finished.set()

	worker = threading.Thread(target=recognize, name="speech-assessment", daemon=True)
	try:
		worker.start()
	except Exception:
		_speech_slots.release()
		raise HTTPException(503, "Speech assessment is temporarily unavailable.") from None
	if not finished.wait(max(0, deadline - time.monotonic())):
		raise HTTPException(503, "Speech assessment timed out. Please try again.")
	if state.get("failed"):
		raise HTTPException(503, "Speech assessment is temporarily unavailable.")
	return state["result"]

# Get accuracy of each IPA symbol of correct pronunciation from Azure's Pronunciation Assessment tool
def azure_transcribe(filepath, sentence, dialect, threshold=DEFAULT_ACCURACY_THRESHOLD):
	deadline = time.monotonic() + SPEECH_TIMEOUT_SECONDS
	speech_config = speechsdk.SpeechConfig(subscription=os.getenv("AZURE_API_KEY"), endpoint=os.getenv("AZURE_ENDPOINT"))
	speech_config.set_property(speechsdk.PropertyId.SpeechServiceConnection_InitialSilenceTimeoutMs, "10000")
	speech_config.set_property(speechsdk.PropertyId.SpeechServiceConnection_EndSilenceTimeoutMs, "1500")
	speech_config.set_property(speechsdk.PropertyId.SpeechServiceConnection_EnableAudioLogging, "false")
	# Consume the isolated, validated WAV fully before starting the SDK. It
	# cannot continue accessing temporary files after an external-call timeout.
	with wave.open(filepath, "rb") as wav:
		stream_format = speechsdk.audio.AudioStreamFormat(
			samples_per_second=wav.getframerate(), bits_per_sample=wav.getsampwidth() * 8,
			channels=wav.getnchannels(),
		)
		pcm = wav.readframes(wav.getnframes())
	stream = speechsdk.audio.PushAudioInputStream(stream_format=stream_format)
	stream.write(pcm)
	stream.close()
	audio_config = speechsdk.audio.AudioConfig(stream=stream)
	lang = ""
	if dialect == "spain":
		lang = "es-ES"
	else:
		lang = "es-MX"
	input_sentence = sentence
	if dialect == "argentina":
		# Preprocess input string to add in features of Argentinian Spanish
		# Aspiration of s before consonants, and sheismo
		input_sentence = input_sentence.lower()
		input_sentence = input_sentence.replace("ll", "sh")
		input_sentence = input_sentence.replace("ñ", "ni")
		input_sentence = re.sub(r'y([aeiouyáéíóú])', r'sh\1', input_sentence)
		input_sentence = re.sub(r's([bcdfgjklmnpqrtvwxz])', r'\1', input_sentence)
		input_sentence = re.sub(r's(\W+[bcdfgjklmnpqrstvwxz])', r'h\1', input_sentence)

	elif dialect == "puerto_rico":
		# Preprocess input string to add in features of Puerto Rican Spanish
		# Aspiration of final s and final d, aspiration of s before consonants, aspiration of intervocalic d
		# r at end of syllables before consonants -> l
		input_sentence = input_sentence.lower()
		input_sentence = re.sub(r'[sd]([\W$])', r'h\1', input_sentence, flags=re.MULTILINE)
		input_sentence = re.sub(r's([bcdfgjklmnpqrstvwxz])', r'\1', input_sentence)
		input_sentence = re.sub(r'([aeiouyáéíóú])d([aeiouyáéíóú])', r'\1h\2', input_sentence)
		input_sentence = re.sub(r'([aeiouyáéíóú])r([bcdfgjklmnpqtvwxz])', r'\1l\2', input_sentence)

	speech_recognizer = speechsdk.SpeechRecognizer(speech_config=speech_config, language=lang, audio_config=audio_config)
	pronunciation_config = speechsdk.PronunciationAssessmentConfig(
		json_string=json.dumps({"referenceText": input_sentence, "gradingSystem": "HundredMark", "granularity": "Phoneme", "phonemeAlphabet": "IPA"})
		)
	

	pronunciation_config.apply_to(speech_recognizer)
	speech_recognition_result = _recognize_with_deadline(speech_recognizer, (stream, audio_config), deadline)
	if speech_recognition_result.reason == speechsdk.ResultReason.Canceled:
		raise HTTPException(503, "Speech assessment is temporarily unavailable.")

	pronunciation_assessment_result = speechsdk.PronunciationAssessmentResult(speech_recognition_result)

	pronounced_correctly = []

	try:
		for word in pronunciation_assessment_result.words:
			for phoneme in word.phonemes:
				pronounced_correctly.append(phoneme.accuracy_score >= threshold)
	except Exception:
		speech_recognition_result = _recognize_with_deadline(speech_recognizer, (stream, audio_config), deadline)
		if speech_recognition_result.reason == speechsdk.ResultReason.Canceled:
			raise HTTPException(503, "Speech assessment is temporarily unavailable.")

		pronunciation_assessment_result = speechsdk.PronunciationAssessmentResult(speech_recognition_result)
		if (hasattr(pronunciation_assessment_result, "words")):
			for word in pronunciation_assessment_result.words:
				for phoneme in word.phonemes:
					pronounced_correctly.append(phoneme.accuracy_score >= threshold)

	return pronounced_correctly
