"""Independent check of study 018: recomputes both tests from the raw parquet files with pandas only (no cit code).

    python reports/study_018/independent_check.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
COINS, SIDE = ["BTC", "ETH", "SOL", "DOGE", "ADA"], 0.0013
SEG = [("history_2020", "2022-06-27", 116), ("history_2y", "2024-09-23", 83), ("forward_2026q4", "2026-09-21", 11)]


def newey_west(y, X, lags=4):
    n, k = X.shape
    bread = np.linalg.inv(X.T @ X)
    b = bread @ X.T @ y
    e = y - X @ b
    meat = sum((1 - abs(i - j) / (lags + 1)) * e[i] * e[j] * np.outer(X[i], X[j])
               for i in range(n) for j in range(max(0, i - lags), min(n, i + lags + 1)))
    return b, np.sqrt(np.diag(bread @ meat @ bread * n / (n - k)))


views = {c: pd.read_parquet(ROOT / f"data/raw/wikimedia/pageviews/attention_2020/{c}.parquet").set_index("day")["views"] for c in COINS}
for c in COINS:
    views[c].index = pd.to_datetime(views[c].index, unit="ms")
rows, strat1, strat2 = [], [], []
for ds, first, n in SEG:
    opens = {}
    for c in COINS:
        f = pd.read_parquet(ROOT / f"data/raw/binance_spot/5m/{ds}/{c}USDT.parquet", columns=["ts", "open"])
        opens[c] = pd.Series(f["open"].to_numpy(), index=pd.to_datetime(f["ts"], unit="ms"))
    mons = pd.date_range(first, periods=n + 1, freq="7D")
    fills = pd.DataFrame({c: opens[c].reindex(mons + pd.Timedelta(minutes=5)).to_numpy() for c in COINS}, index=mons)
    assert fills.notna().all().all()
    ret = (fills.shift(-1) / fills - 1).iloc[:-1]
    att = pd.DataFrame({c: [np.log(views[c][m - pd.Timedelta(days=9):m - pd.Timedelta(days=3)].sum())
                            - np.log(views[c][m - pd.Timedelta(days=37):m - pd.Timedelta(days=10)].sum() / 4) for m in ret.index]
                        for c in COINS}, index=ret.index)
    # H1: fully in BTC or fully in cash, paying 13 bp at each switch and at the end
    was = False
    for i, m in enumerate(ret.index):
        now = att.loc[m, "BTC"] > 0
        v = (1 - SIDE * (now != was)) * (1 + ret.loc[m, "BTC"] * now)
        strat1.append((v * (1 - SIDE) if now and i == n - 1 else v) - 1)
        was = now
    # H2: 50/50 in the two highest, rebalanced each Monday in dollars
    hold = dict.fromkeys(COINS, 0.0)
    for i, m in enumerate(ret.index):
        top = att.loc[m].nlargest(2).index
        traded = sum(abs((0.5 if c in top else 0.0) - hold[c]) for c in COINS)
        val = {c: 0.5 * (1 + ret.loc[m, c]) if c in top else 0.0 for c in COINS}
        tot = sum(val.values())
        hold = {c: val[c] / tot for c in COINS}
        net = (1 - SIDE * traded) * tot
        strat2.append((net * (1 - SIDE) if i == n - 1 else net) - 1)
        logs = np.log1p(ret.loc[m])
        rows.append({"decision": m, "y": logs["BTC"], "r": ret.loc[m, "BTC"], "att": att.loc[m, "BTC"],
                     "x": logs[top].mean() - logs.mean(), "basket": ret.loc[m].mean()})
d = pd.DataFrame(rows)
z = d["att"] / d["att"].std()
b, se = newey_west(d["y"].to_numpy(), np.column_stack([np.ones(len(d)), z]))
xb, xse = newey_west(d["x"].to_numpy(), np.ones((len(d), 1)))
got = {"H1 b": b[1], "H1 se": se[1], "H1 G": np.mean(strat1) - (d["att"] > 0).mean() * d["r"].mean(),
       "H2 x": xb[0], "H2 se": xse[0], "H2 E2": (np.log1p(strat2) - np.log1p(d["basket"])).mean()}
h = json.loads((ROOT / "reports/study_018/summary.json").read_text())["hypotheses"]
want = {"H1 b": h["H1"]["estimate"], "H1 se": h["H1"]["se"], "H1 G": h["H1"]["G"], "H2 x": h["H2"]["estimate"],
        "H2 se": h["H2"]["se"], "H2 E2": h["H2"]["E2_value"]}
for k in want:
    print(f"{k:6s} independent {got[k]:+.10f}  runner {want[k]:+.10f}  difference {abs(got[k] - want[k]):.1e}")
assert len(d) == 210 and all(abs(got[k] - want[k]) < 1e-12 for k in want)
print("all equal, 210 weeks")
