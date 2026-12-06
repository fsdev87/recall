"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import type {
  Commitment,
  EntryStatus,
  FactByType,
  FactEditByType,
  FactType,
  ImportantDate,
  MemoryEvent,
  Place,
  ScreenshotItem,
  Wish,
} from "@/lib/api";
import { formatDate, formatMonthDay, formatTime, humanise, personName } from "@/lib/format";
import { Badge, Button, CertaintyBadge, DateUnclear, Field, inputClass, type Tone } from "./ui";

export type AnyFact = FactByType[FactType];

export const STATUS_TONES: Record<EntryStatus, Tone> = {
  processing: "gray",
  review: "amber",
  committed: "green",
  failed: "red",
};

export const FACT_LABELS: Record<FactType, string> = {
  event: "Event",
  place: "Place",
  commitment: "Commitment",
  wish: "Wish",
  important_date: "Important date",
  screenshot_item: "Screenshot",
};

export const FACT_GROUPS: { type: FactType; title: string; key: keyof EntryFactLists }[] = [
  { type: "screenshot_item", title: "From the screenshot", key: "screenshot_items" },
  { type: "event", title: "Events", key: "events" },
  { type: "commitment", title: "Commitments", key: "commitments" },
  { type: "important_date", title: "Important dates", key: "important_dates" },
  { type: "wish", title: "Wishes", key: "wishes" },
  { type: "place", title: "Places", key: "places" },
];

export interface EntryFactLists {
  events: MemoryEvent[];
  places: Place[];
  commitments: Commitment[];
  wishes: Wish[];
  important_dates: ImportantDate[];
  screenshot_items: ScreenshotItem[];
}

function PersonLinks({ people }: { people: { id: number; display_name: string; disambiguator: string | null }[] }) {
  if (people.length === 0) return null;
  return (
    <>
      {people.map((person, index) => (
        <span key={person.id}>
          {index > 0 && ", "}
          <Link href={`/people/${person.id}`} className="text-indigo-700 hover:underline">
            {personName(person)}
          </Link>
        </span>
      ))}
    </>
  );
}

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-2 text-sm">
      <span className="w-20 shrink-0 text-stone-500">{label}</span>
      <span className="text-stone-800">{children}</span>
    </div>
  );
}

/** The badges that say what kind of fact this is (SPEC section 8). */
export function FactBadges({ type, fact }: { type: FactType; fact: AnyFact }) {
  switch (type) {
    case "event": {
      const event = fact as MemoryEvent;
      const kind = event.modality === "happened" ? "confirmed" : event.modality;
      return (
        <>
          <CertaintyBadge kind={kind} />
          <Badge>{humanise(event.event_type)}</Badge>
        </>
      );
    }
    case "commitment": {
      const commitment = fact as Commitment;
      return (
        <>
          <CertaintyBadge kind="commitment" />
          <Badge tone={commitment.direction === "i_owe" ? "blue" : "gray"}>
            {commitment.direction === "i_owe" ? "I owe" : "Owed to me"}
          </Badge>
          {commitment.state !== "open" && <Badge tone="green">{humanise(commitment.state)}</Badge>}
        </>
      );
    }
    case "wish":
      return <CertaintyBadge kind="wish" />;
    case "important_date":
      return <Badge tone="indigo">{humanise((fact as ImportantDate).kind)}</Badge>;
    case "place":
      return <Badge>Place</Badge>;
    case "screenshot_item":
      return <Badge tone="indigo">{humanise((fact as ScreenshotItem).category)}</Badge>;
  }
}

/** A read-only view of one fact. */
export function FactSummary({ type, fact }: { type: FactType; fact: AnyFact }) {
  switch (type) {
    case "event": {
      const event = fact as MemoryEvent;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">{event.description}</p>
          <Detail label="When">
            {event.date_resolved && event.event_date ? (
              <>
                {formatDate(event.event_date)}
                {event.event_time && `, ${formatTime(event.event_time)}`}
              </>
            ) : (
              <DateUnclear phrase={event.date_phrase} />
            )}
          </Detail>
          {event.people.length > 0 && (
            <Detail label="With">
              <PersonLinks people={event.people} />
            </Detail>
          )}
          {event.place && <Detail label="Where">{event.place.name}</Detail>}
        </div>
      );
    }
    case "commitment": {
      const commitment = fact as Commitment;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">{commitment.description}</p>
          {commitment.counterpart && (
            <Detail label={commitment.direction === "i_owe" ? "To" : "From"}>
              <PersonLinks people={[commitment.counterpart]} />
            </Detail>
          )}
          <Detail label="Due">
            {commitment.due_date ? (
              formatDate(commitment.due_date)
            ) : commitment.date_phrase ? (
              <DateUnclear phrase={commitment.date_phrase} />
            ) : (
              <span className="text-stone-400">no date given</span>
            )}
          </Detail>
        </div>
      );
    }
    case "wish": {
      const wish = fact as Wish;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">{wish.item}</p>
          <Detail label="Who">
            {wish.person ? <PersonLinks people={[wish.person]} /> : <span className="text-amber-700">choose who</span>}
          </Detail>
          {wish.note && <Detail label="Note">{wish.note}</Detail>}
        </div>
      );
    }
    case "important_date": {
      const date = fact as ImportantDate;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">
            {humanise(date.kind)}
            {date.person && (
              <>
                {" of "}
                <PersonLinks people={[date.person]} />
              </>
            )}
          </p>
          <Detail label="Date">
            {date.month && date.day ? formatMonthDay(date.month, date.day, date.year) : <DateUnclear />}
          </Detail>
        </div>
      );
    }
    case "place": {
      const place = fact as Place;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">{place.name}</p>
          {place.place_type && <Detail label="Type">{place.place_type}</Detail>}
          {place.recommended_by && (
            <Detail label="Tip from">
              <PersonLinks people={[place.recommended_by]} />
            </Detail>
          )}
          {place.note && <Detail label="Note">{place.note}</Detail>}
        </div>
      );
    }
    case "screenshot_item": {
      const item = fact as ScreenshotItem;
      const printed = typeof item.fields?.date_text === "string" ? (item.fields.date_text as string) : null;
      return (
        <div className="space-y-1">
          <p className="font-medium text-stone-900">{item.title || "Untitled"}</p>
          <Detail label="Date">
            {item.event_date ? (
              <>
                {formatDate(item.event_date)}
                {item.event_time && `, ${formatTime(item.event_time)}`}
              </>
            ) : (
              <DateUnclear phrase={printed} />
            )}
          </Detail>
          {item.venue && <Detail label="Venue">{item.venue}</Detail>}
        </div>
      );
    }
  }
}

// ---------- Editing ----------

type Draft = Record<string, string>;

function str(value: unknown): string {
  return value === null || value === undefined ? "" : String(value);
}

/** The editable fields of each type, as strings for the inputs. */
function toDraft(type: FactType, fact: AnyFact): Draft {
  switch (type) {
    case "event": {
      const e = fact as MemoryEvent;
      return {
        description: e.description,
        event_type: e.event_type,
        event_date: str(e.event_date),
        event_time: formatTime(e.event_time),
        modality: e.modality,
      };
    }
    case "commitment": {
      const c = fact as Commitment;
      return { description: c.description, direction: c.direction, due_date: str(c.due_date) };
    }
    case "wish": {
      const w = fact as Wish;
      return { item: w.item, note: str(w.note) };
    }
    case "important_date": {
      const d = fact as ImportantDate;
      return { kind: d.kind, month: str(d.month), day: str(d.day), year: str(d.year) };
    }
    case "place": {
      const p = fact as Place;
      return { name: p.name, place_type: str(p.place_type), note: str(p.note) };
    }
    case "screenshot_item": {
      const s = fact as ScreenshotItem;
      return {
        category: s.category,
        title: str(s.title),
        event_date: str(s.event_date),
        event_time: formatTime(s.event_time),
        venue: str(s.venue),
      };
    }
  }
}

const NUMERIC = new Set(["month", "day", "year"]);

/** Only the fields that changed. An emptied field is sent as null, which clears it. */
export function draftChanges<T extends FactType>(type: T, fact: AnyFact, draft: Draft): FactEditByType[T] {
  const before = toDraft(type, fact);
  const changes: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(draft)) {
    const trimmed = value.trim();
    if (trimmed === before[key]) continue;
    if (trimmed === "") changes[key] = null;
    else if (NUMERIC.has(key)) changes[key] = Number(trimmed);
    else changes[key] = trimmed;
  }
  return changes as FactEditByType[T];
}

function Select({ value, onChange, options }: { value: string; onChange: (v: string) => void; options: string[] }) {
  return (
    <select className={inputClass} value={value} onChange={(event) => onChange(event.target.value)}>
      {options.map((option) => (
        <option key={option} value={option}>
          {humanise(option)}
        </option>
      ))}
    </select>
  );
}

/** A form for one fact. `onSave` receives only the changed fields. */
export function FactEditForm<T extends FactType>({
  type,
  fact,
  onSave,
  onCancel,
  busy = false,
  saveLabel = "Save",
}: {
  type: T;
  fact: AnyFact;
  onSave: (changes: FactEditByType[T]) => void;
  onCancel: () => void;
  busy?: boolean;
  saveLabel?: string;
}) {
  const [draft, setDraft] = useState<Draft>(() => toDraft(type, fact));
  const set = (key: string) => (value: string) => setDraft((d) => ({ ...d, [key]: value }));
  const text = (key: string, label: string, kind: "text" | "date" | "time" | "number" = "text") => (
    <Field label={label}>
      <input
        type={kind}
        className={inputClass}
        value={draft[key] ?? ""}
        onChange={(event) => set(key)(event.target.value)}
      />
    </Field>
  );

  let fields: ReactNode;
  switch (type) {
    case "event":
      fields = (
        <>
          {text("description", "Description")}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Type">
              <Select value={draft.event_type} onChange={set("event_type")} options={["meeting", "occasion", "other"]} />
            </Field>
            <Field label="Certainty">
              <Select
                value={draft.modality}
                onChange={set("modality")}
                options={["happened", "planned", "tentative", "cancelled"]}
              />
            </Field>
            {text("event_date", "Date", "date")}
            {text("event_time", "Time", "time")}
          </div>
        </>
      );
      break;
    case "commitment":
      fields = (
        <>
          {text("description", "Description")}
          <div className="grid grid-cols-2 gap-3">
            <Field label="Direction">
              <Select value={draft.direction} onChange={set("direction")} options={["i_owe", "owed_to_me"]} />
            </Field>
            {text("due_date", "Due date", "date")}
          </div>
        </>
      );
      break;
    case "wish":
      fields = (
        <>
          {text("item", "What they want")}
          {text("note", "Note")}
        </>
      );
      break;
    case "important_date":
      fields = (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field label="Kind">
            <Select value={draft.kind} onChange={set("kind")} options={["birthday", "anniversary", "other"]} />
          </Field>
          {text("day", "Day", "number")}
          {text("month", "Month", "number")}
          {text("year", "Year", "number")}
        </div>
      );
      break;
    case "place":
      fields = (
        <>
          {text("name", "Name")}
          {text("place_type", "Type")}
          {text("note", "Note")}
        </>
      );
      break;
    case "screenshot_item":
      fields = (
        <>
          <Field label="Category">
            <Select
              value={draft.category}
              onChange={set("category")}
              options={["event_poster", "invitation", "ticket", "appointment", "recipe", "note", "receipt", "contact", "other"]}
            />
          </Field>
          {text("title", "Title")}
          <div className="grid grid-cols-2 gap-3">
            {text("event_date", "Date", "date")}
            {text("event_time", "Time", "time")}
          </div>
          {text("venue", "Venue")}
        </>
      );
      break;
  }

  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(draftChanges(type, fact, draft));
      }}
    >
      {fields}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" size="sm" busy={busy}>
          {saveLabel}
        </Button>
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Applies changes locally so the review screen can show them before commit. */
export function applyDraft(fact: AnyFact, changes: Record<string, unknown>): AnyFact {
  const next = { ...fact, ...changes } as Record<string, unknown>;
  if ("event_date" in changes) next.date_resolved = changes.event_date !== null;
  if ("due_date" in changes) next.date_resolved = changes.due_date !== null;
  if (typeof changes.event_time === "string") next.event_time = `${changes.event_time}:00`.slice(0, 8);
  return next as unknown as AnyFact;
}
