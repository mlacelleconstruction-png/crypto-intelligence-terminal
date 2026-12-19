"""Study 019: recompute the whole result from the downloaded files with the independent implementation.

    python reports/study_019/independent_check.py

Reads the per-pair parquet files directly and uses tests/study019_reference.py, which was written from the protocol's text
by a separate agent that did not see the runner. Imports nothing from the `cit` package. Prints the largest differences."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "tests"))
from study019_reference import reference  # noqa: E402

DATA, HERE = ROOT / "data" / "raw" / "binance_archive" / "spot_1d" / "wide_2020", ROOT / "reports" / "study_019"
pairs = pd.read_csv(ROOT / "reports" / "study_019_pairs.csv", keep_default_na=False)
symbols = sorted(pairs.loc[pairs["use"] == "yes", "symbol"])
day = pd.date_range("2020-01-01", "2026-11-30").to_numpy("datetime64[ms]").astype("int64")
x = {k: np.full((len(day), len(symbols)), np.nan) for k in ("open", "high", "low", "close", "qv")}
for a, s in enumerate(symbols):
    f = pd.read_parquet(DATA / f"{s}.parquet").set_index("day").reindex(day)
    for k in x:
        x[k][:, a] = f[k]
ref = reference(day, symbols, x["open"], x["high"], x["low"], x["close"], x["qv"])
wk = pd.read_csv(HERE / "weekly.csv", keep_default_na=False, na_values=[""])
hyp = json.loads((HERE / "summary.json").read_text())["hypotheses"]

picks_differ = universe_differs = 0
worst = 0.0
for i, r in enumerate(ref["weeks"]):
    row = wk.iloc[i]
    universe_differs += str(row["decision"])[:10] != r["date"] or row["universe"] != "+".join(r["qualified"])
    if not r["evaluated"]:
        universe_differs += pd.notna(row["basket_return"])
        continue
    worst = max(worst, abs(row["basket_return"] - r["basket"]))
    for h in ("H1", "H2"):
        picks_differ += set(row[f"{h}_coins"].split("+")) != set(r[h]["picks"])
        worst = max(worst, *(abs(row[f"{h}_{m}"] - r[h][k]) for m, k in (("gross", "gross"), ("net", "net20"), ("net_hard", "net30"))))
print(f"weeks {len(ref['weeks'])}; universes that differ: {universe_differs}; picks that differ: {picks_differ}; "
      f"largest difference in a weekly return: {worst:.1e}")
for h in ("H1", "H2"):
    m, r = hyp[h], ref[h]
    for a, b in (("a", "a"), ("se", "se"), ("t", "t"), ("p_one_sided", "p"), ("G", "G20"), ("G_at_30bp", "G30"),
                 ("G_blocks_2_3", "G_blocks_2_3"), ("best_coin_adds", "best_coin_contribution"),
                 ("compounded_net_return", "compounded_net20")):
        print(f"  {h} {a:22s} runner {m[a]:+.8f}  independent {r[b]:+.8f}  difference {abs(m[a] - r[b]):.1e}")
    print(f"  {h} criteria", {c: (m[c], r[c]) for c in "SCBKM"}, "verdict", (m["verdict"], m["label"]), (r["verdict"], r["label"]))
