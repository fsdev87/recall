"use client";

import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError } from "@/lib/api";

// ---------- Layout ----------

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-stone-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-stone-500">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-xl border border-stone-200 bg-white p-4 shadow-sm ${className}`}>{children}</div>;
}

export function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section className="mb-8">
      <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-stone-500">
        {title}
        {count !== undefined && <span className="ml-2 font-normal text-stone-400">{count}</span>}
      </h2>
      {children}
    </section>
  );
}

// ---------- Buttons ----------

type Variant = "primary" | "secondary" | "danger" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-indigo-600 text-white hover:bg-indigo-700 disabled:bg-indigo-300",
  secondary: "border border-stone-300 bg-white text-stone-800 hover:bg-stone-50 disabled:text-stone-400",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300",
  ghost: "text-stone-600 hover:bg-stone-100 disabled:text-stone-300",
};

export function Button({
  variant = "secondary",
  busy = false,
  size = "md",
  className = "",
  children,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean; size?: "sm" | "md" }) {
  const sizing = size === "sm" ? "px-2.5 py-1 text-xs" : "px-4 py-2 text-sm";
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-lg font-medium transition-colors disabled:cursor-not-allowed ${sizing} ${VARIANTS[variant]} ${className}`}
      disabled={disabled || busy}
      {...rest}
    >
      {busy && <Spinner small />}
      {children}
    </button>
  );
}

// ---------- States ----------

export function Spinner({ small = false }: { small?: boolean }) {
  const size = small ? "h-3.5 w-3.5" : "h-5 w-5";
  return (
    <span
      className={`inline-block ${size} animate-spin rounded-full border-2 border-current border-t-transparent opacity-70`}
      role="status"
      aria-label="Loading"
    />
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-10 text-sm text-stone-500">
      <Spinner />
      <span>{label}...</span>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-stone-300 px-4 py-10 text-center">
      <p className="font-medium text-stone-700">{title}</p>
      {children && <div className="mt-1 text-sm text-stone-500">{children}</div>}
    </div>
  );
}

/** Turns any thrown value into a sentence a user can act on. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 501) return "This part is coming soon.";
    if (error.status === 503) return error.message || "The free daily AI quota is used up. Try again later.";
    return error.message;
  }
  if (error instanceof TypeError) {
    return "Can't reach the server. It sleeps when idle and takes about a minute to wake up, so try again shortly.";
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (error instanceof ApiError && error.notBuilt) {
    return (
      <div className="rounded-xl border border-stone-200 bg-stone-50 px-4 py-8 text-center">
        <p className="font-medium text-stone-700">Coming soon</p>
        <p className="mt-1 text-sm text-stone-500">This part of Recall is not built yet.</p>
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
      <p>{errorMessage(error)}</p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="mt-2 font-medium underline underline-offset-2">
          Try again
        </button>
      )}
    </div>
  );
}

/** A small inline error under a button or form. */
export function InlineError({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p className="mt-2 text-sm text-red-700" role="alert">
      {errorMessage(error)}
    </p>
  );
}

// ---------- Badges ----------

const TONES = {
  gray: "bg-stone-100 text-stone-700 ring-stone-200",
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
  blue: "bg-sky-50 text-sky-700 ring-sky-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  indigo: "bg-indigo-50 text-indigo-700 ring-indigo-200",
} as const;

export type Tone = keyof typeof TONES;

export function Badge({ tone = "gray", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}

/** Certainty and type badges used on Review, profiles and answers (SPEC section 8). */
export function CertaintyBadge({ kind }: { kind: "confirmed" | "tentative" | "wish" | "commitment" | "planned" | "cancelled" }) {
  const map = {
    // Certainty, not review status: "Confirmed" read as "already saved" on the Review screen.
    confirmed: { tone: "green", label: "Happened", title: "Something that happened (certainty, not whether it is saved)" },
    planned: { tone: "indigo", label: "Planned", title: "A plan that was stated firmly" },
    tentative: { tone: "amber", label: "Tentative", title: "Might happen. Never sent to the calendar." },
    wish: { tone: "violet", label: "Wish", title: "Something someone wants. Not a promise." },
    commitment: { tone: "blue", label: "Commitment", title: "A promise someone made" },
    cancelled: { tone: "gray", label: "Cancelled", title: "Will not happen" },
  } as const;
  const { tone, label, title } = map[kind];
  return (
    <Badge tone={tone} title={title}>
      {label}
    </Badge>
  );
}

export function DateUnclear({ phrase }: { phrase?: string | null }) {
  return (
    <Badge tone="amber" title="Recall could not work out this date. Add it to keep the reminder accurate.">
      date unclear{phrase ? `: "${phrase}"` : ""}
    </Badge>
  );
}

// ---------- Links ----------

export function EntryLink({ id, children }: { id: number; children?: ReactNode }) {
  return (
    <Link href={`/entries/${id}`} className="text-indigo-700 underline-offset-2 hover:underline">
      {children ?? `Entry #${id}`}
    </Link>
  );
}

/** The exact words a fact came from. */
export function SourceQuote({ text, entryId }: { text: string; entryId?: number }) {
  return (
    <p className="mt-2 border-l-2 border-stone-200 pl-2 text-xs text-stone-500">
      &ldquo;{text}&rdquo;
      {entryId !== undefined && (
        <>
          {" "}
          <EntryLink id={entryId}>source</EntryLink>
        </>
      )}
    </p>
  );
}

// ---------- Form fields ----------

export const inputClass =
  "w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-sm text-stone-900 placeholder:text-stone-400 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100";

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-stone-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-stone-500">{hint}</span>}
    </label>
  );
}

/** Tabs that keep their state in the parent. */
export function Tabs<T extends string>({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: T; label: string; count?: number }[];
  value: T;
  onChange: (id: T) => void;
}) {
  return (
    <div className="-mx-4 mb-5 overflow-x-auto px-4" role="tablist">
      <div className="flex min-w-max gap-1 border-b border-stone-200">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={tab.id === value}
            onClick={() => onChange(tab.id)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm font-medium ${
              tab.id === value
                ? "border-indigo-600 text-indigo-700"
                : "border-transparent text-stone-500 hover:text-stone-800"
            }`}
          >
            {tab.label}
            {tab.count !== undefined && <span className="ml-1.5 text-xs text-stone-400">{tab.count}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}
