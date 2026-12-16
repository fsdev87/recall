"use client";

import Link from "next/link";
import { getInbox } from "@/lib/api";
import { formatDateTime, humanise } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { CorrectionCard, SuggestionCard } from "@/components/cards";
import { FACT_LABELS } from "@/components/facts";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, Route, Section, Stop } from "@/components/ui";

export default function InboxPage() {
  const inbox = useLoad(getInbox);

  if (inbox.loading && !inbox.data) return <Loading label="Loading your inbox" />;
  if (inbox.error) return <ErrorState error={inbox.error} onRetry={inbox.reload} />;
  const data = inbox.data;
  if (!data) return null;

  const total = data.entries.length + data.conflicts.length + data.corrections.length + data.suggestions.length;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Inbox" subtitle="Everything waiting for your decision. Recall never decides these for you." />

      {total === 0 && <Empty title="All clear">Nothing is waiting for review, approval or a decision.</Empty>}

      {data.entries.length > 0 && (
        <Section title="Entries to review" count={data.entries.length}>
          <Route>
            {data.entries.map((entry) => (
              <Stop key={entry.id} tone="signal">
                <Link href={`/review/${entry.id}`} className="block">
                  <Card className="hover:border-brand-300">
                    <div className="mb-1 flex items-center gap-2">
                      <Badge>{humanise(entry.kind)}</Badge>
                      <span className="text-xs text-ink-500">{formatDateTime(entry.recorded_at)}</span>
                    </div>
                    <p className="line-clamp-2 text-[15px] text-ink-900" dir="auto">{entry.raw_text || "No text yet"}</p>
                    <p className="mt-2 text-sm font-extrabold text-brand-700">Review now</p>
                  </Card>
                </Link>
              </Stop>
            ))}
          </Route>
        </Section>
      )}

      {data.corrections.length > 0 && (
        <Section title="Proposed corrections" count={data.corrections.length}>
          <div className="space-y-2">
            {data.corrections.map((correction) => (
              <CorrectionCard key={correction.id} correction={correction} onChange={() => void inbox.reload()} />
            ))}
          </div>
        </Section>
      )}

      {data.conflicts.length > 0 && (
        <Section title="Conflicts" count={data.conflicts.length}>
          <ul className="space-y-2">
            {data.conflicts.map((conflict) => (
              <li key={conflict.id}>
                <Link href={`/conflicts#conflict-${conflict.id}`} className="block">
                  <Card className="hover:border-brand-300">
                    <Badge tone="red">Conflict</Badge>
                    <p className="mt-1 text-sm text-ink-800">
                      Two {FACT_LABELS[conflict.fact_type].toLowerCase()}s disagree on the{" "}
                      {conflict.field === "month_day" ? "date" : humanise(conflict.field).toLowerCase()}.
                    </p>
                    <p className="mt-2 text-sm font-medium text-brand-700">Resolve</p>
                  </Card>
                </Link>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {data.suggestions.length > 0 && (
        <Section title="Calendar reminders to approve" count={data.suggestions.length}>
          <div className="space-y-2">
            {data.suggestions.map((suggestion) => (
              <SuggestionCard key={suggestion.id} suggestion={suggestion} onChange={() => void inbox.reload()} />
            ))}
          </div>
        </Section>
      )}
    </div>
  );
}
