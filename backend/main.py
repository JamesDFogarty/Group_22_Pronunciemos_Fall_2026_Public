"""Pronunciemos API. Authentication and HTTP limits apply to every private route."""
import asyncio
import base64
import json
import logging
import os
import random
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from google.cloud.firestore_v1.base_query import FieldFilter

from models import (AudioData, BaseSchema, CoachingData, Counter, Identifier,
                    Topic, TranscriptionData, UID)
from security import SecurityMiddleware, firebase_app, finish_thread


load_dotenv()
logger = logging.getLogger("pronunciemos.api")
BASE_DIR = Path(__file__).resolve().parent
QUESTION_BANK_PATH = BASE_DIR / "question_bank.json"
development = os.environ.get("APP_ENV", "production") == "development"
app = FastAPI(
    description="API for the Spanish Pronunciation Pro Project",
    title="SPP API",
    docs_url="/docs" if development else None,
    redoc_url="/redoc" if development else None,
    openapi_url="/openapi.json" if development else None,
)
app.mount("/audio", StaticFiles(directory=str(BASE_DIR / "audio")), name="audio")
with (BASE_DIR / "accent_metadata.json").open(encoding="utf-8") as metadata:
    accent_data = json.load(metadata)

# CORS wraps the boundary so even authentication/size errors carry CORS headers.
app.add_middleware(SecurityMiddleware)
origins = ["https://chdr.cs.ucf.edu", "https://spanish-pronunciation-pro.vercel.app",
           "https://spanish-pronunciation-pro-nine.vercel.app"]
if development:
    origins += ["http://localhost:3002", "http://localhost:5173", "http://127.0.0.1:5173"]
if os.environ.get("CORS_ORIGINS"):
    origins = [origin.strip() for origin in os.environ["CORS_ORIGINS"].split(",") if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
                   allow_headers=["Authorization", "Content-Type"])


@app.exception_handler(RequestValidationError)
async def validation_error(_request, _error):
    # Pydantic's default errors include input values, potentially audio or PII.
    return JSONResponse({"detail": "Invalid request parameters."}, status_code=422)


@app.exception_handler(Exception)
async def internal_error(_request, error):
    logger.error("Request failed (%s)", type(error).__name__)
    return JSONResponse({"detail": "Service temporarily unavailable."}, status_code=503,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "Referrer-Policy": "no-referrer"})


@lru_cache(maxsize=1)
def database():
    from firebase_admin import firestore
    return firestore.client(app=firebase_app())


def stats_document(uid):
    documents = database().collection("user_stats").where(
        filter=FieldFilter("id", "==", uid)).limit(1).get(timeout=10)
    if not documents:
        raise HTTPException(404, "User statistics not found.")
    return documents[0]


def update_stats(uid, updates):
    document = stats_document(uid)
    database().collection("user_stats").document(document.id).update(updates, timeout=10)
    return JSONResponse({"message": "User statistics updated."}, status_code=201)


def normalize_bank_key(value: str) -> str:
    normalized = value.strip().lower().replace(" ", "_")

    aliases = {
        "words": "word",
        "sentence": "sentences",
    }

    return aliases.get(normalized, normalized)


def load_question_bank(path: Path):

    if not path.exists():
        raise RuntimeError(
            f"Question bank file was not found: {path}"
        )

    with path.open("r", encoding="utf-8") as bank_file:
        raw_bank = json.load(bank_file)

    loaded_bank = {}

    for chunk, lessons in raw_bank.items():
        for lesson, difficulties in lessons.items():
            for difficulty, questions in difficulties.items():

                clean_questions = []
                seen_texts = set()

                for question in questions:
                    # Support both the legacy bare-string format and the
                    # migrated {"text": ..., "ipa": {...}} format so this
                    # keeps working whether or not question_bank.json has
                    # been run through build_ipa_answer_keys.py yet.
                    if isinstance(question, str):
                        question = {"text": question, "ipa": None}

                    if not isinstance(question, dict):
                        continue

                    text = (question.get("text") or "").strip()
                    if not text or text in seen_texts:
                        continue

                    seen_texts.add(text)
                    clean_questions.append({"text": text, "ipa": question.get("ipa")})

                if not clean_questions:
                    raise ValueError(
                        f"No questions found for "
                        f"{chunk}/{lesson}/{difficulty}"
                    )

                key = (
                    normalize_bank_key(chunk),
                    normalize_bank_key(lesson),
                    normalize_bank_key(difficulty),
                )

                loaded_bank[key] = clean_questions

    return loaded_bank


QUESTION_BANK = load_question_bank(QUESTION_BANK_PATH)

question_queues = {}

last_questions = {}

question_bank_lock = asyncio.Lock()


def refill_question_queue(key):
    """
    shuffle all questions for one lesson and create a new queue
    """

    questions = QUESTION_BANK[key].copy()
    random.shuffle(questions)

    previous_question = last_questions.get(key)
    previous_text = previous_question.get("text") if previous_question else None

    if (
        len(questions) > 1
        and questions[0]["text"] == previous_text
    ):
        questions[0], questions[1] = questions[1], questions[0]

    queue = deque(questions)
    question_queues[key] = queue

    return queue

@app.get("/")
async def root_health():
    return {"message": "Pronunciemos backend is online", "status": "success"}


# Synchronous Firestore routes run in FastAPI's worker pool, never on the loop.
@app.get("/getUserStatistics")
def getUserStatistics(uid: UID):
    return JSONResponse({"user_stats": stats_document(uid).to_dict()}, status_code=201)


@app.post("/setUserStatistics")
def setUserStatistics(data: BaseSchema, request: Request):
    if data.id != request.state.uid:
        raise HTTPException(403, "User access denied.")
    collection = database().collection("user_stats")
    if collection.where(filter=FieldFilter("id", "==", data.id)).limit(1).get(timeout=10):
        raise HTTPException(409, "User statistics already exist.")
    stats = {
        "id": data.id, "accuracy_rate": 0, "combo_count": 0, "practice_sessions": 0,
        "study_streak": 0, "last_login": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "achievements": {}, "activities": [], "completed_combos": [None] * 7,
        "completed_topics": {},
    }
    # Deterministic create prevents duplicate initializations racing to reset data.
    from google.api_core.exceptions import AlreadyExists
    try:
        collection.document(data.id).create(stats, timeout=10)
    except AlreadyExists:
        raise HTTPException(409, "User statistics already exist.") from None
    return JSONResponse({"message": "User statistics initialized."}, status_code=201)


@app.patch("/updateAccuracy")
def updateAccuracy(uid: UID, new_accuracy: Annotated[int, Query(ge=0, le=100)]):
    return update_stats(uid, {"accuracy_rate": new_accuracy})


@app.patch("/updatePracticeSessions")
def updatePracticeSessions(uid: UID, new_session_value: Counter):
    return update_stats(uid, {"practice_sessions": new_session_value})


@app.patch("/updateComboCount")
def updateComboCount(uid: UID, new_combo_count: Counter):
    return update_stats(uid, {"combo_count": new_combo_count})


@app.patch("/updateStudyStreak")
def updateStudyStreak(uid: UID, new_streak: Counter):
    return update_stats(uid, {"study_streak": new_streak,
        "last_login": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")})


@app.patch("/updateAchievements")
def updateAchievements(uid: UID, achievement: Literal["0", "1", "2", "3", "4", "5", "6"]):
    document = stats_document(uid)
    achievements = document.to_dict().get("achievements", {})
    achievements[achievement] = {"completed": True,
        "completion_date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")}
    return update_stats(uid, {"achievements": achievements})


@app.patch("/updateActivityHistory")
def updateActivityHistory(uid: UID, activity: Annotated[str, Query(min_length=1, max_length=500)]):
    document = stats_document(uid)
    activities = document.to_dict().get("activities", [])[-2:]
    activities.append(activity)
    return update_stats(uid, {"activities": activities})


# Mirrors the existing lesson categories, including regional completion keys.
DEFAULT_ACCURACY_THRESHOLD = 75
DIFFICULTY_THRESHOLDS = {"complex_sentences": 70}
COMBO_LESSONS = (
    {"a", "e", "i", "o", "u"},
    {"soft_consonants", "hard_consonants", "vowel_consonant_combos"},
    {"ñ", "rr", "ll", "ch", "qu"},
    {"ai", "ue", "eu", "au", "ei", "ia", "io", "oi", "ui", "ie"},
    {"accent_marks"},
    {"regional_differences", "mexico", "spain", "argentina", "caribe"},
)
COMBO_LEVELS = ({"words", "simple_sentences", "complex_sentences"},
                {"words", "sentences"}, {"words", "sentences"},
                {"words", "sentences"}, {"regional_practice"}, {"easy", "medium", "hard"})


@app.patch("/updateCompletedCombos")
def updateCompletedCombos(uid: UID, lesson: Identifier, topic: Topic, level: Identifier):
    if lesson not in COMBO_LESSONS[topic] or level not in COMBO_LEVELS[topic]:
        raise HTTPException(422, "Invalid lesson combination.")
    document = stats_document(uid)
    combos = document.to_dict().get("completed_combos", [])
    if not isinstance(combos, list):
        raise HTTPException(503, "User progress unavailable.")
    combos += [None] * max(0, 7 - len(combos))
    if combos[topic] is None:
        combos[topic] = {}
    combos[topic][lesson + "-" + level] = True
    return update_stats(uid, {"completed_combos": combos})


@app.patch("/updateTopicProgress")
def updateTopicProgress(uid: UID, topic: Topic):
    document = stats_document(uid)
    topics = document.to_dict().get("completed_topics", {})
    topics[str(topic)] = True
    return update_stats(uid, {"completed_topics": topics})


@app.post("/generateSentence")
async def generateSentence(
    chunk: Identifier,
    lesson: Identifier,
    difficulty: Identifier
):
    """
    Return one premade question without repeating questions
    until the selected bank has been exhausted.
    """

    key = (
        normalize_bank_key(chunk),
        normalize_bank_key(lesson),
        normalize_bank_key(difficulty),
    )

    async with question_bank_lock:

        # The requested combination does not exist in question_bank.json.
        if key not in QUESTION_BANK:
            raise HTTPException(
                status_code=404,
                detail="No premade questions found for this lesson.",
            )

        # Get the existing queue for this lesson.
        queue = question_queues.get(key)

        # Create and shuffle the queue when it is missing or empty.
        if not queue:
            queue = refill_question_queue(key)

        # Remove and return the next question.
        question = queue.popleft()

        # Remember it so the next cycle does not immediately repeat it.
        last_questions[key] = question

    # Return the plaintext only, matching the original API contract.
    # The "ipa" answer key stored on `question` is intentionally NOT sent
    # here: the frontend expects a bare sentence string (it worked that way
    # before question_bank.json was migrated to {text, ipa} objects), and
    # grading never reads this field anyway - /checkPronunciation always
    # recomputes the expected IPA live, per-dialect, from the sentence text
    # at check time. If you later want to show students an answer key (e.g.
    # only on the "regional differences" lesson, or behind a toggle), add a
    # separate opt-in field or endpoint rather than changing this response
    # shape again.
    return question["text"]


def transcribe_worker(data):
    from audio_security import validated_audio
    from openai import OpenAI
    with validated_audio(data.base64_data, data.mime_type) as (_source, wav):
        with OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=30, max_retries=0) as client:
            with open(wav, "rb") as recording:
                transcript = client.audio.transcriptions.create(
                    model="whisper-1", file=recording, response_format="text", language="es")
        return {"transcript": transcript if isinstance(transcript, str) else transcript.text}


@app.post("/sendVoiceNote")
async def send_voice_note(data: AudioData):
    return await finish_thread(transcribe_worker, data)


def assessment_worker(data):
    threshold = DIFFICULTY_THRESHOLDS.get(data.difficulty, DEFAULT_ACCURACY_THRESHOLD)
    from audio_security import validated_audio
    with validated_audio(data.base64_data, data.mime_type) as (_source, wav):
        import pronunciationChecking
        import whisperIPAtranscription as stt
        if data.dialect == "accent_marks":
            return pronunciationChecking.correct_pronunciation_with_accents(data.sentence, wav)
        # Executor waits for both workers, even when one fails, before the
        # TemporaryDirectory can delete their shared request-local WAV.
        with ThreadPoolExecutor(max_workers=2) as executor:
            azure = executor.submit(pronunciationChecking.correct_pronunciation_azure,
                                    data.sentence, wav, data.dialect, threshold)
            whisper = executor.submit(stt.transcribe, wav)
            output, whisper_ipa = azure.result(), whisper.result()
        return pronunciationChecking.attach_heard_phonemes(
            data.sentence, data.dialect, output, whisper_ipa)


@app.post("/checkPronunciation")
async def checkPronunciation(data: TranscriptionData):
    return await finish_thread(assessment_worker, data)


@lru_cache(maxsize=1)
def coaching_model():
    import google.generativeai as genai
    genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
    return genai.GenerativeModel(model_name="gemini-2.5-flash",
                                generation_config={"temperature": 0.4})


def coaching_worker(data):
    from contextlib import nullcontext
    from audio_security import validated_audio
    # Validate optional audio even if deterministic feedback will be enough.
    context = validated_audio(data.base64_data, data.mime_type) if data.base64_data else nullcontext(None)
    with context as paths:
        import pronunciationFeedback
        feedback = pronunciationFeedback.generate_feedback(data.azure_results, data.sentence, data.dialect)
        if not data.failed_letters:
            return {"coach_tip": "Perfect!"}
        if feedback["category"] != "general" or not paths:
            return {"coach_tip": feedback["coach_tip"], "category": feedback["category"]}
        position, marked = 0, ""
        for result in data.azure_results:
            segment = data.sentence[position:position + len(result[0])]
            marked += f"[{segment}]" if result[1] == "False" else segment
            position += len(result[0])
        prompt = [
            {"mime_type": "audio/wav", "data": Path(paths[1]).read_bytes()},
            f"High-precision grading confirmed errors in these bracketed zones: {marked} "
            f"for '{data.sentence}', focusing on '{data.dialect}'. Provide exactly two sentences "
            "of direct physical pronunciation advice in English. Focus on bracketed errors. "
            "Do not show internal analysis or numbered lists.",
        ]
        try:
            response = coaching_model().generate_content(prompt, request_options={"timeout": 10})
            return {"coach_tip": response.text.strip(), "category": "llm_fallback"}
        except Exception as exc:
            logger.warning("Coaching fallback unavailable (%s)", type(exc).__name__)
            return {"coach_tip": feedback["coach_tip"], "category": feedback["category"]}


@app.post("/get-coaching")
async def get_coaching(data: CoachingData):
    return await finish_thread(coaching_worker, data)


@app.post("/generateRegionalSentence")
async def generateRegionalSentence(topic: Literal["regional_differences"],
        region: Literal["", "mexico", "spain", "argentina", "caribe"] = ""):
    # Preserve selection from the full bank: this exercise asks the student to
    # identify a region, so filtering by the suggested region reveals the answer.
    if not accent_data:
        raise HTTPException(404, "No matching audio clips found.")
    clip = random.choice(accent_data)
    return {"sentence": clip["sentence"], "region": clip["accent"],
            "audio_url": f"audio/{clip['file']}", "clip_id": clip["id"]}


# Both supported deployment entry points use the same secured application.
root = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
root.mount("/pronunciemos", app)
