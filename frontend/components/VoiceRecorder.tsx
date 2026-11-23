"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "./ui";

/** Picks a format the browser can record: webm/opus on Chrome and Firefox, mp4 on Safari. */
function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined") return undefined;
  const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return options.find((type) => MediaRecorder.isTypeSupported(type));
}

function extensionFor(mime: string): string {
  if (mime.includes("mp4")) return "m4a";
  if (mime.includes("ogg")) return "ogg";
  return "webm";
}

export interface Recording {
  blob: Blob;
  fileName: string;
}

/** Records one voice note with MediaRecorder, then lets the user play it back before sending. */
export function VoiceRecorder({ onChange }: { onChange: (recording: Recording | null) => void }) {
  const [state, setState] = useState<"idle" | "recording" | "done">("idle");
  const [seconds, setSeconds] = useState(0);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    return () => {
      if (timer.current) clearInterval(timer.current);
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
    };
  }, []);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  async function start() {
    setProblem(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setProblem("This browser cannot record audio. Upload an audio file instead, or type the entry.");
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setProblem("Microphone access was blocked. Allow it in the browser's site settings, or type the entry.");
      return;
    }
    const mimeType = pickMimeType();
    const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks: Blob[] = [];
    rec.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data);
    };
    rec.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      const type = rec.mimeType || mimeType || "audio/webm";
      const blob = new Blob(chunks, { type });
      setPreviewUrl(URL.createObjectURL(blob));
      setState("done");
      onChange({ blob, fileName: `voice-note.${extensionFor(type)}` });
    };
    recorder.current = rec;
    rec.start();
    setSeconds(0);
    setState("recording");
    timer.current = setInterval(() => setSeconds((s) => s + 1), 1000);
  }

  function stop() {
    if (timer.current) clearInterval(timer.current);
    recorder.current?.stop();
  }

  function discard() {
    setPreviewUrl(null);
    setState("idle");
    setSeconds(0);
    onChange(null);
  }

  function uploadFile(file: File | undefined) {
    if (!file) return;
    setProblem(null);
    setPreviewUrl(URL.createObjectURL(file));
    setState("done");
    onChange({ blob: file, fileName: file.name });
  }

  const clock = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

  return (
    <div className="space-y-4">
      {state === "idle" && (
        <div className="flex flex-col items-center gap-3 py-6">
          <button
            type="button"
            onClick={start}
            className="flex h-20 w-20 items-center justify-center rounded-full bg-indigo-600 text-white shadow-md hover:bg-indigo-700 focus:outline-none focus:ring-4 focus:ring-indigo-200"
            aria-label="Start recording"
          >
            <MicIcon />
          </button>
          <p className="text-sm text-stone-500">Tap to record a voice note</p>
          <label className="cursor-pointer text-xs text-indigo-700 hover:underline">
            or upload an audio file
            <input
              type="file"
              accept="audio/*"
              className="sr-only"
              onChange={(event) => uploadFile(event.target.files?.[0])}
            />
          </label>
        </div>
      )}

      {state === "recording" && (
        <div className="flex flex-col items-center gap-3 py-6">
          <button
            type="button"
            onClick={stop}
            className="flex h-20 w-20 items-center justify-center rounded-full bg-red-600 text-white shadow-md hover:bg-red-700 focus:outline-none focus:ring-4 focus:ring-red-200"
            aria-label="Stop recording"
          >
            <span className="h-6 w-6 rounded-sm bg-white" />
          </button>
          <p className="flex items-center gap-2 text-sm font-medium text-red-700">
            <span className="h-2 w-2 animate-pulse rounded-full bg-red-600" /> Recording {clock}
          </p>
        </div>
      )}

      {state === "done" && previewUrl && (
        <div className="space-y-3 py-2">
          <audio controls src={previewUrl} className="w-full" />
          <Button variant="ghost" size="sm" onClick={discard}>
            Discard and record again
          </Button>
        </div>
      )}

      {problem && <p className="text-sm text-amber-800">{problem}</p>}
    </div>
  );
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-8 w-8" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
    </svg>
  );
}
