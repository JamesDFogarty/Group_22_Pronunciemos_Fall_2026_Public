export const REQUEST_TIMEOUT_MS = 45_000;
export const MAX_AUDIO_BYTES = 2 * 1024 * 1024;
export const MAX_RECORDING_MS = 29_000;
const DEFAULT_BACKEND = "https://chdr.cs.ucf.edu/pronunciemos/";

const isLocal = (hostname) => ["localhost", "127.0.0.1", "[::1]"].includes(hostname);

export function resolveBackend(env = {}, location = {}) {
  const localDevelopment = Boolean(env.DEV) && isLocal(location.hostname);
  const configured = localDevelopment
    ? env.VITE_API_URL || env.VITE_API_BASE_URL || DEFAULT_BACKEND
    : env.VITE_API_BASE_URL || env.VITE_API_URL || DEFAULT_BACKEND;
  const backend = new URL(configured);
  if (backend.username || backend.password || backend.search || backend.hash ||
      (backend.protocol !== "https:" && !(localDevelopment && backend.protocol === "http:" && isLocal(backend.hostname))) ||
      (!localDevelopment && isLocal(backend.hostname))) {
    throw new Error("Configure an HTTPS first-party API URL.");
  }
  backend.pathname = backend.pathname.replace(/\/+$/, "") + "/";
  return backend.href;
}

export function backendDestination(baseURL, requestedURL) {
  if (typeof requestedURL !== "string" || !requestedURL || [...requestedURL].some(char => char === "\\" || char.codePointAt(0) <= 32) ||
      requestedURL.startsWith("//") || /%2f|%5c/i.test(requestedURL)) {
    throw new Error("Invalid API destination.");
  }
  const base = new URL(baseURL);
  const destination = new URL(requestedURL.replace(/^\/(?!\/)/, ""), base);
  if (destination.origin !== base.origin || !destination.pathname.startsWith(base.pathname) ||
      destination.username || destination.password || destination.hash) {
    throw new Error("API requests must stay within the configured backend.");
  }
  return destination.href;
}

export function createSessionScope() {
  let uid;
  let generation = 0;
  let controller = new AbortController();
  return {
    update(nextUid) {
      if (nextUid === uid) return false;
      controller.abort();
      controller = new AbortController();
      uid = nextUid;
      generation += 1;
      return true;
    },
    snapshot() { return { uid, generation, signal: controller.signal }; },
    isCurrent(snapshot) { return snapshot.generation === generation && !snapshot.signal.aborted; },
    cancel() {
      controller.abort();
      controller = new AbortController();
      generation += 1;
    },
  };
}

export function createRecordingGate() {
  let active = null;
  let version = 0;
  return {
    begin() {
      if (active) return null;
      active = { version };
      return active;
    },
    invalidate() { version += 1; },
    isCurrent(ticket) { return ticket === active && ticket.version === version; },
    finish(ticket) {
      const valid = ticket === active && ticket.version === version;
      if (ticket === active) active = null;
      return valid;
    },
  };
}

export function combineAbortSignals(signals) {
  const controller = new AbortController();
  const cleanup = () => signals.forEach(signal => signal.removeEventListener("abort", abort));
  const abort = () => { controller.abort(); cleanup(); };
  signals.forEach(signal => signal.addEventListener("abort", abort, { once: true }));
  if (signals.some(signal => signal.aborted)) abort();
  return { signal: controller.signal, cleanup };
}

// Inject Firebase/axios so the same production behavior can be tested offline.
export function secureApiClient(axios, auth, baseURL, session) {
  const client = axios.create({ baseURL, timeout: REQUEST_TIMEOUT_MS, headers: { "Content-Type": "application/json" } });
  client.interceptors.request.use(async (config) => {
    const destination = backendDestination(baseURL, config.url);
    if (config.baseURL !== baseURL && config.baseURL !== undefined) throw new Error("API base URL cannot be overridden.");
    await auth.authStateReady();
    const user = auth.currentUser;
    if (!user) throw new Error("Sign in to continue.");
    // authStateReady can resolve before this module's auth observer is notified.
    session.update(user.uid);
    const scope = session.snapshot();
    const token = await user.getIdToken();
    if (auth.currentUser !== user || !session.isCurrent(scope)) throw new Error("Account changed. Please retry.");
    config.headers.set("Authorization", `Bearer ${token}`);
    config.url = destination;
    config.baseURL = undefined;
    config.timeout = REQUEST_TIMEOUT_MS;
    if (config.signal) {
      const combined = combineAbortSignals([config.signal, scope.signal]);
      config.signal = combined.signal;
      config.cleanupSessionSignal = combined.cleanup;
    } else config.signal = scope.signal;
    config.sessionScope = scope;
    return config;
  });
  client.interceptors.response.use((response) => {
    response.config.cleanupSessionSignal?.();
    if (!session.isCurrent(response.config.sessionScope)) throw new Error("Account changed. Please retry.");
    return response;
  }, (error) => {
    error.config?.cleanupSessionSignal?.();
    return Promise.reject(error);
  });
  return client;
}

export function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[character]));
}

export function validSentence(value) {
  return typeof value === "string" && value.trim().length > 0 && value.length <= 1000 &&
    ![...value].some(char => char === "<" || char === ">" || (char.codePointAt(0) < 32 && ![9, 10, 13].includes(char.codePointAt(0)))) &&
    !/^(error\b|unable\b|failed\b|invalid\b|no sentence\b)/i.test(value.trim());
}

export function validateProfileImage(file) {
  if (!file || !["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size <= 0 || file.size > MAX_AUDIO_BYTES) {
    throw new Error("Choose a JPEG, PNG, or WebP image no larger than 2 MiB.");
  }
}

export async function loadOrCreateStatistics(client, uid, signal) {
  try {
    return (await client.get("getUserStatistics", { params: { uid }, signal })).data;
  } catch (error) {
    if (error.response?.status !== 404) throw error;
    await client.post("setUserStatistics", { id: uid }, { signal });
    return (await client.get("getUserStatistics", { params: { uid }, signal })).data;
  }
}

export function clearUserSession(queryClient, storage) {
  // cancelQueries aborts the supplied query signals synchronously before cache removal.
  void queryClient.cancelQueries();
  queryClient.clear();
  storage.removeItem("lessonSelections");
}

export function readLessonSelections(storage, uid) {
  try {
    const saved = JSON.parse(storage.getItem("lessonSelections"));
    return uid && saved?.uid === uid && saved.selections && typeof saved.selections === "object"
      ? saved.selections : {};
  } catch {
    return {};
  }
}

export function writeLessonSelections(storage, uid, selections) {
  if (uid) storage.setItem("lessonSelections", JSON.stringify({ uid, selections }));
}
