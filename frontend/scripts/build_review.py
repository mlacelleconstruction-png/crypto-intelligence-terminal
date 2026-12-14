"""Build JavaScript-free review pages from an exported dashboard snapshot.

The dashboard fills its panels with JavaScript, so readers that do not run it (crawlers, AI page
fetchers) only see the empty pre-load state. This script renders the SAME snapshot files
(<out>/snapshot/*.json, written by export_snapshot.py) as plain HTML, one page per dashboard section,
into <out>/review/. It reads nothing else and computes nothing new: values are copied from the
snapshot; the only derived numbers are counts of rows that are themselves in the snapshot.

    python frontend/scripts/build_review.py frontend/.next-snapshot
"""
from __future__ import annotations

import html
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO = "https://github.com/mlacelleconstruction-png/crypto-intelligence-terminal"
REPORTS = Path(__file__).resolve().parents[2] / "reports"     # which protocol/results files exist (links only)
SECTIONS = [  # (page, dashboard tab label, snapshot files it shows)
    ("overview", "Overview", ["health", "overview"]),
    ("memory", "Memory", ["data_datasets", "memory_snapshot_asset_*"]),
    ("radar", "Radar", ["radar", "scanner"]),
    ("intelligence", "Intelligence", ["engines", "backtests_*_decisions_split_val_limit_80", "events_after_0"]),
    ("backtest", "Backtest", ["backtests", "backtests_<run>"]),
    ("strategy-lab", "Strategy Lab", ["strategies"]),
    ("research", "Research", ["studies_002", "studies_003", "studies_004", "studies_007"]),
    ("evolve", "Evolve", ["evolve", "evolve_analyze_*"]),
    ("agents", "Agents", ["agents", "agents_drafts_*"]),
    ("paper", "Paper", ["paper_decisions_150", "liquidity_hours_24", "evolve_analyze_paper"]),
    ("risk", "Risk", ["risk"]),
]

CSS = """
body{background:#07070b;color:#d4d4d8;font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;margin:0}
main{max-width:1200px;margin:0 auto;padding:16px 20px 60px}
a{color:#c084fc}h1{font-size:20px;color:#fff;margin:8px 0}h2{font-size:16px;color:#e4e4e7;margin:28px 0 8px;
border-bottom:1px solid #27272a;padding-bottom:4px}h3{font-size:14px;color:#e4e4e7;margin:18px 0 6px}
.banner{border:1px solid #f59e0b;background:#1c1408;color:#fde68a;border-radius:8px;padding:10px 14px;margin:10px 0}
nav{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}nav a{border:1px solid #3f3f46;border-radius:6px;padding:3px 8px;
text-decoration:none;color:#d4d4d8}nav a.on{border-color:#a855f7;color:#fff;background:#2e1065}
table{border-collapse:collapse;width:100%;margin:6px 0 12px;font-size:12px}th,td{border:1px solid #27272a;padding:3px 6px;
text-align:left;vertical-align:top}th{background:#18181b;color:#a1a1aa;font-weight:600}td.n{text-align:right;
font-variant-numeric:tabular-nums}.muted{color:#a1a1aa;font-size:12px}pre{white-space:pre-wrap;background:#0f0f14;
border:1px solid #27272a;padding:10px;border-radius:6px;font-size:12px}.tag{display:inline-block;border:1px solid #52525b;
border-radius:4px;padding:0 6px;font-size:11px;letter-spacing:.05em;margin-right:4px}
"""


def esc(x) -> str:
    return html.escape("—" if x is None else str(x))


def ts(v) -> str:
    """Epoch seconds or milliseconds -> UTC string."""
    if v is None or v == "":
        return "—"
    try:
        v = float(v)
    except (TypeError, ValueError):
        return esc(v)
    if v > 1e11:
        v /= 1000
    return datetime.fromtimestamp(v, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def num(v, d=2) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, int):
        return f"{v:,}"
    if isinstance(v, float):
        return f"{v:,.{d}f}"
    return esc(v)


def bp(v) -> str:
    """Fraction -> basis points."""
    return "—" if v is None else f"{v * 1e4:,.2f}"


def kv(d: dict | None, keys: list[str] | None = None) -> str:
    if not d:
        return "<p class=muted>—</p>"
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{cell(d.get(k))}</td></tr>" for k in (keys or d.keys()))
    return f"<table>{rows}</table>"


def cell(v) -> str:
    if isinstance(v, (dict, list)):
        return f"<code>{esc(json.dumps(v, ensure_ascii=False)[:400])}</code>"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return num(v, 4 if isinstance(v, float) and abs(v) < 1 else 2)
    return esc(v)


def table(rows: list[dict] | None, cols: list[tuple[str, str]] | None = None, fmt: dict | None = None) -> str:
    if not rows:
        return "<p class=muted>No rows in the snapshot.</p>"
    cols = cols or [(k, k) for k in rows[0].keys()]
    fmt = fmt or {}
    head = "".join(f"<th>{esc(label)}</th>" for _, label in cols)
    body = []
    for r in rows:
        tds = []
        for k, _ in cols:
            v = r.get(k)
            f = fmt.get(k)
            s = f(v) if f else cell(v)
            tds.append(f"<td class=n>{s}</td>" if isinstance(v, (int, float)) and not isinstance(v, bool) else f"<td>{s}</td>")
        body.append("<tr>" + "".join(tds) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


class Snap:
    def __init__(self, root: Path):
        self.dir = root / "snapshot"

    def get(self, name: str):
        p = self.dir / f"{name}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def names(self, pattern: str) -> list[str]:
        return sorted(p.stem for p in self.dir.glob(f"{pattern}.json"))


def page(snap_taken: str, active: str, title: str, files: list[str], body: str) -> str:
    nav = "".join(f'<a href="{p}.html" class="{"on" if p == active else ""}">{esc(label)}</a>'
                  for p, label, _ in SECTIONS)
    src = ", ".join(f'<a href="../snapshot/{f}.json">{esc(f)}.json</a>' if "*" not in f and "<" not in f else esc(f + ".json")
                    for f in files)
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CIT review · {esc(title)} · snapshot {esc(snap_taken)}</title><style>{CSS}</style></head><body><main>
<p class=muted><a href="index.html">Review index</a> · <a href="../">Interactive dashboard (needs JavaScript)</a> · <a href="{REPO}">Source code</a></p>
<h1>Crypto Intelligence Terminal · {esc(title)}</h1>
<div class=banner><b>HISTORICAL SNAPSHOT, not real-time.</b> Data synchronised from the local backend at <b>{esc(snap_taken)}</b>
(latest successful sync). Values are copied from the dashboard's own API responses at that moment; anything labelled
"live" was live then and is frozen now. Paper trading and historical simulation only: no live orders, no exchange
credentials, no leverage.</div>
<nav>{nav}</nav>
<p class=muted>Source files: {src}</p>
{body}
</main></body></html>"""


# -- sections -------------------------------------------------------------------------------------
def s_overview(s: Snap) -> str:
    h, o = s.get("health") or {}, s.get("overview") or {}
    run = o.get("latest_historical_run") or {}
    out = ["<h2>Backend status at snapshot time</h2>", kv(h, ["ok", "version", "mode", "snapshot_taken"])]
    out += ["<h2>Global overview</h2>", kv({k: o.get(k) for k in ("mode", "runs", "total_evaluated_queries",
            "total_opportunities_latest", "active_strategies", "jobs_running", "emergency_stop")})]
    out += ["<h3>Paper trading</h3>", kv(o.get("paper_trading"))]
    out += ["<h3>Simulated portfolio (latest historical backtest)</h3>", kv(o.get("simulated_portfolio"))]
    out += ["<h3>Latest historical run</h3>", kv({k: run.get(k) for k in ("run_id", "created_at_utc", "kind", "strategy", "note", "test_unsealed")}),
            kv(run.get("headline"))]
    out += ["<h3>Market scanner</h3>", kv(o.get("scanner"))]
    out += ["<h2>Engine status</h2>", table(o.get("engines"), [("id", "id"), ("name", "engine"), ("status", "status")])]
    return "".join(out)


def s_memory(s: Snap) -> str:
    ds = (s.get("data_datasets") or {}).get("manifest") or {}
    out = ["<h2>Dataset</h2>", kv({k: ds.get(k) for k in ("kind", "source", "interval", "fetched_at_utc")}),
           kv({"requested_start": ts(ds.get("requested_start_ms")), "requested_end": ts(ds.get("requested_end_ms"))}),
           "<p class=muted>MEMORY is a nearest-neighbour pattern memory over historical 5-minute bars. Each asset below shows "
           "the latest stored query and its neighbours, as the Memory tab does. exp_ret is shown in basis points.</p>"]
    for n in s.names("memory_snapshot_asset_*"):
        m = s.get(n) or {}
        q, st = m.get("query") or {}, m.get("stats") or {}
        out.append(f"<h2>{esc(q.get('asset'))} <span class=tag>{esc(m.get('kind'))}</span></h2>")
        out.append(kv({"query bar time": ts(q.get("ts")), "class": st.get("cls"), "direction": st.get("direction"),
                       "p_up": st.get("p_up"), "expected return (bp)": bp(st.get("exp_ret")), "neighbours": st.get("n"),
                       "effective n": st.get("n_eff"), "effective n (clustered)": st.get("n_eff_cluster"),
                       "mean distance": st.get("mean_dist"), "memory bank size": m.get("bank_size")}))
        out.append("<h3>Thresholds</h3>" + kv(m.get("thresholds")))
        nb = [{**r, "when": ts(r.get("ts")), "fwd_bp": bp(r.get("forward_return"))} for r in (m.get("neighbours") or [])[:15]]
        out.append("<h3>Closest 15 neighbours</h3>" + table(nb, [("asset", "asset"), ("when", "bar time"), ("distance", "distance"),
                                                                 ("weight", "weight"), ("fwd_bp", "forward return (bp)")]))
    return "".join(out)


def s_radar(s: Snap) -> str:
    r, sc = s.get("radar") or {}, s.get("scanner") or {}
    out = ["<h2>RADAR · live multi-asset scan, frozen at snapshot time</h2>",
           kv({"kind": r.get("kind"), "completed bar": ts((r.get("bar_ts") or 0) + 300000) if r.get("bar_ts") else None,
               "computed": ts(r.get("computed_ms")), "tradeable assets": r.get("tradeable"),
               "assets with measured costs": r.get("measured_cost_assets"), "note": r.get("note")}),
           table(r.get("rows"), [("asset", "asset"), ("price", "price"), ("change_30m_pct", "30m %"), ("change_24h_pct", "24h %"),
                                 ("spread_bps", "spread bp"), ("round_trip_bps", "round trip bp"), ("cost_source", "cost source"),
                                 ("depth_10bp_usd", "depth ±10bp $"), ("funding_rate", "funding"), ("basis_bps", "basis bp"),
                                 ("activity", "activity"), ("activity_driver", "driver"), ("memory_class", "MEMORY"),
                                 ("expected_ret_bps", "exp. return bp"), ("expected_ret_source", "source")]),
           "<h2>Market scanner · stored historical dataset</h2>",
           kv({"kind": sc.get("kind"), "as of": ts(sc.get("as_of_ts")), "round trip cost (bp)": sc.get("round_trip_cost_bps"),
               "note": sc.get("liquidity_note")}),
           table(sc.get("rows"), [("rank", "rank"), ("asset", "asset"), ("price", "price"), ("change_24h_pct", "24h %"),
                                  ("volatility_24h_pct", "vol 24h %"), ("memory_class", "MEMORY"), ("memory_exp_ret_bps", "exp. return bp"),
                                  ("edge_after_costs_bps", "edge after costs bp")])]
    return "".join(out)


def s_intelligence(s: Snap) -> str:
    e = s.get("engines") or {}
    out = ["<h2>Engines · honest implementation status</h2>",
           table(e.get("engines"), [("name", "engine"), ("status", "status"), ("role", "role"), ("implemented", "implemented"), ("missing", "missing")]),
           "<h3>Data flow</h3>", table(e.get("edges"), [("source", "from"), ("target", "to")])]
    runs = (s.get("backtests") or {}).get("runs") or []
    if runs:
        rid = runs[0]["run_id"]
        d = (s.get(f"backtests_{rid}_decisions_split_val_limit_80") or {}).get("decisions") or []
        tally = Counter((x.get("status"), x.get("reasons") or "", x.get("source")) for x in d)
        out += [f"<h2>Decisions · latest run {esc(rid)} (validation split, first {len(d)} stored)</h2>",
                table([{"status": a, "reasons": b, "source": c, "count": n} for (a, b, c), n in tally.most_common()]),
                table([{**x, "when": ts(x.get("ts")), "exp_bp": bp(x.get("exp_ret"))} for x in d[:40]],
                      [("when", "bar time"), ("asset", "asset"), ("status", "status"), ("reasons", "reasons"), ("source", "source"),
                       ("direction", "dir"), ("exp_bp", "exp. return bp")])]
    ev = (s.get("events_after_0") or {}).get("events") or []
    out += [f"<h2>System events (latest {len(ev)}, newest first)</h2>",
            table([{**x, "when": ts(x.get("ts"))} for x in reversed(ev)],
                  [("when", "time"), ("engine", "engine"), ("kind", "kind"), ("message", "message")])]
    return "".join(out)


def s_backtest(s: Snap) -> str:
    runs = (s.get("backtests") or {}).get("runs") or []
    rows = [{"run_id": r["run_id"], "created": r.get("created_at_utc"), "kind": r.get("kind"), "strategy": r.get("strategy"),
             "note": r.get("note"), **{k: (r.get("headline") or {}).get(k) for k in
             ("primary_split", "trades", "net_pnl", "return_pct", "win_rate_pct", "max_drawdown_pct", "profit_factor",
              "opportunities", "rejected")}, "test_unsealed": r.get("test_unsealed")} for r in runs]
    out = ["<h2>All stored backtest runs (headline = primary split)</h2>",
           "<p class=muted>test_unsealed = False means the run never evaluated its final test split. "
           "Each run's own cost settings are listed below it.</p>", table(rows)]
    for r in runs:
        full = s.get(f"backtests_{r['run_id']}") or {}
        out.append(f"<h2>Run {esc(r['run_id'])} · {esc(r.get('strategy'))} <span class=tag>{esc(r.get('kind'))}</span></h2>")
        dat = full.get("data") or {}
        out.append(kv({"note": full.get("note"), "data": f"{dat.get('source')} · {dat.get('bars')} bars · {ts(dat.get('start_ts'))} → {ts(dat.get('end_ts'))}",
                       "data fingerprint": dat.get("fingerprint"), "leakage audit": full.get("leakage_audit"),
                       "costs (bp)": {k: (full.get("config") or {}).get("execution", {}).get(k)
                                      for k in ("fee_bps", "half_spread_bps", "slippage_bps", "cost_model")},
                       "config hash": full.get("config_hash")}))
        rows = []
        for split, res in (full.get("results") or {}).items():
            m = res.get("metrics") or {}
            rows.append({"split": split, **{k: m.get(k) for k in ("total_trades", "net_pnl", "return_pct", "max_drawdown_pct",
                        "sharpe_annualized", "win_rate_pct", "profit_factor")}})
        out.append(table(rows))
    return "".join(out)


def s_lab(s: Snap) -> str:
    st = s.get("strategies") or {}
    out = ["<h2>Built-in strategies</h2>", table([{"strategy": k, "description": v} for k, v in (st.get("builtin") or {}).items()]),
           "<h2>Saved strategies</h2>",
           table([{**x, "saved": ts(x.get("saved_at"))} for x in st.get("saved") or []],
                 [("name", "name"), ("description", "description"), ("source", "source"), ("overrides", "overrides"), ("saved", "saved")]),
           "<h2>Default settings</h2>"]
    for k, v in (st.get("defaults") or {}).items():
        out += [f"<h3>[{esc(k)}]</h3>", kv(v)]
    return "".join(out)


def s_research(s: Snap) -> str:
    out = ["<p class=muted>Pre-registered studies shown in the Research tab. Selection used the development split only; "
           "validation was touched once; none of these four studies evaluated the final test split. 'Best on validation' rows "
           "are biased and shown for "
           "reference only. Metric: excess return over the cross-sectional market move.</p>"]
    for sid in ("007", "004", "003", "002"):
        d = s.get(f"studies_{sid}")
        if not d:
            continue
        title = (d.get("protocol") or "").splitlines()[0].lstrip("# ").strip()
        out.append(f"<h2>{esc(title or 'Study ' + sid)}</h2>")
        out.append(kv({"status": d.get("status"), "metric": d.get("metric"), "configurations": d.get("configs"),
                       "dev/val t correlation": d.get("dev_val_t_correlation")}))
        if d.get("part_a"):
            rows = [{"hypothesis": k, "n": (v.get("excess") or {}).get("n"), "excess mean bp": (v.get("excess") or {}).get("mean_bps"),
                     "t": (v.get("excess") or {}).get("t"), "p one-sided": v.get("p_one_sided"), "pass": v.get("pass")}
                    for k, v in d["part_a"].items()]
            out.append("<h3>Pre-registered hypotheses</h3>" + table(rows))
        for key in ("selection", "validation"):
            if d.get(key):
                out.append(f"<h3>{esc(key)}</h3>" + kv(d[key]))
        out.append("<h3>Top 10 configurations by development t</h3>" + table((d.get("top_by_dev") or [])[:10],
                   [("label", "configuration"), ("H", "H"), ("dev_n", "dev n"), ("dev_mean_bps", "dev mean bp"), ("dev_t", "dev t"),
                    ("val_n", "val n"), ("val_mean_bps", "val mean bp"), ("val_t", "val t")]))
        if d.get("best_on_validation_for_reference"):
            out.append("<h3>Best on validation (BIASED, reference only)</h3>" + kv(d["best_on_validation_for_reference"]))
    out.append("<h2>All study protocols and results (source repository)</h2><p class=muted>Later studies are reported only "
               "in these files; the dashboard's Research tab shows the four above.</p><ul>")
    for proto in sorted(REPORTS.glob("study_*_protocol.md")):
        n = proto.name.split("_")[1]
        res = REPORTS / f"study_{n}_results.md"
        out.append(f'<li>Study {n}: <a href="{REPO}/blob/main/reports/{proto.name}">protocol</a>'
                   + (f' · <a href="{REPO}/blob/main/reports/{res.name}">results</a>' if res.exists() else " · no results yet") + "</li>")
    out.append(f'<li>EVOLVE: <a href="{REPO}/blob/main/reports/evolve_protocol.md">protocol</a> · '
               f'<a href="{REPO}/blob/main/reports/evolve_cycle1_results.md">cycle 1 results</a></li></ul>')
    return "".join(out)


def s_evolve(s: Snap) -> str:
    ev = s.get("evolve") or {}
    out = ["<h2>EVOLVE · governed strategy search</h2>",
           kv({"protocol": ev.get("protocol"), "validation looks used": ev.get("validation_looks"),
               "next screen alpha": ev.get("next_alpha"), "next forward z": ev.get("next_z")}),
           "<h3>Gates</h3>", kv(ev.get("gates")), "<h3>Cycles</h3>",
           table(ev.get("cycles"), [("cycle", "cycle"), ("name", "name"), ("registered_utc", "registered"), ("n_configs", "configs"),
                                    ("stage", "stage"), ("verdict", "verdict"), ("deployable", "deployable")])]
    for n in s.names("evolve_analyze_*"):
        a = s.get(n) or {}
        rows = []
        for split, v in (a.get("splits") or {}).items():
            rows.append({"split": split, "trades": v.get("trades"), "rejections": v.get("rejections"),
                         "findings": "; ".join(str(f.get("title", f)) if isinstance(f, dict) else str(f) for f in v.get("findings") or [])})
        out.append(f"<h3>Analysis · {esc(a.get('subject'))} <span class=tag>{esc(a.get('kind'))}</span> {esc(a.get('strategy'))}</h3>" + table(rows))
    return "".join(out)


def s_agents(s: Snap) -> str:
    a = s.get("agents") or {}
    out = [f"<h2>Rule-based agents · generated {ts(a.get('generated_ms'))} · overall {esc(a.get('level'))}</h2>",
           "<p class=muted>Read-only watchers. They never trade or change settings.</p>"]
    for ag in a.get("agents") or []:
        out.append(f"<h3>{esc(ag.get('name'))} · {esc(ag.get('level'))}</h3>")
        out.append(table(ag.get("findings"), [("level", "level"), ("title", "finding"), ("detail", "detail")]))
    out.append("<h2>AI-written drafts (suggestions, not results; nothing on the decision path reads them)</h2>")
    for d in a.get("drafts") or []:
        body = s.get(f"agents_drafts_{d['name']}") or {}
        out.append(f"<h3>{esc(d.get('title') or d['name'])} <span class=muted>({ts(d.get('modified_ms'))})</span></h3>"
                   f"<pre>{esc(body.get('markdown', ''))}</pre>")
    return "".join(out)


def why_no_trades(led: dict, tally: Counter) -> str:
    """States the reason only when the snapshot itself shows it: no trades and every listed decision rejected
    for the same reason."""
    if led.get("n_trades") or len(tally) != 1:
        return ""
    (status, reason, _), n = next(iter(tally.items()))
    if status != "REJECTED":
        return ""
    return (f"<p class=muted>No trades so far: all {n} listed decisions were rejected with reason <code>{esc(reason)}</code>"
            + (" (the calibrated expected return was below the round-trip trading cost)." if reason == "edge_below_costs" else ".")
            + "</p>")


def s_paper(s: Snap) -> str:
    p = s.get("paper_decisions_150") or {}
    r, led = p.get("runner") or {}, p.get("ledger") or {}
    curve = led.get("equity_curve") or []
    dec = led.get("decisions") or []
    tally = Counter((x.get("status"), x.get("reasons") or "", x.get("source")) for x in dec)
    out = ["<h2>Paper trading · live public data, simulated fills (state at snapshot time)</h2>",
           kv({"loop state": r.get("state"), "phase": r.get("phase"), "strategy": led.get("strategy"),
               "trading since": ts(led.get("started_at_ms")), "newest bar": ts(led.get("last_bar_ts")),
               "starting capital": led.get("starting_capital"), "equity": led.get("equity"), "cash": led.get("cash"),
               "closed trades": led.get("n_trades"), "net P&L": led.get("net_pnl"), "open positions": len(led.get("open_positions") or []),
               "emergency stop": led.get("emergency_stop"), "halted": led.get("halted_reason"),
               "calibrator slope": (led.get("calibrator") or {}).get("slope"),
               "calibrator labelled signals": (led.get("calibrator") or {}).get("n"),
               "equity curve points": len(curve),
               "equity first / last": f"{curve[0][1]:,.2f} / {curve[-1][1]:,.2f}" if curve else None}),
           why_no_trades(led, tally),
           f"<h3>Closed trades ({len(led.get('trades') or [])})</h3>", table(led.get("trades")),
           f"<h3>Rejected and accepted opportunities: latest {len(dec)} decisions, tallied</h3>",
           table([{"status": a, "reasons": b, "source": c, "count": n} for (a, b, c), n in tally.most_common()]),
           "<h3>Latest 60 decisions</h3>",
           table([{**x, "when": ts(x.get("ts")), "exp_bp": bp(x.get("exp_ret"))} for x in dec[:60]],
                 [("when", "bar time"), ("asset", "asset"), ("status", "status"), ("reasons", "reasons"), ("source", "source"),
                  ("direction", "dir"), ("exp_bp", "exp. return bp")])]
    lq = s.get("liquidity_hours_24") or {}
    out += ["<h2>Liquidity monitor · last 24 h before the snapshot</h2>",
            table(lq.get("summary"), [("asset", "asset"), ("snapshots", "snapshots"), ("spread_bps_median", "spread bp median"),
                                      ("spread_bps_p90", "spread bp p90"), ("depth_10bp_usd_median", "depth ±10bp $ median"),
                                      ("assumed_cost_per_side_bps", "assumed cost/side bp")]),
            "<h3>Study 005 collection progress (no cost statistics before the window closes)</h3>",
            kv({k: (lq.get("study005") or {}).get(k) for k in ("complete", "days_elapsed", "underpowered", "snapshots_per_asset")}
               | {"window started": ts((lq.get("study005") or {}).get("start_ts")),
                  "earliest end": ts((lq.get("study005") or {}).get("earliest_end_ts"))})]
    return "".join(out)


def s_risk(s: Snap) -> str:
    r = s.get("risk") or {}
    return "".join(["<h2>GUARDIAN risk limits (vetoes are final)</h2>", kv(r.get("risk")),
                    "<h3>Execution sizing</h3>", kv(r.get("execution")), "<h3>Overrides</h3>", kv(r.get("overrides")),
                    "<h3>Status</h3>", kv({k: r.get(k) for k in ("paper_trading", "leverage", "live_trading")})])


RENDER = {"overview": s_overview, "memory": s_memory, "radar": s_radar, "intelligence": s_intelligence,
          "backtest": s_backtest, "strategy-lab": s_lab, "research": s_research, "evolve": s_evolve,
          "agents": s_agents, "paper": s_paper, "risk": s_risk}


def index(snap: Snap, taken: str) -> str:
    files = sorted(p.name for p in snap.dir.glob("*.json"))
    secs = "".join(f'<li><a href="{p}.html">{esc(label)}</a></li>' for p, label, _ in SECTIONS)
    raw = "".join(f'<li><a href="../snapshot/{esc(f)}">{esc(f)}</a></li>' for f in files)
    body = (f"<h2>Dashboard sections (JavaScript-free)</h2><ol>{secs}</ol>"
            "<h2>How to read this</h2><ul><li><b>Historical backtest</b> = simulated on stored past candles.</li>"
            "<li><b>Paper</b> = live public market data with simulated fills; no order is ever sent.</li>"
            "<li><b>Live public data</b> = was live at the snapshot time; frozen in this copy.</li>"
            "<li><b>Synthetic</b> = labelled test fixture (none in the headline results).</li></ul>"
            f"<h2>Raw snapshot data ({len(files)} JSON files)</h2><ul>{raw}</ul>")
    return page(taken, "", "Review index", ["health"], body)


def main() -> int:
    out = Path(sys.argv[1])
    snap = Snap(out)
    health = snap.get("health") or {}
    taken = health.get("snapshot_taken")
    if not taken:
        print("snapshot/health.json has no snapshot_taken; run export_snapshot.py first", file=sys.stderr)
        return 1
    dest = out / "review"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_text(index(snap, taken), encoding="utf-8")
    for p, label, files in SECTIONS:
        (dest / f"{p}.html").write_text(page(taken, p, label, files, RENDER[p](snap)), encoding="utf-8")
    print(f"review pages: {len(SECTIONS) + 1} written to {dest} (snapshot {taken})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
