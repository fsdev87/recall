"use client";

import { useState } from "react";
import {
  type Conflict,
  type ConflictResolution,
  type ConflictStatus,
  type FactEdit,
  listConflicts,
  resolveConflict,
} from "@/lib/api";
import { formatDateTime, humanise } from "@/lib/format";
import { notifyInboxChanged, useAction, useLoad } from "@/lib/hooks";
import { type AnyFact, FACT_LABELS, FactBadges, FactEditForm, FactSummary } from "@/components/facts";
import { Badge, Button, Card, Empty, EntryLink, ErrorState, InlineError, Loading, PageHeader, Tabs } from "@/components/ui";

function Side({ label, fact, type }: { label: string; fact: AnyFact; type: Conflict["fact_type"] }) {
  return (
    <div className="rounded-lg border border-stone-200 bg-stone-50 p-3">
      <div className="mb-2 flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-semibold uppercase text-stone-500">{label}</span>
        <FactBadges type={type} fact={fact} />
      </div>
      <FactSummary type={type} fact={fact} />
      <p className="mt-2 text-xs text-stone-500">
        &ldquo;{fact.source_span}&rdquo; · <EntryLink id={fact.entry_id} />
      </p>
    </div>
  );
}

const RESOLUTION_LABELS: Record<ConflictResolution, string> = {
  a: "Kept A",
  b: "Kept B",
  both_valid: "Both valid",
  edited: "Edited",
};

function ConflictCard({ conflict, onResolved }: { conflict: Conflict; onResolved: () => void }) {
  const [editing, setEditing] = useState<"a" | "b" | null>(null);
  const { busy, error, run } = useAction();
  const type = conflict.fact_type;
  const label = FACT_LABELS[type].toLowerCase();

  async function resolve(body: Parameters<typeof resolveConflict>[1], key: string) {
    const result = await run(key, () => resolveConflict(conflict.id, body));
    if (result) {
      notifyInboxChanged();
      onResolved();
    }
  }

  const editedFact = editing === "a" ? conflict.fact_a : editing === "b" ? conflict.fact_b : null;

  return (
    <Card>
      <div id={`conflict-${conflict.id}`} className="mb-3 flex flex-wrap items-center gap-2">
        <Badge tone={conflict.status === "open" ? "red" : "green"}>
          {conflict.status === "open" ? "Open" : conflict.resolution ? RESOLUTION_LABELS[conflict.resolution] : "Resolved"}
        </Badge>
        <span className="text-sm text-stone-700">
          Two {label}s disagree on the{" "}
          <span className="font-medium">
            {conflict.field === "month_day" ? "date" : humanise(conflict.field).toLowerCase()}
          </span>
        </span>
        <span className="text-xs text-stone-400">found {formatDateTime(conflict.created_at)}</span>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <Side label="A" fact={conflict.fact_a} type={type} />
        <Side label="B" fact={conflict.fact_b} type={type} />
      </div>

      {conflict.status === "open" && editing === null && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" busy={busy === "a"} disabled={busy !== null} onClick={() => resolve({ resolution: "a" }, "a")}>
            Keep A
          </Button>
          <Button size="sm" busy={busy === "b"} disabled={busy !== null} onClick={() => resolve({ resolution: "b" }, "b")}>
            Keep B
          </Button>
          <Button
            size="sm"
            busy={busy === "both"}
            disabled={busy !== null}
            onClick={() => resolve({ resolution: "both_valid" }, "both")}
            title="For example, two different meetings"
            aria-label="Both are right"
          >
            Both are right
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing("a")}>
            Edit A
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setEditing("b")}>
            Edit B
          </Button>
        </div>
      )}

      {editing && editedFact && (
        <div className="mt-3 rounded-lg border border-indigo-200 p-3">
          <p className="mb-2 text-sm text-stone-600">
            Correct {editing.toUpperCase()}. The edited version is kept and the other is retired. Both stay in history.
          </p>
          <FactEditForm
            type={type}
            fact={editedFact}
            saveLabel="Save and resolve"
            busy={busy === "edit"}
            onCancel={() => setEditing(null)}
            onSave={(changes) =>
              resolve(
                { resolution: "edited", edit: { type, id: editedFact.id, changes } as FactEdit },
                "edit",
              )
            }
          />
        </div>
      )}
      <InlineError error={error} />
    </Card>
  );
}

export default function ConflictsPage() {
  const [status, setStatus] = useState<ConflictStatus>("open");
  const conflicts = useLoad(() => listConflicts(status), [status]);

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        title="Conflicts"
        subtitle="When two entries disagree, Recall shows both and lets you decide. It never picks one for you."
      />
      <Tabs
        tabs={[
          { id: "open", label: "Open" },
          { id: "resolved", label: "Resolved" },
        ]}
        value={status}
        onChange={setStatus}
      />
      {conflicts.loading && !conflicts.data ? (
        <Loading label="Loading conflicts" />
      ) : conflicts.error ? (
        <ErrorState error={conflicts.error} onRetry={conflicts.reload} />
      ) : (conflicts.data ?? []).length === 0 ? (
        <Empty title={status === "open" ? "No conflicts. Your entries agree." : "Nothing resolved yet."} />
      ) : (
        <div className="space-y-3">
          {(conflicts.data ?? []).map((conflict) => (
            <ConflictCard key={conflict.id} conflict={conflict} onResolved={() => void conflicts.reload()} />
          ))}
        </div>
      )}
    </div>
  );
}
