# Study 018 — Results: Wikipedia attention and next-week returns

**Run:** 2026-12-18, once, with `python -m cit.study018 run` (`reports/study_018_run.log`).

**Order of events:**
1. Protocol `reports/study_018_protocol.md` committed (0a063cd), before any code or data.
2. Runner, page-view fetcher and 24 synthetic tests committed (8e937f7), before the download. A shell error dropped two words
   from that commit's message; the code in it is complete.
3. Page views fetched once (`reports/study_018_fetch.log`), then the run.

## Verdict

**Both hypotheses FAIL.** Over 210 weeks from June 2022 to December 2026, Wikipedia attention said nothing useful about the
next week.

| | H1: timing Bitcoin | H2: picking 2 of 5 coins |
|---|---|---|
| What was measured | Bitcoin's next-week return per standard deviation of attention | Weekly gross excess over the 5-coin basket |
| Estimate | **+0.02% (t 0.05)** | **−0.01% (t −0.05)** |
| 95% interval | −0.76% to +0.80% | −0.53% to +0.50% |
| Verdict | **FAIL: published effect ruled out** | **FAIL** |

| Criterion | H1 | | H2 | |
|---|---|---|---|---|
| S (significance, Holm) | p = 0.48 | fails | p = 0.52 | fails |
| E2 (net benefit) | G = +0.17% a week | passes | −0.22% a week | fails |
| E3 (2 of 3 blocks positive) | +0.10%, +0.49%, −0.10% | passes | +0.17%, −0.48%, −0.35% | fails |
| E5 (not just fixed holdings) | built into G | | −0.04% a week | fails |

**The published Bitcoin effect is ruled out in this period.** Liu & Tsyvinski's +1.84% is 4.6 standard errors above the estimate;
the limit was 1.645. The caveat is that theirs was measured on Google searches and earlier years.

## H1's on/off rule looks better than it is
Bitcoin did better in the weeks the rule held it: +1.09% a week on average, against +0.20% in the weeks it stayed in cash. That
is why E2 and E3 pass. It is not evidence of an edge:
- **The attention measure itself predicts nothing** (t 0.05), and significance was required.
- **Luck explains it easily.** G is at the 83rd percentile of random shifts of the same hold/cash pattern. The 95th percentile is
  +0.28% a week.
- **It rests on a few weeks.** Without its 5 best weeks, G is −0.12% a week; without its 10 best, −0.28%.
- **It comes from 2023 and 2024** (+0.72% and +0.51% a week). It was −1.06% in 2022, +0.10% in 2025 and −0.26% in 2026.

Building a new rule around this pattern would mean choosing it because it looked good on these same weeks.

## Descriptive numbers (no verdict, not corrected)
**Money terms, over the 210 evaluated weeks** (unit level, left-out weeks skipped):

| | H1 net | Holding BTC (no costs) | H2 net | 5-coin basket (no costs) |
|---|---|---|---|---|
| Return | +82% | +100% | −24% | +21% |

- H1 was in Bitcoin for 40% of the weeks. Its Sharpe ratio after costs was 0.61, against 0.59 for holding Bitcoin.
- H2 paid about 0.12% a week in costs (turnover 0.93 a week) and lost before costs too (−1% in total).

**The thesis's last period (92 weeks, 2020-09 → 2022-06):** also nothing, in line with the thesis.

| | Estimate per standard deviation | t |
|---|---|---|
| Bitcoin | +0.37% | 0.31 |
| Ethereum | +0.59% | 0.31 |

**H1's statistic for the other coins, each on its own article:** ETH −0.55% (t −0.92), SOL +0.61% (t 0.60), DOGE +0.78% (t 0.62),
ADA +0.67% (t 0.69). None is distinguishable from zero.

**Is it just momentum?** There was nothing to explain. With the previous week's return added, the estimate is +0.01% (t 0.03).
Attention and the previous week's return are almost unrelated here (correlation 0.02).

**By segment:**

| Segment | Weeks | H1: G | H2: gross excess | H2: net excess |
|---|---|---|---|---|
| A (2022-06 → 2024-09) | 116 | +0.22% a week | +0.02% a week | −0.20% a week |
| B (2024-09 → 2026-04) | 83 | +0.09% | −0.03% | −0.23% |
| C (2026-09 → 2026-12) | 11 | +0.08% | −0.20% | −0.36% |

**By year, H2's net excess:** 2022: +0.08% a week; 2023: +0.26%; 2024: −0.42%; 2025: −0.42%; 2026: −0.68%.

**Luck check for H2:** its net result is at the 46th percentile of 1,000 random pairs with the same turnover.

**The coins behind H2:** it held ETH in 101 weeks, BTC in 98, SOL in 85, ADA in 76 and DOGE in 60. ADA (−0.47% a week against the
basket when held) and DOGE (−0.33%) cost it the most per week held.

**Without the 14 weeks touched by Wikimedia's bot corrections:** H1 −0.01% (t −0.02), H2 +0.04% (t 0.15). Same conclusion.

**GUARDIAN backtest** ($10,000 per segment, 10% per coin, risk settings unchanged):

| | Segment A | Max drawdown | Segment B | Max drawdown | Segment C | Max drawdown |
|---|---|---|---|---|---|---|
| H1 | +$711 | 4.4% | +$159 | 4.5% | −$180 | 2.7% |
| H2 | +$1,569 | 16.5%, halted 2024-07-08 | +$738 | 16.6%, halted 2025-04-07 | −$1,140 | 15.1% |

These are absolute results, so they mostly show the market's direction.

## Data and checks
| Data | Contents | Fingerprint |
|---|---|---|
| Spot, segment A (`history_2020`) | 236,174 bars, 2022-06-19 23:00 → 2024-09-17 00:05 | `207033178d659bcd` |
| Spot, segment B (`history_2y`) | 168,204 bars, 2024-09-20 00:00 → 2026-04-27 00:55 | `9fd9c0679d8834af` |
| Spot, segment C (`forward_2026q4`) | 22,478 bars, 2026-09-20 23:00 → 2026-12-08 00:05 | `3b1b0e11cd1d0e1c` |
| Spot, thesis period (`history_2020`) | 186,050 bars, 2020-09-20 00:00 → 2022-06-28 00:05 | `781ae45bbbf283f0` |
| Page views (`attention_2020`) | 5 articles, to 2026-11-29, no missing day inside any series | `0c07b3de9f8b6985` |

- No outcome or attention value was missing in the 210 weeks. `history_2y`'s test split was not read.
- **Independent check:** `reports/study_018/independent_check.py` recomputes both estimates, their standard errors, G and H2's net
  excess from the raw files, without this project's code. All six match to within 10⁻¹².
- **Planted bugs:** 20 deliberate bugs were put into copies of the code; the tests catch all 20 (3 needed an added test).

## Limits
- **A small effect is still possible.** The test rules out an effect of the published size, not one of 0.3% a week.
- **One measure only.** This is English Wikipedia. It says nothing about Google searches, social media or the content of news.
- **Page views are as published today,** not as they stood each Monday. Wikimedia has corrected some of them since.
- **The prices were not fresh.** Earlier studies used most of these weeks for other signals.
- **5 coins only.** XRP, LINK and BNB had no usable article history.

## Decision
As the protocol says:
- Attention joins the no-edge list.
- *Suggestion:* no further attention or news study on these 8 coins without a new kind of data.
- Nothing changed in the paper loop, the config, GUARDIAN or study 016.
