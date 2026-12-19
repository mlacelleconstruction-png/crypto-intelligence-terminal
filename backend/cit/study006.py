"""Study 006 — ORDER FLOW: does order-book imbalance predict short-horizon excess returns?

Protocol: reports/study_006_protocol.md (committed before the study's data window closed and
before any imbalance-vs-return statistic was computed).

    python -m cit.study006 status     # window progress only (same data window as study 005)
    python -m cit.study006 analyze    # Part A + Part B search on dev + one validation look

Every rule below is fixed by the protocol. The test split is sealed: `analyze` never reads it.
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import pandas as pd
from scipy import stats

from . import study005
from .config import ROOT, Config, load_config
from .evaluation import _thin

OUT = ROOT / "reports" / "study_006"
MIN_MS = 60_000
DEPTHS = (5, 10, 25)
THRESHOLDS = (0.3, 0.5, 0.7)
HORIZONS = (1, 5, 15)            # minutes
SIGNS = (1, -1)                  # +1: long when bids dominate; -1: long when asks dominate
DEV_FRAC, VAL_FRAC = 0.50, 0.25  # remaining 0.25 = sealed test
EMBARGO_MIN = 30
MIN_N = 300
ROUND_GAP_MS = 20_000            # snapshots further apart than this start a new round
BASE_COST_BPS = 3.0              # per side, unless study 005 has reported (see protocol)
FEE_BPS = 10.0
DAY_MS = 86_400_000
# Amendment 1 (2026-12-11): the sealed test's rule, fixed before any statistic existed
TEST_RULE = ("Opened only if S1, S2 and S3 all pass, for the selected config only. Pass: test excess t > 1.96 "
             "AND test raw mean > hurdle AND test excess mean > 0 in >= 6 of 8 assets. A pass leads to a "
             "ROADMAP note and a separate pre-registered paper proposal; nothing is deployed without the owner.")
S2_EXPECTATION = "S2 is expected to fail at h <= 15 min (hurdle >= 26 bp); S1 is the scientific question."


# -- events and labels (evaluation only; signals never see labels) --------------------------------
def rounds(ts: np.ndarray) -> np.ndarray:
    """Round id per snapshot: all assets are snapshotted together once a minute."""
    order = np.argsort(ts, kind="stable")
    gaps = np.diff(ts[order], prepend=ts[order][0]) > ROUND_GAP_MS
    rid = np.empty(len(ts), dtype=np.int64)
    rid[order] = np.cumsum(gaps)
    return rid


def label_snapshot(ts: np.ndarray, h_min: int) -> tuple[np.ndarray, np.ndarray]:
    """For ONE asset's snapshots sorted by time: index of the first snapshot >= ts + h, and whether it
    exists and is at most one minute late."""
    target = ts + h_min * MIN_MS
    j = np.searchsorted(ts, target, side="left")
    ok = j < len(ts)
    ok[ok] &= ts[j[ok]] <= target[ok] + MIN_MS
    return j, ok


def forward_mid_return(ts: np.ndarray, mid: np.ndarray, h_min: int) -> np.ndarray:
    """ln(mid at the first snapshot >= ts + h) - ln(mid now), for ONE asset's snapshots sorted by
    time. NaN if that snapshot is more than one minute late (gap) or does not exist yet."""
    j, ok = label_snapshot(ts, h_min)
    out = np.full(len(ts), np.nan)
    out[ok] = np.log(mid[j[ok]]) - np.log(mid[ok])
    return out


def build_events(df: pd.DataFrame) -> pd.DataFrame:
    """One row per snapshot: signal inputs (book at that instant) + forward labels and excess."""
    df = df.sort_values(["asset", "ts"]).reset_index(drop=True)
    ev = pd.DataFrame({"asset": df["asset"], "ts": df["ts"].astype("int64"), "t": df["ts"] // MIN_MS})
    for x in DEPTHS:
        ev[f"imb{x}"] = df[f"imbalance_{x}bp"].astype(float)
    ev["round"] = rounds(ev["ts"].to_numpy())
    for h in HORIZONS:
        y, e = np.full(len(df), np.nan), np.full(len(df), np.nan)
        for _, g in df.groupby("asset"):
            idx, ts = g.index.to_numpy(), g["ts"].to_numpy()
            y[idx] = forward_mid_return(ts, g["mid"].to_numpy(float), h)
            j, ok = label_snapshot(ts, h)
            e[idx[ok]] = ts[j[ok]]
        ev[f"y{h}"], ev[f"e{h}"] = y, e                               # label and the time it ends
        mkt = ev.groupby("round")[f"y{h}"].transform("mean")          # assets with a known label
        ev[f"x{h}"] = y - mkt
    return ev


def split_bounds(start: int, end: int) -> dict:
    span = end - start
    emb = EMBARGO_MIN * MIN_MS
    d_end = start + int(span * DEV_FRAC)
    v_end = start + int(span * (DEV_FRAC + VAL_FRAC))
    return {"dev": (start, d_end), "val": (d_end + emb, v_end), "test": (v_end + emb, end)}


def in_split(ev: pd.DataFrame, b: tuple[int, int], h: int) -> pd.DataFrame:
    """Events whose label ends inside the split (its last snapshot, not just ts + h; Amendment 2)."""
    return ev[(ev["ts"] >= b[0]) & (ev[f"e{h}"] < b[1])]


def mask(ev: pd.DataFrame, depth: int, thr: float, sign: int) -> np.ndarray:
    s = ev[f"imb{depth}"].to_numpy()
    return (s >= thr) if sign == 1 else (s <= -thr)


def thin(ev: pd.DataFrame, h: int, col: str) -> pd.DataFrame:
    """In time order, at most one event per asset per h minutes of elapsed time, not clock minutes (Amendment 3).
    The next one can start no earlier than the snapshot that ends the last one's label, so labels never overlap."""
    d = ev[np.isfinite(ev[col])].sort_values(["ts", "asset"])
    return _thin(d.assign(t=d["ts"]), h * MIN_MS) if len(d) else d


def thinned(ev: pd.DataFrame, h: int, col: str) -> np.ndarray:
    """Thinned long-signal outcomes in bp: at most one per asset per h minutes."""
    return thin(ev, h, col)[col].to_numpy(float) * 1e4


def thinned_frame(ev: pd.DataFrame, h: int, col: str) -> pd.DataFrame:
    """Like `thinned`, but keeps ts so outcomes can be clustered by UTC day (exploratory)."""
    k = thin(ev, h, col)
    return pd.DataFrame({"ts": k["ts"].to_numpy(), "r": k[col].to_numpy() * 1e4})


def clustered_t(r: np.ndarray, groups: np.ndarray) -> dict:
    """t of the mean with CR1 standard errors clustered by group (exploratory, Amendment 1)."""
    n, gs = len(r), np.unique(groups)
    if n < 2 or len(gs) < 2:
        return {"n": n, "clusters": int(len(gs)), "t": None}
    u = r - r.mean()
    s = np.array([u[groups == g].sum() for g in gs])
    se = np.sqrt(len(gs) / (len(gs) - 1) * (s ** 2).sum()) / n
    return {"n": n, "clusters": int(len(gs)), "t": round(float(r.mean() / se), 4) if se > 0 else None}


def day_clustered(ev: pd.DataFrame, depth: int, thr: float, h: int, sign: int) -> dict:
    f = thinned_frame(ev[mask(ev, depth, thr, sign)], h, f"x{h}")
    return clustered_t(f["r"].to_numpy(), f["ts"].to_numpy() // DAY_MS)


def tstat(r: np.ndarray) -> dict:
    n = len(r)
    if n < 2 or r.std(ddof=1) == 0:
        return {"n": n, "mean_bps": float(r.mean()) if n else None, "t": None}
    t = r.mean() / (r.std(ddof=1) / np.sqrt(n))
    return {"n": n, "mean_bps": float(r.mean()), "t": float(t)}       # unrounded: S1-S3 and ties compare these


def config_stats(ev: pd.DataFrame, depth: int, thr: float, h: int, sign: int) -> dict:
    sel = ev[mask(ev, depth, thr, sign)]
    ex, raw = tstat(thinned(sel, h, f"x{h}")), tstat(thinned(sel, h, f"y{h}"))
    return {"excess": ex, "raw": raw}


def daily_rank_corr(ev: pd.DataFrame, depth: int, h: int) -> dict:
    """A2: Spearman correlation of imbalance with h-min excess, per UTC day; t-test across days."""
    d = ev[np.isfinite(ev[f"x{h}"]) & np.isfinite(ev[f"imb{depth}"])]
    day = d["ts"] // 86_400_000
    rhos = [stats.spearmanr(g[f"imb{depth}"], g[f"x{h}"]).statistic for _, g in d.groupby(day) if len(g) > 50]
    rhos = np.array([r for r in rhos if np.isfinite(r)])
    if len(rhos) < 3:
        return {"days": int(len(rhos)), "mean_rho": None, "t": None, "p_one_sided": None}
    t = rhos.mean() / (rhos.std(ddof=1) / np.sqrt(len(rhos)))
    return {"days": int(len(rhos)), "mean_rho": round(float(rhos.mean()), 5), "t": round(float(t), 4),
            "p_one_sided": float(stats.t.sf(t, len(rhos) - 1))}


def grid():
    for depth in DEPTHS:
        for thr in THRESHOLDS:
            for h in HORIZONS:
                for sign in SIGNS:
                    yield {"depth": depth, "threshold": thr, "h": h, "sign": sign}


def select(dev_rows: list[dict]) -> dict | None:
    """Max dev excess t among configs with >= 300 thinned dev signals; ties -> smaller h."""
    ok = [r for r in dev_rows if r["dev_n"] >= MIN_N and r["dev_t"] is not None]
    assert all(not any(k.startswith("val") for k in r) for r in ok), "selection must not see validation"
    if not ok:
        return None
    return sorted(ok, key=lambda r: (-r["dev_t"], r["h"]))[0]


def round_trip_hurdle() -> tuple[float, str]:
    res = study005.OUT / "results.json"
    if res.exists():
        r = json.loads(res.read_text())
        # null = infinite (the order could not be filled); it must raise the median, not drop out of it
        c = float(np.median([np.inf if p["adopted_cost_bps"] is None else p["adopted_cost_bps"] for p in r["primary"]]))
        return 2 * (FEE_BPS + c), f"study 005 adopted cost (median across assets {c:.2f} bp/side)"
    return 2 * (FEE_BPS + BASE_COST_BPS), "assumed 3 bp/side (study 005 not yet reported)"


# -- run ------------------------------------------------------------------------------------------
def analyze_events(ev: pd.DataFrame, start: int, end: int) -> dict:
    b = split_bounds(start, end)
    dv = {h: pd.concat([in_split(ev, b["dev"], h), in_split(ev, b["val"], h)]) for h in HORIZONS}

    # Part A (confirmatory): dev + validation combined, Holm-corrected one-sided tests
    a1 = config_stats(dv[5], 10, 0.5, 5, 1)
    a1_p = float(stats.norm.sf(a1["excess"]["t"])) if a1["excess"]["t"] is not None else None
    a2 = daily_rank_corr(dv[5], 10, 5)
    tests = {"A1": a1_p, "A2": a2["p_one_sided"]}
    order = sorted((p, k) for k, p in tests.items() if p is not None)
    holm, alive = {}, True
    for i, (p, k) in enumerate(order):
        thr = 0.05 / (len(tests) - i)
        alive = alive and p < thr
        holm[k] = {"p": p, "holm_threshold": thr, "pass": alive}
    part_a = {"A1": {**a1, **holm.get("A1", {"pass": False}),
                     "exploratory_day_clustered": day_clustered(dv[5], 10, 0.5, 5, 1)},
              "A2": {**a2, **holm.get("A2", {"pass": False})}}

    # Part B: search on development only, then one validation look for the selected config
    dev_rows = []
    for c in grid():
        s = config_stats(in_split(ev, b["dev"], c["h"]), c["depth"], c["threshold"], c["h"], c["sign"])
        dev_rows.append({**c, "dev_n": s["excess"]["n"], "dev_mean_bps": s["excess"]["mean_bps"],
                         "dev_t": s["excess"]["t"]})
    sel = select(dev_rows)
    rows = []
    for r in dev_rows:
        v = config_stats(in_split(ev, b["val"], r["h"]), r["depth"], r["threshold"], r["h"], r["sign"])
        rows.append({**r, "val_n": v["excess"]["n"], "val_mean_bps": v["excess"]["mean_bps"],
                     "val_t": v["excess"]["t"], "val_raw_mean_bps": v["raw"]["mean_bps"]})
    hurdle, hurdle_src = round_trip_hurdle()
    crit = {"S1": False, "S2": False, "S3": False}
    sel_val, per_asset = None, {}
    if sel:
        sel_val = next(r for r in rows if all(r[k] == sel[k] for k in ("depth", "threshold", "h", "sign")))
        crit["S1"] = sel_val["val_t"] is not None and sel_val["val_t"] > 1.96
        crit["S2"] = sel_val["val_raw_mean_bps"] is not None and sel_val["val_raw_mean_bps"] > hurdle
        vv = in_split(ev, b["val"], sel["h"])
        for a, g in vv.groupby("asset"):
            r = thinned(g[mask(g, sel["depth"], sel["threshold"], sel["sign"])], sel["h"], f"x{sel['h']}")
            per_asset[a] = float(r.mean()) if len(r) else None
        crit["S3"] = sum(1 for m in per_asset.values() if m is not None and m > 0) >= 6
        sel_val["exploratory_day_clustered"] = day_clustered(in_split(ev, b["val"], sel["h"]), sel["depth"],
                                                             sel["threshold"], sel["h"], sel["sign"])
        raw = sel_val["val_raw_mean_bps"]
        sel_val["exploratory_raw_over_hurdle"] = round(raw / hurdle, 4) if raw is not None else None
    ok_rows = [r for r in rows if r["dev_n"] >= MIN_N and r["val_t"] is not None]
    best_val = max(ok_rows, key=lambda r: r["val_t"]) if ok_rows else None
    dev_t = np.array([r["dev_t"] for r in ok_rows], float)
    val_t = np.array([r["val_t"] for r in ok_rows], float)
    corr = float(np.corrcoef(dev_t, val_t)[0, 1]) if len(ok_rows) > 2 else None
    return {"splits": {k: list(v) for k, v in b.items()}, "part_a": part_a, "selected": sel,
            "selected_val": sel_val, "selected_val_by_asset": per_asset, "criteria": crit,
            "all_pass": all(crit.values()), "test_split": "SEALED", "round_trip_hurdle_bps": hurdle,
            "hurdle_source": hurdle_src, "configs": rows, "dev_val_t_corr": corr,
            "best_on_validation_BIASED": best_val, "test_rule": TEST_RULE, "s2_expectation": S2_EXPECTATION}


def status(cfg: Config | None = None, now_ms: int | None = None) -> dict:
    s = study005.status(cfg, now_ms)
    s["study"] = "006"
    return s


def analyze(cfg: Config | None = None, now_ms: int | None = None, write: bool = True) -> dict:
    cfg = cfg or load_config()
    now_ms = now_ms or int(time.time() * 1000)
    if not (study005.OUT / "results.json").exists():
        raise SystemExit("study 006 needs study 005's results first (its cost hurdle depends on them; Amendment 1)")
    if write and (OUT / "results.json").exists():
        raise SystemExit("study 006 has already been analysed; it is run once only (Amendment 1)")
    df = study005.load_v2(cfg)
    w = study005.window(df, now_ms)
    if not w["complete"]:
        raise SystemExit(f"study 006 window not complete ({w.get('days_elapsed', 0)} days, snapshots "
                         f"{w.get('snapshots_per_asset')}); no results before then (protocol)")
    win = df[(df["ts"] >= w["start_ts"]) & (df["ts"] < w["end_ts"])]
    res = analyze_events(build_events(win), w["start_ts"], w["end_ts"])
    res.update({"study": "006", "kind": "LIVE_PUBLIC_DATA", "window": w, "amendments": [1, 2, 3],
                "input_fingerprint": study005.fingerprint(
                    win, ["asset", "ts", "mid", *[f"imbalance_{x}bp" for x in DEPTHS]]),
                "label": "UNDERPOWERED" if w["underpowered"] else "CONFIRMATORY",
                "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    if write:
        study005.save_once(OUT, res, default=float)
    return res


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m cit.study006")
    ap.add_argument("cmd", choices=["status", "analyze"])
    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(status(), indent=2))
    else:
        r = analyze()
        print(json.dumps({k: r[k] for k in ("label", "part_a", "selected", "selected_val", "criteria")},
                         indent=2, default=float))


if __name__ == "__main__":
    main()
