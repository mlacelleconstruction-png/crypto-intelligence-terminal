"""Second, independent implementation of study 006, written only from reports/study_006_protocol.md.

It exists to be compared with backend/cit/study006.py. It shares no code with it, imports nothing from `cit`,
reads no file, and is deliberately plain: one asset, one round, one signal at a time, with lists and
dictionaries. Where the protocol can be read in more than one way, the reading taken here is marked "READING:".

`reference(snaps, start_ms, end_ms, hurdle_bps)` is the only entry point. Every row at or after the end of the
validation split is thrown away before anything is computed, so the sealed test split cannot influence it.

The default result is the independent one: it was finished and frozen before study006.py was opened. The optional
`code_readings` were added afterwards, when the comparison on synthetic data had shown where the two differ. They
switch single steps to the code's reading, so that a difference on real data can be traced to its cause:

  "label_end"        an event is inside a split if ts + h <= split end, although its label may end up to a minute
                     later (in the embargo; rows from the start of the test split on are still never kept)
  "minute_thinning"  thinning counts clock minutes (ts // 60000) instead of elapsed time (the code until Amendment 3)
  "gap_rounds"       a new round starts only after 20 s without a snapshot
  "day_minimum"      A2 skips days with 50 pairs or fewer, and gives no result under 3 days
"""
from __future__ import annotations

import math

import pandas as pd
from scipy import stats

MINUTE = 60_000
DAY = 86_400_000
DEPTHS = (5, 10, 25)
THRESHOLDS = (0.3, 0.5, 0.7)
HORIZONS = (1, 5, 15)
SIGNS = (1, -1)
EMBARGO_MIN = 30
MAX_LATE_MS = MINUTE
MIN_SIGNALS = 300
ALPHA = 0.05
T_BAR = 1.96
MIN_POSITIVE_ASSETS = 6
BPS = 10_000.0
# READING: a "snapshot round" is one pass of the collector over the assets. Passes are a minute apart and last a few
# seconds, so a new round starts when an asset comes up again or 30 s after the round's first snapshot. The
# wall-clock minute plays no part: a pass that starts at 12:00:58 and ends at 12:01:03 is one round.
ROUND_SPAN_MS = 30_000
CODE_READINGS = ("label_end", "minute_thinning", "gap_rounds", "day_minimum")


# ------------------------------------------------------------------------------------------ small tools
def _mean(values):
    return math.fsum(values) / len(values) if values else math.nan


def _t_stat(values):
    """Mean over its standard error (n - 1 in the variance); NaN when it does not exist."""
    n = len(values)
    if n < 2:
        return math.nan
    m = _mean(values)
    variance = math.fsum((v - m) ** 2 for v in values) / (n - 1)
    if variance <= 0.0:
        return math.nan
    return m / math.sqrt(variance / n)


def _normal_upper_tail(t):
    return math.nan if math.isnan(t) else 0.5 * math.erfc(t / math.sqrt(2.0))


def _ranks(values):
    """Ranks 1..n, tied values share their average rank."""
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def _spearman(x, y):
    """Pearson correlation of the ranks; NaN when either side is constant or there are under 3 pairs."""
    if len(x) < 3:
        return math.nan
    rx, ry = _ranks(x), _ranks(y)
    mx, my = _mean(rx), _mean(ry)
    sxx = math.fsum((a - mx) ** 2 for a in rx)
    syy = math.fsum((b - my) ** 2 for b in ry)
    if sxx <= 0.0 or syy <= 0.0:
        return math.nan
    return math.fsum((a - mx) * (b - my) for a, b in zip(rx, ry)) / math.sqrt(sxx * syy)


# ------------------------------------------------------------------------------------------ splits
def split_bounds(start_ms, end_ms):
    """Half-open [from, to) in ms. First 50 %, next 25 %, last 25 %.

    READING: the 30-minute embargo is taken from the beginning of the later split, so each split ends exactly at
    its percentage mark and the next one begins 30 minutes after that mark.
    """
    length = end_ms - start_ms
    half, three_quarters = start_ms + length * 0.5, start_ms + length * 0.75
    gap = EMBARGO_MIN * MINUTE
    return {"dev": (float(start_ms), half), "val": (half + gap, three_quarters),
            "test": (three_quarters + gap, float(end_ms))}


# ------------------------------------------------------------------------------------------ rounds and labels
def _read_rows(snaps, start_ms, stop_ms):
    """Plain dictionaries, in time order, for start <= ts < stop. Nothing at or after `stop` is kept."""
    rows = []
    columns = [snaps[c].tolist() for c in ("asset", "ts", "mid", "imbalance_5bp", "imbalance_10bp",
                                           "imbalance_25bp")]
    for asset, ts, mid, i5, i10, i25 in zip(*columns):
        if start_ms <= ts < stop_ms:
            rows.append({"asset": asset, "ts": int(ts), "mid": float(mid),
                         "imb": {d: math.nan if x is None else float(x) for d, x in ((5, i5), (10, i10), (25, i25))},
                         "label": {}, "ends": {}, "excess": {}})
    rows.sort(key=lambda r: (r["ts"], str(r["asset"])))
    return rows


def _rounds(rows, by_gap=False):
    """Lists of rows, one list per round."""
    rounds = []
    for row in rows:
        current = rounds[-1] if rounds else None
        if current is None:
            fresh = True
        elif by_gap:
            fresh = row["ts"] - current[-1]["ts"] > 20_000
        else:
            fresh = row["ts"] - current[0]["ts"] > ROUND_SPAN_MS or any(r["asset"] == row["asset"] for r in current)
        if fresh:
            rounds.append([row])
        else:
            current.append(row)
    return rounds


def _attach_labels(rows):
    """ln(mid at the asset's first snapshot >= h minutes later) - ln(mid now); absent if > 1 minute late."""
    by_asset = {}
    for row in rows:
        by_asset.setdefault(row["asset"], []).append(row)
    for series in by_asset.values():
        for h in HORIZONS:
            j = 0
            for row in series:
                due = row["ts"] + h * MINUTE
                while j < len(series) and series[j]["ts"] < due:
                    j += 1
                if j == len(series) or series[j]["ts"] - due > MAX_LATE_MS:
                    continue
                value = math.log(series[j]["mid"]) - math.log(row["mid"])
                if not math.isnan(value):
                    row["label"][h] = value
                    row["ends"][h] = series[j]["ts"]
    return sorted(by_asset, key=str)


def _attach_excess(rounds):
    """READING: the mean is over the assets of the round that have a label, the asset itself included. An asset whose
    imbalance is missing still counts, because its label exists."""
    for members in rounds:
        for h in HORIZONS:
            labels = [r["label"][h] for r in members if h in r["label"]]
            for r in members:
                if h in r["label"]:
                    r["excess"][h] = r["label"][h] - _mean(labels)


def _belongs(row, h, bounds, nominal=False):
    """The event starts inside the split and its label ends inside it."""
    if h not in row["label"] or row["ts"] < bounds[0]:
        return False
    return row["ts"] + h * MINUTE <= bounds[1] if nominal else row["ends"][h] < bounds[1]


# ------------------------------------------------------------------------------------------ signals
def _thinned(rows, depth, threshold, h, sign, unit=1):
    """Signals in time order, at most one per asset per h minutes.

    READING: after a signal the asset is silent until h full minutes have passed (a rolling wait, not fixed clock
    blocks). Only events that belong to the split are candidates, so one without a label takes no slot.
    `unit` is the clock's resolution in ms.
    """
    last = {}
    kept = []
    for row in rows:
        imbalance = row["imb"][depth]
        fires = imbalance >= threshold if sign > 0 else imbalance <= -threshold  # False for NaN
        if not fires:
            continue
        clock = row["ts"] // unit * unit
        if row["asset"] in last and clock - last[row["asset"]] < h * MINUTE:
            continue
        last[row["asset"]] = clock
        kept.append(row)
    return kept


def _holm(p_values):
    """Step down from the smallest p; the first failure stops it. A missing p never passes."""
    decision = {name: False for name in p_values}
    order = sorted(p_values, key=lambda k: math.inf if math.isnan(p_values[k]) else p_values[k])
    for position, name in enumerate(order):
        if not p_values[name] <= ALPHA / (len(order) - position):
            break
        decision[name] = True
    return decision


# ------------------------------------------------------------------------------------------ the study
def reference(snaps: pd.DataFrame, start_ms, end_ms, hurdle_bps, *, code_readings=()) -> dict:
    if not set(code_readings) <= set(CODE_READINGS):
        raise ValueError(f"unknown reading in {code_readings}; known: {CODE_READINGS}")
    nominal = "label_end" in code_readings
    unit = MINUTE if "minute_thinning" in code_readings else 1
    bounds = split_bounds(start_ms, end_ms)
    # The sealed quarter is gone from here on (with "label_end": everything from the test split's start on).
    rows = _read_rows(snaps, start_ms, bounds["test"][0] if nominal else bounds["val"][1])
    assets = _attach_labels(rows)
    _attach_excess(_rounds(rows, "gap_rounds" in code_readings))

    inside = {(split, h): [r for r in rows if _belongs(r, h, bounds[split], nominal)]
              for split in ("dev", "val") for h in HORIZONS}
    both = inside["dev", 5] + inside["val", 5]

    # Part A -------------------------------------------------------------------------------------------
    a1_values = [r["excess"][5] * BPS for r in _thinned(both, 10, 0.5, 5, 1, unit)]
    a1_t = _t_stat(a1_values)
    a1 = {"n": len(a1_values), "mean_bps": _mean(a1_values), "t": a1_t, "p": _normal_upper_tail(a1_t)}

    days = {}
    for r in both:
        if not math.isnan(r["imb"][10]):
            days.setdefault(r["ts"] // DAY, []).append((r["imb"][10], r["excess"][5]))
    fewest, fewest_days = (51, 3) if "day_minimum" in code_readings else (0, 0)
    rhos = {d: _spearman([x for x, _ in pairs], [y for _, y in pairs]) for d, pairs in sorted(days.items())
            if len(pairs) >= fewest}
    usable = [rho for rho in rhos.values() if not math.isnan(rho)]
    n_days = len(usable)
    if n_days < fewest_days:
        usable = []
    a2_t = _t_stat(usable)
    # READING: the protocol writes "(normal approximation)" for A1 only; A2 is a t-test over a dozen days, so its
    # p comes from Student's t with days - 1 degrees of freedom.
    a2 = {"days": n_days, "mean_rho": _mean(usable), "t": a2_t,
          "p": float(stats.t.sf(a2_t, len(usable) - 1)) if not math.isnan(a2_t) else math.nan,
          "rho_by_day": rhos}
    holm = _holm({"A1": a1["p"], "A2": a2["p"]})

    # Part B -------------------------------------------------------------------------------------------
    configs = {}
    val_signals = {}
    for depth in DEPTHS:
        for threshold in THRESHOLDS:
            for h in HORIZONS:
                for sign in SIGNS:
                    key = (depth, threshold, h, sign)
                    dev = [r["excess"][h] * BPS
                           for r in _thinned(inside["dev", h], depth, threshold, h, sign, unit)]
                    val_signals[key] = _thinned(inside["val", h], depth, threshold, h, sign, unit)
                    val = [r["excess"][h] * BPS for r in val_signals[key]]
                    configs[key] = {"dev_n": len(dev), "dev_mean_bps": _mean(dev), "dev_t": _t_stat(dev),
                                    "val_n": len(val), "val_mean_bps": _mean(val), "val_t": _t_stat(val),
                                    "val_raw_bps": _mean([r["label"][h] * BPS for r in val_signals[key]])}

    # Selection sees development numbers only.
    # READING: a tie in t at the same h is not covered by the protocol; the first in grid order is kept.
    development = {key: (c["dev_n"], c["dev_t"]) for key, c in configs.items()}
    selected = None
    for key, (n, t) in development.items():
        if n < MIN_SIGNALS or math.isnan(t):
            continue
        if selected is None or t > development[selected][1] or \
                (t == development[selected][1] and key[2] < selected[2]):
            selected = key

    out = {"splits": bounds, "assets": assets, "A1": a1, "A2": a2, "holm": holm, "configs": configs,
           "selected": selected, "hurdle_bps": hurdle_bps, "per_asset_val_bps": {}, "positive_assets": 0,
           "S1": False, "S2": False, "S3": False}
    if selected is not None:
        h = selected[2]
        for asset in assets:
            values = [r["excess"][h] * BPS for r in val_signals[selected] if r["asset"] == asset]
            out["per_asset_val_bps"][asset] = _mean(values)          # NaN without signals: not positive
        out["positive_assets"] = sum(1 for m in out["per_asset_val_bps"].values() if m > 0)
        out["S1"] = configs[selected]["val_t"] > T_BAR
        out["S2"] = configs[selected]["val_raw_bps"] > hurdle_bps
        out["S3"] = out["positive_assets"] >= MIN_POSITIVE_ASSETS
    return out
