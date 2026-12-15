"use client";
import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { SeedContext } from "./seed";
import { snapshotFile } from "./snapshotPath";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Json = any;

export const WS_URL = (process.env.NEXT_PUBLIC_CIT_WS as string) || "ws://127.0.0.1:8000/ws/events";

/** Static read-only snapshot build (GitHub Pages): GET reads exported JSON files, every write is refused. */
export const SNAPSHOT = process.env.NEXT_PUBLIC_CIT_SNAPSHOT === "1";
const BASE = (process.env.NEXT_PUBLIC_CIT_BASE_PATH as string) || "";

export { snapshotFile };

export async function api<T = Json>(path: string, init?: RequestInit): Promise<T> {
  if (SNAPSHOT) {
    if (init?.method && init.method !== "GET") throw new Error("Read-only snapshot: controls are disabled");
    // Revalidate with the server: GitHub Pages allows 10 min of browser caching, which would show the
    // previous snapshot's JSON over a newer pre-rendered page. Unchanged files come back as 304.
    const r = await fetch(`${BASE}/snapshot/${snapshotFile(path)}`, { cache: "no-cache" });
    if (!r.ok) throw new Error("Not included in this read-only snapshot");
    return (await r.json()) as T;
  }
  const r = await fetch(path, { ...init, headers: { "Content-Type": "application/json", ...(init?.headers || {}) } });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body?.detail ? (typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail)) : `HTTP ${r.status}`);
  return body as T;
}

export function useApi<T = Json>(path: string | null, deps: unknown[] = [], refreshMs = 0) {
  const seed = useContext(SeedContext);   // snapshot build only: values exported at build time, so the HTML holds them
  const [data, setData] = useState<T | null>(() => ((path && seed[path]) as T | undefined) ?? null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);
  useEffect(() => {
    load();
    if (!refreshMs) return;
    const id = setInterval(load, refreshMs);
    return () => clearInterval(id);
  }, [load, refreshMs]);
  return { data, error, loading, reload: load };
}

export interface CitEvent {
  seq: number;
  ts: number;
  engine: string;
  kind: string;
  message: string;
  data: Json;
}

/** Live backend events over WebSocket, with HTTP polling fallback. */
export function useEvents(max = 300) {
  const seed = useContext(SeedContext);
  const [events, setEvents] = useState<CitEvent[]>(() => ((seed["/api/events?after=0"]?.events as CitEvent[] | undefined) ?? []).slice(-max));
  const [connected, setConnected] = useState(false);
  const lastSeq = useRef(0);
  useEffect(() => {
    let ws: WebSocket | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    let closed = false;
    const push = (batch: CitEvent[]) => {
      if (!batch.length) return;
      lastSeq.current = Math.max(lastSeq.current, batch[batch.length - 1].seq);
      setEvents((prev) => {
        const seen = new Set(prev.map((e) => e.seq));
        return [...prev, ...batch.filter((e) => !seen.has(e.seq))].slice(-max);
      });
    };
    const startPoll = () => {
      if (poll) return;
      poll = setInterval(async () => {
        try {
          const r = await api<{ events: CitEvent[] }>(`/api/events?after=${lastSeq.current}`);
          push(r.events);
        } catch {
          /* backend offline */
        }
      }, 2000);
    };
    if (SNAPSHOT) {
      api<{ events: CitEvent[] }>("/api/events?after=0").then((r) => push(r.events)).catch(() => {});
      return () => { closed = true; };
    }
    try {
      ws = new WebSocket(WS_URL);
      ws.onopen = () => setConnected(true);
      ws.onmessage = (m) => push(JSON.parse(m.data));
      ws.onclose = () => {
        setConnected(false);
        if (!closed) startPoll();
      };
      ws.onerror = () => ws?.close();
    } catch {
      startPoll();
    }
    return () => {
      closed = true;
      ws?.close();
      if (poll) clearInterval(poll);
    };
  }, [max]);
  return { events, connected };
}

// The snapshot's HTML is rendered at build time and hydrated in each visitor's browser, so its
// text must not depend on the visitor's locale or time zone (React error #418 otherwise).
const LOCALE = SNAPSHOT ? "en-US" : undefined;

export const fmt = {
  usd: (v: number | null | undefined, d = 2) =>
    v == null ? "—" : `${v < 0 ? "-" : ""}$${Math.abs(v).toLocaleString(LOCALE, { minimumFractionDigits: d, maximumFractionDigits: d })}`,
  pct: (v: number | null | undefined, d = 2, sign = true) => (v == null ? "—" : `${sign && v > 0 ? "+" : ""}${v.toFixed(d)}%`),
  num: (v: number | null | undefined, d = 2) => (v == null ? "—" : v.toLocaleString(LOCALE, { maximumFractionDigits: d, minimumFractionDigits: d })),
  int: (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString(LOCALE)),
  bps: (v: number | null | undefined, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(d)} bp`),
  price: (v: number | null | undefined) =>
    v == null ? "—" : v >= 100 ? v.toLocaleString(LOCALE, { maximumFractionDigits: 2 }) : v >= 1 ? v.toFixed(4) : v.toFixed(6),
  clock: (ms: number) => (SNAPSHOT ? new Date(ms).toISOString().slice(11, 19) + "Z" : new Date(ms).toLocaleTimeString()),
  time: (ms: number | null | undefined) => (ms == null ? "—" : new Date(ms).toISOString().replace("T", " ").slice(0, 16) + "Z"),
};

export const tone = (v: number | null | undefined) => (v == null ? "text-zinc-400" : v > 0 ? "text-profit" : v < 0 ? "text-loss" : "text-zinc-300");
