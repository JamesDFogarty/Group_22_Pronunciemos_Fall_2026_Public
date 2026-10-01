import axios from "axios";
import { onAuthStateChanged } from "firebase/auth";
import { queryClient } from "./queryClient.jsx";
import { auth } from "./firebase.js";

export const api = axios.create({
  baseURL:
    import.meta.env.VITE_API_URL ||
    import.meta.env.VITE_API_BASE_URL ||
    "https://chdr.cs.ucf.edu/pronunciemos/",
  headers: {
    "Content-Type": "application/json",
  },
});

export const renderBridge = axios.create({
  baseURL:
    import.meta.env.VITE_RENDER_BRIDGE_URL ||
    "https://pronunciemos-azure-bridge.onrender.com/",
  headers: {
    "Content-Type": "application/json",
  },
});

// Only this first-party client receives the Firebase token. Never attach it
// to the separate Render bridge or arbitrary absolute URLs.
api.defaults.timeout = 45000;
api.interceptors.request.use(async (config) => {
  const base = new URL(api.defaults.baseURL, window.location.origin);
  const target = new URL(config.url.replace(/^\//, ""), base.href.endsWith("/") ? base : base.href + "/");
  if (target.origin !== base.origin || /^[a-z][a-z0-9+.-]*:/i.test(config.url) || config.url.startsWith("//")) {
    throw new Error("Unexpected API destination.");
  }
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(base.hostname);
  if (base.protocol !== "https:" && !local) throw new Error("The API must use HTTPS.");
  await auth.authStateReady();
  const user = auth.currentUser;
  if (!user) throw new Error("Please sign in to continue.");
  const token = await user.getIdToken();
  if (auth.currentUser?.uid !== user.uid) throw new Error("Your account changed. Please try again.");
  config.headers.Authorization = `Bearer ${token}`;
  return config;
});


function blobToDataURL(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();

    reader.onloadend = () => {
      resolve(reader.result);
    };

    reader.onerror = () => {
      reject(new Error("Could not read the audio recording."));
    };

    reader.readAsDataURL(blob);
  });
}

/**
 * 
 *
 * @param {Blob} audioBlob
 * @returns {Promise<string>}
 */
export async function transcribeVoiceNote(audioBlob) {
  if (!(audioBlob instanceof Blob)) {
    throw new Error("A valid audio recording was not provided.");
  }

  const base64Data = await blobToDataURL(audioBlob);

  try {
    const response = await api.post("sendVoiceNote", {
      base64_data: base64Data,
      mime_type: audioBlob.type || "audio/webm",
    });

    return response.data.transcript;
  } catch (error) {
    const message =
      error.response?.data?.detail ||
      error.message ||
      "The audio could not be transcribed.";

    throw new Error(message);
  }
}

export default api;
let previousUid = null;
onAuthStateChanged(auth, (user) => {
  const uid = user?.uid || null;
  if (uid !== previousUid) {
    queryClient.cancelQueries();
    queryClient.clear();
    localStorage.removeItem("lessonSelections");
    previousUid = uid;
  }
});
