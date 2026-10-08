import React, { useState, useRef, useEffect, useCallback } from 'react';
import { Button } from "@/components/ui/button"; 
import { FaMicrophone, FaStop, FaPlay } from "react-icons/fa";
import { createRecordingGate, MAX_AUDIO_BYTES, MAX_RECORDING_MS } from "../apiSecurity.js";

function AudioRecorder({ onRecordingComplete, disabled = false }) {
  const [isRecording, setIsRecording] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [audioBlob, setAudioBlob] = useState(null);
  const [errorMessage, setErrorMessage] = useState("");
  const mediaRecorderRef = useRef(null);
  const streamRef = useRef(null);
  const timerRef = useRef(null);
  const activeAudioRef = useRef(null);
  const audioUrlRef = useRef(null);
  const mountedRef = useRef(true);
  const disabledRef = useRef(disabled);
  const callbackRef = useRef(onRecordingComplete);
  const recordingGateRef = useRef(createRecordingGate());
  const startingRef = useRef(false);
  disabledRef.current = disabled;
  callbackRef.current = onRecordingComplete;

  const stopTracks = useCallback((stream = streamRef.current) => {
    stream?.getTracks().forEach(track => track.stop());
    if (streamRef.current === stream) streamRef.current = null;
  }, []);
  const stopPlayback = useCallback(() => {
    activeAudioRef.current?.pause();
    activeAudioRef.current = null;
    if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current);
    audioUrlRef.current = null;
  }, []);
  const handleStopRecording = useCallback(() => {
    clearTimeout(timerRef.current);
    if (mediaRecorderRef.current?.state === "recording") mediaRecorderRef.current.stop();
    stopTracks();
    // onstop releases the recorder; keep starts blocked until its final chunk arrives.
    if (!mediaRecorderRef.current && mountedRef.current) setIsRecording(false);
  }, [stopTracks]);
  useEffect(() => {
    const gate = recordingGateRef.current;
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      gate.invalidate();
      handleStopRecording();
      stopPlayback();
    };
  }, [handleStopRecording, stopPlayback]);
  useEffect(() => {
    if (disabled) {
      recordingGateRef.current.invalidate();
      handleStopRecording();
      stopPlayback();
      setAudioBlob(null);
    }
  }, [disabled, handleStopRecording, stopPlayback]);

  const handleStartRecording = async () => {
    if (disabledRef.current || startingRef.current || mediaRecorderRef.current) return;
    startingRef.current = true;
    const ticket = recordingGateRef.current.begin();
    if (!ticket) { startingRef.current = false; return; }
    setIsStarting(true);
    setErrorMessage("");
    stopPlayback();
    setAudioBlob(null);
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        throw new Error("Recording is unavailable in this browser.");
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current || disabledRef.current || !recordingGateRef.current.isCurrent(ticket)) {
        stream.getTracks().forEach(track => track.stop());
        recordingGateRef.current.finish(ticket);
        return;
      }
      streamRef.current = stream;
      const mimeType = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/ogg']
        .find(type => MediaRecorder.isTypeSupported(type));
      if (!mimeType) throw new Error("No compatible recording format is available.");
      const recorder = new MediaRecorder(stream, { mimeType });
      mediaRecorderRef.current = recorder;
      const chunks = [];
      let bytes = 0;
      let tooLarge = false;
      recorder.ondataavailable = (event) => {
        if (!event.data?.size || tooLarge) return;
        bytes += event.data.size;
        if (bytes > MAX_AUDIO_BYTES) {
          tooLarge = true;
          chunks.length = 0;
          if (mountedRef.current) setErrorMessage("Recording exceeds 2 MiB. Try a shorter recording.");
          handleStopRecording();
        } else chunks.push(event.data);
      };
      recorder.onerror = () => {
        tooLarge = true;
        if (mountedRef.current) setErrorMessage("Recording failed. Please try again.");
        handleStopRecording();
      };
      recorder.onstop = () => {
        const maySubmit = recordingGateRef.current.finish(ticket);
        stopTracks(stream);
        if (mediaRecorderRef.current !== recorder) return;
        clearTimeout(timerRef.current);
        mediaRecorderRef.current = null;
        if (!mountedRef.current) return;
        setIsRecording(false);
        const blob = new Blob(chunks, { type: recorder.mimeType });
        if (!maySubmit || disabledRef.current || tooLarge || !blob.size || blob.size > MAX_AUDIO_BYTES) return;
        setAudioBlob(blob);
        callbackRef.current?.(blob);
      };
      recorder.start(250);
      setIsRecording(true);
      timerRef.current = setTimeout(handleStopRecording, MAX_RECORDING_MS);
    } catch {
      recordingGateRef.current.finish(ticket);
      stopTracks();
      mediaRecorderRef.current = null;
      if (mountedRef.current) setErrorMessage("Couldn't access the microphone. Allow microphone access and try again in a supported browser.");
    } finally {
      startingRef.current = false;
      if (mountedRef.current) setIsStarting(false);
    }
  };

  const playRecording = () => {
    if (!audioBlob || disabled) return;
    stopPlayback();
    const audioUrl = URL.createObjectURL(audioBlob);
    audioUrlRef.current = audioUrl;
    const audio = new Audio(audioUrl);
    activeAudioRef.current = audio;
    audio.onended = stopPlayback;
    audio.onerror = stopPlayback;
    audio.play().catch(() => {
      stopPlayback();
      setErrorMessage("Couldn't play this recording.");
    });
  };

  return (
    <div className="flex flex-col items-center space-y-6 py-4">
      <div className="relative">
        {}
        {isRecording && (
          <div className="absolute inset-0 rounded-full bg-[var(--brand-gold)] opacity-20 animate-ping" />
        )}

        <Button
          onClick={isRecording ? handleStopRecording : handleStartRecording}
          disabled={!isRecording && (disabled || isStarting)}
          aria-label={isRecording ? "Stop recording" : "Start recording"}
          variant="outline"
          size="icon"
          className={`relative z-10 rounded-full w-20 h-20 border-2 transition-all duration-300 bg-transparent
            ${isRecording 
              ? 'border-red-500 shadow-[0_0_20px_rgba(239,68,68,0.3)]' 
              : 'border-[var(--brand-gold)] hover:bg-[var(--brand-gold)]/10 shadow-[0_0_15px_rgba(212,175,55,0.1)]'
            }`}
        >
          {isRecording ? (
            <FaStop className="h-8 w-8 text-red-500" />
          ) : (
            <FaMicrophone className="h-8 w-8 text-[var(--brand-gold)]" />
          )}
        </Button>
      </div>

      <p className="text-xs font-bold tracking-widest text-[var(--text-main)] opacity-60 uppercase">
        {isRecording ? 'Listening (up to 29 seconds)...' : disabled ? 'Load a question to practice' : 'Tap to Practice'}
      </p>

      <p className="text-xs text-center text-[var(--text-muted)]">Audio is processed by external speech services. Record up to 29 seconds.</p>
      {errorMessage && <p role="alert" className="text-sm text-red-500">{errorMessage}</p>}
      {audioBlob && (
        <Button
          onClick={playRecording}
          style={{ 
            backgroundColor: 'color-mix(in srgb, var(--bg-card), transparent 85%)',
            backdropFilter: 'blur(16px)',
            WebkitBackdropFilter: 'blur(16px)' 
          }}
          className="border border-[var(--border-color)] text-[var(--text-main)] hover:bg-[var(--bg-card)]/30 rounded-full px-8 py-2 transition-all flex items-center shadow-lg"
        >
          <FaPlay className="mr-2 h-3 w-3 text-[var(--brand-gold)]" /> 
          <span className="text-sm font-semibold tracking-wide">Review Attempt</span>
        </Button>
      )}
    </div>
  );
}

export default AudioRecorder;
