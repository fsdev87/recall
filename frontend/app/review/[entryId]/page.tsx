"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  ApiError,
  commitEntry,
  type Entry,
  type FactEdit,
  type FactKey,
  type FactType,
  fileUrl,
  getReview,
  retryEntry,
  type MentionDecision,
  type Review,
} from "@/lib/api";
import { formatDateTime, plural } from "@/lib/format";
import { notifyInboxChanged, useAction, useLoad } from "@/lib/hooks";
import {
  type AnyFact,
  applyDraft,
  FACT_GROUPS,
  FACT_LABELS,
  FactBadges,
  FactEditForm,
  FactSummary,
} from "@/components/facts";
import { initialChoice, MentionDecider, type MentionChoice } from "@/components/MentionDecider";
import { OriginalEntry } from "@/components/OriginalEntry";
import { Badge, Button, Card, Empty, ErrorState, InlineError, Loading, PageHeader, Section } from "@/components/ui";

const keyOf = (k: FactKey) => `${k.type}:${k.id}`;

export default function ReviewPage() {
  const { entryId } = useParams<{ entryId: string }>();
  const id = Number(entryId);
  const review = useLoad(() => getReview(id), [id]);

  if (review.loading && !review.data) return <Loading label="Loading what Recall understood" />;
  if (review.error) {
    if (review.error instanceof ApiError && review.error.status === 409) {
      return (
        <Empty title="This entry is already in your memory.">
          <EntryLinkButton id={id} />
        </Empty>
      );
    }
    return <ErrorState error={review.error} onRetry={review.reload} />;
  }
  if (!review.data) return null;
  return <ReviewForm key={review.data.entry.updated_at} review={review.data} />;
}

function EntryLinkButton({ id }: { id: number }) {
  return (
    <Link href={`/entries/${id}`} className="mt-2 inline-block font-medium text-indigo-700 hover:underline">
      Open the entry
    </Link>
  );
}

function ReviewForm({ review }: { review: Review }) {
  const entry = review.entry;
  const [edits, setEdits] = useState<Record<string, Record<string, unknown>>>({});
  const [rejected, setRejected] = useState<Set<string>>(new Set());
  const [kept, setKept] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<string | null>(null);
  const [choices, setChoices] = useState<Record<number, MentionChoice>>(() =>
    Object.fromEntries(review.mentions.map((m) => [m.id, initialChoice(m)])),
  );
  const [highlight, setHighlight] = useState<string | null>(null);
  const [saved, setSaved] = useState<Entry | null>(null);
  const { busy, error, run } = useAction();

  const removed = useMemo(() => new Set((review.diff?.removed ?? []).map(keyOf)), [review.diff]);
  const added = useMemo(() => new Set((review.diff?.added ?? []).map(keyOf)), [review.diff]);
  const changed = useMemo(() => new Set((review.diff?.changed ?? []).map(keyOf)), [review.diff]);
  const willSuggest = useMemo(() => new Set(review.will_suggest.map(keyOf)), [review.will_suggest]);

  // Facts to review: pending proposals, plus confirmed facts an entry edit would remove.
  const groups = FACT_GROUPS.map((group) => ({
    ...group,
    facts: (entry[group.key] as AnyFact[]).filter(
      (fact) => fact.status === "pending" || removed.has(keyOf({ type: group.type, id: fact.id })),
    ),
  })).filter((group) => group.facts.length > 0);

  const allFacts = new Map<string, { type: FactType; fact: AnyFact }>();
  for (const group of groups) for (const fact of group.facts) allFacts.set(keyOf({ type: group.type, id: fact.id }), { type: group.type, fact });

  function describeFact(key: FactKey): string {
    const found = allFacts.get(keyOf(key));
    if (!found) return FACT_LABELS[key.type];
    const f = found.fact as unknown as Record<string, unknown>;
    const text = (f.description ?? f.item ?? f.name ?? f.title ?? f.kind ?? "") as string;
    return `${FACT_LABELS[key.type].toLowerCase()}: ${text}`;
  }

  const unclear = review.date_resolutions.filter(
    (d) => !d.resolved && !rejected.has(keyOf(d)) && !(edits[keyOf(d)] && ("event_date" in edits[keyOf(d)] || "due_date" in edits[keyOf(d)])),
  );
  const unanswered = review.mentions.filter((m) => choices[m.id]?.action === null);

  function toggleReject(key: string) {
    setRejected((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function buildRequest() {
    const factEdits = Object.entries(edits)
      .filter(([key, changes]) => !rejected.has(key) && Object.keys(changes).length > 0)
      .map(([key, changes]) => {
        const [type, id] = key.split(":");
        return { type, id: Number(id), changes } as FactEdit;
      });
    const rejectedKeys = [...rejected]
      .filter((key) => !removed.has(key))
      .map((key) => {
        const [type, id] = key.split(":");
        return { type: type as FactType, id: Number(id) };
      });
    const keep = [...kept].map((key) => {
      const [type, id] = key.split(":");
      return { type: type as FactType, id: Number(id) };
    });
    const decisions: MentionDecision[] = [];
    for (const mention of review.mentions) {
      const choice = choices[mention.id];
      if (!choice || choice.action === "keep" || choice.action === null) continue;
      if (choice.action === "ignore") decisions.push({ mention_id: mention.id, action: "ignore" });
      else if (choice.action === "link" && choice.personId !== undefined) {
        decisions.push({ mention_id: mention.id, action: "link", person_id: choice.personId, facts: choice.facts });
      } else if (choice.action === "new") {
        decisions.push({
          mention_id: mention.id,
          action: "new",
          display_name: choice.displayName.trim() || undefined,
          disambiguator: choice.disambiguator.trim() || undefined,
          relation: choice.relation.trim() || undefined,
          facts: choice.facts,
        });
      }
    }
    return { edits: factEdits, rejected: rejectedKeys, mention_decisions: decisions, keep };
  }

  async function confirm() {
    const result = await run("commit", () => commitEntry(entry.id, buildRequest()));
    if (result) {
      setSaved(result);
      notifyInboxChanged();
    }
  }

  if (saved) {
    const suggestions = review.will_suggest.filter((k) => !rejected.has(keyOf(k))).length;
    return (
      <div className="mx-auto max-w-xl">
        <Card className="text-center">
          <p className="text-lg font-semibold text-emerald-700">Saved to your memory</p>
          <p className="mt-2 text-sm text-stone-600">
            {suggestions > 0
              ? `${plural(suggestions, "calendar reminder")} ${suggestions === 1 ? "is" : "are"} waiting for your approval. Nothing is added to your calendar until you approve it.`
              : "No calendar reminders were needed for this entry."}
          </p>
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {suggestions > 0 && (
              <Link href="/reminders" className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">
                Review reminders
              </Link>
            )}
            <Link href={`/entries/${saved.id}`} className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm font-medium hover:bg-stone-50">
              View entry
            </Link>
            <Link href="/" className="rounded-lg border border-stone-300 bg-white px-4 py-2 text-sm font-medium hover:bg-stone-50">
              Capture another
            </Link>
          </div>
        </Card>
      </div>
    );
  }

  if (entry.status === "committed") {
    return (
      <Empty title="This entry is already in your memory.">
        <EntryLinkButton id={entry.id} />
      </Empty>
    );
  }
  if (entry.status === "failed") {
    return (
      <Empty title="Recall could not extract anything from this entry.">
        A model or network error, or a recording with no speech. Try again, or edit its text.{" "}
        <RetryButton id={entry.id} /> <EntryLinkButton id={entry.id} />
      </Empty>
    );
  }

  const activeCount = groups.reduce(
    (n, g) => n + g.facts.filter((f) => !rejected.has(keyOf({ type: g.type, id: f.id }))).length,
    0,
  );

  return (
    <div>
      <PageHeader
        title="Review"
        subtitle={`Check what Recall understood from your ${entry.kind} entry of ${formatDateTime(entry.recorded_at)}. Nothing is saved until you confirm.`}
      />

      {review.diff && (
        <div className="mb-4 rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900">
          You edited this entry. Changes since last time: {review.diff.added.length} added,{" "}
          {review.diff.changed.length} changed, {review.diff.removed.length} removed.
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="lg:sticky lg:top-20 lg:self-start">
          <OriginalEntry
            text={entry.raw_text}
            audioUrl={review.audio_url ? fileUrl(review.audio_url) : null}
            imageUrl={review.image_url ? fileUrl(review.image_url) : null}
            highlight={highlight}
          />
        </div>

        <div>
          {(unanswered.length > 0 || unclear.length > 0) && (
            <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              {unanswered.length > 0 && <p>{plural(unanswered.length, "name needs", "names need")} your decision before saving.</p>}
              {unclear.length > 0 && (
                <p>
                  {plural(unclear.length, "date is", "dates are")} unclear. Edit to set {unclear.length === 1 ? "it" : "them"}, or
                  leave {unclear.length === 1 ? "it" : "them"} unclear: no reminder is made without a date.
                </p>
              )}
            </div>
          )}

          {review.mentions.length > 0 && (
            <Section title="People" count={review.mentions.length}>
              <div className="space-y-2">
                {review.mentions.map((mention) => (
                  <div
                    key={mention.id}
                    onMouseEnter={() => setHighlight(mention.source_span)}
                    onMouseLeave={() => setHighlight(null)}
                  >
                    <MentionDecider
                      mention={mention}
                      choice={choices[mention.id]}
                      onChange={(choice) => setChoices((c) => ({ ...c, [mention.id]: choice }))}
                      describeFact={describeFact}
                    />
                  </div>
                ))}
              </div>
            </Section>
          )}

          {groups.length === 0 && review.mentions.length === 0 && (
            <Empty title="Nothing to remember was found.">Confirm to keep the entry in your timeline anyway.</Empty>
          )}

          {groups.map((group) => (
            <Section key={group.type} title={group.title} count={group.facts.length}>
              <div className="space-y-2">
                {group.facts.map((original) => {
                  const key = keyOf({ type: group.type, id: original.id });
                  const fact = edits[key] ? applyDraft(original, edits[key]) : original;
                  const isRejected = rejected.has(key);
                  const isRemoved = removed.has(key);
                  const isKept = kept.has(key);
                  return (
                    <div
                      key={key}
                      onMouseEnter={() => setHighlight(original.source_span)}
                      onMouseLeave={() => setHighlight(null)}
                      className={`rounded-lg border bg-white p-3 ${isRejected || (isRemoved && !isKept) ? "border-stone-200 opacity-60" : "border-stone-200"}`}
                    >
                      <div className="mb-2 flex flex-wrap items-center gap-1.5">
                        <FactBadges type={group.type} fact={fact} />
                        {edits[key] && <Badge tone="blue">edited</Badge>}
                        {added.has(key) && <Badge tone="green">new since edit</Badge>}
                        {changed.has(key) && <Badge tone="blue">changed since edit</Badge>}
                        {isRemoved && <Badge tone="red">removed by your edit</Badge>}
                        {willSuggest.has(key) && !isRejected && (
                          <Badge tone="indigo" title="Created on confirm, then waits for your approval in Reminders">
                            will suggest a calendar reminder
                          </Badge>
                        )}
                      </div>

                      {editing === key ? (
                        <FactEditForm
                          type={group.type}
                          fact={fact}
                          saveLabel="Apply"
                          onCancel={() => setEditing(null)}
                          onSave={(changes) => {
                            setEdits((e) => ({ ...e, [key]: { ...(e[key] ?? {}), ...changes } }));
                            setEditing(null);
                          }}
                        />
                      ) : (
                        <div className={isRejected ? "line-through" : ""}>
                          <FactSummary type={group.type} fact={fact} />
                        </div>
                      )}

                      <p className="mt-2 text-xs text-stone-400">from &ldquo;{original.source_span}&rdquo;</p>

                      {editing !== key && (
                        <div className="mt-2 flex gap-1">
                          {isRemoved ? (
                            <Button
                              size="sm"
                              variant={isKept ? "secondary" : "ghost"}
                              onClick={() =>
                                setKept((k) => {
                                  const next = new Set(k);
                                  if (next.has(key)) next.delete(key);
                                  else next.add(key);
                                  return next;
                                })
                              }
                            >
                              {isKept ? "Keeping it" : "Keep it anyway"}
                            </Button>
                          ) : (
                            <>
                              {!isRejected && (
                                <Button size="sm" variant="ghost" onClick={() => setEditing(key)}>
                                  Edit
                                </Button>
                              )}
                              <Button size="sm" variant="ghost" onClick={() => toggleReject(key)}>
                                {isRejected ? "Undo reject" : "Reject"}
                              </Button>
                            </>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </Section>
          ))}

          <div className="sticky bottom-0 -mx-4 border-t border-stone-200 bg-stone-50/95 px-4 py-3 backdrop-blur sm:static sm:mx-0 sm:border-0 sm:bg-transparent sm:px-0">
            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant="primary"
                onClick={confirm}
                busy={busy === "commit"}
                disabled={editing !== null || unanswered.length > 0}
                title={unanswered.length > 0 ? "Choose who each highlighted name is first" : undefined}
              >
                {Object.keys(edits).length || rejected.size || review.mentions.some((m) => choices[m.id]?.action !== "keep")
                  ? `Confirm ${plural(activeCount, "item")}`
                  : "Confirm all"}
              </Button>
              <span className="text-xs text-stone-500">Rejected items are dropped. Everything else becomes memory.</span>
            </div>
            <InlineError error={error} />
          </div>
        </div>
      </div>
    </div>
  );
}

/** B4 (A4): send a failed entry through its pipeline again, then reload the page. */
function RetryButton({ id }: { id: number }) {
  const { busy, error, run } = useAction();
  return (
    <>
      <Button
        size="sm"
        variant="primary"
        busy={busy === "retry"}
        onClick={async () => {
          const entry = await run("retry", () => retryEntry(id));
          if (entry) window.location.reload();
        }}
      >
        Try again
      </Button>
      <InlineError error={error} />
    </>
  );
}
