"""Run with: python reports/study_020/independent_check.py
Recompute study 020 with the second version, straight from the stored files, and compare with the saved result."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend" / "tests"))
from study020_reference import HOUR, WEEK, reference

COINS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"]
raw = root / "data" / "raw"
ms = lambda d: int(pd.Timestamp(d, tz="UTC").value // 10**6)
segments = [(ms("2021-01-04"), 193, "history_2020", "history_2020"), (ms("2024-09-23"), 83, "history_2y", "history_2y"),
            (ms("2026-09-21"), 10, "forward_2026q4", "history_2y")]
spot, perp, funding = {}, {}, {}
for c in COINS:
    spot[c], perp[c], pay = {}, {}, {}
    for first, weeks, s_set, f_set in segments:
        end = first + WEEK * weeks
        d = pd.read_parquet(raw / "binance_spot" / "5m" / s_set / f"{c}USDT.parquet")
        d = d[(d.ts >= first) & (d.ts <= end) & (d.ts % HOUR == 0)]
        spot[c] |= {int(t): float(o) for t, o in zip(d.ts, d.open) if o > 0}
        f = pd.read_parquet(raw / "binance_futures" / "funding" / f_set / f"{c}USDT.parquet")
        for t, r in zip(f.funding_time, f.funding_rate):
            h = round(t / HOUR) * HOUR
            assert pay.get(h, r) == r, "the two funding files disagree"
            pay[h] = float(r)
    funding[c] = sorted(pay.items())
    sets = [raw / "binance_futures" / "perp_1h" / x / f"{c}USDT.parquet" for x in ("carry_2021", "carry_2021_days")]
    for p in sets:
        if p.exists():
            d = pd.read_parquet(p)
            for t, *v in d[["ts", "open", "high", "low", "close", "qv"]].itertuples(index=False):
                perp[c].setdefault(int(t), tuple(map(float, v)))
    for t in [t for t in perp[c] if not any(a <= t <= a + WEEK * n for a, n, _, _ in segments)]:
        del perp[c][t]
want = reference(spot, perp, funding, [(a, n) for a, n, _, _ in segments])
s = json.loads((root / "reports/study_020/summary.json").read_text())
wk = pd.read_csv(root / "reports/study_020/weekly.csv")
for h in ("H1", "H2"):
    g, r = s["hypotheses"][h], want[h]
    pairs = [("t", r["t"]), ("p_one_sided", r["p_value"]), ("yearly_on_capital_used", r["yearly"][0]), ("yearly_with_doubled_spreads", r["yearly"][1]),
             ("excess_since_2025", r["recent"]), ("largest_fall", r["fall"]), ("worst_week", r["worst_week"]),
             ("excess_without_10_best_weeks", r["without_10"]), ("excess_without_best_coin", r["without_coin"]), ("coin_weeks_since_2025", r["recent_on"])]
    print(h, "largest weekly difference %.1e" % np.abs(wk[f"{h}_excess"] - np.array(r["x"])).max(),
          "| largest difference in the summary %.1e" % max(abs(g[k] - v) for k, v in pairs),
          "| same criteria", {c: g[c] for c in "SERLB"} == r["criteria"], "| same verdict", g["verdict"] == r["verdict"], r["verdict"])
