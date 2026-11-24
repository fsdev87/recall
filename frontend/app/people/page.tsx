"use client";

import Link from "next/link";
import { useState } from "react";
import { listPeople } from "@/lib/api";
import { personName } from "@/lib/format";
import { useLoad } from "@/lib/hooks";
import { Badge, Card, Empty, ErrorState, Loading, PageHeader, inputClass } from "@/components/ui";

export default function PeoplePage() {
  const people = useLoad(listPeople);
  const [search, setSearch] = useState("");

  if (people.loading && !people.data) return <Loading label="Loading people" />;
  if (people.error) return <ErrorState error={people.error} onRetry={people.reload} />;
  const all = people.data ?? [];

  const needle = search.trim().toLowerCase();
  const shown = needle
    ? all.filter(
        (p) =>
          personName(p).toLowerCase().includes(needle) ||
          p.aliases.some((a) => a.includes(needle)) ||
          (p.relation ?? "").toLowerCase().includes(needle),
      )
    : all;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="People" subtitle="Everyone Recall knows from your confirmed entries." />
      {all.length === 0 ? (
        <Empty title="No people yet">People appear here after you confirm entries that mention them.</Empty>
      ) : (
        <>
          <input
            type="search"
            className={`${inputClass} mb-4`}
            placeholder="Search by name, nickname or relation"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            aria-label="Search people"
          />
          {shown.length === 0 && <Empty title="No one matches that search." />}
          <ul className="grid gap-2 sm:grid-cols-2">
            {shown.map((person) => (
              <li key={person.id}>
                <Link href={`/people/${person.id}`} className="block h-full">
                  <Card className="h-full hover:border-indigo-300">
                    <p className="font-medium text-stone-900">{personName(person)}</p>
                    <div className="mt-1 flex flex-wrap items-center gap-1 text-xs text-stone-500">
                      {person.relation && (
                        <>
                          <span>relation</span>
                          <Badge tone="indigo">{person.relation}</Badge>
                        </>
                      )}
                      {(() => {
                        const nicknames = person.aliases.filter((alias) => alias !== person.display_name.toLowerCase());
                        return nicknames.length > 0 ? (
                          <>
                            <span className={person.relation ? "ml-2" : ""}>also called</span>
                            {nicknames.map((alias) => (
                              <Badge key={alias}>{alias}</Badge>
                            ))}
                          </>
                        ) : null;
                      })()}
                    </div>
                  </Card>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
