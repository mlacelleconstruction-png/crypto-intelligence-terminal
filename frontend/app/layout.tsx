import "./globals.css";
import type { ReactNode } from "react";

export const metadata = {
  title: "CIT — Crypto Intelligence Terminal",
  description: "Historical simulation research terminal (no live trading)",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
