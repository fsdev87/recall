"use client";

import { useState } from "react";
import { Card } from "./ui";

/** Splits the text around the first match of `highlight` so it can be marked. */
function marked(text: string, highlight: string | null) {
  if (!highlight) return text;
  const at = text.indexOf(highlight);
  if (at < 0) return text;
  return (
    <>
      {text.slice(0, at)}
      <mark className="rounded bg-signal px-0.5 text-ink-900">{highlight}</mark>
      {text.slice(at + highlight.length)}
    </>
  );
}

/** The original entry: text, audio player or image. Uploaded files are lost when the API redeploys. */
export function OriginalEntry({
  text,
  audioUrl,
  imageUrl,
  highlight = null,
}: {
  text: string | null;
  audioUrl: string | null;
  imageUrl: string | null;
  highlight?: string | null;
}) {
  const [audioMissing, setAudioMissing] = useState(false);
  const [imageMissing, setImageMissing] = useState(false);

  return (
    <Card>
      <h2 className="mb-2 text-base font-extrabold text-ink-900">Original</h2>
      {imageUrl &&
        (imageMissing ? (
          <p className="mb-3 rounded bg-ink-100 p-2 text-xs text-ink-500">The image is no longer stored on the server.</p>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={imageUrl}
            alt="Uploaded screenshot"
            className="mb-3 max-h-[28rem] w-full rounded-lg border border-ink-200 object-contain"
            onError={() => setImageMissing(true)}
          />
        ))}
      {audioUrl &&
        (audioMissing ? (
          <p className="mb-3 rounded bg-ink-100 p-2 text-xs text-ink-500">The audio is no longer stored on the server.</p>
        ) : (
          <audio controls src={audioUrl} className="mb-3 w-full" onError={() => setAudioMissing(true)} />
        ))}
      {text ? (
        <p className="whitespace-pre-wrap text-lg leading-loose text-ink-900" dir="auto">{marked(text, highlight)}</p>
      ) : (
        <p className="text-sm text-ink-400">No text.</p>
      )}
      {imageUrl && text && <p className="mt-2 text-xs text-ink-400">Text read from the image.</p>}
    </Card>
  );
}
