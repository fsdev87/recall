"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, createScreenshotEntry, createTextEntry, createVoiceEntry, type Entry, getInbox } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { notifyInboxChanged, useAction } from "@/lib/hooks";
import { type Recording, VoiceRecorder } from "@/components/VoiceRecorder";
import { Button, Card, Field, InlineError, PageHeader, Tabs, inputClass } from "@/components/ui";

type Mode = "voice" | "text" | "screenshot";

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"];

export default function CapturePage() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("voice");
  const [text, setText] = useState("");
  const [recording, setRecording] = useState<Recording | null>(null);
  const [image, setImage] = useState<File | null>(null);
  const [imagePreview, setImagePreview] = useState<string | null>(null);
  const [imageProblem, setImageProblem] = useState<string | null>(null);
  const [recordedAt, setRecordedAt] = useState("");
  const [failed, setFailed] = useState<Entry | null>(null);
  const [waiting, setWaiting] = useState<Entry[]>([]);
  const [maybeSaved, setMaybeSaved] = useState(false);
  const { busy, error, run, clearError } = useAction();

  function loadWaiting() {
    return getInbox()
      .then((inbox) => setWaiting(inbox.entries))
      .catch(() => setWaiting([]));
  }

  useEffect(() => {
    void loadWaiting();
  }, []);

  useEffect(() => {
    return () => {
      if (imagePreview) URL.revokeObjectURL(imagePreview);
    };
  }, [imagePreview]);

  function pickImage(file: File | undefined) {
    setImageProblem(null);
    setImage(null);
    setImagePreview(null);
    if (!file) return;
    if (!IMAGE_TYPES.includes(file.type)) {
      setImageProblem("Use a PNG, JPEG or WebP image.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setImageProblem("The image is larger than 10 MB.");
      return;
    }
    setImage(file);
    setImagePreview(URL.createObjectURL(file));
  }

  const when = recordedAt ? new Date(recordedAt) : undefined;
  const ready =
    (mode === "text" && text.trim().length > 0) ||
    (mode === "voice" && recording !== null) ||
    (mode === "screenshot" && image !== null);

  async function submit() {
    if (!ready) return;
    setFailed(null);
    setMaybeSaved(false);
    let problem: unknown;
    const entry = await run("submit", async () => {
      try {
        if (mode === "text") return await createTextEntry(text.trim(), when);
        if (mode === "voice" && recording) {
          const file = new File([recording.blob], recording.fileName, { type: recording.blob.type });
          return await createVoiceEntry(file, when);
        }
        return await createScreenshotEntry(image as File, when);
      } catch (err) {
        problem = err;
        throw err;
      }
    });
    if (!entry) {
      // A timeout or a server restart can lose the reply although the entry was saved. Show what arrived.
      if (problem instanceof TypeError || (problem instanceof ApiError && problem.status >= 500)) {
        await loadWaiting();
        setMaybeSaved(true);
        notifyInboxChanged();
      }
      return;
    }
    notifyInboxChanged();
    if (entry.status === "review") {
      router.push(`/review/${entry.id}`);
    } else if (entry.status === "failed") {
      setFailed(entry);
    } else {
      router.push(`/entries/${entry.id}`);
    }
  }

  const busyLabel =
    mode === "voice" ? "Transcribing and extracting" : mode === "screenshot" ? "Reading the image" : "Extracting";

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        title="Capture a moment"
        subtitle="Speak, type or add a screenshot. Nothing is saved to your memory until you confirm it on the next screen."
      />

      <Card>
        <Tabs<Mode>
          tabs={[
            { id: "voice", label: "Voice note" },
            { id: "text", label: "Type" },
            { id: "screenshot", label: "Screenshot" },
          ]}
          value={mode}
          onChange={(next) => {
            setMode(next);
            clearError();
            setFailed(null);
          }}
        />

        {mode === "voice" && <VoiceRecorder onChange={setRecording} />}

        {mode === "text" && (
          <textarea
            className={`${inputClass} min-h-40`}
            placeholder="I met Ali bhai at the library today. I promised to send him the ML notes by Friday."
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) void submit();
            }}
            aria-label="Entry text"
          />
        )}

        {mode === "screenshot" && (
          <div className="space-y-3">
            <label className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-stone-300 px-4 py-8 text-center hover:border-indigo-400">
              <span className="text-sm font-medium text-stone-700">Choose a poster, invitation, ticket or note</span>
              <span className="mt-1 text-xs text-stone-500">PNG, JPEG or WebP, up to 10 MB</span>
              <input
                type="file"
                accept={IMAGE_TYPES.join(",")}
                className="sr-only"
                onChange={(event) => pickImage(event.target.files?.[0])}
              />
            </label>
            {imageProblem && <p className="text-sm text-amber-800">{imageProblem}</p>}
            {imagePreview && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={imagePreview} alt="Selected screenshot" className="max-h-80 rounded-lg border border-stone-200" />
            )}
          </div>
        )}

        <details className="mt-4 text-sm">
          <summary className="cursor-pointer text-stone-500">When did this happen? (optional)</summary>
          <div className="mt-3 max-w-xs">
            <Field
              label="Recorded at"
              hint="Words like 'yesterday' and 'next Friday' are worked out from this time. Defaults to now."
            >
              <input
                type="datetime-local"
                className={inputClass}
                value={recordedAt}
                onChange={(event) => setRecordedAt(event.target.value)}
              />
            </Field>
          </div>
        </details>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button variant="primary" onClick={submit} disabled={!ready} busy={busy === "submit"}>
            {busy === "submit" ? `${busyLabel}...` : "Save and review"}
          </Button>
          {busy === "submit" && (
            <span className="text-xs text-stone-500">This takes a few seconds, or about a minute if the server was asleep.</span>
          )}
        </div>
        <InlineError error={error} />
        {maybeSaved && (
          <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900" role="status">
            The server may have saved it anyway. Check &ldquo;Waiting for your review&rdquo; below before sending it again.
          </p>
        )}

        {failed && (
          <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            <p className="font-medium">Recall could not understand this entry.</p>
            <p className="mt-1">
              {failed.raw_text
                ? "The text was saved, but no facts could be extracted. You can edit the text and try again."
                : "No speech or text was found. Try recording again or type the entry."}
            </p>
            {failed.raw_text && (
              <Link href={`/entries/${failed.id}`} className="mt-2 inline-block font-medium underline">
                Open the entry to edit it
              </Link>
            )}
          </div>
        )}
      </Card>

      {waiting.length > 0 && (
        <div className="mt-6">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-stone-500">Waiting for your review</h2>
          <ul className="space-y-2">
            {waiting.slice(0, 5).map((entry) => (
              <li key={entry.id}>
                <Link
                  href={`/review/${entry.id}`}
                  className="block rounded-lg border border-stone-200 bg-white px-3 py-2 text-sm hover:border-indigo-300"
                >
                  <span className="line-clamp-1 text-stone-800">{entry.raw_text || `${entry.kind} entry`}</span>
                  <span className="text-xs text-stone-500">{formatDateTime(entry.recorded_at)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
