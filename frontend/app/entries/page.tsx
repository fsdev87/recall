"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { type Entry, type EntryStatus, listEntries } from "@/lib/api";
import { formatDateTime, humanise, plural } from "@/lib/format";
import { DELETED_KEY, useAction, useLoad } from "@/lib/hooks";
import { STATUS_TONES } from "@/components/facts";
import { Badge, Button, Card, Empty, ErrorState, InlineError, Loading, PageHeader, Route, Stop } from "@/components/ui";

const PAGE = 20;

const STATUS_LABELS: Record<EntryStatus, string> = {
  processing: "processing",
  review: "waiting for review",
  committed: "in memory",
  failed: "could not extract",
};

function factCount(entry: Entry): number {
  const current = (list: { status: string }[]) => list.filter((f) => f.status === "confirmed").length;
  return (
    current(entry.events) +
    current(entry.commitments) +
    current(entry.wishes) +
    current(entry.important_dates) +
    current(entry.places) +
    current(entry.screenshot_items)
  );
}

export default function TimelinePage() {
  const first = useLoad(() => listEntries({ limit: PAGE, offset: 0 }));
  const [more, setMore] = useState<Entry[]>([]);
  const [finished, setFinished] = useState(false);
  const { busy, error, run } = useAction();
  const [deleted, setDeleted] = useState<string | null>(null);

  useEffect(() => {
    const id = sessionStorage.getItem(DELETED_KEY);
    if (id) {
      sessionStorage.removeItem(DELETED_KEY);
      setDeleted(id);
    }
  }, []);

  if (first.loading && !first.data) return <Loading label="Loading your timeline" />;
  if (first.error) return <ErrorState error={first.error} onRetry={first.reload} />;
  const entries = [...(first.data ?? []), ...more];
  const done = finished || (first.data?.length ?? 0) < PAGE;

  async function loadMore() {
    const next = await run("more", () => listEntries({ limit: PAGE, offset: entries.length }));
    if (next) {
      setMore((m) => [...m, ...next]);
      if (next.length < PAGE) setFinished(true);
    }
  }

  // Group by the day the entry was recorded, in the viewer's timezone.
  const days: { day: string; entries: Entry[] }[] = [];
  for (const entry of entries) {
    const day = new Date(entry.recorded_at).toLocaleDateString("en-GB", {
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
    });
    const last = days[days.length - 1];
    if (last?.day === day) last.entries.push(entry);
    else days.push({ day, entries: [entry] });
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Timeline" subtitle="Every entry, newest first. Open one to see what was remembered from it." />
      {deleted && (
        <p className="mb-4 rounded-lg border border-brand-200 bg-brand-50 px-3 py-2 text-sm text-brand-900" role="status">
          Entry #{deleted} was deleted with everything that came only from it. Any calendar event it created is
          offered for removal in <Link href="/reminders" className="font-medium underline">Reminders</Link>.
        </p>
      )}
      {entries.length === 0 ? (
        <Empty title="No entries yet">
          <Link href="/" className="text-brand-700 hover:underline">
            Capture your first moment
          </Link>
        </Empty>
      ) : (
        <div className="space-y-6">
          {days.map(({ day, entries: list }) => (
            <section key={day}>
              <h2 className="mb-3 text-lg font-extrabold text-ink-900">{day}</h2>
              <Route>
                {list.map((entry) => {
                  const facts = factCount(entry);
                  return (
                    <Stop key={entry.id} tone={entry.status === "review" ? "signal" : entry.status === "failed" ? "muted" : "brand"}>
                      <Link href={entry.status === "review" ? `/review/${entry.id}` : `/entries/${entry.id}`} className="block">
                        <Card className="hover:border-brand-300">
                          <div className="mb-1 flex flex-wrap items-center gap-1.5">
                            <Badge>{humanise(entry.kind)}</Badge>
                            <Badge tone={STATUS_TONES[entry.status]}>{STATUS_LABELS[entry.status]}</Badge>
                            <span className="text-xs text-ink-400">
                              {formatDateTime(entry.recorded_at)} · #{entry.id}
                            </span>
                          </div>
                          <p className="line-clamp-2 text-[15px] text-ink-900" dir="auto">{entry.raw_text || "No text"}</p>
                          {entry.status === "committed" && (
                            <p className="mt-1 text-xs text-ink-500">{facts ? plural(facts, "fact") : "nothing extracted"}</p>
                          )}
                        </Card>
                      </Link>
                    </Stop>
                  );
                })}
              </Route>
            </section>
          ))}
          {!done && (
            <div className="text-center">
              <Button busy={busy === "more"} onClick={loadMore}>
                Load older entries
              </Button>
              <InlineError error={error} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
