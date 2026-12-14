import "./globals.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "CIT — Crypto Intelligence Terminal",
  description: "Historical simulation research terminal (no live trading)",
};

const SNAPSHOT = process.env.NEXT_PUBLIC_CIT_SNAPSHOT === "1";

/** Snapshot build only: readers that do not run JavaScript (crawlers, AI fetchers) otherwise see the
 *  dashboard's empty pre-load state. Point them at the static, JavaScript-free review pages. */
function NoScriptNotice() {
  return (
    <noscript>
      <div style={{ padding: 16, margin: 16, border: "1px solid #f59e0b", borderRadius: 8, color: "#fde68a", background: "#1c1408", fontFamily: "sans-serif", fontSize: 14 }}>
        <p><b>Read-only historical snapshot of the Crypto Intelligence Terminal.</b> This dashboard loads its
          data with JavaScript; without it, the panels below show only their empty loading state, not the data.</p>
        <p>JavaScript-free review pages with the same snapshot data (all 11 sections, timestamped):{" "}
          <a href="review/index.html" style={{ color: "#fbbf24" }}>review/index.html</a>.
          Raw data (JSON): <a href="snapshot/health.json" style={{ color: "#fbbf24" }}>snapshot/health.json</a> and the other files listed on the review index.</p>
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
