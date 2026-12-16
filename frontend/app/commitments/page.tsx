"use client";

import { useState } from "react";
import { type Commitment, getDashboard, markCommitmentDone, type MemoryEvent } from "@/lib/api";
import { daysFromToday, formatDate, formatDateTime, formatTime, personName } from "@/lib/format";
import { useAction, useLoad } from "@/lib/hooks";
import { FactBadges } from "@/components/facts";
import { Badge, Button, Card, DateBlock, DateUnclear, Empty, EntryLink, ErrorState, InlineError, Loading, PageHeader, SourceQuote, Tabs } from "@/components/ui";
import Link from "next/link";
import { Notifications } from "@/components/Notifications";

type Tab = "i_owe" | "owed_to_me" | "upcoming" | "overdue" | "completed";

function dueLabel(date: string): { text: string; tone: "red" | "amber" | "gray" } {
  const days = daysFromToday(date);
  if (days < 0) return { text: `overdue by ${-days} day${days === -1 ? "" : "s"}`, tone: "red" };
  if (days === 0) return { text: "due today", tone: "amber" };
  if (days === 1) return { text: "due tomorrow", tone: "amber" };
  return { text: `in ${days} days`, tone: "gray" };
}

function CommitmentCard({ commitment, onDone }: { commitment: Commitment; onDone: (c: Commitment) => void }) {
  const { busy, error, run } = useAction();
  const due = commitment.due_date && commitment.state === "open" ? dueLabel(commitment.due_date) : null;

  return (
    <Card>
      <div className="flex flex-wrap items-start gap-4">
        <DateBlock date={commitment.due_date} tone={due?.tone === "red" ? "late" : due?.tone === "amber" ? "soon" : "plain"} />
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap gap-1.5">
            <FactBadges type="commitment" fact={commitment} />
            {due && <Badge tone={due.tone}>{due.text}</Badge>}
          </div>
          <p className="text-lg font-bold leading-snug text-ink-900">{commitment.description}</p>
          <p className="text-sm text-ink-600">
            {commitment.counterpart && (
              <>
                {commitment.direction === "i_owe" ? "To " : "From "}
                <Link href={`/people/${commitment.counterpart.id}`} className="text-brand-700 hover:underline">
                  {personName(commitment.counterpart)}
                </Link>
                {" · "}
              </>
            )}
            {commitment.due_date ? (
              `due ${formatDate(commitment.due_date)}`
            ) : commitment.date_phrase ? (
              <DateUnclear phrase={commitment.date_phrase} />
            ) : (
              "no due date"
            )}
          </p>
          {commitment.state === "done" && commitment.completed_at && (
            <p className="mt-1 text-xs text-brand-700">
              Done {formatDateTime(commitment.completed_at)}
              {commitment.completed_by_entry_id && (
                <>
                  {" "}
                  (from <EntryLink id={commitment.completed_by_entry_id} />)
                </>
              )}
            </p>
          )}
          <SourceQuote text={commitment.source_span} entryId={commitment.entry_id} />
        </div>
        {commitment.state === "open" && (
          <Button
            size="sm"
            busy={busy === "done"}
            onClick={async () => {
              const result = await run("done", () => markCommitmentDone(commitment.id));
              if (result) onDone(result);
            }}
          >
            Mark done
          </Button>
        )}
      </div>
      <InlineError error={error} />
    </Card>
  );
}

function EventCard({ event }: { event: MemoryEvent }) {
  const days = event.event_date ? daysFromToday(event.event_date) : null;
  return (
    <Card className="flex items-start gap-4">
      <DateBlock date={event.event_date} tone={days !== null && days <= 1 ? "soon" : "plain"} />
      <div className="min-w-0 flex-1">
      <div className="mb-1 flex flex-wrap gap-1.5">
        <FactBadges type="event" fact={event} />
        {days !== null && <Badge>{days === 0 ? "today" : days === 1 ? "tomorrow" : `in ${days} days`}</Badge>}
      </div>
      <p className="text-lg font-bold leading-snug text-ink-900">{event.description}</p>
      <p className="text-sm text-ink-600">
        {formatDate(event.event_date)}
        {event.event_time && `, ${formatTime(event.event_time)}`}
        {event.place && ` · ${event.place.name}`}
        {event.people.length > 0 && ` · with ${event.people.map(personName).join(", ")}`}
      </p>
      {event.modality === "tentative" && (
        <p className="mt-1 text-xs text-amber-700">Tentative: shown here, but never sent to your calendar.</p>
      )}
      <SourceQuote text={event.source_span} entryId={event.entry_id} />
      </div>
    </Card>
  );
}

export default function CommitmentsPage() {
  const dashboard = useLoad(getDashboard);
  const [tab, setTab] = useState<Tab>("i_owe");

  if (dashboard.loading && !dashboard.data) return <Loading label="Loading commitments" />;
  if (dashboard.error) return <ErrorState error={dashboard.error} onRetry={dashboard.reload} />;
  const data = dashboard.data;
  if (!data) return null;

  const tabs: { id: Tab; label: string; count: number }[] = [
    { id: "i_owe", label: "I owe", count: data.i_owe.length },
    { id: "owed_to_me", label: "Owed to me", count: data.owed_to_me.length },
    { id: "upcoming", label: "Upcoming events", count: data.upcoming_events.length },
    { id: "overdue", label: "Overdue", count: data.overdue.length },
    { id: "completed", label: "Completed", count: data.completed.length },
  ];

  const empty: Record<Tab, string> = {
    i_owe: "You have no open promises.",
    owed_to_me: "Nobody owes you anything right now.",
    upcoming: "Nothing planned in the next 14 days.",
    overdue: "Nothing is overdue.",
    completed: "No completed commitments yet.",
  };

  const list = tab === "upcoming" ? data.upcoming_events : data[tab];

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Commitments" subtitle="Promises you made, promises made to you, and what is coming up." />
      <Notifications />
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {list.length === 0 ? (
        <Empty title={empty[tab]} />
      ) : (
        <div className="space-y-2">
          {tab === "upcoming"
            ? data.upcoming_events.map((event) => <EventCard key={event.id} event={event} />)
            : (list as Commitment[]).map((commitment) => (
                <CommitmentCard key={commitment.id} commitment={commitment} onDone={() => void dashboard.reload()} />
              ))}
        </div>
      )}
    </div>
  );
}
