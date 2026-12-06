"use client";

import { useState } from "react";
import { type Anchor, deleteMyData, exportData, listAnchors, setAnchorDate, updateSettings } from "@/lib/api";
import { useAuth } from "@/components/AuthGate";
import { formatDate, todayIso } from "@/lib/format";
import { notifyInboxChanged, useAction, useLoad } from "@/lib/hooks";
import { Button, Card, ErrorState, InlineError, Loading, PageHeader, Section, inputClass } from "@/components/ui";

function EmailSettings() {
  const { me, refresh } = useAuth();
  const { busy, error, run } = useAction();
  if (!me) return null;

  async function toggle(key: "reflection_email" | "reminder_email") {
    if (!me) return;
    await run(key, () => updateSettings({ ...me.settings, [key]: !me.settings[key] }));
    await refresh();
  }

  return (
    <Section title="Email">
      <Card>
        {!me.auth_enabled || !me.email ? (
          <p className="text-sm text-stone-600">Email needs an account with an email address.</p>
        ) : (
          <>
            <p className="text-sm text-stone-600">
              Sent to {me.email}. Reflections go out on Monday mornings for the week before; reminders once a day.
              {!me.mail_enabled && " Email is not set up on this server yet, so both stay in the app for now."}
            </p>
            {(["reflection_email", "reminder_email"] as const).map((key) => (
              <label key={key} className="mt-3 flex items-center gap-3 text-sm text-stone-800">
                <input
                  type="checkbox"
                  checked={me.settings[key]}
                  disabled={busy !== null}
                  onChange={() => toggle(key)}
                  className="h-4 w-4 rounded border-stone-300"
                />
                {key === "reflection_email" ? "Email me my weekly reflection" : "Email me reminders for promises and birthdays"}
              </label>
            ))}
            <InlineError error={error} />
          </>
        )}
      </Card>
    </Section>
  );
}

function AnchorRow({ anchor, onSaved }: { anchor: Anchor; onSaved: (a: Anchor) => void }) {
  const [value, setValue] = useState(anchor.date ?? "");
  const { busy, error, run } = useAction();
  const changed = (value || null) !== anchor.date;

  async function save(date: string | null) {
    const result = await run("save", () => setAnchorDate(anchor.id, date));
    if (result) {
      onSaved(result);
      setValue(result.date ?? "");
    }
  }

  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-medium capitalize text-stone-900">{anchor.name}</p>
          <p className="text-xs text-stone-500">
            {anchor.date ? formatDate(anchor.date) : "No date set"}
            {anchor.aliases.length > 0 && ` · also "${anchor.aliases.join('", "')}"`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="date"
            className={`${inputClass} w-auto`}
            value={value}
            onChange={(event) => setValue(event.target.value)}
            aria-label={`Date for ${anchor.name}`}
          />
          <Button size="sm" variant="primary" disabled={!changed} busy={busy === "save"} onClick={() => save(value || null)}>
            Save
          </Button>
          {anchor.date && (
            <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => save(null)}>
              Clear
            </Button>
          )}
        </div>
      </div>
      <InlineError error={error} />
    </li>
  );
}

export default function SettingsPage() {
  const anchors = useLoad(listAnchors);
  const { busy, error, run } = useAction();
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleted, setDeleted] = useState(false);

  async function download() {
    const data = await run("export", exportData);
    if (!data) return;
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `recall-export-${todayIso()}.json`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function removeAll() {
    const ok = await run("delete", async () => {
      await deleteMyData();
      return true;
    });
    if (ok) {
      setDeleted(true);
      setDeleting(false);
      setConfirmText("");
      notifyInboxChanged();
      void anchors.reload();
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader title="Settings" />

      <EmailSettings />

      <Section title="Important dates">
        <Card>
          <p className="mb-2 text-sm text-stone-600">
            Phrases like &ldquo;after Eid&rdquo; or &ldquo;before mids&rdquo; can only become real dates when these are set.
            Until then they stay marked as date unclear. Setting one updates entries still waiting for review.
          </p>
          {anchors.loading && !anchors.data ? (
            <Loading label="Loading dates" />
          ) : anchors.error ? (
            <ErrorState error={anchors.error} onRetry={anchors.reload} />
          ) : (
            <ul className="divide-y divide-stone-100">
              {(anchors.data ?? []).map((anchor) => (
                <AnchorRow
                  key={anchor.id}
                  anchor={anchor}
                  onSaved={(saved) => anchors.setData((anchors.data ?? []).map((a) => (a.id === saved.id ? saved : a)))}
                />
              ))}
            </ul>
          )}
        </Card>
      </Section>

      <Section title="Processing mode">
        <Card>
          <p className="font-medium text-stone-900">Cloud mode</p>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-stone-600">
            <li>Voice notes are sent to Groq (Whisper) to be transcribed.</li>
            <li>Text and screenshots are sent to Google Gemini to extract facts and answer questions.</li>
            <li>Your memory is stored in a Supabase Postgres database, encrypted at rest.</li>
            <li>Only approved reminders are written to Google Calendar.</li>
          </ul>
          <p className="mt-3 text-sm text-stone-600">
            This build uses free API tiers, which may use submitted data to improve their models. Use synthetic data only.
            A fully local mode, where audio and text never leave your device, is a planned extension (not in this version).
          </p>
        </Card>
      </Section>

      <Section title="Your data">
        <Card>
          <p className="text-sm text-stone-600">Download everything Recall stores about you as one JSON file.</p>
          <Button className="mt-3" busy={busy === "export"} onClick={download}>
            Export my data
          </Button>
        </Card>

        <Card className="mt-3 border-red-200">
          <p className="font-medium text-red-800">Delete all my data</p>
          <p className="mt-1 text-sm text-stone-600">
            Removes every entry, fact, person, conflict and reminder. Calendar events created by Recall are offered for
            removal in Reminders. This cannot be undone.
          </p>
          {deleted && <p className="mt-2 text-sm text-emerald-700">All your data was deleted.</p>}
          {!deleting ? (
            <Button variant="danger" className="mt-3" onClick={() => setDeleting(true)}>
              Delete everything
            </Button>
          ) : (
            <div className="mt-3 space-y-2">
              <label className="block text-sm text-stone-700">
                Type <span className="font-mono font-semibold">DELETE</span> to confirm
                <input
                  className={`${inputClass} mt-1 max-w-xs`}
                  value={confirmText}
                  onChange={(event) => setConfirmText(event.target.value)}
                  autoFocus
                />
              </label>
              <div className="flex gap-2">
                <Button variant="danger" disabled={confirmText !== "DELETE"} busy={busy === "delete"} onClick={removeAll}>
                  Delete permanently
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => {
                    setDeleting(false);
                    setConfirmText("");
                  }}
                >
                  Cancel
                </Button>
              </div>
            </div>
          )}
        </Card>
        <InlineError error={error} />
      </Section>
    </div>
  );
}
