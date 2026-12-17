# Study 017 — Results: study 015's H1 on 2024–2026 data

**Run:** 2026-12-17, once, with `python -m cit.study017 run` (`reports/study_017_run.log`).

**Order of events:**
1. Protocol `reports/study_017_protocol.md` committed (25ba818), before any code or data.
2. Runner and 21 synthetic tests committed (29724bf), before the funding download.
3. Funding fetched once (`reports/study_017_fetch_funding.log`), then the run.

## Verdict

**H1 is NOT REPLICATED.** In 2024–2026 the 2 lowest-funding coins did slightly *worse* than simply holding all 8.

| | H1 in study 015 (2021–2024) | H1 in this study (2024–2026) |
|---|---|---|
| Weeks | 193 | 94 |
| Gross excess over the basket | +0.91% a week (t 2.83) | **−0.20% a week (t −0.60)** |
| Net excess after costs | +0.50% a week | **−0.43% a week** |

**H1 failed every criterion:**

| Criterion | Needed | Result | |
|---|---|---|---|
| S (significance) | x̄ > 0, p < 0.05 | x̄ = −0.20%, p = 0.73 | fails |
| E2 (net benefit) | > 0 | −0.43% a week | fails |
| E3 (3 blocks) | 2 of 3 positive | 0 of 3 (−1.04%, −0.23%, −0.03%) | fails |
| E5 (timing) | T > 0 | −0.19% a week | fails |

**Both NOT REPLICATED rules are met;** either was enough:
- x̄ is at or below 0.
- x̄ is significantly below study 015's 0.91% (z = −3.30; the limit was −1.645).

**H2 and H3 get no verdict,** because the protocol tests them only if H1 is REPLICATED. Their numbers are descriptive:

| | Gross excess | t | Net excess | Timing T | Turnover a week |
|---|---|---|---|---|---|
| H1: 2 lowest-funding coins | −0.20% | −0.60 | −0.43% | −0.19% | 0.88 |
| H2: against the coin's own norm | −0.09% | −0.27 | −0.30% | −0.11% | 1.09 |
| H3: 4 coins with a buffer | +0.08% | 0.42 | −0.03% | +0.09% | 0.41 |

None of the three beat the basket after costs.

## What this means
- **H1 should not be treated as an edge.** Study 015's pass was probably luck, or an effect that has since gone. This
  study cannot tell which.
- **The likely range is poor.** The 95% interval for the gross excess is −0.86% to +0.46% a week. Costs took about
  0.11% a week, before the drag of holding only 2 coins.
- **It was not a near miss.** With no edge at all, this verdict had a 63% chance. With study 015's edge unchanged, it had a
  5% chance (protocol, Power).
- **BNB did not carry it this time.** BNB was held in 64 of 94 weeks and earned −0.04% a week over the basket in those
  weeks, against +0.49% in the weeks it was not held.
- **The falling-market excuse does not apply.** The test is against the basket, which fell too.

## Descriptive numbers (no verdict, not corrected)
**Money terms, over the 94 evaluated weeks** (unit level, fully invested, the 21 left-out weeks skipped):

| | H1 net | H2 net | H3 net | Equal-weight basket (no costs) |
|---|---|---|---|---|
| Return | −55% | −50% | −35% | −33% |

**By segment:**

| Segment | Weeks | Basket | H1 gross excess | H1 net excess |
|---|---|---|---|---|
| A (2024-09 → 2026-04) | 83 | +18% | −0.35% a week | −0.58% a week |
| B (2026-09 → 2026-12) | 11 | −43% | +0.87% a week | +0.69% a week |

Eleven weeks are far too few to read anything into segment B.

**By year of decision (H1 gross excess):** 2024: −0.94% (15 weeks); 2025: −0.26% (52); 2026: +0.31% (27).

**Luck checks:**
- H1's net result is at the 27th percentile of 1,000 random pairs with the same turnover. The 95th percentile is +0.43% a
  week.
- Its timing is at the 29th percentile of random re-orderings of its own picks.
- Without its 5 best weeks, x̄ is −0.60% a week; without its 10 best, −0.92%.

**The coins behind it:** SOL was held in 50 weeks and lost 1.02% a week against the basket in them. XRP, the strongest coin
of the period (+0.90% a week over the basket), was held in 27.

**Paired differences:** H2 − H1 is +0.12% a week (t 0.25); H3 − H1 is +0.29% (t 1.26). Neither is distinguishable from zero.

**Both periods together (biased: it includes the data that produced H1):** +0.54% a week gross over 287 weeks (t 2.16).
By simple week-weighting, the net figure is about +0.19%.

**GUARDIAN backtest** ($10,000 per segment, 10% per coin, risk settings unchanged):

| | Segment A | Max drawdown | Halted | Segment B | Max drawdown | Halted |
|---|---|---|---|---|---|---|
| H1 | −$256 | 15.9% | 2026-02-02 | −$915 | 13.0% | no |
| H2 | +$653 | 15.7% | 2026-01-26 | −$907 | 12.5% | no |
| H3 | +$1,448 | 18.4% | 2025-03-10 | −$1,217 | 17.4% | 2026-11-16 |

These are absolute results, so they mostly show the market's direction.

## Data and checks
| Data | Contents | Fingerprint |
|---|---|---|
| Spot, segment A (`history_2y`) | 168,204 bars, 2024-09-20 00:00 → 2026-04-27 00:55, none missing | `d52921707a2ec75c` |
| Spot, segment B (`forward_2026q4`) | 22,478 bars, 2026-09-20 23:00 → 2026-12-08 00:05, none missing | `9918d1ebdf357dba` |
| Funding (`history_2y`) | 3,561 prints per coin, 2023-09-01 → 2026-11-30, no gap over 8 h | `3cfb40d3389ff00d` |

- The new funding matches study 015's exactly where they overlap (1,155 prints per coin).
- No outcome, F7 or R7 value was missing. `history_2y`'s test split was not read.
- **Independent check:** `reports/study_017/independent_check.py` recomputes the picks, the weekly excess, the net returns and
  H1's standard error from the raw files, without this project's code. All 282 sets of picks match, and no weekly value
  differs by more than 2 × 10⁻¹⁶.

## Limits
- **z = −3.30 treats study 015's 0.91% as exact.** Allowing for that estimate's own error, the two periods differ with
  t ≈ 2.4 (calculated after the run, not pre-registered). The verdict does not depend on it, because x̄ is below 0.
- **The prices were not fresh.** Earlier studies used them at horizons up to 3 days.
- **94 weeks cannot rule out a small edge.** They do rule out, at the 5% level, one the size study 015 reported.
- **8 coins only.** This says nothing about funding in a wider set of coins.

## Decision
As the protocol says:
- This is recorded against H1. Study 016's rules, thresholds and dates do not change.
- The owner decides whether to start study 016's paper book (`funding_pair`, still off). Tracking needs it running before
  2027-01-04.
- No forward protocol for H2 or H3 follows from this study.
- Nothing changed in the paper loop, the config or GUARDIAN.
