"use client";

import { useState } from "react";
import { getIdentityHint, type FactKey, type IdentityHint, type Review } from "@/lib/api";
import { formatDate, personName } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import { Badge, Button, Field, InlineError, inputClass } from "./ui";

export type ReviewMention = Review["mentions"][number];

/** What the user chose for one name. "keep" sends nothing and accepts what Recall proposed. */
export interface MentionChoice {
  action: "keep" | "link" | "new" | "ignore" | null;
  personId?: number;
  displayName: string;
  disambiguator: string;
  relation: string;
  /** For facts shared by two same-name people: the ones about this person. */
  facts: FactKey[];
}

export function initialChoice(mention: ReviewMention): MentionChoice {
  return {
    action: mention.resolution === "unresolved" ? null : "keep",
    displayName: mention.surface_text,
    disambiguator: "",
    relation: mention.candidates.relation_hint ?? "",
    facts: [],
  };
}

function sameKey(a: FactKey, b: FactKey) {
  return a.type === b.type && a.id === b.id;
}

/** One name in the entry: shows Recall's identity decision and lets the user change or make it. */
export function MentionDecider({
  mention,
  choice,
  onChange,
  describeFact,
}: {
  mention: ReviewMention;
  choice: MentionChoice;
  onChange: (choice: MentionChoice) => void;
  describeFact: (key: FactKey) => string;
}) {
  const candidates = mention.candidates.people;
  const shared = mention.candidates.facts.filter((link) => link.shared);
  const usedBy = mention.candidates.facts.filter((link) => !link.shared);
  const linked = candidates.find((c) => c.person_id === mention.person_id);
  const unresolved = mention.resolution === "unresolved";
  const open = choice.action !== "keep";
  const set = (patch: Partial<MentionChoice>) => onChange({ ...choice, ...patch });
  const [hint, setHint] = useState<IdentityHint | null>(null);
  const hinting = useAction();

  let status: React.ReactNode;
  if (unresolved && choice.action === null) {
    status = <Badge tone="amber">Who is this? Choose below</Badge>;
  } else if (choice.action === "keep") {
    status =
      mention.resolution === "new_person" ? (
        <Badge tone="indigo">New person</Badge>
      ) : (
        <Badge tone="green">Linked to {linked ? personName(linked) : "a known person"}</Badge>
      );
  } else if (choice.action === "link") {
    const person = candidates.find((c) => c.person_id === choice.personId);
    status = <Badge tone="green">Linked to {person ? personName(person) : "person"}</Badge>;
  } else if (choice.action === "new") {
    status = <Badge tone="indigo">New person</Badge>;
  } else if (choice.action === "ignore") {
    status = <Badge>Not a person to remember</Badge>;
  }

  return (
    <div
      className={`rounded-lg border p-3 ${unresolved && choice.action === null ? "border-amber-300 bg-amber-50/40" : "border-stone-200 bg-white"}`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-stone-900">&ldquo;{mention.surface_text}&rdquo;</span>
          {status}
        </div>
        {!unresolved && (
          <button
            type="button"
            className="text-xs font-medium text-indigo-700 hover:underline"
            onClick={() => set({ action: open ? "keep" : (mention.person_id ? "link" : "new"), personId: mention.person_id ?? undefined })}
          >
            {open ? "Undo change" : "Change"}
          </button>
        )}
      </div>

      {usedBy.length > 0 && (
        <p className="mt-1 text-xs text-stone-500">Used in: {usedBy.map(describeFact).join("; ")}</p>
      )}

      {open && unresolved && candidates.length > 0 && (
        <div className="mt-2 text-sm">
          {!hint ? (
            <Button
              size="sm"
              variant="ghost"
              busy={hinting.busy === "hint"}
              onClick={async () => {
                const found = await hinting.run("hint", () => getIdentityHint(mention.entry_id, mention.id));
                if (found) setHint(found);
              }}
            >
              Ask AI for a hint
            </Button>
          ) : (
            <p className="rounded-md bg-indigo-50 px-3 py-2 text-indigo-900">
              {hint.status === "suggested" ? (
                <>
                  Hint: maybe <strong>{hint.display_name}</strong>. {hint.reason}{" "}
                  <span className="text-indigo-700">Clue: &ldquo;{hint.evidence}&rdquo;</span>
                </>
              ) : (
                hint.reason
              )}{" "}
              <span className="text-xs text-indigo-700">You decide; nothing is linked until you choose.</span>
            </p>
          )}
          <InlineError error={hinting.error} />
        </div>
      )}

      {open && (
        <div className="mt-3 space-y-2">
          {candidates.map((candidate) => {
            const selected = choice.action === "link" && choice.personId === candidate.person_id;
            return (
              <button
                key={candidate.person_id}
                type="button"
                onClick={() => set({ action: "link", personId: candidate.person_id })}
                className={`block w-full rounded-lg border px-3 py-2 text-left text-sm ${selected ? "border-indigo-500 bg-indigo-50 ring-2 ring-indigo-100" : "border-stone-200 bg-white hover:border-indigo-300"}`}
              >
                <span className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{personName(candidate)}</span>
                  {candidate.relation && <Badge>{candidate.relation}</Badge>}
                  {candidate.match === "fuzzy" && <Badge tone="amber">similar spelling</Badge>}
                </span>
                <span className="mt-0.5 block text-xs text-stone-500">
                  {candidate.last_seen ? `Last seen ${formatDate(candidate.last_seen)}` : "Not seen yet"}
                  {candidate.snippet && <> · &ldquo;{candidate.snippet}&rdquo;</>}
                </span>
              </button>
            );
          })}

          <div
            className={`rounded-lg border px-3 py-2 text-sm ${choice.action === "new" ? "border-indigo-500 bg-indigo-50 ring-2 ring-indigo-100" : "border-stone-200 bg-white"}`}
          >
            <button type="button" className="w-full text-left font-medium" onClick={() => set({ action: "new" })}>
              New person
            </button>
            {choice.action === "new" && (
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                <Field label="Name">
                  <input
                    className={inputClass}
                    value={choice.displayName}
                    onChange={(event) => set({ displayName: event.target.value })}
                  />
                </Field>
                <Field label="Label" hint={candidates.length > 0 ? "Needed: this name is taken" : "Optional"}>
                  <input
                    className={inputClass}
                    placeholder="cousin, uni"
                    value={choice.disambiguator}
                    onChange={(event) => set({ disambiguator: event.target.value })}
                  />
                </Field>
                <Field label="Relation">
                  <input
                    className={inputClass}
                    placeholder="optional"
                    value={choice.relation}
                    onChange={(event) => set({ relation: event.target.value })}
                  />
                </Field>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => set({ action: "ignore" })}
            className={`block w-full rounded-lg border px-3 py-2 text-left text-sm ${choice.action === "ignore" ? "border-stone-500 bg-stone-100" : "border-stone-200 bg-white hover:border-stone-400"}`}
          >
            Not a person to remember
          </button>
        </div>
      )}

      {shared.length > 0 && choice.action !== "ignore" && (
        <div className="mt-3 rounded-md bg-stone-50 p-2 text-sm">
          <p className="mb-1 text-xs font-medium text-stone-600">
            Two people with this name are in the entry. Which facts are about this one?
          </p>
          {shared.map((link) => {
            const key = { type: link.type, id: link.id };
            const checked = choice.facts.some((f) => sameKey(f, key));
            return (
              <label key={`${link.type}-${link.id}`} className="flex items-center gap-2 py-0.5">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() =>
                    set({ facts: checked ? choice.facts.filter((f) => !sameKey(f, key)) : [...choice.facts, key] })
                  }
                />
                {describeFact(key)}
              </label>
            );
          })}
        </div>
      )}
    </div>
  );
}
