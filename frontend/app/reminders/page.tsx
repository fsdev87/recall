"use client";

import { useState } from "react";
import { listSuggestions, type Suggestion } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { SuggestionCard } from "@/components/cards";
import { Empty, ErrorState, Loading, PageHeader, Tabs } from "@/components/ui";

type Tab = "waiting" | "history";

const WAITING = new Set<Suggestion["status"]>(["suggested", "failed"]);

export default function RemindersPage() {
  const suggestions = useLoad(() => listSuggestions());
  const [tab, setTab] = useState<Tab>("waiting");

  if (suggestions.loading && !suggestions.data) return <Loading label="Loading reminders" />;
  if (suggestions.error) return <ErrorState error={suggestions.error} onRetry={suggestions.reload} />;
  const all = suggestions.data ?? [];

  const waiting = all.filter((s) => WAITING.has(s.status));
  const history = all
    .filter((s) => !WAITING.has(s.status))
    .sort((a, b) => (b.decided_at ?? b.created_at).localeCompare(a.decided_at ?? a.created_at));
  const shown = tab === "waiting" ? waiting : history;

  function replace(updated: Suggestion) {
    suggestions.setData(all.map((s) => (s.id === updated.id ? updated : s)));
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Reminders"
        subtitle="Calendar events Recall suggests from your confirmed memory. Nothing reaches Google Calendar until you approve it."
      />
      <Tabs
        tabs={[
          { id: "waiting", label: "Waiting for you", count: waiting.length },
          { id: "history", label: "History", count: history.length },
        ]}
        value={tab}
        onChange={setTab}
      />
      {shown.length === 0 ? (
        <Empty title={tab === "waiting" ? "No reminders to approve." : "No decisions yet."}>
          {tab === "waiting" &&
            "Suggestions appear after you confirm entries with planned events, due dates or birthdays. Tentative plans and wishes never create one."}
        </Empty>
      ) : (
        <div className="space-y-2">
          {shown.map((suggestion) => (
            <SuggestionCard key={suggestion.id} suggestion={suggestion} onChange={replace} />
          ))}
        </div>
      )}
      <p className="mt-6 text-xs text-stone-400">
        During development every approved event goes to the shared test calendar, never to anyone&rsquo;s own calendar.
      </p>
    </div>
  );
}
