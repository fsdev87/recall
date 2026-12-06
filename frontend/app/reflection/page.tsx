"use client";

import Link from "next/link";
import { useState } from "react";
import { buildReflection, emailReflection, listReflections, type Reflection } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { useAction, useLoad } from "@/lib/hooks";
import { useAuth } from "@/components/AuthGate";
import { Badge, Button, Card, Empty, ErrorState, InlineError, Loading, PageHeader, inputClass } from "@/components/ui";

function ReflectionView({ reflection, onEmailed }: { reflection: Reflection; onEmailed: (r: Reflection) => void }) {
  const { me } = useAuth();
  const { busy, error, run } = useAction();
  const content = reflection.content;
  const facts = Object.fromEntries(content.facts.map((f) => [f.ref, f]));

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">
            {formatDate(content.week_start)} to {formatDate(content.week_end)}
          </h2>
          <p className="mt-1 text-sm text-stone-600">{content.summary}</p>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={content.generator === "llm" ? "indigo" : "gray"} title="How the sentences were written">
            {content.generator === "llm" ? "Worded by AI, checked by code" : "Written by template"}
          </Badge>
          {me?.mail_enabled && me.email && (
            <Button
              size="sm"
              busy={busy === "email"}
              onClick={async () => {
                const updated = await run("email", () => emailReflection(reflection.id));
                if (updated) onEmailed(updated);
              }}
            >
              {reflection.emailed_at ? "Email again" : "Email it to me"}
            </Button>
          )}
        </div>
      </div>
      <InlineError error={error} />
      {reflection.emailed_at && <p className="mt-1 text-xs text-stone-500">Emailed {formatDateTime(reflection.emailed_at)}</p>}

      {content.sections.length === 0 ? (
        <p className="mt-4 text-sm text-stone-500">Nothing was recorded and confirmed this week.</p>
      ) : (
        <div className="mt-4 space-y-4">
          {content.sections.map((section) => (
            <section key={section.key}>
              <h3 className="text-sm font-semibold text-stone-800">{section.title}</h3>
              <ul className="mt-1 space-y-1">
                {section.sentences.map((sentence, i) => (
                  <li key={i} className="text-sm text-stone-700">
                    {sentence.text}{" "}
                    {sentence.refs.map((ref) =>
                      facts[ref] ? (
                        <Link
                          key={ref}
                          href={`/entries/${facts[ref].entry_id}`}
                          className="ml-1 text-xs text-indigo-700 hover:underline"
                          title="Open the entry this comes from"
                        >
                          [source]
                        </Link>
                      ) : null,
                    )}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
      <p className="mt-5 border-t border-stone-100 pt-3 text-xs text-stone-500">
        Built only from facts you confirmed. Counts and dates come from code. Recall never guesses how you or anyone else
        feels.
      </p>
    </Card>
  );
}

export default function ReflectionPage() {
  const reflections = useLoad(listReflections);
  const { busy, error, run } = useAction();
  const [week, setWeek] = useState("");

  if (reflections.loading && !reflections.data) return <Loading label="Loading reflections" />;
  if (reflections.error) return <ErrorState error={reflections.error} onRetry={reflections.reload} />;
  const all = reflections.data ?? [];

  async function build(weekStart?: string) {
    const made = await run("build", () => buildReflection(weekStart));
    if (made) reflections.setData([made, ...all.filter((r) => r.id !== made.id)]);
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        title="Weekly reflection"
        subtitle="A summary of one week from your confirmed memory, with a source for every line."
        action={
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              className={`${inputClass} w-auto`}
              value={week}
              onChange={(e) => setWeek(e.target.value)}
              aria-label="Any day of the week to reflect on"
            />
            <Button variant="primary" busy={busy === "build"} onClick={() => build(week || undefined)}>
              {week ? "Build that week" : "Build last week"}
            </Button>
          </div>
        }
      />
      <InlineError error={error} />
      {all.length === 0 ? (
        <Empty title="No reflections yet">Build one for last week, or pick any day of an earlier week.</Empty>
      ) : (
        <div className="space-y-4">
          {all.map((r) => (
            <ReflectionView
              key={r.id}
              reflection={r}
              onEmailed={(updated) => reflections.setData(all.map((x) => (x.id === updated.id ? updated : x)))}
            />
          ))}
        </div>
      )}
    </div>
  );
}
