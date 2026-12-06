"use client";

import { type AppNotification, listNotifications, readAllNotifications, readNotification } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAction, useLoad } from "@/lib/hooks";
import { Badge, Button, Card, InlineError } from "@/components/ui";

const KIND: Record<AppNotification["kind"], { label: string; tone: "red" | "amber" | "violet" | "blue" }> = {
  overdue: { label: "Overdue", tone: "red" },
  due_soon: { label: "Due soon", tone: "amber" },
  event_soon: { label: "Coming up", tone: "blue" },
  birthday: { label: "Birthday", tone: "violet" },
};

/** F6 reminders worked out by code from confirmed facts. Each one appears once until dismissed. */
export function Notifications() {
  const list = useLoad(listNotifications);
  const { busy, error, run } = useAction();
  const items = list.data ?? [];
  if (list.error || items.length === 0) return null;

  async function dismiss(id?: number) {
    await run(id ? `read-${id}` : "all", () => (id ? readNotification(id) : readAllNotifications()));
    list.setData(id ? items.filter((n) => n.id !== id) : []);
  }

  return (
    <Card className="mb-5 border-amber-200 bg-amber-50/40">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-semibold text-stone-800">Reminders for today ({items.length})</h2>
        <Button size="sm" variant="ghost" busy={busy === "all"} onClick={() => dismiss()}>
          Dismiss all
        </Button>
      </div>
      <ul className="mt-2 divide-y divide-amber-100">
        {items.map((n) => (
          <li key={n.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span className="flex items-center gap-2">
              <Badge tone={KIND[n.kind].tone}>{KIND[n.kind].label}</Badge>
              <span className="text-stone-800">{n.title.replace(/\d{4}-\d{2}-\d{2}/, (d) => formatDate(d))}</span>
            </span>
            <Button size="sm" variant="ghost" busy={busy === `read-${n.id}`} onClick={() => dismiss(n.id)}>
              Dismiss
            </Button>
          </li>
        ))}
      </ul>
      <InlineError error={error} />
    </Card>
  );
}
