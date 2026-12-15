"""Study 016: the `funding_pair` PAPER book (reports/study_016_protocol.md). No orders ever leave this process.

Study 015's H1, traded live on paper beside the main paper strategy:
  * each Monday 00:00 UTC, download every coin's funding prints with time in [Monday - 8 d, Monday) through
    `public_get`, compute F7 with study 015's `f7_at` and take the pair with `pick(F7, 2, lowest=True)`;
  * decide at the first FRESH bar at or after Monday 00:00 within 24 h (later than the Monday bar = LATE);
    a failed download is retried at the next fresh bar; after 24 h without a decision the week is MISSED;
  * a coin that stays in the pair is kept, a coin that drops out is sold at the next open (signal exit), a new
    coin is a long candidate (score = -F7) that GUARDIAN judges like every other candidate;
  * no stop, target or time exit; positions are stored by timestamp, so a coin held longer than the paper
    loop's candle window survives a restart;
  * Mondays before the evaluation start are SHAKEDOWN; at the first evaluated decision the shakedown ledger is
    archived and the book restarts with fresh capital.
The book has its own PortfolioSim, Guardian and ledger (state/paper/funding_pair/). It never touches the main
paper ledger, and nothing here can stop the main tick: the caller catches every exception.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import numpy as np

from .. import events
from ..backtest.engine import PortfolioSim, Position
from ..config import Config, deep_merge, from_dict
from ..data.store import Panel
from ..engines.guardian import Candidate
from ..funding import fetch_funding
from ..study015 import PAIR, WEEK_MS, f7_at, pick
from .feeds import public_get

BOOK = "funding_pair"
DAY_MS = 86_400_000
EVAL_START_MS = 1_799_020_800_000          # Monday 2027-01-04 00:00 UTC: first evaluated decision
DECIDE_WITHIN_MS = DAY_MS                  # after 24 h without a decision the week is MISSED
FETCH_BACK_MS = 8 * DAY_MS                 # prints in [Monday - 8 d, Monday)
HOLD_BARS = 10 ** 8                        # no time exit within the test
NO_STOP_BPS = 1e9                          # no stop, no target
KIND_PAPER = "PAPER"
MAX_DECISIONS = 3000
EQUITY_EVERY_MS = 3_600_000                # hourly equity points (no cap: ~8,800 a year)


def monday_of(ts_ms: int) -> int:
    """Monday 00:00 UTC of the week containing ts_ms (1970-01-01 was a Thursday)."""
    d = int(ts_ms) // DAY_MS
    return (d - (d + 3) % 7) * DAY_MS


def book_config(cfg: Config) -> Config:
    """The paper trader's config with the book's exit settings: hold through the test, no stop or target."""
    return from_dict(deep_merge(cfg.to_dict(), {"strategy": {"hold_bars": HOLD_BARS, "stop_loss_bps": NO_STOP_BPS,
                                                             "take_profit_bps": NO_STOP_BPS}}))


class BookSim(PortfolioSim):
    """PortfolioSim whose restore maps timestamps to bar indices arithmetically (the panel grid is regular), so
    a position opened before the first bar of the current window keeps its entry and due bar. For timestamps
    inside the window this equals PortfolioSim.load_state's lookup."""

    def load_state(self, s: dict, panel: Panel) -> None:
        t0, step = int(panel.ts[0]), panel.step_ms
        ix = lambda ts: (int(ts) - t0) // step
        self.cash, self.peak, self.day_start = s["cash"], s["peak"], s["day_start"]
        self.last_equity, self.cur_day = s["last_equity"], s["cur_day"]
        self.last_close = np.array([np.nan if x is None else x for x in s["last_close"]], dtype=float)
        self.guardian.halted_reason = s.get("halted_reason")
        self.exit_pending = {int(a) for a in s.get("exit_pending", [])}
        self.positions = {}
        for d in s["positions"]:
            d = dict(d)
            due_ts = d.pop("exit_due_ts")
            et = ix(d["entry_ts"])
            self.positions[d["asset"]] = Position(entry_t=et, exit_due_t=et + (due_ts - d["entry_ts"]) // step, **d)
        self.pending = [(Candidate(t=ix(d["ts"]), asset=d["asset"], direction=d["direction"], score=d["score"],
                                   exp_ret=d["exp_ret"], meta=d["meta"]), d["notional"]) for d in s["pending"]]


class FundingPairBook:
    def __init__(self, cfg: Config, paper_dir: Path, get: Callable = public_get, now_ms: Callable[[], int] | None = None,
                 eval_start_ms: int = EVAL_START_MS, pause_s: float = 0.3):
        self.dir = Path(paper_dir) / BOOK
        self.dir.mkdir(parents=True, exist_ok=True)
        self.get, self.pause_s = get, pause_s
        self.now_ms = now_ms
        self.eval_start_ms = int(eval_start_ms)
        self.assets = list(cfg.data.assets)
        self.quote = cfg.data.quote
        self.cfg = book_config(cfg)
        self.sim = BookSim(self.cfg, len(self.assets), self.assets)
        self.panel: Panel | None = None
        self.last_bar_ts: int | None = None
        self.weeks: dict[int, dict] = {}          # Monday ms -> week record
        self.equity_curve: list[list] = []
        self.started_at: int | None = None
        self.phase = "SHAKEDOWN"
        self.restored = False
        self.errors, self.last_error = 0, None
        self.archived: list[str] = []

    # ------------------------------------------------------------------ config
    def refresh(self, cfg: Config) -> None:
        """Follow the paper trader's re-read config (risk overrides such as the emergency stop) every tick."""
        self.cfg = book_config(cfg)
        self.sim.cfg = self.cfg
        self.sim.guardian.risk = self.cfg.risk
        self.sim.guardian.strat = self.cfg.strategy

    # ------------------------------------------------------------------ panel handling
    def _attach(self, panel: Panel) -> None:
        if list(panel.assets) != self.assets:
            raise ValueError(f"panel assets {list(panel.assets)} differ from the book's {self.assets}")
        if not self.restored:
            self.restored = True
            self._restore(panel)
        elif self.panel is not None and panel is not self.panel:
            self.sim.load_state(self.sim.to_state(self.panel), panel)      # bar indices shift as the window rolls
        self.panel = panel

    # ------------------------------------------------------------------ signal
    def funding_window(self, monday_ms: int) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """asset -> (times, rates) of prints in [Monday - 8 d, Monday). Raises if any download fails."""
        out = {}
        for a in self.assets:
            df = fetch_funding(f"{a}{self.quote}", monday_ms - FETCH_BACK_MS, monday_ms, get=self.get,
                               pause_s=self.pause_s)
            out[a] = (df["funding_time"].to_numpy("int64"), df["funding_rate"].to_numpy(float))
        return out

    def choose(self, prints: dict, monday_ms: int) -> tuple[np.ndarray, list[int]]:
        """F7 as of Monday 00:00 and the pair: study 015's f7_at and pick, unchanged."""
        f7 = f7_at(prints, self.assets, np.array([monday_ms], dtype="int64"))[0]
        return f7, pick(f7, PAIR, lowest=True)

    # ------------------------------------------------------------------ one tick
    def tick(self, panel: Panel, fresh: bool) -> dict:
        """Process every bar of `panel` newer than the last one done; decide only at the newest bar, if fresh."""
        self._attach(panel)
        n = len(panel.ts)
        todo = [i for i in range(n) if self.last_bar_ts is None or panel.ts[i] > self.last_bar_ts]
        if self.last_bar_ts is None:
            todo = todo[-1:]                       # start-up: the book starts trading now
            self.started_at = int(panel.ts[todo[0]]) if todo else None
        info = {}
        for t in todo:
            info = self._step(panel, t, latest=(t == n - 1) and fresh)
        self.save()
        return info

    def _step(self, panel: Panel, t: int, latest: bool) -> dict:
        ts = int(panel.ts[t])
        monday = monday_of(ts)
        due = (monday not in self.weeks and self.started_at is not None and ts - monday < DECIDE_WITHIN_MS
               and monday + DECIDE_WITHIN_MS > self.started_at)
        if not due and monday not in self.weeks and ts - monday >= DECIDE_WITHIN_MS and self.started_at is not None \
                and monday + DECIDE_WITHIN_MS > self.started_at:
            self.weeks[monday] = {"monday_ms": monday, "status": "MISSED", "phase": self._phase_of(monday)}
            events.emit("STRATEGY_LAB", "funding_pair_missed", "PAPER funding_pair: no decision within 24 h of "
                        "Monday 00:00 UTC; the week is MISSED and holdings are kept", data_kind=KIND_PAPER)
        info = {"bar_ts": ts}
        cands, exits, rec = [], [], None
        if due and latest:
            try:
                prints = self.funding_window(monday)
            except Exception as e:                 # retried at the next fresh bar within 24 h
                self.errors += 1
                self.last_error = f"funding download: {type(e).__name__}: {e}"
                prints = None
            if prints is not None:
                if self._phase_of(monday) == "EVALUATION" and self.phase == "SHAKEDOWN":
                    self._reset_for_evaluation(panel, t)
                f7, pair = self.choose(prints, monday)
                held = set(self.sim.positions) | {c.asset for c, _ in self.sim.pending}
                exits = sorted(held - set(pair))
                new = [a for a in pair if a not in held]
                cands = [{"asset": a, "direction": 1, "score": -float(f7[a]), "exp_ret": 0.0} for a in new]
                rec = {"monday_ms": monday, "status": "DECIDED", "phase": self._phase_of(monday),
                       "decided_bar_ts": ts, "late": ts > monday,
                       "f7": {a: (None if not np.isfinite(f7[j]) else float(f7[j])) for j, a in enumerate(self.assets)},
                       "prints": {a: [[int(x), float(r)] for x, r in zip(*prints[a])] for a in self.assets},
                       "pair": [self.assets[a] for a in pair], "kept": [self.assets[a] for a in pair if a in held],
                       "sold": [self.assets[a] for a in exits], "candidates": [self.assets[a] for a in new]}
        n_dec = len(self.sim.decisions)
        eq = self.sim.step(panel, t, cands, decide=rec is not None, exit_assets=exits)
        for d in self.sim.decisions[n_dec:]:
            d["book"] = BOOK
        if rec is not None:
            rec["equity_at_decision"] = float(eq)
            rec["guardian"] = [{"asset": d["asset"], "status": d["status"], "reasons": d["reasons"]}
                               for d in self.sim.decisions[n_dec:]]
            self.weeks[monday] = rec
            acc = [g["asset"] for g in rec["guardian"] if g["status"] == "ACCEPTED"]
            events.emit("STRATEGY_LAB", "funding_pair_decision",
                        f"PAPER funding_pair ({rec['phase'].lower()}): pair {'+'.join(rec['pair']) or 'none'}; "
                        f"keep {rec['kept'] or '-'}, sell {rec['sold'] or '-'}, buy {acc or '-'}"
                        + (" (late)" if rec["late"] else ""), data_kind=KIND_PAPER)
            info = {"decided": rec["pair"], "late": rec["late"]}
        if ts % EQUITY_EVERY_MS == 0 or rec is not None:
            self.equity_curve.append([ts, float(eq)])
        self.last_bar_ts = ts
        return info

    def _phase_of(self, monday_ms: int) -> str:
        return "EVALUATION" if monday_ms >= self.eval_start_ms else "SHAKEDOWN"

    def _reset_for_evaluation(self, panel: Panel, t: int) -> None:
        """Archive the shakedown ledger; restart with fresh capital and no positions (protocol: Shakedown)."""
        self.phase = "EVALUATION"
        if not (self.sim.trades or self.sim.positions or self.sim.pending or self.weeks):
            return                                 # nothing happened before the evaluation: nothing to archive
        self.phase = "SHAKEDOWN"
        self.save()
        f = self.dir / "ledger.json"
        name = f"shakedown-{int(panel.ts[t])}.json"
        if f.exists():
            f.replace(self.dir / name)
            self.archived.append(name)
        self.sim = BookSim(self.cfg, len(self.assets), self.assets)
        self.weeks = {m: w for m, w in self.weeks.items() if w.get("phase") == "EVALUATION"}
        self.equity_curve = []
        self.started_at = int(panel.ts[t])
        self.phase = "EVALUATION"
        events.emit("STRATEGY_LAB", "funding_pair_evaluation_start", f"PAPER funding_pair: shakedown ledger archived "
                    f"as {name}; evaluation starts with fresh capital", data_kind=KIND_PAPER)

    # ------------------------------------------------------------------ persistence
    def ledger(self) -> dict:
        p = self.panel
        open_pos = [{"asset": self.assets[a], "qty": pos.qty, "entry_ts": pos.entry_ts, "entry_px": pos.entry_px,
                     "notional": pos.notional, "mark": float(self.sim.last_close[a])}
                    for a, pos in self.sim.positions.items()] if p is not None else []
        return {"kind": KIND_PAPER, "book": BOOK, "study": "016", "protocol": "reports/study_016_protocol.md",
                "phase": self.phase, "eval_start_ms": self.eval_start_ms, "started_at_ms": self.started_at,
                "last_bar_ts": self.last_bar_ts, "assets": self.assets,
                "starting_capital": self.cfg.execution.starting_capital, "equity": self.sim.last_equity,
                "cash": self.sim.cash, "halted_reason": self.sim.guardian.halted_reason, "open_positions": open_pos,
                "weeks": [self.weeks[m] for m in sorted(self.weeks)], "trades": self.sim.trades,
                "decisions": [{k: v for k, v in d.items() if k != "t"} for d in self.sim.decisions[-MAX_DECISIONS:]],
                "equity_curve": self.equity_curve,
                "errors": self.errors, "last_error": self.last_error, "archived": self.archived,
                "sim": self.sim.to_state(p) if p is not None else None}

    def save(self) -> None:
        tmp = self.dir / "ledger.json.tmp"
        tmp.write_text(json.dumps(self.ledger(), default=float))
        tmp.replace(self.dir / "ledger.json")

    def _restore(self, panel: Panel) -> None:
        f = self.dir / "ledger.json"
        if not f.exists():
            return
        d = json.loads(f.read_text())
        if d.get("kind") != KIND_PAPER or d.get("book") != BOOK or d.get("sim") is None:
            return
        self.sim.load_state(d["sim"], panel)
        self.sim.trades, self.sim.decisions = d["trades"], d["decisions"]
        self.weeks = {int(w["monday_ms"]): w for w in d["weeks"]}
        self.equity_curve = d["equity_curve"]
        self.last_bar_ts, self.started_at = d["last_bar_ts"], d["started_at_ms"]
        self.phase = d.get("phase", "SHAKEDOWN")
        self.errors, self.last_error = d.get("errors", 0), d.get("last_error")
        self.archived = d.get("archived", [])
