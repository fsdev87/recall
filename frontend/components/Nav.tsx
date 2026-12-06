"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { getInbox } from "@/lib/api";
import { useAuth } from "@/components/AuthGate";

const LINKS = [
  { href: "/", label: "Capture" },
  { href: "/inbox", label: "Inbox" },
  { href: "/ask", label: "Ask" },
  { href: "/commitments", label: "Commitments" },
  { href: "/people", label: "People" },
  { href: "/entries", label: "Timeline" },
  { href: "/reminders", label: "Reminders" },
  { href: "/reflection", label: "Reflection" },
  { href: "/conflicts", label: "Conflicts" },
  { href: "/settings", label: "Settings" },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/" || pathname.startsWith("/review");
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** Top bar with a scrolling link row on phones and the inbox count as a badge. */
export function Nav() {
  const pathname = usePathname();
  const { me, signOut } = useAuth();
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

  if (pathname === "/login") {
    return (
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto max-w-5xl px-4 py-3 text-lg font-semibold tracking-tight text-indigo-700">Recall</div>
      </header>
    );
  }

  return (
    <header className="sticky top-0 z-20 border-b border-stone-200 bg-white/90 backdrop-blur">
      <div className="mx-auto flex max-w-5xl items-center gap-4 px-4">
        <Link href="/" className="py-3 text-lg font-semibold tracking-tight text-indigo-700">
          Recall
        </Link>
        <nav className="-mr-4 flex flex-1 gap-1 overflow-x-auto pr-4" aria-label="Main">
          {LINKS.map((link) => {
            const active = isActive(pathname, link.href);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? "page" : undefined}
                className={`relative my-2 whitespace-nowrap rounded-md px-2.5 py-1.5 text-sm ${
                  active ? "bg-indigo-50 font-medium text-indigo-700" : "text-stone-600 hover:bg-stone-100"
                }`}
              >
                {link.label}
                {link.href === "/inbox" && count !== null && count > 0 && (
                  <span
                    className="ml-1.5 inline-flex min-w-5 items-center justify-center rounded-full bg-indigo-600 px-1.5 text-xs font-semibold text-white"
                    aria-label={`${count} waiting`}
                  >
                    {count}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
        {me?.auth_enabled && (
          <div className="flex shrink-0 items-center gap-2 py-2 text-sm">
            <span className="hidden max-w-32 truncate text-stone-500 sm:inline" title={me.email ?? undefined}>
              {me.name}
            </span>
            <button type="button" onClick={signOut} className="rounded-md px-2 py-1 text-stone-600 hover:bg-stone-100">
              Sign out
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
