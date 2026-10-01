import { useState, useRef, useEffect } from 'react';
import { Button } from './ui/button';
import { FaMicrophone, FaStop, FaPlay } from 'react-icons/fa';
import { toast } from 'sonner';

export default function AudioRecorder({ onRecordingComplete, disabled = false }) {
  const [recording, setRecording] = useState(false);
  const [blob, setBlob] = useState(null);
  const recorder = useRef(null);
  const stream = useRef(null);
  const timer = useRef(null);
  const player = useRef(null);
  const playerUrl = useRef(null);
  const mounted = useRef(true);
  const pending = useRef(false);
  const stopPlayback = () => {
    player.current?.pause();
    if (playerUrl.current) URL.revokeObjectURL(playerUrl.current);
    player.current = null;
    playerUrl.current = null;
  };
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      clearTimeout(timer.current);
      if (recorder.current) {
        recorder.current.onstop = null;
        if (recorder.current.state !== 'inactive') recorder.current.stop();
      }
      stream.current?.getTracks().forEach(track => track.stop());
      stopPlayback();
    };
  }, []);
  const stop = () => {
    clearTimeout(timer.current);
    if (recorder.current?.state === 'recording') recorder.current.stop();
    stream.current?.getTracks().forEach(track => track.stop());
    if (mounted.current) setRecording(false);
  };
  const start = async () => {
    if (disabled || pending.current || recording) return;
    pending.current = true;
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
        throw new Error('unsupported');
      }
      const acquired = await navigator.mediaDevices.getUserMedia({audio: true});
      if (!mounted.current) { acquired.getTracks().forEach(track => track.stop()); return; }
      stream.current = acquired;
      stopPlayback();
      const type = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg']
        .find(value => MediaRecorder.isTypeSupported(value));
      const current = new MediaRecorder(acquired, type ? {mimeType: type} : undefined);
      recorder.current = current;
      const chunks = [];
      let bytes = 0;
      let oversized = false;
      current.ondataavailable = event => {
        bytes += event.data.size;
        if (bytes > 2 * 1024 * 1024) { oversized = true; stop(); return; }
        if (event.data.size) chunks.push(event.data);
      };
      current.onerror = () => { stop(); toast.error('Recording failed. Please try again.'); };
      current.onstop = () => {
        clearTimeout(timer.current);
        acquired.getTracks().forEach(track => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        if (oversized) { toast.error('Recording is too large. Please record a shorter attempt.'); return; }
        const result = new Blob(chunks, {type: current.mimeType || type || 'audio/webm'});
        if (!result.size) { toast.error('No audio recorded. Please try again.'); return; }
        setBlob(result);
        onRecordingComplete?.(result);
      };
      setBlob(null);
      current.start(250);
      setRecording(true);
      // Leave a little margin for encoder buffering under the server's 30s cap.
      timer.current = setTimeout(stop, 29000);
    } catch {
      stream.current?.getTracks().forEach(track => track.stop());
      toast.error('Microphone unavailable. Allow microphone access and use an HTTPS page.');
    } finally { pending.current = false; }
  };
  const play = () => {
    stopPlayback();
    playerUrl.current = URL.createObjectURL(blob);
    player.current = new Audio(playerUrl.current);
    player.current.onended = stopPlayback;
    player.current.play().catch(() => { stopPlayback(); toast.error('Could not play this recording.'); });
  };
  return <div className="flex flex-col items-center space-y-6 py-4">
    <Button onClick={recording ? stop : start} disabled={disabled && !recording}
      aria-label={recording ? 'Stop recording' : 'Start recording'}
      className="rounded-full w-20 h-20 bg-[var(--brand-gold)] text-black">
      {recording ? <FaStop /> : <FaMicrophone />}
    </Button>
    <p role="status">{recording ? 'Listening… maximum 30 seconds' : 'Tap to Practice'}</p>
    <p className="text-xs text-center text-[var(--text-muted)]">
      Your recording is sent to speech services for pronunciation feedback.
      Temporary server audio files are deleted after processing.
    </p>
    {blob && <Button onClick={play}><FaPlay className="mr-2" />Review Attempt</Button>}
  </div>;
}
