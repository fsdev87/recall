"use client";

import { useState } from "react";
import {
  applyCorrection,
  approveSuggestion,
  type Correction,
  dismissCorrection,
  dismissSuggestion,
  type Suggestion,
} from "@/lib/api";
import { formatDate, formatDateTime, formatMonthDay, formatTime, humanise } from "@/lib/format";
import { notifyInboxChanged, useAction } from "@/lib/hooks";
import { FACT_LABELS } from "./facts";
import { Badge, Button, Card, EntryLink, InlineError, type Tone } from "./ui";

/** Shows a correction value: dates, {month, day, year} and plain text. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "nothing";
  if (typeof value === "object") {
    const v = value as Record<string, unknown>;
    if ("month" in v && "day" in v) return formatMonthDay(v.month as number, v.day as number, v.year as number | null);
    return JSON.stringify(value);
  }
  if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value);
  if (typeof value === "string" && /^\d{2}:\d{2}(:\d{2})?$/.test(value)) return formatTime(value);
  return String(value).replace(/_/g, " ");
}

const SUGGESTION_TONES: Record<Suggestion["status"], Tone> = {
  suggested: "amber",
  approved: "blue",
  created: "green",
  dismissed: "gray",
  failed: "red",
  stale: "gray",
};

const ACTION_LABELS: Record<Suggestion["action"], string> = {
  create: "Add to calendar",
  update: "Update calendar event",
  delete: "Remove calendar event",
};

/** A calendar suggestion. Approve is the only thing in the app that writes to Google Calendar. */
export function SuggestionCard({ suggestion, onChange }: { suggestion: Suggestion; onChange: (s: Suggestion) => void }) {
  const { busy, error, run } = useAction();
  const open = suggestion.status === "suggested" || suggestion.status === "failed";

  async function act(kind: "approve" | "dismiss") {
    const result = await run(kind, () =>
      kind === "approve" ? approveSuggestion(suggestion.id) : dismissSuggestion(suggestion.id),
    );
    if (result) {
      onChange(result);
      notifyInboxChanged();
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <Badge tone={suggestion.action === "delete" ? "red" : "indigo"}>{ACTION_LABELS[suggestion.action]}</Badge>
            <Badge tone={SUGGESTION_TONES[suggestion.status]}>
              {suggestion.status === "created" ? "in calendar" : suggestion.status}
            </Badge>
            {suggestion.recurrence && <Badge>repeats yearly</Badge>}
          </div>
          <p className="font-medium text-stone-900">{suggestion.title}</p>
          <p className="text-sm text-stone-600">
            {formatDate(suggestion.start_date)}
            {suggestion.all_day ? ", all day" : suggestion.start_time ? `, ${formatTime(suggestion.start_time)}` : ""}
          </p>
          <p className="mt-1 text-xs text-stone-500">
            From {/^[aeiou]/i.test(FACT_LABELS[suggestion.source_fact_type]) ? "an" : "a"}{" "}
            {FACT_LABELS[suggestion.source_fact_type].toLowerCase()}
            {suggestion.entry_id !== null && (
              <>
                {" in "}
                <EntryLink id={suggestion.entry_id} />
              </>
            )}
            {suggestion.decided_at && ` · decided ${formatDateTime(suggestion.decided_at)}`}
          </p>
          {suggestion.status === "failed" && (
            <p className="mt-1 text-xs text-red-700">Google Calendar did not accept it last time. You can try again.</p>
          )}
        </div>
        {open && (
          <div className="flex shrink-0 gap-2">
            <Button variant="primary" size="sm" busy={busy === "approve"} disabled={busy !== null} onClick={() => act("approve")}>
              {suggestion.status === "failed" ? "Retry" : "Approve"}
            </Button>
            <Button size="sm" busy={busy === "dismiss"} disabled={busy !== null} onClick={() => act("dismiss")}>
              Dismiss
            </Button>
          </div>
        )}
      </div>
      <InlineError error={error} />
    </Card>
  );
}

/** A proposed change from a conversational correction. Code applies it as a new version. */
export function CorrectionCard({ correction, onChange }: { correction: Correction; onChange: (c: Correction) => void }) {
  const { busy, error, run } = useAction();
  const [done, setDone] = useState<string | null>(null);

  async function act(kind: "apply" | "dismiss") {
    const result = await run(kind, () =>
      kind === "apply" ? applyCorrection(correction.id) : dismissCorrection(correction.id),
    );
    if (result) {
      setDone(kind === "apply" ? "Applied. The old value is kept in the fact's history." : "Dismissed. Nothing changed.");
      onChange(result);
      notifyInboxChanged();
    }
  }

  const field = correction.field === "month_day" ? "date" : humanise(correction.field).toLowerCase();

  return (
    <Card>
      <div className="mb-1 flex flex-wrap gap-1.5">
        <Badge tone="blue">Proposed correction</Badge>
        <Badge>{FACT_LABELS[correction.fact_type]}</Badge>
        {correction.status !== "proposed" && <Badge tone={correction.status === "applied" ? "green" : "gray"}>{correction.status}</Badge>}
      </div>
      <p className="text-sm text-stone-500">&ldquo;{correction.input_text}&rdquo;</p>
      <p className="mt-2 text-sm text-stone-800">
        Change the {field} from <span className="font-medium line-through decoration-red-400">{formatValue(correction.old_value)}</span>{" "}
        to <span className="font-medium text-emerald-700">{formatValue(correction.new_value)}</span>
      </p>
      {correction.status === "proposed" && !done && (
        <div className="mt-3 flex gap-2">
          <Button variant="primary" size="sm" busy={busy === "apply"} disabled={busy !== null} onClick={() => act("apply")}>
            Apply
          </Button>
          <Button size="sm" busy={busy === "dismiss"} disabled={busy !== null} onClick={() => act("dismiss")}>
            Dismiss
          </Button>
        </div>
      )}
      {done && <p className="mt-2 text-sm text-emerald-700">{done}</p>}
      <InlineError error={error} />
    </Card>
  );
}
