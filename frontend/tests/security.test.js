import test from "node:test";
import assert from "node:assert/strict";
import axios from "axios";
import {
  backendDestination, clearUserSession, combineAbortSignals, createRecordingGate, createSessionScope, escapeHtml,
  loadOrCreateStatistics, MAX_AUDIO_BYTES, MAX_RECORDING_MS, REQUEST_TIMEOUT_MS,
  resolveBackend, secureApiClient, validSentence, validateProfileImage, readLessonSelections, writeLessonSelections,
} from "../src/apiSecurity.js";

const base = "https://example.test/pronunciemos/";
const deferred = () => {
  let resolve;
  const promise = new Promise(done => { resolve = done; });
  return { promise, resolve };
};
const setup = (getIdToken = async () => "firebase-id-token") => {
  const auth = { currentUser: { uid: "owner", getIdToken }, authStateReady: async () => {} };
  const session = createSessionScope();
  session.update("owner");
  const client = secureApiClient(axios, auth, base, session);
  const calls = [];
  client.defaults.adapter = async config => {
    calls.push(config);
    return { data: { ok: true }, status: 200, statusText: "OK", headers: {}, config };
  };
  return { auth, session, client, calls };
};

test("production config prioritizes the deployed base over legacy localhost", () => {
  assert.equal(resolveBackend({ VITE_API_BASE_URL: base, VITE_API_URL: "http://localhost:8000", DEV: false }), base);
  assert.throws(() => resolveBackend({ VITE_API_URL: "http://localhost:8000", DEV: false }), /HTTPS/);
  assert.throws(() => resolveBackend({ VITE_API_URL: "http://example.test", DEV: true }, { hostname: "localhost" }), /HTTPS/);
  assert.equal(resolveBackend({ VITE_API_URL: "http://localhost:8000", DEV: true }, { hostname: "localhost" }), "http://localhost:8000/");
  assert.equal(resolveBackend({ VITE_API_BASE_URL: base, VITE_API_URL: "http://127.0.0.1:8080", DEV: true },
    { hostname: "localhost" }), "http://127.0.0.1:8080/");
});

test("API destinations preserve deployment path and reject origin/path escapes", () => {
  assert.equal(backendDestination(base, "/getUserStatistics?uid=owner"), `${base}getUserStatistics?uid=owner`);
  for (const url of ["https://external.test/", "//external.test/", "https://example.test/private", "../private",
    "%2e%2e/private", "..%2fprivate", "..\\private", "https://name:secret@example.test/pronunciemos/private", "x#fragment"]) {
    assert.throws(() => backendDestination(base, url));
  }
});

test("authenticated API attaches a current ID token and enforces 45-second timeout", async () => {
  const { client, calls } = setup();
  await client.get("/getUserStatistics", { timeout: 0 });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].headers.get("Authorization"), "Bearer firebase-id-token");
  assert.equal(calls[0].url, `${base}getUserStatistics`);
  assert.equal(calls[0].timeout, REQUEST_TIMEOUT_MS);
});

test("external and Render-bridge destinations never obtain or send a token", async () => {
  let tokenCalls = 0;
  const { client, calls } = setup(async () => { tokenCalls += 1; return "token"; });
  await assert.rejects(client.post("https://pronunciemos-azure-bridge.onrender.com/checkPronunciation"));
  await assert.rejects(client.get("https://external.test/"));
  await assert.rejects(client.get("getUserStatistics", { baseURL: "https://external.test/" }));
  assert.equal(tokenCalls, 0);
  assert.equal(calls.length, 0);
});

test("API waits for Firebase initialization", async () => {
  const ready = deferred();
  const { client, auth, calls } = setup();
  auth.authStateReady = () => ready.promise;
  const request = client.get("getUserStatistics");
  await Promise.resolve();
  assert.equal(calls.length, 0);
  ready.resolve();
  await request;
  assert.equal(calls.length, 1);
});

test("anonymous and failed Firebase-token requests never reach the adapter", async () => {
  const first = setup();
  first.auth.currentUser = null;
  await assert.rejects(first.client.get("getUserStatistics"), /Sign in/);
  assert.equal(first.calls.length, 0);
  const second = setup(async () => { throw new Error("Offline Firebase"); });
  await assert.rejects(second.client.get("getUserStatistics"));
  assert.equal(second.calls.length, 0);
});

test("account switching while obtaining a token rejects the old request", async () => {
  const pending = deferred();
  const tokenStarted = deferred();
  const { client, auth, session, calls } = setup(() => { tokenStarted.resolve(); return pending.promise; });
  const request = client.get("getUserStatistics");
  await tokenStarted.promise;
  auth.currentUser = { uid: "other", getIdToken: async () => "other-token" };
  session.update("other");
  pending.resolve("old-token");
  await assert.rejects(request, /Account changed/);
  assert.equal(calls.length, 0);
});

test("logout cancels an in-flight user request and rejects its late response", async () => {
  const { client, session } = setup();
  const pending = deferred();
  const started = deferred();
  let requestSignal;
  client.defaults.adapter = async config => {
    requestSignal = config.signal;
    started.resolve();
    await pending.promise;
    return { data: { private: "old user" }, status: 200, headers: {}, config };
  };
  const request = client.get("getUserStatistics");
  await started.promise;
  session.update(null);
  assert.equal(requestSignal.aborted, true);
  pending.resolve();
  await assert.rejects(request);
});

test("same account returning after logout cannot revive a stale profile/upload scope", () => {
  const session = createSessionScope();
  session.update("first");
  const first = session.snapshot();
  session.update(null);
  session.update("first");
  assert.equal(session.isCurrent(first), false);
  assert.equal(first.signal.aborted, true);
  assert.equal(session.isCurrent(session.snapshot()), true);
});

test("caller cancellation remains connected alongside logout cancellation", () => {
  const controller = new AbortController();
  const sessionController = new AbortController();
  const combined = combineAbortSignals([controller.signal, sessionController.signal]);
  controller.abort();
  assert.equal(combined.signal.aborted, true);
  combined.cleanup();
});

test("session reset cancels queries, clears cache and saved lesson choices", () => {
  const actions = [];
  clearUserSession({ cancelQueries: () => actions.push("cancel"), clear: () => actions.push("clear") },
    { removeItem: key => actions.push(key) });
  assert.deepEqual(actions, ["cancel", "clear", "lessonSelections"]);
});

test("statistics are initialized only after a genuine HTTP 404", async () => {
  for (const status of [undefined, 400, 401, 403, 429, 500, 503]) {
    let created = false;
    const error = Object.assign(new Error("request failed"), { response: status ? { status } : undefined });
    await assert.rejects(loadOrCreateStatistics({ get: async () => { throw error; }, post: async () => { created = true; } }, "owner"));
    assert.equal(created, false);
  }
  const calls = [];
  const expected = { user_stats: { combo_count: 0 } };
  const response = await loadOrCreateStatistics({
    get: async (path, options) => {
      calls.push([path, options.params.uid]);
      if (calls.length === 1) throw Object.assign(new Error("missing"), { response: { status: 404 } });
      return { data: expected };
    },
    post: async (path, payload) => calls.push([path, payload.id]),
  }, "owner");
  assert.deepEqual(response, expected);
  assert.deepEqual(calls, [["getUserStatistics", "owner"], ["setUserStatistics", "owner"], ["getUserStatistics", "owner"]]);
});

test("HTML escaping protects AI tips and feedback while preserving Spanish", () => {
  const hostile = '<img src=x onerror="alert(1)"> & &#60;script&#62; \' ¡Español, ñ, á, ü!';
  const safe = escapeHtml(hostile);
  assert.equal(safe, '&lt;img src=x onerror=&quot;alert(1)&quot;&gt; &amp; &amp;#60;script&amp;#62; &#39; ¡Español, ñ, á, ü!');
  assert.equal(safe.includes("<"), false);
  assert.equal(escapeHtml("&lt;script&gt;"), "&amp;lt;script&amp;gt;");
});

test("invalid question/error responses cannot enable practice recording", () => {
  for (const response of [null, {}, [], "", " ", "Error generating sentence.", "No sentence found", "<script>alert(1)</script>", "x".repeat(1001)]) {
    assert.equal(validSentence(response), false);
  }
  assert.equal(validSentence("¡Hola! ¿Cómo estás? Niño y pingüino."), true);
  assert.equal(validSentence("x".repeat(1000)), true);
});

test("profile image validation allows only JPEG, PNG and WebP up to 2 MiB", () => {
  for (const type of ["image/jpeg", "image/png", "image/webp"]) {
    assert.doesNotThrow(() => validateProfileImage({ type, size: MAX_AUDIO_BYTES }));
  }
  for (const file of [null, { type: "image/svg+xml", size: 100 }, { type: "image/gif", size: 100 },
    { type: "image/png", size: 0 }, { type: "image/png", size: MAX_AUDIO_BYTES + 1 }]) {
    assert.throws(() => validateProfileImage(file));
  }
  assert.equal(MAX_RECORDING_MS, 29_000);
});

test("recorder invalidation discards old onstop and blocks overlapping recordings", () => {
  const recorder = createRecordingGate();
  const first = recorder.begin();
  assert.equal(recorder.begin(), null);
  recorder.invalidate();
  assert.equal(recorder.isCurrent(first), false);
  assert.equal(recorder.begin(), null); // Wait for the old recorder's final onstop.
  assert.equal(recorder.finish(first), false);
  const second = recorder.begin();
  assert.equal(recorder.isCurrent(second), true);
  assert.equal(recorder.finish(first), false); // An old callback cannot release the new stream.
  assert.equal(recorder.begin(), null);
  assert.equal(recorder.finish(second), true);
});

test("saved selections cannot load another account or legacy unowned state", () => {
  let saved = JSON.stringify({ vowels: { currentLesson: "a" } });
  const storage = { getItem: () => saved, setItem: (_key, value) => { saved = value; } };
  assert.deepEqual(readLessonSelections(storage, "owner"), {});
  writeLessonSelections(storage, "owner", { vowels: { currentLesson: "e" } });
  assert.deepEqual(readLessonSelections(storage, "other"), {});
  assert.deepEqual(readLessonSelections(storage, "owner"), { vowels: { currentLesson: "e" } });
  assert.deepEqual(readLessonSelections(storage, null), {});
});

test("auth readiness reconciles a late session observer before sending the token", async () => {
  const { client, session, calls } = setup();
  session.update(null);
  await client.get("getUserStatistics");
  assert.equal(session.snapshot().uid, "owner");
  assert.equal(calls.length, 1);
});
