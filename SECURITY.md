# Security hardening and deployment

These changes require a coordinated frontend/backend release. The backend now
requires Firebase ID tokens for private APIs; an old frontend will receive 401
responses. Nothing in this change publishes Firebase rules or deploys services.
Credentials, password handling, question-bank content, and scoring semantics are
outside the change.

For local startup and pre-push commands, see [README.md](README.md#running-the-app).
The [frontend guide](frontend/README.md) describes browser configuration and
development conventions; [CHANGELOG.md](CHANGELOG.md) records the release scope
and dated verification results.

## Application protections

- The backend verifies Firebase ID tokens with revocation and disabled-account
  checking in a worker thread. Missing/malformed/invalid/expired/revoked/disabled
  authentication returns 401; authentication infrastructure failures return a
  generic 503. Verified token identity controls ownership checks on query and
  JSON user identifiers; cross-user access returns 403 and duplicate identifiers
  are rejected. The health route `/` and packaged `/audio/` lesson files remain
  public. The legacy question-bank entry point imports the secured application.
  Production API documentation/schema and `/testAI` are unavailable.
- The shared browser API client waits for Firebase initialization, obtains a
  current ID token, checks that the account did not change, bounds request time,
  and restricts destinations to the configured backend. First-party tokens are
  never sent to the separate Render bridge or arbitrary URLs. Production needs
  HTTPS and rejects localhost API configuration. Failed or invalid questions
  clear the current question and prevent recording; missing statistics are
  initialized only after a genuine 404.
- HTTP limits apply before JSON parsing: 3 MiB per request and a 15-second upload
  deadline, including streamed bodies. The connection-peer IP limit is 600/minute
  before token verification; verified-user limits are 180/minute and 20 combined
  transcription/assessment/coaching requests per minute. Counters expire, have a
  fixed capacity, and synchronize updates. CORS preflights are exempt from these
  counters. Rate-limit responses are 429 with `Retry-After`.
- Inputs have explicit types, bounded sizes/ranges, and legitimate lesson/topic/
  achievement values. Validation errors do not echo submitted contents. Audio
  must be strict, nonempty base64, decode to an allowed recorder format, be at
  most 2 MiB, and last no longer than 30 seconds. Decoding uses bounded subprocess
  work. Each request owns temporary audio files, and cleanup waits for workers
  even after errors or cancellation. Shared model work is synchronized where
  needed and service calls have timeouts.
- The recorder sends its MIME type, stops around 29 seconds, enforces 2 MiB,
  reports microphone permission failures, releases tracks and object URLs, and
  explains that speech is processed by external services. Transcription returns
  `{"transcript":"..."}`. Untrusted feedback/coaching text is escaped before
  trusted formatting. Sensitive transcript/assessment/audio/profile logging is
  removed and response errors use safe messages.
- Logout/account changes cancel outstanding authenticated API requests, clear
  user caches and saved lesson selections, reset profile state, and reject stale results. Login
  failures and password-reset confirmations use general messages. This does
  **not** enable Firebase's separate email-enumeration-protection console setting.
- Profile uploads use `users/{uid}/profile`, allow only JPEG/PNG/WebP up to
  2 MiB, and reject results belonging to an account that is no longer active.
  Existing `users/{uid}/profile_TIMESTAMP` images remain owner-readable/deletable
  through the Storage SDK; new timestamp uploads are denied. An in-flight Storage
  upload may finish after logout, but its result cannot update the new session.

## Changed files and responsibilities

| Files | Responsibility |
| --- | --- |
| `backend/security.py`, `backend/main.py`, `backend/models.py` | Shared authentication/ownership/HTTP boundary, secured routes, input constraints, safe errors, CORS, production docs settings |
| `backend/audio_security.py`, `backend/azureIPAtranscription.py`, `backend/whisperIPAtranscription.py`, `backend/pronunciationChecking.py` | Audio validation, isolated temporary files, bounded worker/service operations, safe diagnostics; existing grading retained |
| `backend/pronunciemos_backend_question_bank.py` | Compatibility import of the secured app |
| `backend/requirements.txt`, `backend/Dockerfile` | FastAPI `>=0.115,<1.0`, Pydantic `>=2.8,<3.0`, offline test dependencies in the Docker installation path, and access logging disabled to keep user/activity query parameters out of logs |
| `frontend/src/api.js`, `frontend/src/apiSecurity.js`, `frontend/src/fetchData.js` | Destination-bound authenticated requests, request/session safeguards, safe statistics initialization and HTML/image/question validation helpers |
| `frontend/src/pages/lessons.jsx`, `frontend/src/pages/lessonsPracticePage.jsx`, `frontend/src/pages/regionalLesson.jsx` | Authenticated progress/question requests, safe question/error handling, escaped feedback |
| `frontend/src/components/audioRecorder.jsx` | Compatible bounded recording and microphone/playback cleanup |
| `frontend/src/App.jsx`, `frontend/src/profileContext.jsx`, `frontend/src/components/navbar.jsx` | User-scoped routes/profile state, cache cancellation/reset, logout cleanup |
| `frontend/src/pages/loginPage.jsx`, `frontend/src/pages/passwordReset.jsx`, `frontend/src/pages/signup.jsx`, `frontend/src/pages/profilePage.jsx` | General account messages and safe stable profile uploads |
| `frontend/.env.production` | Production first-party HTTPS API base |
| `frontend/default.conf`, `frontend/vercel.json` | Frontend response headers; Nginx also blocks hidden files and limits request uploads |
| `firestore.rules`, `storage.rules`, `firebase.json` | Separately published browser data-access rules and local emulator configuration |
| `backend/tests/test_security.py`, `backend/tests/test_audio_security.py`, `backend/tests/test_audio_workers.py`, `frontend/tests/security.test.js`, `frontend/package.json`, `tests/firebase/package.json`, `tests/firebase/rules.test.mjs` | Offline regressions, normal test commands, and demo-project emulator rule tests |
| `SECURITY.md`, `README.md`, `frontend/README.md`, `CHANGELOG.md` | Security behavior, local startup/configuration, deployment/rule publication, release changes, verification steps, and remaining limits |

## Configuration and release steps

1. Preserve existing Firebase/Azure/AI credential sources. Do not paste credentials
   or tokens into logs, shell history, screenshots, or bug reports. No secret
   rotation/removal is performed by this change. Use Python 3.10+ as in the backend
   Dockerfile and a supported Node.js release for frontend tooling.
2. In backend deployment environment, leave `APP_ENV=production` (also the
   default). Set `CORS_ORIGINS` to the exact intended HTTPS frontend origins as a
   comma-separated list, for example `https://chdr.cs.ucf.edu`. Origins contain
   only scheme/host/port, never `/pronunciemos-app/`. Development can use
   `APP_ENV=development` for localhost origins and interactive API docs.
   CORS allows the needed GET/POST/PATCH/OPTIONS methods and Authorization/
   Content-Type headers without credentialed CORS.
3. Set build-time `VITE_API_BASE_URL=https://chdr.cs.ucf.edu/pronunciemos/` for the
   current production deployment, or the actual first-party HTTPS backend if the
   deployment changes. The production client prefers this variable over `VITE_API_URL`.
   Vite development on localhost/loopback instead prefers `VITE_API_URL`, currently
   `http://127.0.0.1:8080`, so local testing reaches the local backend even when
   a production base is present. Remove overriding production `.env.*.local` or
   CI API values that point to localhost. Vite embeds the API URL at **build** time; changing a
   running static container's environment does not change its JavaScript. Local
   development can keep a localhost API URL. The HTTPS/localhost guard runs when
   the browser initializes the client; a successful build does not validate the
   API URL. Keep Firebase client variables
   unchanged. Running locally still uses the configured Firebase project and
   external services: account/progress/profile changes are real writes, and
   speech/AI requests may incur charges. Only the offline suites below mock them.
4. Install and verify the complete normal dependency paths before deployment:

   ```powershell
   python -m pip install -r backend/requirements.txt
   python -m unittest discover -s backend/tests -v
   cd frontend
   npm ci
   npm test
   npm run build
   cd ..
   ```

   The offline backend suite mocks Firebase/database/speech/AI. It does not need
   a credential, a paid service call, or a speech model download. A full backend
   dependency install includes production ML packages and can take substantially
   longer than the mocked test suite. Real local audio-decoding integration tests
   require both `ffmpeg` and `ffprobe`; they report explicit skips when unavailable.
5. For the existing Docker deployment, build from the verified working tree:

   ```powershell
   docker build -t pronunciemos-backend:security-hardening backend
   docker build -t pronunciemos-frontend:security-hardening frontend
   ```

   The frontend image copies the already-built `frontend/dist`; build it first.
   Release both images together through the existing deployment mechanism. The
   backend Docker command serves `main:app` on port 8080 with `--no-access-log`;
   retain the existing edge
   mapping that exposes it at `/pronunciemos/` and strips that prefix before
   forwarding to `main:app`. Keep the frontend Vite/Nginx base
   `/pronunciemos-app/`, SPA fallback, assets, and the missing-slash redirect.
   If the proxy forwards `/pronunciemos/...` unchanged, serve `main:root` instead
   so it mounts the prefix itself. Choose one prefix mapping and verify packaged
   `/audio/` files through it; do not both mount and strip the prefix accidentally.
   Disable or redact URI query strings, Authorization headers, and request bodies
   in the actual edge/reverse-proxy access logs as well. Application logging
   changes cannot remove sensitive values from a separate proxy's logs.
6. Install the supplied Nginx configuration on the actual serving layer (the
   frontend Dockerfile copies it automatically), then run `nginx -t` before
   reloading. If Vercel serves the frontend, its supplied config adds equivalent
   response headers. Set the real backend edge/proxy body limit to 3 MiB and an
   appropriate upload timeout as well; frontend Nginx settings do not configure
   a separate backend proxy. Keep TLS enabled. The Python static-server helper
   is a development tool; it does not install these production protections.
   Apply equivalent dotfile blocking and request limits at any other host.
7. Configure trusted proxies explicitly. The limiter does not inspect arbitrary
   `X-Forwarded-For`; it uses the ASGI connection peer, which Uvicorn can change
   only for configured trusted proxies. Set `FORWARDED_ALLOW_IPS` to the exact
   trusted proxy addresses/networks and keep the backend unreachable from
   untrusted direct clients. Never use `*` on a publicly reachable backend.
   Without trusted proxy configuration, users behind the same proxy share its
   IP counter; without a shared limiter, each process has its own counters.

## Firebase rules: validate and publish separately

Repository inspection found no browser Firestore imports/access: statistics and
progress use the backend's Admin SDK. `firestore.rules` therefore denies all
direct browser Firestore reads/writes. Admin bypasses these rules, making server
authorization essential. Review any other application sharing this Firebase
project before publishing, because unrelated clients may need separate rules.

Storage rules permit only owner `get`/`delete` on the stable profile path and
legacy timestamp paths; only stable-path owner creates/updates are allowed,
with nonempty JPEG/PNG/WebP MIME metadata and 2 MiB maximum size. All listing and
unintended paths are denied. MIME metadata checks are **not malware scanning**.
Firebase bearer download URLs remain usable by anyone who holds a valid URL;
owner-only SDK rules do **not** make existing download links private or revoke
them automatically.

Use a supported Node.js release and a modern JDK (21 is recommended for current
Firebase tooling). The self-contained rules test package runs only against a
`demo-` project and refuses to run without emulator environment variables:

```powershell
cd tests/firebase
npm install
npm test
cd ../..
```

The Firebase CLI may download emulator binaries on its first local run. The tests
cover direct Firestore denial, owner profile CRUD, all allowed MIME types, exact
2 MiB and oversized images, empty/disallowed files, cross-user/anonymous denial,
denied listing, and legacy compatibility. Emulator assertions evaluate metadata
and authorization; they do not claim the uploaded bytes are valid raster images.

Publishing requires the Firebase CLI on `PATH` and an authenticated account with
permission to publish the target project's rules. The test package's local CLI
installation alone does not add `firebase` to the repository-root shell's `PATH`.

After successful validation and a review of the target project's existing rules,
an authorized maintainer can publish **only** these rules from the repository
root (substitute the project's actual ID):

```powershell
firebase deploy --config firebase.json --project YOUR_FIREBASE_PROJECT_ID --only firestore:rules,storage
```

The application build/deployment does not run this command. No Firebase rules
have been published as part of implementation.

## Live verification after release

Use staging and two dedicated test accounts. Keep tokens out of command output;
use the browser Network panel or a trusted API client. Do not enable request-body
or Authorization logging to troubleshoot failures.

1. Load `/pronunciemos-app/` and its missing-slash redirect; refresh lesson/profile
   deep links and check the existing mobile menu, theme, assets, fonts, lesson
   audio, and regional lessons. Inspect the HTML and static response headers for
   nosniff, frame denial, no-referrer, microphone-self Permissions-Policy, and the
   baseline CSP. A hidden-file probe such as `/pronunciemos-app/.env` must be
   denied. Confirm required `.well-known` hosting paths still work.
2. Verify backend `/` and a packaged `/audio/<existing-file>.mp3` without a token.
   Verify a protected route without a token returns 401; invalid/expired/revoked
   and disabled-account tokens must also return 401. Infrastructure failures
   should return generic 503. Confirm `/docs`, `/redoc`, `/openapi.json`, and
   `/testAI` are not publicly available in production.
3. In the first account, confirm statistics load and valid progress writes work.
   Changing `uid`/JSON `id` to the other account must return 403; duplicate user
   identifiers must fail. Invalid accuracy/counters/topics/achievements must
   fail with safe 4xx responses. Check allowed-origin preflight and 401/422
   responses carry readable CORS headers; unrelated origins do not receive
   permissive CORS. Private responses must include `Cache-Control: no-store`.
4. Verify the browser sends a current Bearer token only to the first-party
   backend, and no token to the Render bridge or external URLs. Test logout and
   switching accounts while statistics/profile requests and an upload are in
   flight; old data and saved lesson selections must not appear in the new
   session. A genuine missing-statistics 404 may initialize statistics; a network
   failure, 401, or 503 must not reset them.
5. On supported desktop/mobile browsers, allow and deny microphone access; record
   a short sample, check transcription/assessment JSON and question validation,
   then confirm tracks stop and recording ends near 29 seconds. Exercise failed
   requests and navigation during recording. Use mocked services for bulk/error
   audio tests; a real transcription/assessment/coaching request can incur
   external-service charges and must be separately authorized.
6. With published rules in a staging project, confirm the owner's valid profile
   image upload/replacement and an existing legacy image display. Reject >2 MiB,
   SVG/GIF, another user's path, arbitrary files, listing, and direct Firestore
   reads/writes. Confirm login errors and password-reset messages are general;
   separately verify the Firebase console's email-enumeration setting.
7. Exercise declared and chunked oversized requests, slow uploads, and rate limits
   in staging using local mocked services and controlled load. Confirm 413, 408,
   and 429 behavior at both the real edge and application; check real proxy peer
   attribution without trusting spoofed forwarded headers. Confirm temporary
   files disappear after failed/cancelled audio work and logs contain no tokens,
   raw audio, transcripts, assessments, or personal profile data.

## Verification boundaries and remaining limitations

Implementation verification on 2026-10-08:

- `python -m unittest discover -s backend/tests -v`: 52 tests discovered,
  50 passed and 2 real-decoder integration tests skipped because FFmpeg/ffprobe
  are absent. Firebase, database, speech, and AI calls were mocked.
- `python -m compileall -q backend`: passed.
- `npm test` in `frontend`: all 18 offline tests passed, including token
  destinations, auth/account races, cancellation, HTML/entity escaping, missing
  statistics, owned lesson selections, and recording lifecycle guards.
- `npm run build` in `frontend`: passed (1,843 modules). Vite reports the existing
  large-bundle warning; this change does not restructure application bundles.
- `npm run lint`: remains failing with 16 pre-existing errors and 10 warnings.
  A read-only comparison of all 40 tracked JavaScript/JSX files on `main` found
  20 errors and 10 warnings. New lint errors/warnings introduced during this work
  were resolved; unrelated baseline lint cleanup is outside this change.
- `git diff --check` and Firebase/Vercel JSON checks: passed. The seven Firebase
  emulator tests were added and syntax-checked but not executed because this
  machine lacks the required emulator/JDK environment. Nginx runtime, real
  browser/mobile microphone flows, and live Firebase/speech/AI behavior remain
  unverified. No paid service requests, production-data changes, publication,
  pushing, merging, or deployment were performed.

Offline tests and a production build are distinct from real-browser/device,
Firebase-rule publication, edge-header, deployment, and paid-service verification.
Record actual command results in the change report; do not infer emulator or
live-service success from mocked tests or syntax checks. On the implementation
machine the Firebase CLI is absent, the available Java runtime is version 8,
and no usable Docker daemon was found; emulator/Nginx-container validation needs
a suitable environment.

- Users still submit their own scores/counters. Input validation and ownership
  prevent malformed/cross-user changes; they do not prevent cheating or provide
  server-authoritative scoring.
- Rate counters are process-local, use fixed windows, and are bounded. Multiple
  workers/replicas multiply the effective allowance; use a shared limiter or an
  edge gateway for a global quota. IP limits can affect shared-network users.
- The CSP is a compatible baseline for `object-src`, `base-uri`, and
  `frame-ancestors`; it is not a complete script-execution policy.
- Audio is sent to configured external speech/AI services. Timeouts cannot undo
  work already accepted by those services. Temporary files, worker serialization,
  and limits reduce exposure but do not establish a full privacy-retention policy.
  Azure's native recognition cannot be forcibly interrupted: the Azure helper
  waits up to 40 seconds for recognition; decoding and parallel Whisper/model
  work can make the overall request longer. A timed-out Azure call retains its
  capacity slot and in-memory PCM until it exits (at most four lingering SDK calls
  per process). It cannot
  continue reading deleted temporary files. Decoder limits bound runtime, output,
  threads, and individual allocations; they are not an OS sandbox or total-memory
  quota. Whisper loads lazily once; its first real inference may fetch the
  configured model unless the deployment provides a cached local model. Set
  `IPA_MODEL_PATH` to the pre-provisioned model path when using a local cache;
  the default model is `neurlang/ipa-whisper-base`.
- Download URLs are bearer links and MIME metadata is caller-controlled. Stronger
  private-image delivery or content scanning would be separate work.
- Firebase console protections, published rules, TLS/reverse-proxy settings, and
  deployment configuration must be verified by the operator. Excluded secret/key
  remediation remains undone; this change does not claim all vulnerabilities are
  eliminated.

References: [Firebase Storage rule conditions](https://firebase.google.com/docs/storage/security/rules-conditions),
[Firebase rules testing](https://firebase.google.com/docs/rules/unit-tests),
[Nginx response-header directives](https://nginx.org/en/docs/http/ngx_http_headers_module.html).
