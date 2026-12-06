"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import {
  editPerson,
  getPerson,
  listPeople,
  mergePeople,
  type PersonDetail,
  type PersonOverview,
  type PersonEdit,
  splitPerson,
} from "@/lib/api";
import { formatDate, formatDateTime, formatMonthDay, formatTime, humanise, personName } from "@/lib/format";
import { useAction, useLoad } from "@/lib/hooks";
import { FactBadges } from "@/components/facts";
import {
  Badge,
  Button,
  Card,
  EntryLink,
  ErrorState,
  Field,
  InlineError,
  Loading,
  Section,
  SourceQuote,
  inputClass,
} from "@/components/ui";

export default function PersonPage() {
  const { id } = useParams<{ id: string }>();
  const personId = Number(id);
  const person = useLoad(() => getPerson(personId), [personId]);
  const [panel, setPanel] = useState<"edit" | "merge" | "split" | null>(null);

  if (person.loading && !person.data) return <Loading label="Loading profile" />;
  if (person.error) return <ErrorState error={person.error} onRetry={person.reload} />;
  const p = person.data;
  if (!p) return null;

  const done = () => {
    setPanel(null);
    void person.reload();
  };

  return (
    <div className="mx-auto max-w-3xl">
      <Link href="/people" className="text-sm text-stone-500 hover:text-stone-800">
        ← People
      </Link>

      <header className="mb-6 mt-2">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">{personName(p)}</h1>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {p.relation && <Badge tone="indigo">{p.relation}</Badge>}
              {p.aliases.map((alias) => (
                <Badge key={alias} title="Name or nickname that points to this person">
                  {alias}
                </Badge>
              ))}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant={panel === "edit" ? "primary" : "secondary"} onClick={() => setPanel(panel === "edit" ? null : "edit")}>
              Edit
            </Button>
            <Button size="sm" variant={panel === "merge" ? "primary" : "secondary"} onClick={() => setPanel(panel === "merge" ? null : "merge")}>
              Merge
            </Button>
            <Button
              size="sm"
              variant={panel === "split" ? "primary" : "secondary"}
              onClick={() => setPanel(panel === "split" ? null : "split")}
              disabled={p.mentions.length < 2}
              title={p.mentions.length < 2 ? "Needs at least two mentions" : undefined}
            >
              Split
            </Button>
          </div>
        </div>
        <p className="mt-3 text-sm text-stone-600">
          {p.last_seen ? (
            <>
              Last seen {formatDate(p.last_seen.date)}
              {p.last_seen.date_is_recording_day && <span className="text-stone-400"> (day the entry was recorded)</span>} ·{" "}
              <EntryLink id={p.last_seen.entry_id}>source</EntryLink>
            </>
          ) : (
            "Not seen in any confirmed entry yet."
          )}
          {" · "}
          {p.meetings_last_30_days.length} meeting{p.meetings_last_30_days.length === 1 ? "" : "s"} in the last 30 days
        </p>
        {p.notes && <p className="mt-2 text-sm text-stone-700">{p.notes}</p>}
      </header>

      {panel === "edit" && <EditPanel person={p} onDone={done} onCancel={() => setPanel(null)} />}
      {panel === "merge" && <MergePanel person={p} onDone={done} onCancel={() => setPanel(null)} />}
      {panel === "split" && <SplitPanel person={p} onCancel={() => setPanel(null)} />}

      {p.overview && <Overview overview={p.overview} />}

      <Section title="Important dates" count={p.important_dates.length}>
        {p.important_dates.length === 0 ? (
          <p className="text-sm text-stone-400">None recorded.</p>
        ) : (
          <div className="space-y-2">
            {p.important_dates.map((d) => (
              <Card key={d.id}>
                <p className="font-medium">
                  {humanise(d.kind)}: {formatMonthDay(d.month, d.day, d.year)}
                </p>
                <SourceQuote text={d.source_span} entryId={d.entry_id} />
              </Card>
            ))}
          </div>
        )}
      </Section>

      <Section title="Open commitments" count={p.open_commitments.length}>
        {p.open_commitments.length === 0 ? (
          <p className="text-sm text-stone-400">None open.</p>
        ) : (
          <div className="space-y-2">
            {p.open_commitments.map((c) => (
              <Card key={c.id}>
                <div className="mb-1 flex flex-wrap gap-1.5">
                  <FactBadges type="commitment" fact={c} />
                </div>
                <p className="font-medium">{c.description}</p>
                <p className="text-sm text-stone-600">{c.due_date ? `due ${formatDate(c.due_date)}` : "no due date"}</p>
                <SourceQuote text={c.source_span} entryId={c.entry_id} />
              </Card>
            ))}
          </div>
        )}
      </Section>

      <Section title="Wishes" count={p.wishes.length}>
        {p.wishes.length === 0 ? (
          <p className="text-sm text-stone-400">None recorded.</p>
        ) : (
          <div className="space-y-2">
            {p.wishes.map((w) => (
              <Card key={w.id}>
                <div className="mb-1">
                  <FactBadges type="wish" fact={w} />
                </div>
                <p className="font-medium">{w.item}</p>
                {w.note && <p className="text-sm text-stone-600">{w.note}</p>}
                <SourceQuote text={w.source_span} entryId={w.entry_id} />
              </Card>
            ))}
          </div>
        )}
      </Section>

      <Section title="Recent interactions" count={p.recent_interactions.length}>
        {p.recent_interactions.length === 0 ? (
          <p className="text-sm text-stone-400">No events with this person yet.</p>
        ) : (
          <div className="space-y-2">
            {p.recent_interactions.map((e) => (
              <Card key={e.id}>
                <div className="mb-1 flex flex-wrap gap-1.5">
                  <FactBadges type="event" fact={e} />
                </div>
                <p className="font-medium">{e.description}</p>
                <p className="text-sm text-stone-600">
                  {e.event_date ? formatDate(e.event_date) : "date unclear"}
                  {e.event_time && `, ${formatTime(e.event_time)}`}
                  {e.place && ` · ${e.place.name}`}
                </p>
                <SourceQuote text={e.source_span} entryId={e.entry_id} />
              </Card>
            ))}
          </div>
        )}
      </Section>

      {p.recommended_places.length > 0 && (
        <Section title="Places they recommended" count={p.recommended_places.length}>
          <div className="space-y-2">
            {p.recommended_places.map((place) => (
              <Card key={place.id}>
                <p className="font-medium">{place.name}</p>
                {place.note && <p className="text-sm text-stone-600">{place.note}</p>}
                <SourceQuote text={place.source_span} entryId={place.entry_id} />
              </Card>
            ))}
          </div>
        </Section>
      )}

      <Section title="Mentioned in" count={p.mentions.length}>
        <ul className="divide-y divide-stone-100 rounded-xl border border-stone-200 bg-white">
          {p.mentions.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-3 px-4 py-2 text-sm">
              <span>
                &ldquo;{m.surface_text}&rdquo; <span className="text-stone-400">· {formatDateTime(m.recorded_at)}</span>
              </span>
              <EntryLink id={m.entry_id} />
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}

function EditPanel({ person, onDone, onCancel }: { person: PersonDetail; onDone: () => void; onCancel: () => void }) {
  const [form, setForm] = useState({
    display_name: person.display_name,
    disambiguator: person.disambiguator ?? "",
    relation: person.relation ?? "",
    notes: person.notes ?? "",
    alias: "",
  });
  const { busy, error, run } = useAction();
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [key]: event.target.value }));

  async function save() {
    const changes: PersonEdit = {};
    if (form.display_name.trim() !== person.display_name) changes.display_name = form.display_name.trim();
    const nullable = (value: string) => value.trim() || null;
    if (nullable(form.disambiguator) !== person.disambiguator) changes.disambiguator = nullable(form.disambiguator);
    if (nullable(form.relation) !== person.relation) changes.relation = nullable(form.relation);
    if (nullable(form.notes) !== person.notes) changes.notes = nullable(form.notes);
    const aliases = form.alias
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean);
    if (aliases.length) changes.add_aliases = aliases;
    if (Object.keys(changes).length === 0) return onCancel();
    const result = await run("save", () => editPerson(person.id, changes));
    if (result) onDone();
  }

  return (
    <Card className="mb-6">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name">
          <input className={inputClass} value={form.display_name} onChange={set("display_name")} />
        </Field>
        <Field label="Label" hint="Tells same-name people apart, e.g. uni or cousin">
          <input className={inputClass} value={form.disambiguator} onChange={set("disambiguator")} />
        </Field>
        <Field label="Relation">
          <input className={inputClass} value={form.relation} onChange={set("relation")} />
        </Field>
        <Field label="Add nicknames" hint="Comma separated">
          <input className={inputClass} value={form.alias} onChange={set("alias")} placeholder="Hamzu, H" />
        </Field>
        <div className="sm:col-span-2">
          <Field label="Notes">
            <textarea className={inputClass} rows={2} value={form.notes} onChange={set("notes")} />
          </Field>
        </div>
      </div>
      <div className="mt-3 flex gap-2">
        <Button variant="primary" size="sm" busy={busy === "save"} onClick={save}>
          Save
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      <InlineError error={error} />
    </Card>
  );
}

function MergePanel({ person, onDone, onCancel }: { person: PersonDetail; onDone: () => void; onCancel: () => void }) {
  const people = useLoad(listPeople);
  const [otherId, setOtherId] = useState<number | null>(null);
  const [confirming, setConfirming] = useState(false);
  const { busy, error, run } = useAction();
  const others = (people.data ?? []).filter((p) => p.id !== person.id);
  const other = others.find((p) => p.id === otherId);

  async function merge() {
    if (otherId === null) return;
    const result = await run("merge", () => mergePeople(person.id, otherId));
    if (result) onDone();
  }

  return (
    <Card className="mb-6">
      <p className="mb-3 text-sm text-stone-600">
        Merge another person into <span className="font-medium">{personName(person)}</span>. Their mentions, facts and
        nicknames move here. Use this only when both are the same real person.
      </p>
      {people.loading && !people.data ? (
        <Loading label="Loading people" />
      ) : people.error ? (
        <ErrorState error={people.error} onRetry={people.reload} />
      ) : (
        <Field label="Same person as">
          <select
            className={inputClass}
            value={otherId ?? ""}
            onChange={(event) => {
              setOtherId(event.target.value ? Number(event.target.value) : null);
              setConfirming(false);
            }}
          >
            <option value="">Choose a person</option>
            {others.map((p) => (
              <option key={p.id} value={p.id}>
                {personName(p)}
                {p.relation ? ` · ${p.relation}` : ""}
              </option>
            ))}
          </select>
        </Field>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {!confirming ? (
          <Button variant="primary" size="sm" disabled={!other} onClick={() => setConfirming(true)}>
            Merge
          </Button>
        ) : (
          <Button variant="danger" size="sm" busy={busy === "merge"} onClick={merge}>
            Yes, merge {other ? personName(other) : ""} into {personName(person)}
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      <InlineError error={error} />
    </Card>
  );
}

function SplitPanel({ person, onCancel }: { person: PersonDetail; onCancel: () => void }) {
  const router = useRouter();
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [name, setName] = useState(person.display_name);
  const [label, setLabel] = useState("");
  const { busy, error, run } = useAction();

  async function split() {
    const result = await run("split", () =>
      splitPerson(person.id, { mention_ids: [...selected], display_name: name.trim(), disambiguator: label.trim() || null }),
    );
    if (result) router.push(`/people/${result.id}`);
  }

  const all = selected.size === person.mentions.length;

  return (
    <Card className="mb-6">
      <p className="mb-3 text-sm text-stone-600">
        Two different people were treated as one. Pick the mentions that belong to the other person.
      </p>
      <ul className="mb-3 space-y-1">
        {person.mentions.map((m) => (
          <li key={m.id}>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={selected.has(m.id)}
                onChange={() =>
                  setSelected((s) => {
                    const next = new Set(s);
                    if (next.has(m.id)) next.delete(m.id);
                    else next.add(m.id);
                    return next;
                  })
                }
              />
              &ldquo;{m.surface_text}&rdquo; <span className="text-stone-400">{formatDateTime(m.recorded_at)}</span>
              <EntryLink id={m.entry_id} />
            </label>
          </li>
        ))}
      </ul>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="New person's name">
          <input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="Label" hint="Needed when the name is the same, e.g. cousin">
          <input className={inputClass} value={label} onChange={(event) => setLabel(event.target.value)} />
        </Field>
      </div>
      <div className="mt-3 flex gap-2">
        <Button
          variant="primary"
          size="sm"
          busy={busy === "split"}
          disabled={selected.size === 0 || all || !name.trim()}
          onClick={split}
        >
          Move {selected.size} mention{selected.size === 1 ? "" : "s"} to a new person
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
      {all && <p className="mt-2 text-xs text-amber-700">Leave at least one mention with this person.</p>}
      <InlineError error={error} />
    </Card>
  );
}

/** F8 (A4): a summary of the relationship as recorded. Counts come from the API, never from a model. */
function Overview({ overview: o }: { overview: PersonOverview }) {
  const most = Math.max(1, ...o.meetings_by_month.map((m) => m.count));
  const month = (key: string) =>
    new Date(`${key}-01T00:00:00`).toLocaleDateString("en-GB", { month: "short" });
  return (
    <Card className="mb-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <div>
          <p className="text-xs uppercase tracking-wide text-stone-500">Met</p>
          <p className="text-lg font-semibold">
            {o.times_met} time{o.times_met === 1 ? "" : "s"}
          </p>
          <p className="text-xs text-stone-500">
            {o.first_seen ? `First recorded ${formatDate(o.first_seen)}` : "No meeting recorded yet"} · named in{" "}
            {o.entries_mentioning} entr{o.entries_mentioning === 1 ? "y" : "ies"}
          </p>
        </div>
        <div className="sm:col-span-2">
          <p className="text-xs uppercase tracking-wide text-stone-500">Meetings, last 6 months</p>
          <div className="mt-1 flex h-14 items-end gap-2" role="img" aria-label="Meetings per month">
            {o.meetings_by_month.map((m) => (
              <div key={m.month} className="flex flex-1 flex-col items-center gap-1" title={`${m.count} in ${month(m.month)}`}>
                <div className="w-full rounded-t bg-indigo-400" style={{ height: `${(m.count / most) * 36}px` }} />
                <span className="text-[10px] text-stone-500">{month(m.month)}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
        {o.next_important_date && (
          <p>
            <span className="text-stone-500">Next date: </span>
            {humanise(o.next_important_date.kind)} on {formatDate(o.next_important_date.date)} (in{" "}
            {o.next_important_date.days_until} day{o.next_important_date.days_until === 1 ? "" : "s"}) ·{" "}
            <EntryLink id={o.next_important_date.entry_id}>source</EntryLink>
          </p>
        )}
        {o.places_together.length > 0 && (
          <p>
            <span className="text-stone-500">Places together: </span>
            {o.places_together.map((pl) => `${pl.name} (${pl.count})`).join(", ")}
          </p>
        )}
        {o.seen_with.length > 0 && (
          <p>
            <span className="text-stone-500">Often with: </span>
            {o.seen_with.map((w, i) => (
              <span key={w.id}>
                {i > 0 && ", "}
                <Link className="text-indigo-700 hover:underline" href={`/people/${w.id}`}>
                  {personName(w)}
                </Link>{" "}
                ({w.count})
              </span>
            ))}
          </p>
        )}
        {o.upcoming_plans.length > 0 && (
          <p>
            <span className="text-stone-500">Coming up: </span>
            {o.upcoming_plans
              .map((e) => `${e.description}${e.modality === "tentative" ? " (maybe)" : ""}, ${e.event_date ? formatDate(e.event_date) : "date unclear"}`)
              .join("; ")}
          </p>
        )}
        {o.kept_commitments.length > 0 && (
          <p>
            <span className="text-stone-500">Promises kept: </span>
            {o.kept_commitments.map((c) => c.description).join("; ")}
          </p>
        )}
      </div>
    </Card>
  );
}
