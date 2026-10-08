# Changelog

## Unreleased

### Security

- Require verified Firebase ID tokens for private backend routes, check token
  revocation/disabled accounts, and enforce user ownership across query/body
  identifiers. Keep health and packaged lesson audio public; secure the legacy
  entry point and disable production API docs and the `/testAI` endpoint.
- Bound request bodies, upload time, input types/ranges, and per-IP/per-user
  traffic. Return safe errors without reflecting submitted audio or personal data.
- Validate base64 audio, supported media formats, a 2 MiB decoded size, and a
  30-second maximum duration using FFmpeg/ffprobe. Isolate temporary files and
  wait for worker completion before cleanup, including failure and cancellation.
- Bound speech/AI calls and decoder work, synchronize lazy Whisper model loading
  and inference, and remove sensitive speech/assessment logging. Disable backend
  access logging for URLs that contain user/activity query parameters.
- Route private frontend requests through a destination-bound Firebase token
  client with timeouts. Cancel old-account API requests and reject stale results;
  clear user caches, profiles, and saved selections on session changes.
- Escape untrusted feedback/coaching text, use general account/reset messages,
  and restrict stable-path profile uploads to nonempty JPEG/PNG/WebP up to 2 MiB.
- Add deny-by-default browser Firestore rules and owner-only profile Storage
  rules, including legacy profile reads/deletes. Add Nginx/Vercel security
  headers and Nginx hidden-file/upload protections.

### Compatibility and usability

- Keep lesson content, pronunciation grading, theme/mobile navigation, and the
  `/pronunciemos-app/` base path. Support either stripped backend proxy paths
  (`main:app`) or an explicitly mounted `/pronunciemos` prefix (`main:root`).
- Prefer the local API variable during localhost Vite development and the HTTPS
  base in the production client. Remove the separate Render transcription bridge.
- Return transcription as `{"transcript":"..."}`. Send recorder MIME types,
  stop recordings near 29 seconds, enforce size limits, and clean up microphone
  tracks/playback URLs. Clear invalid questions and disable recording on failure.
- Initialize missing statistics only after 404 and prevent duplicate initialization
  from replacing an existing record. Retain legacy statistics lookup by owner UID.
- Replace template frontend documentation and document the exact local startup
  commands, browser URL, configuration, tests, and release requirements.

### Recorded verification (2026-10-08)

| Check | Result |
| --- | --- |
| Backend offline tests | 52 discovered: 50 passed, 2 real-decoder tests skipped because FFmpeg/ffprobe were unavailable. |
| Backend compilation | Passed. |
| Frontend offline tests | 18 passed. |
| Frontend production build | Passed; existing Vite large-bundle warning remains. |
| ESLint | 16 existing errors and 10 warnings remain; the comparison against `main` had 20 errors and 10 warnings. |
| Diff whitespace and Firebase/Vercel JSON checks | Passed. |
| Firebase emulator tests | Seven tests added and syntax-checked; not run because the required emulator/JDK environment was unavailable. |

Offline tests mock Firebase, database, speech, and AI operations. Nginx runtime,
full browser/mobile microphone flows, live services, and deployed rules still
need verification. See the [security verification record](SECURITY.md#verification-boundaries-and-remaining-limitations)
for commands, environment limitations, and remaining security boundaries.

### Release requirements

Release the frontend and backend together: the old frontend cannot authenticate
against the hardened backend. Build the frontend before its Docker image, retain
the correct proxy/base paths, and configure HTTPS, allowed origins, trusted
proxies, and query-safe edge logging. Validate and publish Firebase rules as a
separate authorized operation. No rules or services were deployed by this change.

See [README.md](README.md#running-the-app) for local startup and
[SECURITY.md](SECURITY.md#configuration-and-release-steps) for the complete
deployment and live verification procedure. Client-supplied scoring, process-local
rate limits, bearer image links, and operator-managed Firebase/proxy settings
remain explicit limitations.
