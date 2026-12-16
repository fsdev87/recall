import type { Metadata, Viewport } from "next";
import { Noto_Naskh_Arabic, Overpass } from "next/font/google";
import type { ReactNode } from "react";
import { AuthGate } from "@/components/AuthGate";
import { Shell } from "@/components/Nav";
import "./globals.css";

const overpass = Overpass({ subsets: ["latin"], variable: "--font-overpass", display: "swap" });
// Entries can be in Urdu script; this covers it where the system has no good face.
const urdu = Noto_Naskh_Arabic({ subsets: ["arabic"], variable: "--font-urdu", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Recall", template: "%s · Recall" },
  description: "Personal memory assistant: capture moments, review what was understood, ask with sources.",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0a3a2b" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${overpass.variable} ${urdu.variable}`}>
      <body className="min-h-screen bg-ink-50 text-ink-900 antialiased">
        <AuthGate>
          <Shell>{children}</Shell>
        </AuthGate>
      </body>
    </html>
  );
}
