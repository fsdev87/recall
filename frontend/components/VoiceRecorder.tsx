"use client";

import { useEffect, useRef, useState } from "react";
import { MicIcon } from "./icons";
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
            className="flex h-28 w-28 items-center justify-center rounded-full bg-brand-600 text-white shadow-lg shadow-brand-900/25 ring-8 ring-brand-100 transition-transform hover:scale-105 hover:bg-brand-700 active:scale-95"
            aria-label="Start recording"
          >
            <MicIcon className="h-11 w-11" />
          </button>
          <p className="mt-2 text-lg font-extrabold text-ink-900">Tap and tell me what happened</p>
          <p className="text-sm text-ink-500">English, Urdu or both</p>
          <label className="cursor-pointer text-xs text-brand-700 hover:underline">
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
          <span className="relative flex h-28 w-28">
            <span className="absolute inset-0 rounded-full bg-red-600 [animation:record-ring_1.4s_cubic-bezier(0.16,1,0.3,1)_infinite]" aria-hidden />
            <button
              type="button"
              onClick={stop}
              className="relative flex h-28 w-28 items-center justify-center rounded-full bg-red-600 text-white shadow-lg hover:bg-red-700"
              aria-label="Stop recording"
            >
              <span className="h-8 w-8 rounded-md bg-white" />
            </button>
          </span>
          <p className="tabular mt-3 flex items-center gap-2 text-lg font-extrabold text-red-700">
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
