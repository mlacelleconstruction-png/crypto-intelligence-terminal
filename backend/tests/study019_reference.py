"""Second, independent implementation of study 019, written only from reports/study_019_protocol.md.

It exists to be compared with backend/cit/study019.py. It shares no code with it, imports nothing from
`cit`, and is deliberately slow and plain: one coin, one week, one day at a time, with calendar dates.
Where the protocol can be read in two ways, the reading taken here is marked "READING:".
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

import numpy as np

HYPOTHESES = ("H1", "H2")
N_PICKS = 6
WEIGHT = 1.0 / 6.0
UNIVERSE = 30
MIN_CLOSES = 181
VOL_FLOOR = 0.01
MIN_DOLLAR_VOLUME = 1_000_000.0
VOLUME_DAYS = 30
STRENGTH_DAYS = 21
EXIT_PENALTY = 0.10
COST_20 = 0.0020
COST_30 = 0.0030
NW_LAGS = 4
ALPHA = 0.05
MIN_COINS_HELD = 10
MAX_UNCHANGED = 0.90
SMALL_EDGE = 0.005
DAY_MS = 86_400_000


# ------------------------------------------------------------------------------------------ small tools
def _mean(values):
    return math.fsum(values) / len(values)


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n % 2 == 1:
        return ordered[n // 2]
    return (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0


def _sample_std(values):
    m = _mean(values)
    return math.sqrt(math.fsum((v - m) ** 2 for v in values) / (len(values) - 1))


def _slope(y, x):
    """Least-squares slope of y on x with an intercept; None when it cannot be fitted."""
    if len(x) < 2:
        return None
    mx, my = _mean(x), _mean(y)
    sxx = math.fsum((xi - mx) ** 2 for xi in x)
    if sxx <= 0.0:
        return None
    return math.fsum((xi - mx) * (yi - my) for xi, yi in zip(x, y)) / sxx


def _regress(y, x):
    """y = a + b x + error. Newey-West (Bartlett, 4 lags, times N/(N-K)) standard error of a.

    Returns (a, b, se, t, p); p is one-sided for a > 0 from the normal distribution.
    """
    n = len(y)
    b = _slope(y, x)
    if b is None or n < 3:
        return None, None, None, None, None
    a = _mean(y) - b * _mean(x)
    errors = [yi - a - b * xi for yi, xi in zip(y, x)]

    # Scores: h_t = error_t * (1, x_t). Their long-run covariance is the "meat".
    scores = [(e, e * xi) for e, xi in zip(errors, x)]
    meat = [[0.0, 0.0], [0.0, 0.0]]
    for i in range(2):
        for j in range(2):
            total = math.fsum(s[i] * s[j] for s in scores)
            for lag in range(1, NW_LAGS + 1):
                bartlett = 1.0 - lag / (NW_LAGS + 1.0)
                forward = math.fsum(scores[t][i] * scores[t - lag][j] for t in range(lag, n))
                backward = math.fsum(scores[t - lag][i] * scores[t][j] for t in range(lag, n))
                total += bartlett * (forward + backward)
            meat[i][j] = total

    # First row of (X'X)^-1, which is all that the variance of a needs.
    sx = math.fsum(x)
    sxx = math.fsum(xi * xi for xi in x)
    det = n * sxx - sx * sx
    top = (sxx / det, -sx / det)
    variance = 0.0
    for i in range(2):
        for j in range(2):
            variance += top[i] * meat[i][j] * top[j]
    variance *= n / (n - 2)
    se = math.sqrt(max(variance, 0.0))

    if se > 0.0:
        t = a / se
    elif a == 0.0:
        t = 0.0
    else:
        t = math.copysign(math.inf, a)
    p = 0.5 * math.erfc(t / math.sqrt(2.0))
    return a, b, se, t, p


def _g(net, basket, b):
    """G = mean weekly return after costs - b x the basket's mean weekly return."""
    if b is None or not net:
        return None
    return _mean(net) - b * _mean(basket)


def _above_zero(value):
    return value is not None and value > 0.0


# ------------------------------------------------------------------------------------------- the study
def reference(day_ms, symbols, open_, high, low, close, qv, first_monday="2020-07-06", n_weeks=334,
              block_ends=("2022-05-30", "2024-08-26"), min_weeks=250, min_universe=20) -> dict:
    # ---- inputs as plain Python lists, addressed [day][coin]
    stamps = [int(v) for v in np.asarray(day_ms)]
    symbols = [str(s) for s in symbols]
    for earlier, later in zip(stamps, stamps[1:]):
        if later - earlier != DAY_MS:
            raise ValueError("day_ms must hold every calendar day")
    if symbols != sorted(symbols) or len(set(symbols)) != len(symbols):
        raise ValueError("symbols must be sorted and unique")
    opens = np.asarray(open_, dtype=np.float64).tolist()
    highs = np.asarray(high, dtype=np.float64).tolist()
    lows = np.asarray(low, dtype=np.float64).tolist()
    closes = np.asarray(close, dtype=np.float64).tolist()
    volumes = np.asarray(qv, dtype=np.float64).tolist()
    n_days, n_coins = len(stamps), len(symbols)

    row_of = {}
    for d, stamp in enumerate(stamps):
        moment = datetime.fromtimestamp(stamp // 1000, tz=timezone.utc)
        if stamp % DAY_MS != 0:
            raise ValueError("day_ms must be UTC midnights")
        row_of[moment.date()] = d

    # ---- series: first_day[d][c] is the row where the unbroken series that contains day d began,
    #      or None when day d has no valid candle.
    first_day = [[None] * n_coins for _ in range(n_days)]
    for c in range(n_coins):
        for d in range(n_days):
            o, h, l, k, v = opens[d][c], highs[d][c], lows[d][c], closes[d][c], volumes[d][c]
            valid = all(math.isfinite(p) and p > 0.0 for p in (o, h, l, k))
            valid = valid and h >= max(o, k) and l <= min(o, k)
            valid = valid and math.isfinite(v) and v > 0.0
            if not valid:
                continue
            continues = d > 0 and first_day[d - 1][c] is not None
            if continues:
                previous_close = closes[d - 1][c]
                if o > 2.0 * previous_close or o < 0.5 * previous_close:
                    continues = False
            first_day[d][c] = first_day[d - 1][c] if continues else d

    # ---- what one dollar put into a coin at Monday's open has become at next Monday's open
    def outcome(c, sunday, monday, next_monday):
        series = first_day[sunday][c]
        if first_day[monday][c] != series:
            return "cash", 0.0  # no candle or a jump on Monday: never bought
        for d in range(monday + 1, next_monday + 1):
            if first_day[d][c] != series:
                last_close = closes[d - 1][c]
                return "sold", last_close * (1.0 - EXIT_PENALTY) / opens[monday][c] - 1.0
        return "held", opens[next_monday][c] / opens[monday][c] - 1.0

    # ---- pass 1: who qualifies, who is picked, returns before costs
    start = date.fromisoformat(first_monday)
    if start.weekday() != 0:
        raise ValueError("first_monday is not a Monday")
    weeks = []
    for w in range(n_weeks):
        this_monday = start + timedelta(days=7 * w)
        for needed in (this_monday - timedelta(days=1), this_monday, this_monday + timedelta(days=7)):
            if needed not in row_of:
                raise ValueError(f"the panel does not contain {needed}")
        sunday = row_of[this_monday - timedelta(days=1)]
        monday = row_of[this_monday]
        next_monday = row_of[this_monday + timedelta(days=7)]

        passed = []  # (coin, median volume, strength, volatility)
        for c in range(n_coins):
            series = first_day[sunday][c]
            if series is None or sunday - series + 1 < MIN_CLOSES:
                continue
            last_closes = [closes[d][c] for d in range(sunday - MIN_CLOSES + 1, sunday + 1)]
            log_returns = [math.log(b / a) for a, b in zip(last_closes, last_closes[1:])]
            volatility = _sample_std(log_returns)
            if volatility < VOL_FLOOR:
                continue
            volume = _median([volumes[d][c] for d in range(sunday - VOLUME_DAYS + 1, sunday + 1)])
            if volume < MIN_DOLLAR_VOLUME:
                continue
            strength = math.log(closes[sunday][c] / closes[sunday - STRENGTH_DAYS][c])
            passed.append((c, volume, strength, volatility))
        passed.sort(key=lambda row: (-row[1], symbols[row[0]]))
        universe = passed[:UNIVERSE]

        week = {
            "date": this_monday.isoformat(),
            "qualified": sorted(symbols[row[0]] for row in universe),
            "evaluated": len(universe) >= min_universe,
            "basket": None,
        }
        for name in HYPOTHESES:
            week[name] = {"picks": [], "gross": None, "net20": None, "net30": None}
        if week["evaluated"]:
            results = {symbols[row[0]]: outcome(row[0], sunday, monday, next_monday) for row in universe}
            week["basket"] = math.fsum(r for _, r in results.values()) / len(results)
            strongest = sorted(universe, key=lambda row: (-row[2], symbols[row[0]]))
            calmest = sorted(universe, key=lambda row: (row[3], symbols[row[0]]))
            week["H1"]["picks"] = [symbols[row[0]] for row in strongest[:N_PICKS]]
            week["H2"]["picks"] = [symbols[row[0]] for row in calmest[:N_PICKS]]
            for name in HYPOTHESES:
                chosen = {s: results[s] for s in week[name]["picks"]}
                week[name]["_results"] = chosen
                week[name]["gross"] = math.fsum(WEIGHT * r for _, r in chosen.values())
        weeks.append(week)

    # ---- pass 2: costs
    for name in HYPOTHESES:
        drifted = {}  # weights at this Monday's open, before trading
        for w, week in enumerate(weeks):
            if not week["evaluated"]:
                drifted = {}  # everything was sold at the end of the last evaluated week
                continue
            mine = week[name]
            target = {s: WEIGHT for s, (state, _) in mine["_results"].items() if state != "cash"}
            turnover = math.fsum(abs(target.get(s, 0.0) - drifted.get(s, 0.0))
                                 for s in sorted(set(target) | set(drifted)))
            # READING: "after the week's price moves" = divided by 1 + the return before costs.
            # The mid-week selling fee is not taken out of the denominator (effect below 1e-6 a week).
            sold_value = 0.0
            drifted = {}
            for s in target:
                state, r = mine["_results"][s]
                if state == "sold":
                    sold_value += WEIGHT * (1.0 + r)
                else:
                    drifted[s] = WEIGHT * (1.0 + r) / (1.0 + mine["gross"])
            run_ends = w + 1 == len(weeks) or not weeks[w + 1]["evaluated"]
            for key, cost in (("net20", COST_20), ("net30", COST_30)):
                value = (1.0 - cost * turnover) * (1.0 + mine["gross"] - cost * sold_value)
                if run_ends:
                    value *= 1.0 - cost * math.fsum(drifted.values())
                mine[key] = value - 1.0

    # ---- pass 3: statistics for each hypothesis
    used = [week for week in weeks if week["evaluated"]]
    basket = [week["basket"] for week in used]
    first_end, second_end = block_ends  # ISO dates compare correctly as text
    block_of = [1 if week["date"] <= first_end else 2 if week["date"] <= second_end else 3 for week in used]
    out = {"weeks": weeks}
    for name in HYPOTHESES:
        gross = [week[name]["gross"] for week in used]
        net20 = [week[name]["net20"] for week in used]
        net30 = [week[name]["net30"] for week in used]
        a, b, se, t, p = _regress(gross, basket)

        def g_of(blocks):
            rows = [i for i, block in enumerate(block_of) if block in blocks]
            x = [basket[i] for i in rows]
            return _g([net20[i] for i in rows], x, _slope([gross[i] for i in rows], x))

        g20, g30 = _g(net20, basket, b), _g(net30, basket, b)
        g_blocks = [g_of((1,)), g_of((2,)), g_of((3,))]
        g_late = g_of((2, 3))

        # What each ticker added beyond the market. A pick that never traded was not held: it adds nothing.
        added = {}
        for week in used:
            for s, (state, r) in week[name]["_results"].items():
                if state != "cash" and b is not None:
                    added.setdefault(s, []).append(WEIGHT * (r - b * week["basket"]))
        contribution = {s: math.fsum(parts) / len(used) for s, parts in added.items()}
        best_coin = min(contribution, key=lambda s: (-contribution[s], s)) if contribution else None
        best = contribution[best_coin] if best_coin is not None else None

        growth = 1.0
        for r in net20:
            growth *= 1.0 + r

        # READING: only coins really bought count as "ever held".
        held = {s for week in used for s, (state, _) in week[name]["_results"].items() if state != "cash"}
        # READING: neighbours are calendar neighbours; a pair across a cash week is not counted.
        pairs = same = 0
        for before, after in zip(weeks, weeks[1:]):
            if before["evaluated"] and after["evaluated"]:
                pairs += 1
                same += set(before[name]["picks"]) == set(after[name]["picks"])
        unchanged = same / pairs if pairs else None

        # READING: the "picks unchanged" test is for H1 alone and makes only H1 degenerate.
        degenerate = len(used) < min_weeks or len(held) < MIN_COINS_HELD
        if name == "H1" and unchanged is not None and unchanged > MAX_UNCHANGED:
            degenerate = True

        out[name] = {
            "a": a, "b": b, "se": se, "t": t, "p": p, "n_weeks": len(used),
            "G20": g20, "G30": g30, "G_blocks": g_blocks, "G_blocks_2_3": g_late,
            "best_coin": best_coin, "best_coin_contribution": best,
            "compounded_net20": growth - 1.0,
            "coins_held": len(held), "unchanged_share": unchanged,
            "S": False,
            "C": _above_zero(g20) and _above_zero(g30),
            "B": sum(_above_zero(g) for g in g_blocks) >= 2 and _above_zero(g_late),
            "K": g20 is not None and best is not None and g20 - best > 0.0,
            "M": growth - 1.0 > 0.0,
            "degenerate": degenerate, "verdict": None, "label": None,
        }

    # ---- Holm at 5% over the hypotheses that are not degenerate
    family = sorted((out[name]["p"], name) for name in HYPOTHESES
                    if not out[name]["degenerate"] and out[name]["p"] is not None)
    for rank, (p, name) in enumerate(family):
        if p > ALPHA / (len(family) - rank):
            break
        out[name]["S"] = out[name]["a"] > 0.0

    # ---- verdicts
    for name in HYPOTHESES:
        h = out[name]
        if h["degenerate"]:
            h["verdict"] = "DEGENERATE"
        elif all(h[key] for key in ("S", "C", "B", "K", "M")):
            h["verdict"] = "SUPPORTED"
        else:
            h["verdict"] = "FAIL"
            top = None if h["a"] is None else h["a"] + 1.645 * h["se"]
            h["label"] = "too small to matter" if top is not None and top < SMALL_EDGE else "not settled"
    for week in weeks:
        for name in HYPOTHESES:
            week[name].pop("_results", None)
    return out
