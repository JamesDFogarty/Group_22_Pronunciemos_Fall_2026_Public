import axios from "axios";
import { onAuthStateChanged } from "firebase/auth";
import { auth } from "./firebase.js";
import { createSessionScope, resolveBackend, secureApiClient, MAX_AUDIO_BYTES } from "./apiSecurity.js";

export const sessionScope = createSessionScope();
onAuthStateChanged(auth, (user) => sessionScope.update(user?.uid ?? null));
export const api = secureApiClient(axios, auth, resolveBackend(import.meta.env, window.location), sessionScope);

export function blobToDataURL(blob) {
  if (!(blob instanceof Blob) || !blob.size || blob.size > MAX_AUDIO_BYTES) {
    return Promise.reject(new Error("Record between 1 byte and 2 MiB of audio."));
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Could not read the audio recording."));
    reader.readAsDataURL(blob);
  });
}

export async function transcribeVoiceNote(audioBlob) {
  const base64Data = await blobToDataURL(audioBlob);
  const response = await api.post("sendVoiceNote", { base64_data: base64Data, mime_type: audioBlob.type || "audio/webm" });
  if (typeof response.data?.transcript !== "string") throw new Error("The audio could not be transcribed.");
  return response.data.transcript;
}

export default api;
