"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import {
  deleteEntry,
  editEntry,
  editFact,
  type Entry,
  type FactEditByType,
  type FactType,
  fileUrl,
  getEntry,
  getFactHistory,
} from "@/lib/api";
import { formatDateTime, humanise } from "@/lib/format";
import { DELETED_KEY, notifyInboxChanged, useAction, useLoad } from "@/lib/hooks";
import { type AnyFact, FACT_GROUPS, FactBadges, FactEditForm, FactSummary, STATUS_TONES } from "@/components/facts";
import { OriginalEntry } from "@/components/OriginalEntry";
import {
  Badge,
  Button,
  Card,
  Empty,
  ErrorState,
  InlineError,
  Loading,
  Section,
  inputClass,
} from "@/components/ui";

const REASONS: Record<string, string> = {
  extraction: "extracted",
  user_edit: "edited by you",
  correction: "corrected in Ask",
  entry_edit: "from an entry edit",
};

function History({ type, id }: { type: FactType; id: number }) {
  const history = useLoad(() => getFactHistory(type, id), [type, id]);
  if (history.loading && !history.data) return <Loading label="Loading versions" />;
  if (history.error) return <ErrorState error={history.error} onRetry={history.reload} />;
  const versions = [...(history.data ?? [])].sort((a, b) => b.version - a.version);
  return (
    <ol className="mt-3 space-y-2 border-l-2 border-stone-200 pl-3">
      {versions.map((version) => (
        <li key={version.id} className="text-sm">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <span className="font-medium">Version {version.version}</span>
            <Badge tone={version.status === "confirmed" ? "green" : "gray"}>
              {version.status === "superseded" ? "replaced" : version.status}
            </Badge>
            {version.change_reason && <span className="text-xs text-stone-500">{REASONS[version.change_reason]}</span>}
            <span className="text-xs text-stone-400">{formatDateTime(version.created_at)}</span>
          </div>
          <div className="opacity-80">
            <FactSummary type={type} fact={version as AnyFact} />
          </div>
        </li>
      ))}
    </ol>
  );
}

function FactRow({ type, fact, onChanged }: { type: FactType; fact: AnyFact; onChanged: () => void }) {
  const [mode, setMode] = useState<"view" | "edit" | "history">("view");
  const { busy, error, run } = useAction();

  async function save(changes: FactEditByType[FactType]) {
    if (Object.keys(changes).length === 0) return setMode("view");
    const result = await run("save", () => editFact(type, fact.id, changes as never));
    if (result) {
      setMode("view");
      notifyInboxChanged();
      onChanged();
    }
  }

  return (
    <Card>
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <FactBadges type={type} fact={fact} />
        {fact.version > 1 && <Badge tone="blue">version {fact.version}</Badge>}
      </div>
      {mode === "edit" ? (
        <FactEditForm type={type} fact={fact} busy={busy === "save"} onSave={save} onCancel={() => setMode("view")} />
      ) : (
        <FactSummary type={type} fact={fact} />
      )}
      <p className="mt-2 text-xs text-stone-400">from &ldquo;{fact.source_span}&rdquo;</p>
      {mode !== "edit" && (
        <div className="mt-2 flex gap-1">
          <Button size="sm" variant="ghost" onClick={() => setMode("edit")}>
            Edit
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setMode(mode === "history" ? "view" : "history")}>
            {mode === "history" ? "Hide history" : "History"}
          </Button>
        </div>
      )}
      {mode === "edit" && (
        <p className="mt-2 text-xs text-stone-500">Saving keeps the old version in history and may suggest a calendar update.</p>
      )}
      {mode === "history" && <History type={type} id={fact.id} />}
      <InlineError error={error} />
    </Card>
  );
}

export default function EntryPage() {
  const { id } = useParams<{ id: string }>();
  const entryId = Number(id);
  const entry = useLoad(() => getEntry(entryId), [entryId]);

  if (entry.loading && !entry.data) return <Loading label="Loading entry" />;
  if (entry.error) return <ErrorState error={entry.error} onRetry={entry.reload} />;
  if (!entry.data) return null;
  return <EntryView entry={entry.data} reload={entry.reload} />;
}

function EntryView({ entry, reload }: { entry: Entry; reload: () => Promise<void> }) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(entry.raw_text ?? "");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const { busy, error, run } = useAction();

  const groups = FACT_GROUPS.map((group) => ({
    ...group,
    facts: (entry[group.key] as AnyFact[]).filter((f) => f.status === "confirmed"),
  })).filter((g) => g.facts.length > 0);
  const people = entry.mentions.filter((m) => m.person_id !== null);

  async function saveText() {
    const result = await run("edit", () => editEntry(entry.id, text.trim()));
    if (result) {
      notifyInboxChanged();
      router.push(`/review/${entry.id}`);
    }
  }

  async function remove() {
    const result = await run("delete", async () => {
      await deleteEntry(entry.id);
      return true;
    });
    if (result) {
      notifyInboxChanged();
      sessionStorage.setItem(DELETED_KEY, String(entry.id)); // the timeline says what happened next
      router.push("/entries");
    }
  }

  return (
    <div>
      <Link href="/entries" className="text-sm text-stone-500 hover:text-stone-800">
        ← Timeline
      </Link>
      <header className="mb-6 mt-2 flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold tracking-tight">Entry #{entry.id}</h1>
        <Badge>{humanise(entry.kind)}</Badge>
        <Badge tone={STATUS_TONES[entry.status]}>{entry.status}</Badge>
        <span className="text-sm text-stone-500">{formatDateTime(entry.recorded_at)}</span>
      </header>

      {entry.status === "review" && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          This entry is waiting for your review.{" "}
          <Link href={`/review/${entry.id}`} className="font-medium underline">
            Review it
          </Link>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <div className="space-y-4">
          {editing ? (
            <Card>
              <textarea
                className={`${inputClass} min-h-40`}
                value={text}
                onChange={(event) => setText(event.target.value)}
                aria-label="Entry text"
              />
              <p className="mt-2 text-xs text-stone-500">
                Saving extracts again and shows you what changed before anything is replaced.
              </p>
              <div className="mt-3 flex gap-2">
                <Button
                  variant="primary"
                  size="sm"
                  busy={busy === "edit"}
                  disabled={!text.trim() || text.trim() === entry.raw_text}
                  onClick={saveText}
                >
                  Save and review
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                  Cancel
                </Button>
              </div>
            </Card>
          ) : (
            <OriginalEntry
              text={entry.raw_text}
              audioUrl={entry.audio_path ? fileUrl(`/entries/${entry.id}/audio`) : null}
              imageUrl={entry.image_path ? fileUrl(`/entries/${entry.id}/image`) : null}
            />
          )}

          <div className="flex flex-wrap gap-2">
            {!editing && entry.kind !== "screenshot" && entry.status !== "processing" && (
              <Button size="sm" onClick={() => setEditing(true)}>
                Edit text
              </Button>
            )}
            {!confirmDelete ? (
              <Button size="sm" variant="ghost" className="text-red-700" onClick={() => setConfirmDelete(true)}>
                Delete entry
              </Button>
            ) : (
              <Card className="w-full border-red-200 bg-red-50">
                <p className="text-sm text-red-900">
                  Delete this entry and everything that only came from it: its facts, name links and pending reminders.
                  Calendar events it created will be offered for removal in Reminders. This cannot be undone.
                </p>
                <div className="mt-3 flex gap-2">
                  <Button variant="danger" size="sm" busy={busy === "delete"} onClick={remove}>
                    Delete permanently
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
                    Keep it
                  </Button>
                </div>
              </Card>
            )}
          </div>
          {entry.kind === "screenshot" && (
            <p className="text-xs text-stone-500">Screenshot text cannot be edited. Edit the fields on the right instead.</p>
          )}
          <InlineError error={error} />

          {entry.model && (
            <p className="text-xs text-stone-400">
              Extracted by {entry.model} with prompt {entry.prompt_version}
            </p>
          )}
        </div>

        <div>
          {people.length > 0 && (
            <Section title="People" count={people.length}>
              <div className="flex flex-wrap gap-2">
                {people.map((m) => (
                  <Link
                    key={m.id}
                    href={`/people/${m.person_id}`}
                    className="rounded-full border border-stone-200 bg-white px-3 py-1 text-sm hover:border-indigo-300"
                  >
                    {m.surface_text}
                  </Link>
                ))}
              </div>
            </Section>
          )}

          {groups.length === 0 ? (
            entry.status === "committed" ? (
              <Empty title="Nothing was remembered from this entry." />
            ) : null
          ) : (
            groups.map((group) => (
              <Section key={group.type} title={group.title} count={group.facts.length}>
                <div className="space-y-2">
                  {group.facts.map((fact) => (
                    <FactRow key={fact.id} type={group.type} fact={fact} onChanged={() => void reload()} />
                  ))}
                </div>
              </Section>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
