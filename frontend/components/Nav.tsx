"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { getInbox } from "@/lib/api";
import { useAuth } from "@/components/AuthGate";
import {
  AskIcon,
  BellIcon,
  CheckIcon,
  ForkIcon,
  GearIcon,
  InboxIcon,
  Mark,
  MicIcon,
  MoreIcon,
  PeopleIcon,
  RouteIcon,
  WeekIcon,
} from "@/components/icons";

const GROUPS = [
  [
    { href: "/", label: "Capture", icon: MicIcon },
    { href: "/inbox", label: "Inbox", icon: InboxIcon },
    { href: "/ask", label: "Ask", icon: AskIcon },
  ],
  [
    { href: "/people", label: "People", icon: PeopleIcon },
    { href: "/entries", label: "Timeline", icon: RouteIcon },
    { href: "/commitments", label: "Commitments", icon: CheckIcon },
    { href: "/reflection", label: "Reflection", icon: WeekIcon },
  ],
  [
    { href: "/reminders", label: "Reminders", icon: BellIcon },
    { href: "/conflicts", label: "Conflicts", icon: ForkIcon },
    { href: "/settings", label: "Settings", icon: GearIcon },
  ],
];
const LINKS = GROUPS.flat();
const TABS = ["/", "/inbox", "/ask", "/people"];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/" || pathname.startsWith("/review");
  return pathname === href || pathname.startsWith(`${href}/`);
}

function useInboxCount(pathname: string): number | null {
  const [count, setCount] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    if (pathname === "/login") return;
    try {
      const inbox = await getInbox();
      setCount(inbox.entries.length + inbox.conflicts.length + inbox.corrections.length + inbox.suggestions.length);
    } catch {
      setCount(null);
    }
  }, [pathname]);

  useEffect(() => {
    void refresh();
  }, [pathname, refresh]);

  useEffect(() => {
    window.addEventListener("recall:inbox-changed", refresh);
    return () => window.removeEventListener("recall:inbox-changed", refresh);
  }, [refresh]);

  return count;
}

function Count({ count }: { count: number }) {
  return (
    <span
      className="tabular inline-flex min-w-5 items-center justify-center rounded-md bg-signal px-1.5 text-xs font-extrabold text-ink-900"
      aria-label={`${count} waiting`}
    >
      {count}
    </span>
  );
}

function Brand() {
  return (
    <Link href="/" className="flex items-center gap-2.5 text-xl font-extrabold tracking-tight text-white">
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-signal text-ink-900">
        <Mark className="h-5 w-5" />
      </span>
      Recall
    </Link>
  );
}

/** The app frame: a signage rail on wide screens, a top bar and bottom tabs on phones. */
export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { me, signOut } = useAuth();
  const count = useInboxCount(pathname);
  const [more, setMore] = useState(false);

  useEffect(() => setMore(false), [pathname]);

  if (pathname === "/login") {
    return (
      <div className="min-h-screen">
        <header className="on-rail bg-brand-900 px-4 py-4">
          <div className="mx-auto max-w-5xl">
            <Brand />
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-4 py-8">{children}</main>
        <Notice />
      </div>
    );
  }

  const account = me?.auth_enabled ? (
    <div className="flex items-center justify-between gap-2 text-sm">
      <span className="min-w-0 truncate text-brand-200" title={me.email ?? undefined}>
        {me.name}
      </span>
      <button type="button" onClick={signOut} className="shrink-0 rounded-md px-2 py-1 font-semibold text-white hover:bg-white/10">
        Sign out
      </button>
    </div>
  ) : null;

  const item = (link: (typeof LINKS)[number]) => {
    const active = isActive(pathname, link.href);
    return (
      <li key={link.href}>
        <Link
          href={link.href}
          aria-current={active ? "page" : undefined}
          className={`flex items-center gap-3 rounded-lg px-3 py-2 text-[15px] transition-colors ${
            active ? "bg-white font-extrabold text-brand-900" : "font-semibold text-brand-100 hover:bg-white/10 hover:text-white"
          }`}
        >
          <link.icon className="h-5 w-5 shrink-0" />
          <span className="flex-1">{link.label}</span>
          {link.href === "/inbox" && count !== null && count > 0 && <Count count={count} />}
        </Link>
      </li>
    );
  };

  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="on-rail fixed inset-y-0 left-0 z-30 hidden w-60 flex-col overflow-y-auto bg-brand-900 p-4 lg:flex">
        <div className="px-1 pb-6 pt-1">
          <Brand />
        </div>
        <nav aria-label="Main" className="flex-1">
          {GROUPS.map((group, index) => (
            <ul key={index} className={`space-y-1 ${index ? "mt-3 border-t border-white/15 pt-3" : ""}`}>
              {group.map(item)}
            </ul>
          ))}
        </nav>
        {account && <div className="mt-4 border-t border-white/15 pt-3">{account}</div>}
      </aside>

      <header className="on-rail sticky top-0 z-20 flex items-center justify-between gap-3 bg-brand-900 px-4 py-3 lg:hidden">
        <Brand />
        {account && <div className="min-w-0">{account}</div>}
      </header>

      <main className="mx-auto max-w-4xl px-4 py-6 sm:px-6 lg:py-10">{children}</main>
      <Notice />

      {more && (
        <div id="more-menu" className="on-rail fixed inset-x-0 bottom-16 z-30 border-t border-white/15 bg-brand-900 p-3 lg:hidden">
          <ul className="grid grid-cols-2 gap-1">{LINKS.filter((l) => !TABS.includes(l.href)).map(item)}</ul>
        </div>
      )}
      <nav aria-label="Main" className="on-rail fixed inset-x-0 bottom-0 z-30 grid h-16 grid-cols-5 bg-brand-900 lg:hidden">
        {LINKS.filter((l) => TABS.includes(l.href)).map((link) => {
          const active = isActive(pathname, link.href);
          return (
            <Link
              key={link.href}
              href={link.href}
              aria-current={active ? "page" : undefined}
              className={`relative flex flex-col items-center justify-center gap-1 text-[11px] font-semibold ${
                active ? "text-signal" : "text-brand-100"
              }`}
            >
              <link.icon className="h-5 w-5" />
              {link.label}
              {link.href === "/inbox" && count !== null && count > 0 && (
                <span className="absolute left-1/2 top-1.5 ml-1">
                  <Count count={count} />
                </span>
              )}
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => setMore((open) => !open)}
          aria-expanded={more}
          aria-controls="more-menu"
          className={`flex flex-col items-center justify-center gap-1 text-[11px] font-semibold ${
            more || LINKS.some((l) => !TABS.includes(l.href) && isActive(pathname, l.href)) ? "text-signal" : "text-brand-100"
          }`}
        >
          <MoreIcon className="h-5 w-5" />
          More
        </button>
      </nav>
    </div>
  );
}

function Notice() {
  return (
    <footer className="mx-auto max-w-4xl px-4 pb-24 text-xs text-ink-400 sm:px-6 lg:pb-8">
      Cloud mode: audio goes to Groq, text and images to Gemini. Your entries are visible only to your account.
    </footer>
  );
}
