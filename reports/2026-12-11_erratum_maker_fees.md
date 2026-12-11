# Erratum — the "6 bp maker round trip" upper bound (2026-12-11)

**What was wrong:**
* Studies 002, 003, 004, 007 and 008 reported a *maker upper bound* next to their taker results.
  It assumed a 6 bp round trip for limit-order execution (`MAKER_RT_BPS = 6.0` in
  `cit/study.py`, `study003.py`, `study004.py`, `study007.py`, `study008.py`).
* That figure implies maker fees of about 2 bp per side or less. On Binance spot, such fees exist
  only at the top VIP tiers.

**Binance's published spot fees**, from https://www.binance.com/en/fee/schedule, fetched
2026-12-11:

| Tier | Maker | Taker | With BNB (maker / taker) | 30-day volume needed |
|---|---|---|---|---|
| Regular user (VIP 0) | 0.100% | 0.100% | 0.075% / 0.075% | < $1M |
| VIP 6 | 0.020% | 0.029% | 0.015% / 0.022% | ≥ $400M |
| VIP 9 | 0.011% | 0.023% | 0.008% / 0.017% | ≥ $4B |

**Corrected maker round trip for this project's account size** ($10k, VIP 0):
* fees of 2 × 10 bp = **20 bp**, or 15 bp when paying fees in BNB;
* minus whatever spread a passive fill captures, plus adverse selection.

A maker therefore saves at most the spread-and-slippage part of the taker cost (2 × 3 bp
assumed). A maker does not save fees at this size.

**Effect on conclusions:** none of the verdicts change.
* Every study failed its taker test (26 bp), and its effects were far below even the optimistic
  6 bp.
* The "maker upper bound" columns were labelled as bounds and never decided anything. They
  overstated how close a maker strategy could come.
* The study 003 sentence "at least 6 bp as a maker" should read "at least ~15–20 bp as a maker at
  this account size".

The past reports and code are left unchanged as historical records; this note supersedes the
6 bp figure. Re-check the live fee page before relying on these numbers, because fee schedules
change.
