"""PAPER trading on live public candles. No orders ever leave this process.

The trader is an incremental driver of `backtest.engine.PortfolioSim`, so paper fills, exits,
costs and GUARDIAN checks are exactly the backtest's rules:
  * decisions only at the close of the NEWEST completed bar, and only if the feed is fresh;
  * bars missed while offline are replayed for fills/exits but never get new decisions
    (we could not have acted on them in real time);
  * approved orders fill at the next bar's open with the configured spread/slippage/fees;
  * the risk overrides file (emergency stop etc.) is re-read every bar, and Guardian has the
    final word on every candidate.
The ledger is persisted by timestamp in state/paper/ledger.json and is labelled kind=PAPER,
separate from historical backtests in runs/.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from .. import db, events
from ..backtest.engine import PortfolioSim
from ..calibration import Calibrator, training_rows
from ..config import ROOT, Config, deep_merge, load_config
from ..data.sources import INTERVAL_MS
from ..data.store import Panel, build_panel
from ..engines.memory import MemoryEngine
from ..features import build_features
from ..strategies import memory_match, momentum_30m, momentum_engine

KIND_PAPER = "PAPER"
STATE_DIR = ROOT / "state"
MAX_DECISIONS = 3000

KlineFetcher = Callable[[str, int, int], pd.DataFrame]       # (symbol, start_ms, now_ms) -> candles


PAPER_SECTIONS = ("strategy", "memory", "momentum")      # what a saved strategy may change in paper trading
LIVE_STRATEGIES = ("memory_match", "momentum_30m", "momentum_engine", "rules")


def trader_overrides(selection: dict | None) -> tuple[dict, list[str] | None]:
    """Config overrides + traded assets for the paper trader from a saved strategy selection.

    Only signal settings carry over. Costs, sizing, risk limits and data settings always come from the
    configured TOML + risk overrides: a strategy saved from a backtest form with, say, zero fees must
    not paper-trade with zero fees."""
    if not selection or not selection.get("overrides"):
        return {}, None
    ov = selection["overrides"]
    out = {k: ov[k] for k in PAPER_SECTIONS if k in ov}
    name = (ov.get("strategy") or {}).get("name")
    if name:
        if name not in LIVE_STRATEGIES:
            raise ValueError(f"strategy {name!r} cannot run in the paper loop")
        out["live"] = {"strategy": name}
    assets = (ov.get("data") or {}).get("assets") or None
    return out, assets


def load_selection(state_dir: Path | None = None) -> dict | None:
    p = (state_dir or STATE_DIR) / "paper" / "selection.json"
    return json.loads(p.read_text()) if p.exists() else None


def _risk_overrides(state_dir: Path) -> dict:
    p = state_dir / "risk_overrides.json"
    return json.loads(p.read_text()) if p.exists() else {}


class PaperTrader:
    def __init__(self, cfg: Config, fetch: KlineFetcher, now_ms: Callable[[], int] | None = None,
                 state_dir: Path | None = None, base_overrides: dict | None = None,
                 trade_assets: list[str] | None = None, selection: dict | None = None, radar_memory: bool = False,
                 candle_store: Path | None = None, funding_get: Callable | None = None):
        self.base_overrides = base_overrides or {}
        self.candle_store = candle_store          # SQLite market.db: persist every completed candle fetched
        # The panel always holds every configured asset (RADAR, MEMORY); a rule strategy may trade a subset.
        self.trade_assets = list(trade_assets) if trade_assets else list(cfg.data.assets)
        unknown = set(self.trade_assets) - set(cfg.data.assets)
        if unknown:
            raise ValueError(f"trade assets {sorted(unknown)} are not in the configured assets")
        self.selection = selection or {"strategy_id": None, "name": cfg.live.strategy}
        self._exits: list[int] = []               # rule-exit signals at the bar being decided
        self.radar_memory = radar_memory           # keep MEMORY current for RADAR even if the strategy ignores it
        self.cfg = cfg
        self.fetch = fetch
        self.now_ms = now_ms or (lambda: int(time.time() * 1000))
        self.state_dir = state_dir or STATE_DIR
        self.paper_dir = self.state_dir / "paper"
        self.paper_dir.mkdir(parents=True, exist_ok=True)
        self.step_ms = INTERVAL_MS[cfg.data.interval]
        self.symbols = {a: f"{a}{cfg.data.quote}" for a in cfg.data.assets}
        self.frames: dict[str, pd.DataFrame] = {}
        self.sim = PortfolioSim(cfg, len(cfg.data.assets), cfg.data.assets)
        self.panel: Panel | None = None
        self.last_bar_ts: int | None = None
        self.mem_cache = pd.DataFrame()
        self.mem_latest: dict[str, dict] = {}      # RADAR's read-only view of MEMORY at the newest bar
        self.calibrator: Calibrator | None = None
        self.cal_fit_ts: int | None = None
        self.equity_curve: list[list] = []
        self.status: dict = {"state": "starting"}
        self.started_at = self.now_ms()
        # Study 016: a second, separate PAPER book (own sim, GUARDIAN and ledger). Off unless [funding_pair] enabled.
        self.book = None
        self.book_status: dict | None = None
        self.book_errors = 0
        if cfg.funding_pair.enabled:
            from .feeds import public_get
            from .funding_pair import FundingPairBook
            self.book = FundingPairBook(cfg, self.paper_dir, get=funding_get or public_get, now_ms=self.now_ms)

    # ------------------------------------------------------------------ data
    def _refresh_config(self) -> None:
        """Re-read risk overrides (emergency stop, limits) so dashboard changes apply next bar."""
        cfg = load_config(overrides=deep_merge(self.base_overrides, {"risk": _risk_overrides(self.state_dir)}))
        self.cfg = cfg
        self.sim.cfg = cfg
        self.sim.guardian.risk = cfg.risk

    def _pull(self) -> None:
        now = self.now_ms()
        keep_from = now - self.cfg.live.max_history_days * 86_400_000
        for a, sym in self.symbols.items():
            old = self.frames.get(a)
            start = (int(old["ts"].iloc[-1]) + self.step_ms) if old is not None and len(old) else \
                now - self.cfg.live.bootstrap_days * 86_400_000
            new = self.fetch(sym, start, now)
            if self.candle_store is not None and new is not None and len(new):
                try:
                    db.upsert_candles(self.candle_store, "binance_spot_live", self.cfg.data.interval, a, new)
                except Exception:                    # storage must never stop trading or collection
                    pass
            df = pd.concat([old, new]) if old is not None else new
            df = df.drop_duplicates("ts").sort_values("ts")
            self.frames[a] = df[df["ts"] >= keep_from].reset_index(drop=True)

    def _rebuild_panel(self) -> Panel:
        old = self.panel
        state = self.sim.to_state(old) if old is not None else None
        panel = build_panel(self.frames, self.step_ms, KIND_PAPER, "binance_spot_live",
                            self.cfg.data.stale_after_minutes, self.now_ms())
        if state is not None:
            self.sim.load_state(state, panel)       # bar indices shift as the window rolls
        self.panel = panel
        return panel

    # ------------------------------------------------------------------ signals
    def _memory_signals(self, panel: Panel, t: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        cfg = self.cfg
        fs = build_features(panel, cfg.memory)
        key = fs.asset.astype(np.int64) * (1 << 50) + panel.ts[fs.t]
        cached = set(self.mem_cache["key"]) if len(self.mem_cache) else set()
        todo = np.nonzero(~np.isin(key, list(cached)) & (fs.t <= t))[0]
        if len(todo):
            eng = MemoryEngine(fs, cfg.memory)
            new = eng.evaluate(todo)
            if len(new):
                new = new.assign(key=key[new["fs_index"].to_numpy()], ts=panel.ts[new["t"].to_numpy()])
                keep = ["key", "ts", "asset", "cls", "direction", "p_up", "exp_ret", "dir_score", "mean_dist", "n_eff"]
                self.mem_cache = pd.concat([self.mem_cache, new[[c for c in keep if c in new]]], ignore_index=True)
        if not len(self.mem_cache):
            return pd.DataFrame(), pd.DataFrame()
        # labels as known now, aligned to cache rows
        pos = pd.Series(np.arange(len(fs)), index=key)
        m = self.mem_cache[self.mem_cache["key"].isin(pos.index)].reset_index(drop=True)
        fi = pos.loc[m["key"]].to_numpy()
        y = fs.y[fi]
        eligible = fs.label_ready[fi] + cfg.memory.embargo_bars
        cur = m[m["ts"] == panel.ts[t]].copy()
        if not len(cur):
            return pd.DataFrame(), pd.DataFrame()
        cur["t"] = t
        if cfg.memory.calibration == "walk_forward":
            refit = self.calibrator is None or self.cal_fit_ts is None or \
                (panel.ts[t] - self.cal_fit_ts) >= cfg.memory.rebuild_every_bars * self.step_ms
            if refit:
                tr = training_rows(eligible, y, t)
                if len(tr) >= cfg.memory.calibration_min_samples:
                    assert eligible[tr].max() <= t, "calibration would use an unknown label"
                    self.calibrator = Calibrator(m["p_up"].to_numpy()[tr], m["exp_ret"].to_numpy()[tr], y[tr])
                    self.cal_fit_ts = int(panel.ts[t])
            if self.calibrator is not None:
                cur["p_up_cal"], cur["exp_ret_cal"] = self.calibrator.apply(cur["p_up"].to_numpy(), cur["exp_ret"].to_numpy())
            else:
                cur["p_up_cal"] = cur["exp_ret_cal"] = np.nan
            # remember the calibrated value as known at this bar (rule strategies read it later)
            cal = pd.Series(cur["exp_ret_cal"].to_numpy(), index=cur["key"].to_numpy())
            if "exp_ret_cal" not in self.mem_cache:
                self.mem_cache["exp_ret_cal"] = np.nan
            hit = self.mem_cache["key"].isin(cal.index)
            self.mem_cache.loc[hit, "exp_ret_cal"] = cal.loc[self.mem_cache.loc[hit, "key"]].to_numpy()
        self.mem_latest = {panel.assets[int(r["asset"])]: {k: r.get(k) for k in ("cls", "direction", "exp_ret", "exp_ret_cal")}
                           for r in cur.to_dict("records")}
        return memory_match(cur, cfg)

    def _rules_signals(self, panel: Panel, t: int) -> tuple[list[dict], pd.DataFrame]:
        """Rule strategy on the TRADED assets only, so the walk-forward estimate pools exactly the
        assets its backtest pooled. MEMORY (if the rule uses it) comes from the full live bank."""
        from ..rules import exit_mask, needs, parse_spec, rules_strategy
        spec = parse_spec(self.cfg.strategy.rules)
        mem = None
        if "memory" in needs(spec):
            self._memory_signals(panel, t)                       # updates the cache incl. calibration at t
            mc = self.mem_cache
            if len(mc):
                pos = pd.Series(np.arange(len(panel.ts)), index=panel.ts)
                mc = mc[mc["ts"].isin(pos.index)]
                full_names = [panel.assets[int(a)] for a in mc["asset"]]
                keep = np.isin(full_names, self.trade_assets)
                mem = mc[keep].assign(t=pos.loc[mc["ts"][keep]].to_numpy(),
                                      asset=[self.trade_assets.index(n) for n, k in zip(full_names, keep) if k])
        sub = panel.select_assets(self.trade_assets)
        cands, rej = rules_strategy(sub, np.array([t]), self.cfg, mem)
        back = {i: panel.assets.index(a) for i, a in enumerate(self.trade_assets)}
        xm = exit_mask(sub, spec, mem)
        self._exits = [back[i] for i in np.nonzero(xm[t])[0]] if xm is not None else []
        for df in (cands, rej):
            if len(df):
                df["asset"] = df["asset"].map(back)
        return (cands.sort_values("score", ascending=False, kind="stable").to_dict("records") if len(cands) else []), rej

    def _signals(self, panel: Panel, t: int) -> tuple[list[dict], pd.DataFrame]:
        if self.cfg.live.strategy == "rules":
            return self._rules_signals(panel, t)
        if self.cfg.live.strategy == "momentum_30m":
            cands, rej = momentum_30m(panel, np.array([t]), self.cfg)
        elif self.cfg.live.strategy == "momentum_engine":
            cands, rej = momentum_engine(panel, np.array([t]), self.cfg)
        else:
            cands, rej = self._memory_signals(panel, t)
        recs = cands.sort_values("score", ascending=False, kind="stable").to_dict("records") if len(cands) else []
        return recs, rej

    # ------------------------------------------------------------------ main step
    def tick(self) -> dict:
        """Fetch new completed bars and process them. Safe to call at any time."""
        self._refresh_config()
        self._pull()
        panel = self._rebuild_panel()
        now = self.now_ms()
        newest = int(panel.ts[-1])
        age_min = (now - (newest + self.step_ms)) / 60_000
        stale_assets = [a for a, r in panel.reports.items() if r.get("stale")]
        fresh = age_min <= self.cfg.data.stale_after_minutes and not stale_assets
        todo = [i for i, ts in enumerate(panel.ts) if self.last_bar_ts is None or ts > self.last_bar_ts]
        if self.last_bar_ts is None:
            todo = todo[-1:]            # start-up: history only seeds MEMORY; trading starts now
        n_dec0 = len(self.sim.decisions)
        for t in todo:
            latest = t == len(panel.ts) - 1
            self._exits = []
            cands, rej = self._signals(panel, t) if (latest and fresh) else ([], pd.DataFrame())
            if latest and fresh and self.radar_memory and not self._uses_memory():
                self._memory_signals(panel, t)             # RADAR's view only; not used for these decisions
            eq = self.sim.step(panel, t, cands, decide=latest and fresh, exit_assets=self._exits)
            for rec in rej.to_dict("records") if len(rej) else []:
                self.sim.decisions.append({"t": t, "ts": int(panel.ts[t]), "asset": panel.assets[int(rec["asset"])],
                                           "status": "REJECTED", "reasons": rec["reasons"],
                                           "direction": int(rec["direction"]), "score": float(rec.get("score", np.nan)),
                                           "exp_ret": float(rec.get("exp_ret", np.nan)), "source": "STRATEGY"})
            self.equity_curve.append([int(panel.ts[t]), float(eq)])
            self.last_bar_ts = int(panel.ts[t])
        new_dec = self.sim.decisions[n_dec0:]
        self.status = {"state": "running" if fresh else "feed_stale", "last_tick_ms": now,
                       "newest_bar_ts": newest, "newest_bar_age_min": round(age_min, 2),
                       "stale_assets": stale_assets, "bars_processed": len(todo),
                       "decisions_this_tick": len(new_dec)}
        if not fresh:
            events.emit("RADAR", "feed_stale", f"Live feed stale ({age_min:.1f} min) — no paper decisions",
                        stale_assets=stale_assets)
        acc = [d for d in new_dec if d["status"] == "ACCEPTED"]
        if acc:
            events.emit("GUARDIAN", "paper_approved", f"PAPER: {len(acc)} order(s) approved for next open",
                        assets=[d["asset"] for d in acc], data_kind=KIND_PAPER)
        self.save()
        if self.book is None:
            return self.status
        self._book_tick(panel, fresh)            # after the main ledger is saved; never changes it
        return {**self.status, "funding_pair": self.book_status}

    def _book_tick(self, panel: Panel, fresh: bool) -> None:
        """Study 016's funding_pair book. Any error is caught: it must never stop paper trading or collection."""
        try:
            self.book.refresh(self.cfg)
            self.book_status = {"state": "ok", **self.book.tick(panel, fresh)}
        except Exception as e:
            self.book_errors += 1
            msg = f"{type(e).__name__}: {e}"
            self.book_status = {"state": "error", "error": msg, "errors": self.book_errors}
            if self.book_errors == 1 or self.book_errors % 100 == 0:
                events.emit("RADAR", "funding_pair_error", f"PAPER funding_pair book error ({self.book_errors}); "
                            f"main paper trading is unaffected: {msg}", data_kind=KIND_PAPER)

    # ------------------------------------------------------------------ persistence
    def ledger(self) -> dict:
        p = self.panel
        eq = self.sim.last_equity
        open_pos = [{"asset": p.assets[a], "direction": pos.direction, "qty": pos.qty, "entry_ts": pos.entry_ts,
                     "entry_px": pos.entry_px, "sl": pos.sl, "tp": pos.tp, "notional": pos.notional,
                     "mark": float(self.sim.last_close[a]),
                     "unrealised": pos.direction * pos.qty * (float(self.sim.last_close[a]) - pos.entry_eff)}
                    for a, pos in self.sim.positions.items()] if p is not None else []
        return {"kind": KIND_PAPER, "strategy": self.cfg.live.strategy, "config_hash": self.cfg.hash(),
                "strategy_key": self.strategy_key(), "selection": self.selection, "trade_assets": self.trade_assets,
                "started_at_ms": self.started_at, "status": self.status, "last_bar_ts": self.last_bar_ts,
                "starting_capital": self.cfg.execution.starting_capital, "equity": eq, "cash": self.sim.cash,
                "emergency_stop": self.cfg.risk.emergency_stop, "halted_reason": self.sim.guardian.halted_reason,
                "open_positions": open_pos, "trades": self.sim.trades,
                "decisions": [{k: v for k, v in d.items() if k != "t"} for d in self.sim.decisions[-MAX_DECISIONS:]],
                "equity_curve": self.equity_curve[-20000:],
                "calibrator": None if self.calibrator is None else
                {"fit_ts": self.cal_fit_ts, "n": self.calibrator.n, "slope": float(self.calibrator.b)},
                "sim": self.sim.to_state(p) if p is not None else None}

    def _uses_memory(self) -> bool:
        if self.cfg.live.strategy == "memory_match":
            return True
        if self.cfg.live.strategy == "rules":
            from ..rules import needs, parse_spec
            return "memory" in needs(parse_spec(self.cfg.strategy.rules))
        return False

    def strategy_key(self) -> str:
        """Identity of what is being paper-traded. A different key means a different ledger."""
        import hashlib
        s = self.cfg.to_dict()["strategy"]
        blob = json.dumps({"live": self.cfg.live.strategy, "strategy": s, "momentum": self.cfg.to_dict()["momentum"]
                           if self.cfg.live.strategy == "momentum_engine" else None, "assets": self.trade_assets},
                          sort_keys=True)
        return hashlib.sha256(blob.encode()).hexdigest()[:12]

    def save(self) -> None:
        tmp = self.paper_dir / "ledger.json.tmp"
        tmp.write_text(json.dumps(self.ledger(), default=float))
        tmp.replace(self.paper_dir / "ledger.json")

    def restore(self) -> bool:
        """Resume a saved ledger. Call after the first panel exists (tick does that)."""
        f = self.paper_dir / "ledger.json"
        if not f.exists():
            return False
        d = json.loads(f.read_text())
        if d.get("kind") != KIND_PAPER or d.get("sim") is None:
            return False
        if d.get("strategy_key", self.strategy_key() if d.get("strategy") == self.cfg.live.strategy else None) \
                != self.strategy_key():
            arch = self.paper_dir / "archive"
            arch.mkdir(exist_ok=True)
            name = f"{d.get('started_at_ms', 0)}-{d.get('strategy', 'unknown')}.json"
            f.replace(arch / name)                               # never mix two strategies in one ledger
            events.emit("STRATEGY_LAB", "paper_ledger_archived",
                        f"Paper strategy changed ({d.get('strategy')} -> {self.cfg.live.strategy}); previous ledger "
                        f"archived as {name}", data_kind=KIND_PAPER)
            return False
        self._pull()
        panel = self._rebuild_panel()
        try:
            self.sim.load_state(d["sim"], panel)
        except KeyError:
            events.emit("STRATEGY_LAB", "paper_restore_failed", "Saved paper positions fall outside fetched history")
            return False
        self.sim.trades = d["trades"]
        self.sim.decisions = d["decisions"]
        self.equity_curve = d["equity_curve"]
        self.last_bar_ts = d["last_bar_ts"]
        self.started_at = d["started_at_ms"]
        return True
