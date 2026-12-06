import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { AuthGate } from "@/components/AuthGate";
import { Nav } from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Recall", template: "%s · Recall" },
  description: "Personal memory assistant: capture moments, review what was understood, ask with sources.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-stone-50 text-stone-900 antialiased">
        <AuthGate>
          <Nav />
          <main className="mx-auto max-w-5xl px-4 py-6 sm:py-8">{children}</main>
          <footer className="mx-auto max-w-5xl px-4 pb-8 text-xs text-stone-400">
            Cloud mode: audio goes to Groq, text and images to Gemini. Your entries are visible only to your account.
          </footer>
        </AuthGate>
      </body>
    </html>
  );
}
