import "./globals.css";
import type { ReactNode } from "react";
import { TABS } from "@/lib/tabs";

export const metadata = {
  title: "CIT — Crypto Intelligence Terminal",
  description: "Historical simulation research terminal (no live trading)",
};

const SNAPSHOT = process.env.NEXT_PUBLIC_CIT_SNAPSHOT === "1";
const BASE = process.env.NEXT_PUBLIC_CIT_BASE_PATH || "";

/** Snapshot build only: tells readers that do not run JavaScript (crawlers, AI fetchers) where each
 *  section's pre-rendered page and the plain review pages are. */
function NoScriptNotice() {
  return (
    <noscript>
      <div style={{ padding: 16, margin: 16, border: "1px solid #f59e0b", borderRadius: 8, color: "#fde68a", background: "#1c1408", fontFamily: "sans-serif", fontSize: 14 }}>
        <p><b>Read-only historical snapshot of the Crypto Intelligence Terminal.</b> The panels below show the
          snapshot&apos;s values; switching sections and charts needs JavaScript. Each section also has its own page:{" "}
          {TABS.map((t, i) => (<span key={t.id}>{i ? " · " : ""}<a href={`${BASE}/${t.id === "overview" ? "" : t.id + "/"}`} style={{ color: "#fbbf24" }}>{t.label}</a></span>))}.</p>
        <p>Plain review pages with the same snapshot data (all 11 sections, timestamped):{" "}
          <a href={`${BASE}/review/index.html`} style={{ color: "#fbbf24" }}>review/index.html</a>.
          Raw data (JSON): <a href={`${BASE}/snapshot/health.json`} style={{ color: "#fbbf24" }}>snapshot/health.json</a> and the other files listed on the review index.</p>
        <p>Paper trading and historical simulation only. No live orders, no exchange credentials, no leverage.</p>
      </div>
    </noscript>
  );
}

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{SNAPSHOT && <NoScriptNotice />}{children}</body>
    </html>
  );
}
