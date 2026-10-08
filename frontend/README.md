# Pronunciemos frontend

React 19/Vite frontend for Spanish pronunciation lessons, recording, progress,
and Firebase account/profile management. The app is served under
`/pronunciemos-app/` in development and production.

## Run locally

Start the backend in a separate terminal using the
[repository startup instructions](../README.md#running-the-app). Then, from this
`frontend` directory:

```powershell
npm ci
npm run dev
```

Open **[http://localhost:5173/pronunciemos-app/](http://localhost:5173/pronunciemos-app/)**.
After the first dependency install, only `npm run dev` is needed. Keep both the
frontend and backend terminals running.

## Configuration

Vite reads `frontend/.env`, mode-specific files such as `.env.production`, and
local overrides. Restart the development server after changes; rebuild for
production changes. Values named `VITE_*` are embedded in browser JavaScript.

| Variable | Purpose |
| --- | --- |
| `VITE_API_URL` | Local API, currently `http://127.0.0.1:8080`; preferred only in Vite development when the page is on localhost/loopback. |
| `VITE_API_BASE_URL` | Preferred API outside local development, currently `https://chdr.cs.ucf.edu/pronunciemos/`. Production requires a non-local HTTPS URL. |
| `VITE_FIREBASE_API_KEY`, `VITE_AUTH_DOMAIN`, `VITE_PROJECT_ID`, `VITE_STORAGE_BUCKET`, `VITE_MESSAGING_SENDER_ID`, `VITE_APP_ID` | Existing Firebase browser configuration used by `src/firebase.js`. Preserve the configured project. |

Each API variable falls back to the other if unset, then to the configured
production default. For local testing, retain
`VITE_API_URL=http://127.0.0.1:8080` so authenticated requests reach your local
backend. The Vite development server and backend must use compatible CORS
origins; port 5173 is included when the backend runs with `APP_ENV=development`.

Do not place Firebase Admin, Azure, OpenAI, or Gemini credentials in frontend
environment variables. An environment change on an already-running static
container does not update its bundled API URL.

## Commands

Run these from `frontend`:

| Command | Purpose |
| --- | --- |
| `npm ci` | Install dependencies from the lockfile. |
| `npm run dev` | Start Vite with live updates. |
| `npm test` | Run offline Node security regressions with mocked auth/API services. |
| `npm run build` | Build production files in `dist/`. |
| `npm run preview` | Preview `dist/` locally; open the reported URL with `/pronunciemos-app/`. |
| `npm run lint` | Run ESLint; existing failures are documented in the security guide. |

The production client rejects localhost/non-HTTPS API URLs when it starts in
the browser; `npm run build` does not validate this setting. To exercise the
local backend, use `npm run dev`. A local production preview uses the API URL
embedded at build time; preview does not reproduce the Nginx/Vercel deployment
headers. The frontend Dockerfile copies an existing `dist/`, so run
`npm run build` before building that image.

## Security behavior and development conventions

- Use the shared client exported by `src/api.js` for private backend requests.
  It waits for Firebase auth, attaches the current ID token, limits destinations
  to the configured backend path, and enforces a 45-second request timeout.
  Keep third-party requests separate so Firebase tokens never reach them.
- Preserve account-scoped cancellation and stale-result checks. Logout/account
  changes abort API requests, clear user caches/selections, and reset profile
  state. A Storage upload may finish after logout; its stale result must be ignored.
  Initialize statistics only after a genuine missing-record 404.
- Validate practice questions before enabling recording. The recorder chooses
  a supported MIME type, stops near 29 seconds, caps audio at 2 MiB, and releases
  streams/playback URLs on completion or navigation. Denied microphone access
  must leave a usable page.
- Escape untrusted text with the shared helper before inserting trusted feedback
  markup. Preserve the existing pronunciation scoring and Spanish lesson content.
- Profile images use `users/{uid}/profile` and must be nonempty JPEG/PNG/WebP up
  to 2 MiB. Keep upload results bound to the initiating account.
- Direct browser Firestore access is denied by the supplied rules; progress and
  statistics use the authenticated backend. Firebase rule publication is separate
  from building or pushing this app.

See [SECURITY.md](../SECURITY.md) for deployment, Firebase rule tests, live checks,
and known limitations, and [CHANGELOG.md](../CHANGELOG.md) for this release's
changes and recorded validation.
