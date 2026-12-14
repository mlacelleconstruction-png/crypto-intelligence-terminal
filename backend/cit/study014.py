"""Study 014 runner — implements reports/study_014_protocol.md (committed 8364912, Amendments 1 and 2) exactly.

    python -m cit.study014 run    # once only, from 2027-03-15 UTC, after study 013, on forward_2027q1v

Does volatility-targeted sizing make each position's realised risk steadier than fixed sizing?
Strategy-free long entries, no stops, no portfolio for the tests. sigma is the engine's own
`realized_vol_bps` (vectorised here and checked against it in the tests); the sizing constants are the
ExecutionConfig code defaults. Written 2026-12-13, before any of the evaluation data existed.
"""
from __future__ import annotations

import json
import sys
import time

import numpy as np
import pandas as pd

from .backtest.engine import run_backtest
from .config import ROOT, ExecutionConfig, load_config
from .data.store import load_panel
from .strategies import random_candidates
from .study009 import DAY_MS
from .study011 import holm

OUT = ROOT / "reports" / "study_014"
STUDY013_SUMMARY = ROOT / "reports" / "study_013" / "summary.json"
DATA = {"dataset": "forward_2027q1v", "start_date": "2026-12-12", "end_date": "2027-03-15"}
EVAL_FROM_MS = 1_797_206_400_000          # 2026-12-14 00:00 UTC (decision bars from)
EVAL_TO_MS = 1_804_982_400_000            # 2027-03-14 00:00 UTC (decision bars before)
RUN_NOT_BEFORE_MS = 1_805_068_800_000     # 2027-03-15 00:00 UTC

_EXE = ExecutionConfig()                  # the rule as built on 2026-12-13 (code defaults, not today's TOML)
BASE_FRAC = _EXE.position_fraction        # 0.10
TARGET_BPS = _EXE.vol_target_bps          # 15
LOOKBACK = _EXE.vol_lookback_bars         # 288
MIN_MULT, MAX_MULT = _EXE.vol_min_mult, _EXE.vol_max_mult   # 0.5, 2.0
MIN_VALID = _EXE.vol_min_valid            # 0.8

PRIMARY_H, SECONDARY_H = 6, (12, 48)
BOOT, SEED = 2000, 14
ECON = {"V1": 0.15, "V2": 0.05}           # minimum relative variance reduction (point estimate)
TAIL_Q, ES_Q = 0.99, 0.975                # guardrail T quantile; expected-shortfall level reported
MAX_EXCLUDED = 0.05                       # > 5 % of entries without sigma or with a gap -> DATA-LIMITED
MOSTLY_CLIPPED = 0.5                      # > half the entries at a clip -> stated next to the verdict
REPLAY_SEEDS, REPLAY_CANDS = 20, 2000     # Amendment 1: portfolio replay with random entries
RV_FLOOR_Q = 0.01                         # Amendment 2: robustness row, RV floored at each asset's 1st percentile


def _log(m: str) -> None:
    print(time.strftime("%H:%M:%S"), m, flush=True)


# -- inputs (bars <= t) ---------------------------------------------------------------------------
def log_returns(panel) -> np.ndarray:
    """r[t] = ln(close[t] / close[t-1]); r[0] = NaN."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.diff(np.log(panel.close), axis=0)
    return np.vstack([np.full((1, r.shape[1]), np.nan), r])


def sigma_bps(panel) -> np.ndarray:
    """(T, A) vectorised `realized_vol_bps(panel, t, a, 288, 0.8)`: population std of the finite 5m log
    returns among the LOOKBACK ending at t, in bp. NaN where the engine returns None."""
    r = pd.DataFrame(log_returns(panel))
    need = max(2, int(np.ceil(MIN_VALID * LOOKBACK)))
    s = r.rolling(LOOKBACK, min_periods=need).std(ddof=0).to_numpy() * 1e4
    s[:LOOKBACK] = np.nan                                  # engine needs closes t-LOOKBACK .. t
    s[~(s > 0)] = np.nan                                   # sigma 0 -> no size
    return s


def multiplier(sig: np.ndarray) -> np.ndarray:
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.clip(TARGET_BPS / sig, MIN_MULT, MAX_MULT)


# -- outcomes (bars t+1 .. t+H; evaluation only) --------------------------------------------------
def outcomes(panel, H: int) -> dict[str, np.ndarray]:
    """(T, A) arrays: RV (bp, sqrt of summed squared log returns t+1..t+H) and RET (bp, open[t+1] to
    close[t+H]). NaN where any bar in the window is missing or beyond the data."""
    r, o, c = log_returns(panel), panel.open, panel.close
    T, A = c.shape
    rv = np.full((T, A), np.nan)
    ret = np.full((T, A), np.nan)
    if T > H:
        win = np.lib.stride_tricks.sliding_window_view(r[1:], H, axis=0)     # [t] -> r[t+1 .. t+H]
        n = win.shape[0]                                                      # t = 0 .. T-H-1
        ok = np.isfinite(win).all(axis=-1) & np.isfinite(o[1:n + 1])
        with np.errstate(invalid="ignore", divide="ignore"):
            rv[:n] = np.where(ok, np.sqrt((win ** 2).sum(axis=-1)) * 1e4, np.nan)
            ret[:n] = np.where(ok, (c[H:H + n] - o[1:n + 1]) / o[1:n + 1] * 1e4, np.nan)
    return {"RV": rv, "RET": ret}


# -- weighted statistics (weights = bootstrap day counts) ------------------------------------------
def _wvar(x: np.ndarray, w: np.ndarray) -> float:
    W = w.sum()
    m = (w * x).sum() / W
    return float((w * (x - m) ** 2).sum() / W)


def _demean(x: np.ndarray, g: np.ndarray, w: np.ndarray, n_groups: int) -> np.ndarray:
    sw = np.bincount(g, w, n_groups)
    sx = np.bincount(g, w * x, n_groups)
    with np.errstate(invalid="ignore", divide="ignore"):
        mu = np.where(sw > 0, sx / sw, 0.0)
    return x - mu[g]


def _wquantile_sorted(xs: np.ndarray, ws: np.ndarray, q: float) -> float:
    cw = np.cumsum(ws)
    return float(xs[min(np.searchsorted(cw, q * cw[-1], side="left"), len(xs) - 1)])


def _wes_upper_sorted(xs: np.ndarray, ws: np.ndarray, q: float) -> float:
    """Mean of the worst (1-q) weight share of xs (sorted ascending); fractional at the cut."""
    k = (1 - q) * ws.sum()
    cw = np.cumsum(ws[::-1])
    full = cw <= k
    v = xs[::-1]
    s = float((v[full] * ws[::-1][full]).sum())
    rem = k - (cw[full][-1] if full.any() else 0.0)
    if rem > 0 and (~full).any():
        s += rem * v[np.argmax(~full)]
    return s / k


class Sample:
    """Eligible entries of one horizon, pre-sorted for fast weighted tail statistics."""

    def __init__(self, lnRf, lnRv, m, ret, asset, day, n_assets, lnsig=None):
        self.lnRf, self.lnRv, self.m, self.ret, self.lnsig = lnRf, lnRv, m, ret, lnsig
        self.asset, self.day, self.A = asset, day, n_assets
        self.loss_f = -BASE_FRAC * ret                           # bp of equity
        self.loss_v_raw = -BASE_FRAC * m * ret
        self.of = np.argsort(self.loss_f, kind="stable")

    def stats(self, w: np.ndarray) -> dict:
        vf, vv = _wvar(self.lnRf, w), _wvar(self.lnRv, w)
        wf = _wvar(_demean(self.lnRf, self.asset, w, self.A), w)
        wv = _wvar(_demean(self.lnRv, self.asset, w, self.A), w)
        k = 1.0 / ((w * self.m).sum() / w.sum())                 # exposure match: mean(0.10) / mean(0.10 m)
        lv = self.loss_v_raw * k
        ov = np.argsort(lv, kind="stable")
        qf = _wquantile_sorted(self.loss_f[self.of], w[self.of], TAIL_Q)
        qv = _wquantile_sorted(lv[ov], w[ov], TAIL_Q)
        ef = _wes_upper_sorted(self.loss_f[self.of], w[self.of], ES_Q)
        ev = _wes_upper_sorted(lv[ov], w[ov], ES_Q)
        ef2 = (w * self.ret ** 2).sum()                          # Amendment 2: exposure-matched P&L variance ratio
        vr = (w * (k * self.m * self.ret) ** 2).sum() / ef2 if ef2 > 0 else np.nan
        return {"rho_pool": 1 - vv / vf if vf > 0 else np.nan,
                "rho_within": 1 - wv / wf if wf > 0 else np.nan,
                "Q": qv / qf if qf > 0 else np.nan,
                "ES_ratio": ev / ef if ef > 0 else np.nan,
                "var_ratio": vr, "k": k, "q99_loss_fixed": qf, "q99_loss_vol": qv}


def bootstrap(s: Sample, clusters: np.ndarray, reps: int = BOOT, seed: int = SEED) -> dict[str, np.ndarray]:
    """Cluster bootstrap: resample clusters (days or weeks) with replacement; statistics recomputed per draw."""
    rng = np.random.default_rng(seed)
    u, idx = np.unique(clusters, return_inverse=True)
    out: dict[str, list] = {"rho_pool": [], "rho_within": [], "Q": [], "var_ratio": []}
    for _ in range(reps):
        cnt = np.bincount(rng.integers(0, len(u), len(u)), minlength=len(u)).astype(float)
        w = cnt[idx]
        if w.sum() == 0:
            continue
        st = s.stats(w)
        for key in out:
            out[key].append(st[key])
    return {k: np.asarray(v, float) for k, v in out.items()}


def p_positive(draws: np.ndarray) -> float:
    """One-sided p for 'statistic > 0': share of draws <= 0."""
    d = draws[np.isfinite(draws)]
    return float((d <= 0).mean()) if len(d) else 1.0


def ci(draws: np.ndarray) -> list[float]:
    d = draws[np.isfinite(draws)]
    return [float(np.quantile(d, 0.025)), float(np.quantile(d, 0.975))] if len(d) else [np.nan, np.nan]


def iso_week(day: np.ndarray) -> np.ndarray:
    return (day + 3) // 7                                       # Monday-based (1970-01-01 was a Thursday)


# -- one horizon -----------------------------------------------------------------------------------
def entries(panel, lo: int, hi: int, H: int, sig: np.ndarray) -> tuple[Sample | None, dict]:
    A = len(panel.assets)
    out = outcomes(panel, H)
    t = np.arange(lo, hi)
    t = t[(t - lo) % H == 0]
    tt, aa = np.meshgrid(t, np.arange(A), indexing="ij")
    tt, aa = tt.ravel(), aa.ravel()
    s, rv, ret = sig[tt, aa], out["RV"][tt, aa], out["RET"][tt, aa]
    no_sigma = ~np.isfinite(s)
    gap = ~np.isfinite(rv) | ~np.isfinite(ret)
    zero_rv = np.isfinite(rv) & (rv <= 0)
    ok = ~no_sigma & ~gap & ~zero_rv
    counts = {"entries": int(len(tt)), "sigma_unavailable": int(no_sigma.sum()),
              "window_gap": int((gap & ~no_sigma).sum()), "zero_rv": int((zero_rv & ~no_sigma).sum()),
              "eligible": int(ok.sum())}
    counts["excluded_share"] = float((no_sigma | gap).mean()) if len(tt) else 1.0
    if ok.sum() < 10:
        return None, counts
    m = multiplier(s[ok])
    lnRf = np.log(BASE_FRAC * rv[ok])
    lnRv = lnRf + np.log(m)
    day = panel.ts[tt[ok]] // DAY_MS
    return Sample(lnRf, lnRv, m, ret[ok], aa[ok], day, A, np.log(s[ok])), counts


def floored(s: Sample) -> Sample:
    """Amendment 2: RV floored at each asset's RV_FLOOR_Q quantile (over its eligible entries), in both arms."""
    lnRf = s.lnRf.copy()
    for a in range(s.A):
        i = s.asset == a
        if i.any():
            lnRf[i] = np.maximum(lnRf[i], np.quantile(lnRf[i], RV_FLOOR_Q))
    return Sample(lnRf, lnRf + np.log(s.m), s.m, s.ret, s.asset, s.day, s.A, s.lnsig)


def placebo_rho(s: Sample, seed: int = SEED) -> dict:
    """m permuted across time within each asset: same sizes, no link to current volatility."""
    rng = np.random.default_rng(seed)
    mp = s.m.copy()
    for a in range(s.A):
        i = np.nonzero(s.asset == a)[0]
        mp[i] = mp[rng.permutation(i)]
    p = Sample(s.lnRf, s.lnRf + np.log(mp), mp, s.ret, s.asset, s.day, s.A)
    st = p.stats(np.ones(len(s.m)))
    return {"rho_pool": st["rho_pool"], "rho_within": st["rho_within"]}


def per_asset(s: Sample, assets: list[str]) -> list[dict]:
    rows = []
    for a, name in enumerate(assets):
        i = s.asset == a
        n = int(i.sum())
        row = {"asset": name, "n": n}
        if n >= 10:
            vf, vv = np.var(s.lnRf[i]), np.var(s.lnRv[i])
            x, y = s.lnsig[i], s.lnRf[i] - np.log(BASE_FRAC)     # ln sigma -> ln RV
            slope = float(np.polyfit(x, y, 1)[0]) if np.var(x) > 0 else None
            sub = Sample(s.lnRf[i], s.lnRv[i], s.m[i], s.ret[i], np.zeros(n, int), s.day[i], 1)
            row.update({"rho": float(1 - vv / vf) if vf > 0 else None, "forecast_slope": slope,
                        "mean_m": float(s.m[i].mean()), "share_min_clip": float((s.m[i] <= MIN_MULT).mean()),
                        "share_max_clip": float((s.m[i] >= MAX_MULT).mean()), "Q": sub.stats(np.ones(n))["Q"]})
        rows.append(row)
    return rows


def floored_row(s: Sample, reps: int) -> dict:
    f = floored(s)
    st = f.stats(np.ones(len(f.m)))
    b = bootstrap(f, f.day, reps)
    return {"label": f"DESCRIPTIVE (Amendment 2): RV floored at each asset's {RV_FLOOR_Q:.0%} quantile, both arms",
            "rho_pool": st["rho_pool"], "rho_pool_ci95": ci(b["rho_pool"]), "rho_pool_p": p_positive(b["rho_pool"]),
            "rho_within": st["rho_within"], "rho_within_ci95": ci(b["rho_within"]),
            "rho_within_p": p_positive(b["rho_within"])}


def analyze_horizon(panel, lo: int, hi: int, H: int, sig: np.ndarray, reps: int = BOOT) -> dict:
    s, counts = entries(panel, lo, hi, H, sig)
    res: dict = {"H": H, "counts": counts, "data_limited": counts["excluded_share"] > MAX_EXCLUDED}
    if s is None:
        res.update({"pass": False, "note": "too few eligible entries"})
        return res
    w1 = np.ones(len(s.m))
    point = s.stats(w1)
    bd = bootstrap(s, s.day, reps)
    bw = bootstrap(s, iso_week(s.day), reps)
    pv = {"V1": p_positive(bd["rho_pool"]), "V2": p_positive(bd["rho_within"])}
    sig_h = holm(pv)
    v1 = {"rho_pool": point["rho_pool"], "p_one_sided": pv["V1"], "ci95": ci(bd["rho_pool"]),
          "holm_sig": sig_h["V1"], "econ_pass": bool(point["rho_pool"] >= ECON["V1"])}
    v2 = {"rho_within": point["rho_within"], "p_one_sided": pv["V2"], "ci95": ci(bd["rho_within"]),
          "holm_sig": sig_h["V2"], "econ_pass": bool(point["rho_within"] >= ECON["V2"])}
    v1["pass"] = bool(v1["holm_sig"] and v1["econ_pass"])
    v2["pass"] = bool(v2["holm_sig"] and v2["econ_pass"])
    q = bd["Q"][np.isfinite(bd["Q"])]
    p_q = float((q <= 1.0).mean()) if len(q) else 1.0           # one-sided p for Q > 1
    T = {"Q": point["Q"], "ci95": ci(bd["Q"]), "p_one_sided_Q_gt_1": p_q, "ES975_ratio": point["ES_ratio"],
         "k_exposure_match": point["k"], "q99_loss_fixed_bp": point["q99_loss_fixed"],
         "q99_loss_vol_bp": point["q99_loss_vol"]}
    T["fails"] = bool(point["Q"] > 1.0 and p_q < 0.05)
    week = {"V1_p": p_positive(bw["rho_pool"]), "V2_p": p_positive(bw["rho_within"]),
            "clusters": int(len(np.unique(iso_week(s.day))))}
    clip_lo, clip_hi = float((s.m <= MIN_MULT).mean()), float((s.m >= MAX_MULT).mean())
    passed = bool(v1["pass"] and v2["pass"] and not T["fails"])
    res.update({
        "V1": v1, "V2": v2, "T": T, "holm": sig_h,
        "week_clustered": week,
        "week_clustered_disagrees": bool(passed and (week["V1_p"] >= 0.05 or week["V2_p"] >= 0.05)),
        "clip": {"share_min": clip_lo, "share_max": clip_hi, "mostly_clipped": clip_lo + clip_hi > MOSTLY_CLIPPED},
        "mean_m": float(s.m.mean()),
        "placebo": placebo_rho(s),
        "exposure_matched_pnl_variance_ratio": {
            "label": "DESCRIPTIVE (Amendment 2): E[(k m RET)^2] / E[RET^2]; < 1 = less P&L variance at the same "
                     "average size. Never decides the pass.",
            "ratio": point["var_ratio"], "ci95": ci(bd["var_ratio"])},
        "floored_rv_robustness": floored_row(s, reps),
        "pnl_per_unit_exposure_bp": {
            "label": "random long entries: market drift weighted by size, NOT a test of edge",
            "fixed": float((BASE_FRAC * s.ret).mean() / BASE_FRAC),
            "vol_matched": float((BASE_FRAC * s.m * s.ret).mean() * point["k"] / BASE_FRAC)},
        "per_asset": per_asset(s, list(panel.assets)),
        "pass": bool(passed and not res["data_limited"]),
    })
    return res


def analyze(panel, lo: int, hi: int, reps: int = BOOT) -> dict:
    """Pure function of a panel and the decision-bar range [lo, hi). Returns the pre-registered tables."""
    sig = sigma_bps(panel)
    out: dict = {"horizons": {}}
    for H in (PRIMARY_H, *SECONDARY_H):
        out["horizons"][H] = analyze_horizon(panel, lo, hi, H, sig, reps)
    p = out["horizons"][PRIMARY_H]
    partial = bool(p.get("V1", {}).get("pass") and not p.get("V2", {}).get("pass"))
    out["verdict"] = {
        "vol_target_eligible": bool(p["pass"]),
        "partial_asset_level_only": partial,
        "data_limited": p["data_limited"],
        "week_clustered_disagrees": p.get("week_clustered_disagrees", False),
        "mostly_clipped": p.get("clip", {}).get("mostly_clipped", False),
        "note": "Eligible means the owner MAY set [execution] sizing = \"vol_target\" (then restart the paper loop "
                "and the API); nothing is deployed by this study. Partial: the gain is from per-asset size levels "
                "only; sizing stays fixed.",
    }
    return out


# -- Amendment 1: portfolio replay with seeded random entries (descriptive) ------------------------
def replay(panel, data: dict, lo: int, hi: int, seeds: int = REPLAY_SEEDS, n_cand: int = REPLAY_CANDS) -> dict:
    """Seeded random long entries through the real PortfolioSim (stops, GUARDIAN, costs) with today's
    config, sizing fixed vs vol_target, everything else equal. One path per seed; no inference."""
    day = panel.ts[lo:hi] // DAY_MS
    last = np.r_[day[1:] != day[:-1], True]
    rows, configs, hashes = [], {}, {}
    for sizing in ("fixed", "vol_target"):
        cfg = load_config(overrides={"data": data, "execution": {"sizing": sizing},
                                     "strategy": {"allow_short": False}})
        configs[sizing] = cfg.to_dict()                          # Amendment 2: the TOML may change before March
        hashes[sizing] = cfg.hash()
        for k in range(seeds):
            c = random_candidates(n_cand, lo, hi, len(panel.assets), False, 14_000 + k)
            res = run_backtest(panel, c, cfg, lo, hi, f"s014_{sizing}")
            eq = res.equity
            d_eq = np.r_[res.starting_capital, eq[last]]
            unav = int(res.decisions["reasons"].astype(str).str.contains("vol_unavailable").sum()) \
                if len(res.decisions) and "reasons" in res.decisions else 0
            dd = float((eq / np.maximum.accumulate(eq) - 1).min() * 100) if len(eq) else 0.0
            rows.append({"sizing": sizing, "seed": k, "trades": int(len(res.trades)),
                         "return_pct": float((eq[-1] / res.starting_capital - 1) * 100) if len(eq) else 0.0,
                         "max_dd_pct": dd, "daily_pnl_std_pct": float(np.std(np.diff(d_eq) / d_eq[:-1], ddof=1) * 100),
                         "vol_unavailable": unav})
    df = pd.DataFrame(rows)
    med = df.groupby("sizing")[["trades", "return_pct", "max_dd_pct", "daily_pnl_std_pct", "vol_unavailable"]].median()
    return {"label": "DESCRIPTIVE: random entries, one path per seed, no inference; the strategy has shown no edge",
            "seeds": seeds, "candidates_per_seed": n_cand, "config": configs,
            "config_hash": hashes,
            "active_settings": {"cost_model": configs["fixed"]["execution"].get("cost_model"),
                                "toxicity_veto": configs["fixed"]["risk"].get("toxicity_veto")},
            "median_by_sizing": {s: {k: float(v) for k, v in r.items()} for s, r in med.iterrows()},
            "per_seed": rows}


def eval_range(panel) -> tuple[int, int]:
    return int(np.searchsorted(panel.ts, EVAL_FROM_MS)), int(np.searchsorted(panel.ts, EVAL_TO_MS))


def run(now_ms: int | None = None) -> dict:
    now_ms = now_ms or int(time.time() * 1000)
    if now_ms < RUN_NOT_BEFORE_MS:
        raise SystemExit("study 014 may not run before 2027-03-15 00:00 UTC (protocol): its evaluation range "
                         "2026-12-14 -> 2027-03-14 is not complete, and no statistic may be computed on it early")
    if not STUDY013_SUMMARY.exists():
        raise SystemExit("study 014 runs only after study 013 (protocol): reports/study_013/summary.json is missing")
    if (OUT / "summary.json").exists():
        raise SystemExit("study 014 has already been run; it is run once only")
    panel = load_panel(load_config(overrides={"data": DATA}))
    lo, hi = eval_range(panel)
    assert panel.ts[lo] == EVAL_FROM_MS and lo >= LOOKBACK, "warm-up must precede 2026-12-14"
    assert hi + max(SECONDARY_H) < len(panel.ts), "holding windows of the last entries need data after 2027-03-14"
    _log(f"panel {panel.fingerprint()}: decision bars {lo}..{hi - 1}")
    res = analyze(panel, lo, hi)
    _log("tests done; portfolio replay (descriptive)")
    res["replay"] = replay(panel, DATA, lo, hi)
    res.update({"study": "014", "fingerprint": panel.fingerprint(), "dataset": DATA, "amendment": 2,
                "rule": {"position_fraction": BASE_FRAC, "vol_target_bps": TARGET_BPS, "lookback": LOOKBACK,
                         "clip": [MIN_MULT, MAX_MULT], "min_valid": MIN_VALID},
                "eval_from": "2026-12-14T00:00Z", "eval_to": "2027-03-14T00:00Z",
                "run_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, indent=2, default=float))
    _log(json.dumps(res["verdict"], indent=1))
    return res


if __name__ == "__main__":
    {"run": run}[sys.argv[1] if len(sys.argv) > 1 else "run"]()
