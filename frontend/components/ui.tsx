"use client";

import Link from "next/link";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError } from "@/lib/api";

// ---------- Layout ----------

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-3xl font-extrabold tracking-tight text-ink-900 sm:text-4xl">{title}</h1>
        {subtitle && <p className="mt-2 max-w-xl text-[15px] text-ink-500">{subtitle}</p>}
      </div>
      {action}
    </header>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-lg border border-ink-200 bg-white p-4 sm:p-5 ${className}`}>{children}</div>;
}

export function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section className="mb-10">
      <h2 className="mb-3 flex items-center gap-2 text-lg font-extrabold text-ink-900">
        {title}
        {count !== undefined && (
          <span className="tabular rounded-md bg-ink-200 px-1.5 text-sm font-bold text-ink-700">{count}</span>
        )}
      </h2>
      {children}
    </section>
  );
}

// ---------- Buttons ----------

type Variant = "primary" | "secondary" | "danger" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-brand-600 text-white hover:bg-brand-700 active:bg-brand-800 disabled:bg-ink-200 disabled:text-ink-500",
  secondary: "border border-ink-300 bg-white text-ink-800 hover:border-ink-400 hover:bg-ink-50 disabled:text-ink-400",
  danger: "bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300",
  ghost: "text-ink-600 hover:bg-ink-100 disabled:text-ink-300",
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
  const sizing = size === "sm" ? "min-h-8 px-3 py-1 text-[13px]" : "min-h-11 px-5 py-2 text-[15px]";
  return (
    <button
      type="button"
      className={`inline-flex items-center justify-center gap-2 rounded-lg font-bold transition-colors disabled:cursor-not-allowed ${sizing} ${VARIANTS[variant]} ${className}`}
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
    <div className="py-6">
      <div className="flex items-center gap-3 text-sm font-semibold text-ink-500">
        <Spinner />
        <span>{label}...</span>
      </div>
      <div className="mt-4 space-y-2" aria-hidden>
        <div className="h-14 animate-pulse rounded-lg bg-ink-200/70" />
        <div className="h-14 animate-pulse rounded-lg bg-ink-200/50" />
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-lg bg-ink-100 px-4 py-10 text-center">
      <p className="text-lg font-extrabold text-ink-800">{title}</p>
      {children && <div className="mt-1 text-sm text-ink-500">{children}</div>}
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
      <div className="rounded-lg border border-ink-200 bg-ink-50 px-4 py-8 text-center">
        <p className="font-medium text-ink-700">Coming soon</p>
        <p className="mt-1 text-sm text-ink-500">This part of Recall is not built yet.</p>
      </div>
    );
  }
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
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
  gray: "bg-ink-100 text-ink-700 ring-ink-200",
  green: "bg-brand-50 text-brand-700 ring-brand-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
  blue: "bg-sky-50 text-sky-700 ring-sky-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  indigo: "bg-brand-50 text-brand-700 ring-brand-200",
} as const;

export type Tone = keyof typeof TONES;

export function Badge({ tone = "gray", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-flex items-center whitespace-nowrap rounded-md px-2 py-0.5 text-xs font-bold ring-1 ring-inset ${TONES[tone]}`}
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
    <Link href={`/entries/${id}`} className="text-brand-700 underline-offset-2 hover:underline">
      {children ?? `Entry #${id}`}
    </Link>
  );
}

/** The exact words a fact came from. */
export function SourceQuote({ text, entryId }: { text: string; entryId?: number }) {
  return (
    <p className="mt-2 rounded-md bg-ink-50 px-2.5 py-1.5 text-[13px] text-ink-600" dir="auto">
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
  "w-full rounded-lg border border-ink-300 bg-white px-3 py-2.5 text-[15px] text-ink-900 placeholder:text-ink-400 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-200";

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium text-ink-700">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-ink-500">{hint}</span>}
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
    <div className="-mx-1 mb-6 overflow-x-auto px-1 py-0.5" role="tablist">
      <div className="flex w-max min-w-full gap-1 rounded-lg bg-ink-100 p-1">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={tab.id === value}
            onClick={() => onChange(tab.id)}
            className={`flex-1 whitespace-nowrap rounded-md px-3 py-2 text-sm font-bold transition-colors ${
              tab.id === value ? "bg-white text-brand-700 ring-1 ring-ink-200" : "text-ink-500 hover:text-ink-900"
            }`}
          >
            {tab.label}
            {tab.count !== undefined && <span className="tabular ml-1.5 text-xs text-ink-400">{tab.count}</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------- Route line ----------

/** Time-ordered things as stops on a line, like a route sign. */
export function Route({ children }: { children: ReactNode }) {
  return <ol className="relative">{children}</ol>;
}

export function Stop({ tone = "brand", children }: { tone?: "brand" | "signal" | "muted"; children: ReactNode }) {
  const dot = { brand: "border-brand-600 bg-white", signal: "border-ink-900 bg-signal", muted: "border-ink-300 bg-ink-200" };
  return (
    <li className="group relative pb-3 pl-9 last:pb-0">
      <span className="absolute bottom-[-1.25rem] left-[0.6875rem] top-5 w-0.5 bg-brand-300 group-last:hidden" aria-hidden />
      <span className={`absolute left-1 top-4 h-4 w-4 rounded-full border-[3px] ${dot[tone]}`} aria-hidden />
      {children}
    </li>
  );
}

/** A date set like a timetable entry: big day, small month. */
export function DateBlock({ date, tone = "plain" }: { date: string | null; tone?: "plain" | "late" | "soon" }) {
  const tones = { plain: "bg-ink-100 text-ink-900", late: "bg-red-700 text-white", soon: "bg-signal text-ink-900" };
  const value = date ? new Date(`${date.slice(0, 10)}T00:00:00`) : null;
  return (
    <div className={`tabular flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-lg leading-none ${tones[tone]}`} aria-hidden>
      {value ? (
        <>
          <span className="text-2xl font-extrabold">{value.getDate()}</span>
          <span className="mt-0.5 text-xs font-bold">{value.toLocaleDateString("en-GB", { month: "short" })}</span>
        </>
      ) : (
        <span className="text-2xl font-extrabold">?</span>
      )}
    </div>
  );
}
