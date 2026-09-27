import axios from "axios";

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