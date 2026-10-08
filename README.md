# Spanish-Pronunciation-Pro

A web application designed to help users improve their Spanish pronunciation through interactive lessons, real-time feedback, and fun achievements.

See [CHANGELOG.md](CHANGELOG.md) for the changes in this release,
[SECURITY.md](SECURITY.md) for security behavior and deployment requirements, and
the [frontend guide](frontend/README.md) for frontend configuration.

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Getting Started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Installation](#installation)
  - [Running the App](#running-the-app)
- [Project Structure](#project-structure)
- [Usage](#usage)
- [Testing Before Pushing](#testing-before-pushing)
- [Troubleshooting Local Startup](#troubleshooting-local-startup)

---

## Features

- Speech-to-text transcription for Spanish pronunciation using Azure and Whisper
- IPA (International Phonetic Alphabet) transliteration for accurate feedback
- Real-time pronunciation feedback with visual and audio cues
- User authentication and personalized profiles
- Progress tracking, study streaks, and achievements to motivate learning
- Gamified lessons and practice sessions with interactive UI

## Tech Stack

- **Frontend:** React, Vite, JavaScript, Tailwind.CSS, shadcn
- **Backend:** Python FastAPI, Azure/Whisper for speech recognition
- **Database:** Firebase Firestore
- **Other:** Docker, Firebase

## Getting Started

### Prerequisites

- Node.js and npm (the frontend was verified with Node.js 22)
- Python 3.10+ (the backend Docker image uses Python 3.10)
- FFmpeg and ffprobe on `PATH` for pronunciation/audio processing; the backend
  Docker image installs them automatically. See the [FFmpeg downloads](https://ffmpeg.org/download.html).
- Existing Firebase configuration for authentication, Firestore, and profile
  storage, plus the configured speech/AI service credentials
- Docker, if using containers instead of the local commands below

### Installation

From the repository root, install both sets of dependencies:

```powershell
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
cd ..
```

Keep the existing Firebase/Azure/AI credential configuration. The backend loads
its environment when started from `backend`; the frontend reads Vite variables
from `frontend/.env` and mode-specific files. Do not put server credentials in
`VITE_*` variables, which are included in browser JavaScript. Configuration and
release details are in [SECURITY.md](SECURITY.md#configuration-and-release-steps).

### Running the App

Open **two PowerShell terminals**, each starting in the repository root. If
dependencies are already installed, these are the only startup commands needed.

**Terminal 1 (backend):**

```powershell
cd backend
$env:APP_ENV = "development"
python -m uvicorn main:app --port 8080 --no-access-log
```

**Terminal 2 (frontend):**

```powershell
cd frontend
npm run dev
```

Open **[http://localhost:5173/pronunciemos-app/](http://localhost:5173/pronunciemos-app/)**.
Leave both terminals running; stop each with `Ctrl+C` when finished.

The backend health URL is [http://127.0.0.1:8080/](http://127.0.0.1:8080/).
Development API docs are at [http://127.0.0.1:8080/docs](http://127.0.0.1:8080/docs).
Development mode allows the local frontend origin. Keep `--no-access-log`
because query strings can contain user IDs and activity text. Add `--reload`
to the backend command if you want it to restart after Python edits.

For a POSIX shell, replace the PowerShell environment assignment with
`export APP_ENV=development` before running Uvicorn.

Local Vite development on localhost uses `VITE_API_URL` first; this checkout
sets it to `http://127.0.0.1:8080`. The production client prefers
`VITE_API_BASE_URL` and requires a non-local HTTPS backend when it starts in the
browser; the build does not validate this setting. See the
[frontend configuration guide](frontend/README.md#configuration).

## Project Structure

```
Group_22_Pronunciemos_Fall_2026/
  backend/
    main.py
    models.py
    security.py
    audio_security.py
    tests/
    requirements.txt
    Dockerfile
    ...
  frontend/
    src/
      App.jsx
      pages/
      components/
      ...
    package.json
    index.html
    tests/
    README.md
  tests/firebase/
  firebase.json
  firestore.rules
  storage.rules
  CHANGELOG.md
  SECURITY.md
  README.md
```

## Usage

1. Register or log in to your account on the web app.
2. Select a lesson or practice session from the dashboard.
3. Use the built-in audio recorder to practice pronunciation.
4. Receive instant feedback and IPA transliteration.
5. Track your progress, earn achievements, and maintain your study streak.
6. Adjust your profile and settings as needed. Profile images must be nonempty
   JPEG, PNG, or WebP files no larger than 2 MiB.

Recordings stop near 29 seconds and cannot exceed 2 MiB. Allow microphone access
when prompted. Speech processing uses the configured external services; starting
the app locally does not replace Firebase or speech/AI services with emulators.

## Testing Before Pushing

Run these commands from the repository root:

```powershell
python -m unittest discover -s backend/tests -v
cd frontend
npm test
npm run build
cd ..
git diff --check
```

Backend and frontend unit tests mock external services. Real audio-decoder tests
require FFmpeg and ffprobe and explicitly skip when they are unavailable.
Firebase rules have a separate emulator suite; setup and commands are in
[SECURITY.md](SECURITY.md#firebase-rules-validate-and-publish-separately).

Before pushing, use a test account to check login, lessons, statistics, profile
updates, and logout. Check account switching to confirm the previous user's
progress and selections disappear. If testing microphone recording, use a short
sample and expect the configured live speech/AI services to be contacted.

The [recorded verification results](SECURITY.md#verification-boundaries-and-remaining-limitations)
include the existing ESLint failures and the Vite large-bundle warning. Passing
offline tests does not verify live services, published Firebase rules, or
production proxy behavior. Release the frontend and backend together; rule
publication is a separate step described in [SECURITY.md](SECURITY.md).

## Troubleshooting Local Startup

| Symptom | Check |
| --- | --- |
| Browser page is missing or blank | Use `http://localhost:5173/pronunciemos-app/`, including the base path. Keep the Vite terminal running. |
| Vite starts on a port other than 5173 | Free port 5173 and restart, or add the actual frontend origin to backend `CORS_ORIGINS` and restart the backend. |
| Python reports a missing module | Install `backend/requirements.txt` using the same `python` executable used to start Uvicorn. |
| API requests fail or report CORS errors | Keep the backend running on port 8080 with `APP_ENV=development`; check `VITE_API_URL=http://127.0.0.1:8080`. A custom `CORS_ORIGINS` replaces the default origin list. Restart Vite after changing frontend environment variables. |
| Private API returns 401 | Sign in again; private routes require a current Firebase ID token. |
| Private API returns 503 | Check backend Firebase/service configuration and connectivity; the public health route alone does not verify external services. |
| Recording fails after the app opens | Check microphone permission, `ffmpeg -version`, `ffprobe -version`, and the configured speech service credentials. |
