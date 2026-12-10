"""RADAR — continuous multi-asset scanning and ranking. Deterministic, read-only.

RADAR does not trade and does not feed the decision path: strategies, GUARDIAN and the paper
simulator are unchanged by it. Every completed bar it scores each asset on

  * data health      bar age, gaps, order-book snapshot age
  * measured costs   $1k market-order cost from the latest order book (study 005 collector);
                     falls back to the configured assumption, and says so
  * market state     trend(48) z, volatility expansion rx, volume expansion vx, taker flow z(6)
                     (study 004 / 007 definitions), book imbalance, funding, perp basis
  * MEMORY           latest classification and (calibrated) expected 30-min return

and produces two rankings that must not be confused:

  * opportunity: expected edge after MEASURED round-trip costs (only MEMORY gives an expected
    return). `tradeable` needs a MATCH, positive edge after costs, an allowed direction and
    healthy data. GUARDIAN still has the final word on anything a strategy proposes.
  * activity:    how unusual the asset's state is versus its OWN recent history: per feature, the
    percentile of today's value among all earlier bars in the live window; overall, max**k over
    the k features (so an ordinary bar scores ~0.5, not ~0.8). Descriptive, NOT a forecast:
    studies 004 and 007 found these features carry ~1 bp, far below costs.
"""
from __future__ import annotations

import numpy as np

from ..config import Config
from ..data.store import Panel
from .momentum import momentum_features
from .orderflow import flow_z

BOOK_MAX_AGE_S = 180
VOL_SPIKE_RX = 2.0
VOLUME_SURGE_VX = 2.0
EXTREME_FUNDING = 0.0003           # per 8 h (3 bp; the usual baseline is 1 bp)
WIDE_BASIS_BPS = 10.0
THIN_BOOK_MULT = 2.0               # measured $1k cost > 2x the assumed per-side cost
MIN_HISTORY = 288                  # bars of history before an activity percentile is reported

ACTIVITY_FEATURES = {               # name -> (how to make it "more unusual = larger")
    "trend": "abs", "flow": "abs", "volatility": "high", "volume": "high",
}


def _pct_of_history(x: np.ndarray, t: int, mode: str) -> float | None:
    """Share of earlier bars (0..t-1) whose value is less extreme than bar t's. Causal."""
    v = np.abs(x[: t + 1]) if mode == "abs" else x[: t + 1]
    hist = v[:t][np.isfinite(v[:t])]
    if len(hist) < MIN_HISTORY or not np.isfinite(v[t]):
        return None
    return float((hist < v[t]).mean())


def _f(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if np.isfinite(x) else None


def scan(panel: Panel, t: int, cfg: Config, now_ms: int, memory: dict | None = None,
         books: dict | None = None, derivs: dict | None = None) -> dict:
    """RADAR snapshot at the close of bar t.

    memory: asset -> {"cls", "direction", "exp_ret", "exp_ret_cal"} for bar t (or missing)
    books:  asset -> latest order-book row (feeds.book_metrics output) ; derivs: asset -> latest row
    """
    memory, books, derivs = memory or {}, books or {}, derivs or {}
    exe = cfg.execution
    assumed_side = exe.half_spread_bps + exe.slippage_bps
    mf = momentum_features(panel)
    trend = mf.signal("trend", 48)
    feats = {"trend": trend, "volatility": mf.rx, "volume": mf.vx}
    try:
        feats["flow"] = flow_z(panel, 6)
    except ValueError:                                   # no taker data (e.g. synthetic panel)
        feats["flow"] = np.full(panel.close.shape, np.nan)
    bar_close_ms = int(panel.ts[t]) + panel.step_ms
    rows = []
    for j, a in enumerate(panel.assets):
        c = panel.close[:, j]
        flags = []
        recent_ok = bool(np.isfinite(c[max(0, t - 5): t + 1]).all())
        if not recent_ok or (now_ms - bar_close_ms) > cfg.data.stale_after_minutes * 60_000:
            flags.append("STALE_DATA")

        def chg(n):
            return _f((c[t] / c[t - n] - 1) * 100) if t - n >= 0 else None

        b = books.get(a)
        book_age = (now_ms - int(b["ts"])) / 1000 if b else None
        cost_side, cost_src = assumed_side, "ASSUMED"
        if b and book_age is not None and book_age <= BOOK_MAX_AGE_S:
            cb, cs = _f(b.get("cost_buy_1k_bps")), _f(b.get("cost_sell_1k_bps"))
            if cb is None or cs is None:
                flags.append("THIN_BOOK")
            else:
                cost_side, cost_src = (cb + cs) / 2, "MEASURED"
                if cost_side > THIN_BOOK_MULT * assumed_side:
                    flags.append("THIN_BOOK")
        elif b:
            flags.append("BOOK_STALE")
        round_trip = 2 * (exe.fee_bps + cost_side)

        state = {k: _f(v[t, j]) for k, v in feats.items()}
        if state["volatility"] is not None and state["volatility"] >= VOL_SPIKE_RX:
            flags.append("VOL_SPIKE")
        if state["volume"] is not None and state["volume"] >= VOLUME_SURGE_VX:
            flags.append("VOLUME_SURGE")
        d = derivs.get(a) or {}
        funding, basis = _f(d.get("funding_rate")), _f(d.get("basis_bps"))
        if funding is not None and abs(funding) >= EXTREME_FUNDING:
            flags.append("EXTREME_FUNDING")
        if basis is not None and abs(basis) >= WIDE_BASIS_BPS:
            flags.append("WIDE_BASIS")

        pct = {k: _pct_of_history(feats[k][:, j], t, mode) for k, mode in ACTIVITY_FEATURES.items()}
        known = {k: v for k, v in pct.items() if v is not None}
        # The max of k percentiles is ~k/(k+1) on an ordinary bar (0.8 for k = 4), so report
        # max**k instead: the chance an ordinary bar's most extreme feature is less extreme
        # (exact for independent features; conservative when they are correlated).
        activity = max(known.values()) ** len(known) if known else None
        driver = max(known, key=known.get) if known else None

        m = memory.get(a) or {}
        cls, direction = m.get("cls"), int(m.get("direction") or 0)
        er = _f(m.get("exp_ret_cal"))
        er_src = "CALIBRATED" if er is not None else None
        if er is None and _f(m.get("exp_ret")) is not None:
            er, er_src = _f(m.get("exp_ret")), "RAW"
        edge = er * direction * 1e4 - round_trip if er is not None and direction else None
        blockers = [f for f in flags if f in ("STALE_DATA", "THIN_BOOK")]
        why_not = []
        if cls != "MATCH":
            why_not.append(f"memory_{(cls or 'pending').lower()}")
        if direction == -1 and not cfg.strategy.allow_short:
            why_not.append("short_not_allowed")
        if edge is None or edge <= 0:
            why_not.append("edge_below_costs")
        why_not += [f.lower() for f in blockers]
        rows.append({
            "asset": a, "price": _f(c[t]), "change_30m_pct": chg(6), "change_1h_pct": chg(12),
            "change_24h_pct": chg(288),
            "spread_bps": _f(b.get("spread_bps")) if b else None, "book_age_s": _f(book_age),
            "cost_side_bps": round(cost_side, 4), "cost_source": cost_src, "round_trip_bps": round(round_trip, 4),
            "depth_10bp_usd": (_f(b.get("bid_depth_10bp")) or 0) + (_f(b.get("ask_depth_10bp")) or 0) if b and
            b.get("bid_depth_10bp") is not None and b.get("ask_depth_10bp") is not None else None,
            "imbalance_10bp": _f(b.get("imbalance_10bp")) if b else None,
            "funding_rate": funding, "basis_bps": basis,
            "trend_z": state["trend"], "volatility_rx": state["volatility"], "volume_vx": state["volume"],
            "taker_flow_z": state["flow"],
            "activity": None if activity is None else round(activity, 4), "activity_driver": driver,
            "activity_pct": {k: (None if v is None else round(v, 4)) for k, v in pct.items()},
            "memory_class": cls, "memory_direction": direction or None,
            "expected_ret_bps": None if er is None else round(er * 1e4, 4), "expected_ret_source": er_src,
            "edge_after_costs_bps": None if edge is None else round(edge, 4),
            "tradeable": not why_not, "not_tradeable_because": why_not, "flags": flags,
        })
    # tradeable rows first (an untradeable short or SPLIT must never outrank them), then by edge
    opp = sorted(rows, key=lambda r: (not r["tradeable"],
                                      -(r["edge_after_costs_bps"] if r["edge_after_costs_bps"] is not None else -1e9)))
    act = sorted(rows, key=lambda r: -(r["activity"] if r["activity"] is not None else -1))
    for i, r in enumerate(opp):
        r["opportunity_rank"] = i + 1
    for i, r in enumerate(act):
        r["activity_rank"] = i + 1
    return {"kind": "LIVE_PUBLIC", "engine": "RADAR", "bar_ts": int(panel.ts[t]), "computed_ms": int(now_ms),
            "rows": opp, "tradeable": [r["asset"] for r in rows if r["tradeable"]],
            "measured_cost_assets": sum(r["cost_source"] == "MEASURED" for r in rows),
            "note": "Activity is descriptive, not a forecast. Opportunity uses measured costs where a fresh "
                    "order book exists. RADAR never trades; GUARDIAN rules every strategy candidate."}
