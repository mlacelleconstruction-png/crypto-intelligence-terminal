"""Second, plain implementation of study 020, written from the text of reports/study_020_protocol.md.

It exists to be compared with backend/cit/study020.py. It shares no code with it and imports nothing from `cit`. The runner splits
profit into kinds per day; this one keeps a cash account per coin, walks hour by hour and asks what everything is worth. The same AI
wrote both, so agreement guards against coding slips, not against a shared misreading of the text.

    reference(spot, perp, funding, segments)
      spot     coin -> {time ms: price}, only valid prices
      perp     coin -> {time ms: (open, high, low, close, volume)}
      funding  coin -> [(time ms, rate), ...]
      segments [(first Monday ms, number of weeks), ...]
"""
from __future__ import annotations

import math

HOUR = 3_600_000
DAY, WEEK = 24 * HOUR, 168 * HOUR
RECENT = 1_736_121_600_000                       # 2025-01-06 00:00 UTC


def _valid(c):
    if c is None or not all(math.isfinite(v) for v in c):
        return False
    o, h, low, cl, vol = c
    return min(o, h, low, cl) > 0 and vol > 0 and h >= o and h >= cl and low <= o and low <= cl


def _nearest_hour(t):
    return int(math.floor(t / HOUR + 0.5)) * HOUR


def trailing_funding(payments, monday):
    """Yearly rate from the payments of the last 28 days, or None when they do not cover the window."""
    start = monday - 28 * DAY
    inside = [(t, r) for t, r in payments if start <= t < monday]
    if not inside or inside[0][0] > start + 8 * HOUR:
        return None
    times = [t for t, _ in inside] + [monday]
    if any(b - a > 9 * HOUR for a, b in zip(times, times[1:])):
        return None
    return math.fsum(r for _, r in inside) * 365 / 28


class Slot:
    """One coin's slot: a cash account, the coins held and the perpetuals sold short."""
    def __init__(self, size, spot_cost, perp_cost, reset_at):
        self.size, self.cs, self.cp, self.reset_at = size, spot_cost, perp_cost, reset_at
        self.cash = self.coins = self.short = self.ref = 0.0
        self.on = False

    def worth(self, s, p):
        return self.cash + self.coins * s - self.short * p

    def trade_to(self, coins, short, s, p):
        self.cash -= (coins - self.coins) * s + abs(coins - self.coins) * s * self.cs
        self.cash += (short - self.short) * p - abs(short - self.short) * p * self.cp
        self.coins, self.short = coins, short

    def open_or_reset(self, s, p):
        q = self.size / 2 / max(s, p)
        self.trade_to(q, q, s, p)
        self.ref, self.on = p, True

    def needs_reset(self, p):
        return self.short == 0 or p >= self.ref * (1 + self.reset_at) or p <= self.ref * (1 - self.reset_at)

    def liquidate(self):
        """Buying back costs what the sale brought in plus the whole cover of half a slot."""
        self.cash -= self.short * self.ref + self.size / 2
        self.short = 0.0


def run_coin(spot, perp, payments, decisions, first, size, cs, cp, reset_at=0.25):
    """Profit of each week (worth after closing, before opening) and the worth at each midnight (after trades)."""
    paid = {}
    for t, r in payments:
        paid[t] = paid.get(t, 0.0) + r
    slot = Slot(size, cs, cp, reset_at)
    week_marks, midnight, last_worth, last_close = [0.0], [], 0.0, None
    end = first + WEEK * len(decisions)
    for t in range(first, end + HOUR, HOUR):
        candle = perp.get(t)
        candle = candle if _valid(candle) else None
        # 1. funding for what was held until now
        if slot.short > 0 and t in paid:
            slot.cash += paid[t] * slot.short * (candle[0] if candle else last_close)
        # 2. trades
        if (t - first) % DAY == 0:
            s, p = spot.get(t), candle[0] if candle else None
            priced = s is not None and p is not None
            if (t - first) % WEEK == 0:
                wanted = t < end and decisions[(t - first) // WEEK]
                if slot.on and not wanted:
                    slot.trade_to(0.0, 0.0, s, p)
                    slot.on = False
                if t > first:
                    week_marks.append(slot.worth(s or 0.0, p or 0.0))
                if wanted and (not slot.on or slot.needs_reset(p)):
                    slot.open_or_reset(s, p)
            elif slot.on and priced and slot.needs_reset(p):
                slot.open_or_reset(s, p)
            if priced or not slot.on:
                last_worth = slot.worth(s or 0.0, p or 0.0)
            midnight.append(last_worth)
        # 3. this hour's high
        if t < end and slot.short > 0 and candle and candle[1] >= 1.9 * slot.ref:
            slot.liquidate()
        if candle:
            last_close = candle[3]
    return [b - a for a, b in zip(week_marks, week_marks[1:])], midnight


def newey_west_t(x, lags=8):
    n = len(x)
    m = math.fsum(x) / n
    u = [v - m for v in x]
    s = math.fsum(v * v for v in u)
    for k in range(1, lags + 1):
        s += 2 * (1 - k / (lags + 1)) * math.fsum(u[i] * u[i - k] for i in range(k, n))
    var = s / n ** 2 * n / (n - 1)
    return m / math.sqrt(var) if var > 0 else math.nan


def reference(spot, perp, funding, segments, reset_at=0.25):
    coins = list(spot)
    size = 1 / len(coins)
    pays = {c: sorted((_nearest_hour(t), r) for t, r in funding[c]) for c in coins}
    rules = {"H1": {}, "H2": {}}
    for k, (first, weeks) in enumerate(segments):
        for c in coins:
            on, picks = False, []
            for w in range(weeks):
                a = trailing_funding(pays[c], first + WEEK * w)
                on = a is not None and (a >= 0.10 if on else a >= 0.15)
                picks.append(on)
            rules["H1"][k, c], rules["H2"][k, c] = picks, [True] * weeks
    mondays = [first + WEEK * w for first, weeks in segments for w in range(weeks)]
    out = {}
    for h, picks in rules.items():
        def total(cs, cp):
            profit, path = {c: [] for c in coins}, []
            for k, (first, _) in enumerate(segments):
                runs = {c: run_coin(spot[c], perp[c], pays[c], picks[k, c], first, size, cs, cp, reset_at) for c in coins}
                base = path[-1] if path else 0.0
                path += [base + math.fsum(v) for v in zip(*(runs[c][1] for c in coins))]
                for c in coins:
                    profit[c] += runs[c][0]
            return profit, path
        (profit, path), (dear, _) = total(0.0013, 0.0008), total(0.0016, 0.0011)
        on = {c: [v for k in range(len(segments)) for v in picks[k, c]] for c in coins}
        n_on = [sum(on[c][w] for c in coins) for w in range(len(mondays))]
        p = [math.fsum(profit[c][w] for c in coins) for w in range(len(mondays))]
        x = [v - 0.05 * 7 / 365 * n / len(coins) for v, n in zip(p, n_on)]
        by_coin = {c: math.fsum(profit[c]) - 0.05 * 7 / 365 * sum(on[c]) / len(coins) for c in coins}
        used = sum(n_on) / len(coins)
        peak = fall = 0.0
        for v in path:
            peak = max(peak, v)
            fall = max(fall, peak - v)
        t = newey_west_t(x)
        yearly = [math.fsum(math.fsum(q[c]) for c in coins) / used * 365 / 7 if used else math.nan for q in (profit, dear)]
        recent = math.fsum(v for v, m in zip(x, mondays) if m >= RECENT)
        out[h] = {"p": p, "x": x, "n_on": n_on, "t": t, "p_value": 0.5 * math.erfc(t / math.sqrt(2)) if not math.isnan(t) else 1.0,
                  "yearly": yearly, "recent": recent, "fall": fall, "worst_week": min(p), "by_coin": by_coin,
                  "without_10": math.fsum(sorted(x)[:-10]), "without_coin": math.fsum(x) - max(by_coin.values()),
                  "recent_on": sum(n for n, m in zip(n_on, mondays) if m >= RECENT), "mean": math.fsum(x) / len(x)}
    lo, hi = sorted(out, key=lambda h: out[h]["p_value"])
    significant = {lo: out[lo]["p_value"] < 0.025}
    significant[hi] = significant[lo] and out[hi]["p_value"] < 0.05
    for h, r in out.items():
        r["criteria"] = {"S": significant[h] and r["mean"] > 0, "E": all(v >= 0.08 for v in r["yearly"]), "R": r["recent"] > 0,
                         "L": r["worst_week"] >= -0.05 and r["fall"] < 0.10, "B": r["without_10"] > 0 and r["without_coin"] > 0}
        c, quiet = r["criteria"], h == "H1" and r["recent_on"] < 52
        if all(c.values()) and not quiet:
            r["verdict"] = "PASS"
        elif c["S"] and c["E"] and c["L"] and c["B"] and quiet:
            r["verdict"] = "DORMANT"
        else:
            r["verdict"] = "FAIL"
    return out
