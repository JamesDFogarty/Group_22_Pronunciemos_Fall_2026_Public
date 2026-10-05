import os
import json
import base64
import uvicorn
from fastapi import FastAPI, HTTPException, Form, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import random
import librosa
import soundfile as sf
import numpy as np
import string
import asyncio
import subprocess
from collections import deque
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, auth, firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from pydantic import BaseModel

from models import LoginSchema, SignUpSchema, ChunkSchema, BaseSchema



#import pyrebase
#import config
from datetime import datetime, timezone
from google.cloud.firestore_v1.base_query import FieldFilter
from openai import OpenAI

import pronunciationChecking
import pronunciationFeedback
import ipaTransliteration as epi
import whisperIPAtranscription as stt
import random
import librosa
import soundfile as sf
import numpy as np
import string

from dotenv import load_dotenv
load_dotenv()

import requests
import traceback
import httpx

if not firebase_admin._apps:
    #check if file exists
    if os.path.exists("spanish-pronunciation-pro-firebase-adminsdk-fbsvc-c91263f812.json"):
        cred = credentials.Certificate("spanish-pronunciation-pro-firebase-adminsdk-fbsvc-c91263f812.json")
    else:
        firebase_creds_json = os.environ.get("FIREBASE_CREDENTIALS")
        temp_path = "/tmp/firebase_credentials.json"
        with open(temp_path, "w") as f:
            f.write(firebase_creds_json)
        cred = credentials.Certificate(temp_path)
    firebase_admin.initialize_app(cred)


app = FastAPI(
    root_path="/pronunciemos",
    description = "API's for the Spanish Pronunciation Pro Project",
    title = "SPP API's",
    
)

app.mount("/audio", StaticFiles(directory="audio"), name="audio")

with open("accent_metadata.json", "r", encoding="utf-8") as f:
    accent_data = json.load(f)


BASE_DIR = Path(__file__).resolve().parent

QUESTION_BANK_PATH = BASE_DIR / "question_bank.json"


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
async def root():
    return {"message": "Pronunciemos backend is online", "status": "success"}


'''
if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8080, reload=True)
'''


origins = [
    "http://localhost:3002",
    "https://chdr.cs.ucf.edu", 
    "http://chdr.cs.ucf.edu:3002",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://spanish-pronunciation-pro.vercel.app",
	"https://spanish-pronunciation-pro-nine.vercel.app"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins = origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = firestore.client()
#firebase = pyrebase.initialize_app(config.firebaseConfig)

class AudioData(BaseModel):
    base64_data: str

from typing import Optional

class TranscriptionData(BaseModel):
     sentence: str
     base64_data: str
     dialect: str
     mime_type: Optional[str] = None

"""class TranscriptionData(BaseModel):
     sentence: str
     base64_data: str
     dialect: str
"""
###
# openai import
import openai
openai.api_key = os.getenv("OPENAI_API_KEY")

#gemini import
import google.generativeai as genai
genai.configure(api_key=os.getenv("GEMINI_API_KEY"))
generation_config = {
  "temperature": 0.4,
}

model = genai.GenerativeModel(
  model_name="gemini-2.5-flash",
  generation_config=generation_config,
)


@app.post("/sendVoiceNote")
async def send_voice_note(data: AudioData):
    try:
        # Decode base64 string
        audio_bytes = base64.b64decode(data.base64_data)

        # Write to disk
        audio_file_name = "audio.webm"
        with open(audio_file_name, "wb") as f:
            f.write(audio_bytes)

        # Transcribe using OpenAI Whisper
        with open(audio_file_name, "rb") as audio_file:
            transcript = openai.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                response_format="text",
                language="es" 
            )
            print(f"DEBUG: Whisper heard: {transcript.text}")

        return transcript  # returns raw text
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Error processing audio: {str(e)}"
        )

# user statistics are display on the profile page.
@app.get("/getUserStatistics")
async def getUserStatistics(uid):
    try:

        doc_ref = db.collection('user_stats')

        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        
        return JSONResponse(content={"user_stats": query_ref[0].to_dict()},
                             status_code=201)

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error finding user statistics. {str(e)}"
        )
    
# Initialize the user statistics after the user creates an account.
@app.post("/setUserStatistics")
async def setUserStatistics(request: BaseSchema):
    try:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        
        doc_ref = db.collection('user_stats')

        data = {
            'id': request.id,
            'accuracy_rate': int(0),
            'combo_count': int(0),
            'practice_sessions': int(0),
            'study_streak': int(0),
            'last_login': date,
            'achievements': {},
            'activities': [],
            'completed_combos': [None] * 7,
            'completed_topics': {},
        }

        query_ref = doc_ref.where(filter= FieldFilter("id", "==", request.id)).get()
        if(query_ref):
                    raise HTTPException(
                    status_code=400,
                    detail= f"User statistics already exist."
                ) 
        else:
            doc = doc_ref.document()
            doc.set(data)
            return JSONResponse(content={"message": "User statistics were successfully intialized."}, 
                                    status_code = 201)
        
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error intializing user statistics {str(e)}."
        )

# After calculating the users new accuracy, update the accuracy value.
@app.patch("/updateAccuracy")
async def updateAccuracy(uid, new_accuracy: int):
    try:
        doc_ref = db.collection('user_stats')
        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        doc_id = query_ref[0].id
        doc_ref = db.collection('user_stats').document(doc_id).update({"accuracy_rate": new_accuracy})
        return JSONResponse(content={"message": f"Accuracy was successfully updated to a value of {(new_accuracy)}%" }, 
                                    status_code = 201)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error updating user accuracy. {str(e)}"
        )
    
# When the user completes a practice session, update the value.
@app.patch("/updatePracticeSessions")
async def updatePracticeSessions(uid, new_session_value):
    try:
        doc_ref = db.collection('user_stats')
        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        doc_id = query_ref[0].id
        doc_ref = db.collection('user_stats').document(doc_id).update({"practice_sessions": new_session_value})
        return JSONResponse(content={"message": f"User has successfully completed a practice session." }, 
                                    status_code = 201)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error completing practice session. {str(e)}"
        )

# When the user finishes all the chunks present in a lesson, update the amount of lessons they've completed.
@app.patch("/updateComboCount")
async def updateComboCount(uid, new_combo_count):
    try:
        doc_ref = db.collection('user_stats')
        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        doc_id = query_ref[0].id
        doc_ref = db.collection('user_stats').document(doc_id).update({"combo_count": new_combo_count})
        return JSONResponse(content={"message": f"User has successfully completed a lesson, the amount of lessons they've completed has been incremented." }, 
                                    status_code = 201)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error completing lesson. {str(e)}"
        )
    
# When a user logs in consecutively update their study streak.
@app.patch("/updateStudyStreak")
async def updateStudyStreak(uid, new_streak):
    try:
        date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        doc_ref = db.collection('user_stats')
        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        doc_id = query_ref[0].id
        doc_ref = db.collection('user_stats').document(doc_id).update({"study_streak": new_streak,
                                                                       "last_login": date})
        return JSONResponse(content={"message": f"User has logged in consecutively, study streak was incremented." }, 
                                    status_code = 201)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error updating streak. {str(e)}"
        )

# Set an achievment to true.
@app.patch("/updateAchievements")
async def updateAchievements(uid, achievement: str):
     try:
          date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

          doc_ref = db.collection('user_stats')

          query_ref = doc_ref.where(filter=FieldFilter("id", "==", uid)).get()
          
          doc = query_ref[0]
          doc_id = doc.id
          achievements = doc.to_dict().get('achievements', [])

          achievements[achievement] = {
               "completed": True,
               "completion_date": date
          }
          
          doc_ref = db.collection('user_stats').document(doc_id).update({"achievements": achievements})

          return JSONResponse(content={"message": f"User has successfully earned achievement {achievement}"},
                            status_code=201)      
        
     except Exception as e:
                         raise HTTPException(
            status_code=400,
            detail= f"Error updating achievements. {str(e)}"
        )

        
# Push newest activity to the activities array, if the list is full then pop the old activities.
@app.patch("/updateActivityHistory")
async def updateActivityHistory(uid, activity):
    try:
        doc_ref = db.collection('user_stats')
        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()
        doc_id = query_ref[0].id
        doc_ref = db.collection('user_stats').document(doc_id).get()
        activities = doc_ref.to_dict().get('activities', [])

        while(len(activities) >= 3 and len(activities) > 0):
            activities.pop(0)

        activities.append(activity)

        doc_ref = db.collection('user_stats').document(doc_id).update({"activities": activities})

        return JSONResponse(content={"message": f"User's recent activity has been added to their history.'" }, 
                                    status_code = 201)

    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail= f"Error updating activity history. {str(e)}"
        )

# Set a chunk to completed, (Stored as a map as firestore does not allow the storage of 2-d arrays / lists)
@app.patch("/updateCompletedCombos")
# chunk, lesson, difficulty
async def updateCompletedCombos(uid, lesson: str, topic: int, level: str):
    try:
        doc_ref = db.collection('user_stats')

        query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()

        doc = query_ref[0]
        doc_id = doc.id
        data = doc.to_dict()
        combos = data.get('completed_combos', [])

        if combos[topic] is None:
              combos[topic] = {}

        combos[topic][lesson+"-"+level] = True

        doc_ref = db.collection('user_stats').document(doc_id).update({"completed_combos": combos})

        return JSONResponse(content={"message": "Chunk was successfully updated."},
                            status_code=201)
    except Exception as e:
                raise HTTPException(
            status_code=400,
            detail= f"Error updating chunk progress. {str(e)}"
        )

# Updates the lesson progress array in the lessons collection.
@app.patch("/updateTopicProgress")
async def updateTopicProgress(uid, topic: int):
     try:

          doc_ref = db.collection('user_stats')
          query_ref = doc_ref.where(filter= FieldFilter("id", "==", uid)).get()

          doc = query_ref[0]
          doc_id = doc.id
          topics = doc.to_dict().get('completed_topics', {})

          print(topics)

          topics[str(topic)] = True

          doc_ref = db.collection('user_stats').document(doc_id).update({"completed_topics": topics})

          return JSONResponse(content={"message": "Lesson progress was successfully updated."}, 
                                    status_code = 201)
        
     except Exception as e:
         raise HTTPException(
              status_code=400,
              detail= f"Error updating lesson progress. {str(e)}"
         )


@app.post("/generateSentence")
async def generateSentence(
    chunk: str,
    lesson: str,
    difficulty: str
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
                detail=(
                    "No premade questions found for "
                    f"chunk='{chunk}', "
                    f"lesson='{lesson}', "
                    f"difficulty='{difficulty}'."
                ),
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


@app.post("/get-coaching")
async def get_coaching(data: dict):
    failed_letters = data.get("failed_letters", [])
    sentence = data.get("sentence", "")
    dialect = data.get("dialect", "latam")
    base64_audio = data.get("base64_data")
    results = data.get("azure_results", [])
    
    print(f"DEBUG: Coaching request received. azure_results: {results}, Sentence: '{sentence}', Dialect: '{dialect}'")

    if not failed_letters:
        return {"coach_tip": "Perfect!"}

    marked_word = ""
    current_pos = 0

    for result in results:
        sound = result[0]      
        is_correct = result[1] 
       
        sound_len = len(sound)
        
        original_segment = sentence[current_pos : current_pos + sound_len]
        
        if is_correct == "False":
            marked_word += f"[{original_segment}]"
        else:
            marked_word += original_segment
            
        
        current_pos += sound_len

    print(f"DEBUG: Received coaching request with failed letters: {marked_word}, sentence: '{sentence}', dialect: '{dialect}'")

    # DECISION TREE (primary, deterministic): classify the errors already
    # graded by Azure into a fixed set of phonetic categories (trilled r,
    # tapped r, enye, jota, ceceo, sheismo, intervocalic b/d/g, vowel
    # purity, stress placement, etc.) and return a canned, reviewable tip.
    # Same input -> same output every time, which the LLM call below can't
    # guarantee.
    feedback = pronunciationFeedback.generate_feedback(results, sentence, dialect)

    # FALLBACK (Gemini): only used when the decision tree couldn't pin the
    # error to one of its known categories ("general") - e.g. an unusual or
    # compound error the tree doesn't have a rule for yet. Remove this
    # block entirely if you'd rather always stay deterministic.
    if feedback["category"] != "general" or not base64_audio:
        return {"coach_tip": feedback["coach_tip"], "category": feedback["category"]}

    prompt = [
        { "mime_type": "audio/wav", "data": base64_audio },
        f"SYSTEM: High-precision grading (Azure) confirmed errors in these bracketed zones: {marked_word} for the word/text '{sentence}', with focus on '{dialect}' dialect/sound. "
        f"ANALYSIS TASK (Internal): Listen to the audio. Why did they miss the bracketed sounds? Did they substitute a word (like 'dog')? "
        f"OUTPUT RULE: Do NOT show your internal analysis. Do NOT list '1.' or '2.' in your response. "
        f"COACHING TIP: Provide exactly 2 sentences of direct, physical advice to the student, written in English (the student is an English speaker learning Spanish). "
        f"Focus ONLY on the bracketed errors. If they said the wrong word entirely, tell them."
    ]

    try:
        response = await asyncio.wait_for(
            asyncio.to_thread(model.generate_content, prompt),
            timeout=10,
        )
        return {"coach_tip": response.text.strip(), "category": "llm_fallback"}
    except asyncio.TimeoutError:
        print("DEBUG: Gemini coaching call timed out, falling back to deterministic tip.")
        return {"coach_tip": feedback["coach_tip"], "category": feedback["category"]}
    except Exception as e:
        print(f"DEBUG: Gemini coaching call failed ({e}), falling back to deterministic tip.")
        return {"coach_tip": feedback["coach_tip"], "category": feedback["category"]}

@app.post("/generateRegionalSentence")
async def generateRegionalSentence(topic: str, region: str = ""):
    try:
        matches = [
            item for item in accent_data
        ]
        if not matches:
            raise HTTPException(status_code=404, detail="No matching audio clips found")

        clip = random.choice(matches)

        return {
            "sentence": clip["sentence"],
            "region": clip["accent"],
            "audio_url": f"audio/{clip['file']}",
            "clip_id": clip["id"]
        }

    except Exception as e:
        print(f"Audio clip selection error: {e}")
        raise HTTPException(status_code=500, detail=f"Error loading audio: {str(e)}")
    



@app.get("/testAI")
async def testAI():
    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    try:
        # A tiny 2-word prompt
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "Say hi"}],
            max_tokens=5,
            timeout=200.0
        )
        return {"status": "success", "response": response.choices[0].message.content}
    except Exception as e:
        return {"status": "error", "detail": str(e)}



@app.post("/checkPronunciation")
async def checkPronunciation(data: TranscriptionData):
    input_file = None
    output_file = None
    converted = None

    try:
        sentence = data.sentence
        audio_bytes = base64.b64decode(data.base64_data)
        mime_type = (data.mime_type or "").split(";")[0].strip().lower()

        ext_map = {
            "audio/webm": ".webm",
            "audio/wav": ".wav",
            "audio/x-wav": ".wav",
            "audio/mp4": ".mp4",
            "audio/mpeg": ".mp3",
            "audio/ogg": ".ogg",
        }

        input_ext = ext_map.get(mime_type, ".webm")
        input_file = ''.join(random.choices(string.ascii_letters + string.digits, k=20)) + input_ext
        output_file = "tmp_" + ''.join(random.choices(string.ascii_letters + string.digits, k=20)) + ".wav"

        with open(input_file, "wb") as f:
            f.write(audio_bytes)

        print("Saved input file:", input_file)
        print("Mime type:", mime_type if mime_type else "missing")
        print("Input size:", os.path.getsize(input_file))
        import subprocess  # (or rely on the import at line 500 if it's at module level)

        converted = "conv_" + ''.join(random.choices(string.ascii_letters + string.digits, k=20)) + ".wav"
        subprocess.run(
            ["ffmpeg", "-y", "-i", input_file, "-ar", "16000", "-ac", "1", converted],
            check=True, capture_output=True,
        )
        audio, sampling_rate = librosa.load(converted, sr=16000, mono=True, duration=30.0)  # float32, no dtype argument
        sf.write(output_file, audio, 16000, subtype="PCM_32")

        print("Converted output file:", output_file)
        print("Converted output size:", os.path.getsize(output_file))

        if data.dialect == "accent_marks":
            # This lesson already used Whisper internally (sequentially) -
            # unaffected by this change other than getting the preloaded,
            # already-faster model from the restructured module.
            output = pronunciationChecking.correct_pronunciation_with_accents(sentence, output_file)
        else:
            # Run Azure grading and Whisper IPA transcription concurrently
            # instead of back-to-back. Azure's call is blocking network I/O
            # and Whisper's is blocking CPU inference, so both are wrapped
            # in asyncio.to_thread and awaited together via gather() - total
            # added latency is max(azure_time, whisper_time), not the sum.
            azure_task = asyncio.to_thread(
                pronunciationChecking.correct_pronunciation_azure, sentence, output_file, data.dialect
            )
            whisper_task = stt.transcribe_async(output_file)

            output, whisper_ipa = await asyncio.gather(azure_task, whisper_task)

            # Enrich Azure's per-phoneme output with what Whisper's model
            # actually heard, for positions Azure marked incorrect. Adds a
            # 5th field per row (None / "" / the heard text - see
            # attach_heard_phonemes' docstring for what each means).
            output = pronunciationChecking.attach_heard_phonemes(sentence, data.dialect, output, whisper_ipa)

        return output

    except Exception as e:
        print("Error:", str(e))
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Error in pronunciation checking: {str(e)}"
        )

    finally:
        for path in [input_file, output_file]:
            if path and os.path.exists(path):
                os.remove(path)
                print(f"{path} deleted successfully.")
                
                
root = FastAPI(lifespan=app.router.lifespan_context)
root.mount("/pronunciemos", app)