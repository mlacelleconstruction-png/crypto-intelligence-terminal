"""Descriptive metrics for the external audit, from saved backtest runs and the paper ledger.
Reads only: runs/*/summary.json, runs/*/trades.csv, the stored candles, state/paper/ledger.json.
Writes only: reports/external_audit/. Test splits are never loaded (they were never run)."""
import json, glob, os, sys, math, datetime as D
import numpy as np, pandas as pd

ROOT = sys.argv[1]
OUT = os.path.join(ROOT, "reports", "external_audit")
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, os.path.join(ROOT, "backend"))
os.chdir(os.path.join(ROOT, "backend"))
from cit.config import config_for_replay
from cit.data.store import load_panel

def iso(ms): return D.datetime.fromtimestamp(ms / 1000, D.timezone.utc).strftime("%Y-%m-%d %H:%M")

panels = {}
rows, all_trades = [], []
for sp in sorted(glob.glob(os.path.join(ROOT, "runs", "*", "summary.json"))):
    run = os.path.basename(os.path.dirname(sp))
    s = json.load(open(sp))
    tp = os.path.join(os.path.dirname(sp), "trades.csv")
    tr = pd.read_csv(tp) if os.path.exists(tp) and os.path.getsize(tp) > 5 else pd.DataFrame()
    cfg = config_for_replay(s["config"])
    # MFE/MAE from candles, only if the stored data still matches the run's fingerprint
    mfe_ok = False
    try:
        key = (cfg.data.source, getattr(cfg.data, "dataset", None), cfg.data.start_date, cfg.data.end_date)
        if key not in panels:
            panels[key] = load_panel(cfg)
        pn = panels[key]
        mfe_ok = pn.fingerprint() == s["data"]["fingerprint"]
    except Exception as e:  # noqa
        pn = None
    if len(tr):
        tr["run_id"] = run
        tr["strategy"] = s["config"]["strategy"]["name"]
        tr["mfe_bps"] = np.nan; tr["mae_bps"] = np.nan
        if mfe_ok:
            idx = {int(t): i for i, t in enumerate(pn.ts)}
            A = {a: i for i, a in enumerate(pn.assets)}
            for j, r in tr.iterrows():
                i0, i1, a = idx.get(int(r.entry_ts)), idx.get(int(r.exit_ts)), A[r.asset]
                if i0 is None or i1 is None:
                    continue
                hi = np.nanmax(pn.high[i0:i1 + 1, a]); lo = np.nanmin(pn.low[i0:i1 + 1, a])
                d = r.direction
                fav = (hi / r.entry_px - 1) if d == 1 else (1 - lo / r.entry_px)
                adv = (lo / r.entry_px - 1) if d == 1 else (1 - hi / r.entry_px)
                tr.at[j, "mfe_bps"] = fav * 1e4; tr.at[j, "mae_bps"] = adv * 1e4
        tr["gross_bps"] = tr.gross_pnl / tr.notional * 1e4
        tr["net_bps"] = tr.net_pnl / tr.notional * 1e4
        all_trades.append(tr)
    for split, res in s["results"].items():
        m = res["metrics"]
        t = tr[tr.split == split] if len(tr) and "split" in tr else pd.DataFrame()
        wins, losses = (t[t.net_pnl > 0], t[t.net_pnl <= 0]) if len(t) else (t, t)
        mf = t.mfe_bps.dropna() if len(t) else pd.Series(dtype=float)
        pos = t[(t.mfe_bps > 0)] if len(t) else t
        rows.append({
            "run_id": run, "note": s.get("note"), "strategy": s["config"]["strategy"]["name"],
            "dataset": s["config"]["data"].get("dataset") or "80-day", "split": split,
            "period": f"{iso(s['data']['start_ts'])} → {iso(s['data']['end_ts'])} (whole dataset)",
            "start_balance": m["starting_balance"], "end_balance": m["ending_balance"],
            "gross_pnl": m["gross_pnl_before_costs"], "net_pnl": m["net_pnl"],
            "fees": m["total_fees"], "spread_slippage": m["total_spread_slippage"],
            "trades": m["total_trades"], "win_rate_pct": m["win_rate_pct"], "profit_factor": m["profit_factor"],
            "avg_win": float(wins.net_pnl.mean()) if len(wins) else None,
            "avg_loss": float(losses.net_pnl.mean()) if len(losses) else None,
            "avg_hold_min": m["avg_trade_minutes"], "max_dd_pct": m["max_drawdown_pct"],
            "avg_gross_bps": float(t.gross_bps.mean()) if len(t) else None,
            "avg_net_bps": float(t.net_bps.mean()) if len(t) else None,
            "avg_mfe_bps": float(mf.mean()) if len(mf) else None,
            "avg_mae_bps": float(t.mae_bps.dropna().mean()) if len(mf) else None,
            "capture_pct": float(pos.gross_bps.sum() / pos.mfe_bps.sum() * 100) if len(pos) and pos.mfe_bps.sum() > 0 else None,
            "giveback_bps": float((pos.mfe_bps - pos.gross_bps).mean()) if len(pos) else None,
            "exit_reasons": m.get("exit_reasons"), "rejection_reasons": m.get("rejection_reasons"),
            "mfe_available": bool(mfe_ok),
            "buy_hold_return_pct": res.get("baselines", {}).get("buy_and_hold_equal_weight", {}).get("return_pct"),
            "random_timing_percentile": res.get("baselines", {}).get("random_timing", {}).get("strategy_percentile"),
            "test_unsealed": s.get("test_unsealed"),
        })

perf = pd.DataFrame(rows)
perf.to_csv(os.path.join(OUT, "backtest_performance.csv"), index=False)
trades = pd.concat(all_trades, ignore_index=True)
trades.to_csv(os.path.join(OUT, "backtest_trades_all_runs.csv"), index=False)

# per-asset and per-strategy (all runs, all splits pooled; descriptive)
by_asset = trades.groupby(["strategy", "asset"]).agg(trades=("net_pnl", "size"), net_pnl=("net_pnl", "sum"),
            gross_pnl=("gross_pnl", "sum"), win_rate=("net_pnl", lambda x: (x > 0).mean() * 100),
            avg_net_bps=("net_bps", "mean"), avg_gross_bps=("gross_bps", "mean")).reset_index()
by_asset.to_csv(os.path.join(OUT, "backtest_by_strategy_asset.csv"), index=False)
by_strat = trades.groupby("strategy").agg(trades=("net_pnl", "size"), net_pnl=("net_pnl", "sum"),
            gross_pnl=("gross_pnl", "sum"), win_rate=("net_pnl", lambda x: (x > 0).mean() * 100),
            avg_net_bps=("net_bps", "mean"), avg_gross_bps=("gross_bps", "mean"),
            avg_mfe_bps=("mfe_bps", "mean"), avg_hold_bars=("bars_held", "mean")).reset_index()
by_strat.to_csv(os.path.join(OUT, "backtest_by_strategy.csv"), index=False)
exits = trades.groupby(["strategy", "exit_reason"]).size().rename("trades").reset_index()
exits.to_csv(os.path.join(OUT, "backtest_exit_reasons.csv"), index=False)

# paper ledger
L = json.load(open(os.path.join(ROOT, "state", "paper", "ledger.json")))
dec = pd.DataFrame(L["decisions"])
dec.insert(1, "time_utc", dec.ts.map(iso))
dec.to_csv(os.path.join(OUT, "paper_decisions.csv"), index=False)
pd.DataFrame(L["trades"]).to_csv(os.path.join(OUT, "paper_trades.csv"), index=False)
paper = {"strategy": L["strategy"], "config_hash": L["config_hash"], "started_utc": iso(L["started_at_ms"]),
         "last_bar_utc": iso(L["last_bar_ts"]), "starting_capital": L["starting_capital"], "equity": L["equity"],
         "cash": L["cash"], "trades": len(L["trades"]), "open_positions": len(L["open_positions"]),
         "decisions": len(dec), "decision_outcomes": dec.groupby(["status", "reasons"]).size().to_dict(),
         "score_bps_max": float(dec.score.max() * 1e4), "score_bps_median": float(dec.score.median() * 1e4),
         "score_bps_p99": float(dec.score.quantile(.99) * 1e4), "halted_reason": L["halted_reason"]}
paper["decision_outcomes"] = {f"{k[0]}:{k[1]}": int(v) for k, v in paper["decision_outcomes"].items()}
json.dump(paper, open(os.path.join(OUT, "paper_summary.json"), "w"), indent=2)
print(json.dumps(paper, indent=2))
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
print(perf.drop(columns=["note", "period", "exit_reasons", "rejection_reasons"]).round(2).to_string())
print(by_strat.round(2).to_string())
print(exits.to_string())
