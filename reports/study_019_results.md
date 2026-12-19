# Study 019 — Results: weekly strength and low volatility on a wider set of coins

**Run:** 2026-12-18, once, with `python -m cit.study019 run` (`reports/study_019_run.log`).

**Order of events:**
1. Protocol and the fixed list of pairs committed (0da75fe), before any code or prices.
2. Runner, downloader, synthetic tests and Amendment 1 committed (797fc74), before the download. Amendment 1 followed a pre-run
   audit. It added data checks and reporting, and changed no hypothesis, threshold or criterion.
3. The download stopped on 2 of 25,392 files that hold one day twice. Amendment 2 (625213b) lets an exact repeat count once.
4. Data check committed (8f2d1f0), counts only. Then the run.

## Verdict

**Both hypotheses FAIL.** Over 334 weeks from July 2020 to November 2026, neither rule passed, and both lost money.

| | H1: the 6 strongest coins | H2: the 6 steadiest coins |
|---|---|---|
| Added beyond the market, before costs (a) | **−0.09% a week (t −0.23)** | **+0.46% a week (t 1.84)** |
| 95% interval | −0.83% to +0.65% | −0.03% to +0.95% |
| $10,000 after costs becomes | **$186** (−98%) | **$6,780** (−32%) |
| Verdict | **FAIL: not settled** | **FAIL: not settled** |

For comparison, the basket of all 30 coins turned $10,000 into $1,156 (−88%), with no costs charged. Cash would have stayed at $10,000.

| Criterion | H1 | | H2 | |
|---|---|---|---|---|
| S (significance, Holm) | p = 0.59 | fails | p = 0.033, limit 0.025 | fails |
| C (covers costs at 20 and 30 bp) | G = −0.29%, −0.39% a week | fails | +0.40%, +0.37% | passes |
| B (blocks 1, 2, 3; then 2 and 3 together) | +1.20%, −0.59%, −1.33%; −0.94% | fails | +0.41%, +0.34%, +0.32%; +0.32% | passes |
| K (without its best coin) | −0.48% (MATIC) | fails | +0.22% (TRX) | passes |
| M (makes money) | −98% | fails | −32% | fails |

## Strength (H1): the published effect is not there any more
- **It worked only in the years the published studies cover.** It beat the market by 1.20% a week in block 1 (July 2020 to May
  2022), then trailed it by 0.59% and 1.33% a week in blocks 2 and 3.
- **It did worse than picking at random.** It is at the 33rd percentile of 1,000 random sequences with the same number of swaps.
- **The published size is ruled out here.** The best group in Fieberg et al.'s 100 largest coins beat the average by about 1.9% a
  week. That is 5.2 standard errors above this estimate. The top of the one-sided range is +0.53% a week, just above the
  0.5% line for "too small to matter", so the label stays "not settled". The caveat is that theirs was a trained trend score, not
  this simple 21-day rule.
- Costs are not the reason. It lost to the market before costs too.

## Low volatility (H2): a near miss that still lost money
**For it:**
- It beat the market after costs in all three blocks, without its best coin, at the harder cost, and when bought a day later (t 1.88).
- It is at the 93rd percentile of random picks.

**Against it:**
- **It failed twice, for separate reasons.** It missed the significance limit (0.033 against 0.025), and it lost 32%. Tested alone at
  5% it would have passed S, but it would still have failed M.
- **It fell less than the market; it did not rise.** Its worst drop was 94%, against 99% for the basket. Turning "falls less" into
  profit needs short selling, which this project does not do.
- **It rests on a few weeks.** Without its 5 best weeks, G is +0.11% a week. Without its 10 best, it is −0.07%.
- **It is mostly two coins.** It held LTC in 304 of the 334 weeks and TRX in 278. Those two added the most.
- It was negative in 2 of the 7 calendar years (2021 and 2025).

**A forward test would take too long.** At this size and noise, about 640 weeks (12 years) would be needed for an 80% chance of
seeing it (one-sided 5%). *Opinion:* it is not worth a paper book. Re-testing variations on these same weeks would be choosing a
rule because it looked good here.

## Descriptive numbers (no verdict, not corrected)
**G by year, % a week, with the compounded return after costs:**

| Year | Weeks | H1: G | H1 return | H2: G | H2 return | Basket return |
|---|---|---|---|---|---|---|
| 2020 (from July) | 26 | +1.98 | +227% | +1.70 | +116% | +78% |
| 2021 | 52 | +1.25 | +281% | −0.56 | +97% | +188% |
| 2022 | 52 | −0.51 | −91% | +0.89 | −69% | −87% |
| 2023 | 52 | −0.74 | −3% | +0.63 | +91% | +54% |
| 2024 | 53 | −0.77 | −29% | +0.18 | +25% | +15% |
| 2025 | 52 | +0.35 | −66% | −0.43 | −66% | −72% |
| 2026 (to November) | 47 | −3.13 | −93% | +0.68 | −37% | −64% |

| | H1 | H2 |
|---|---|---|
| Plain difference from the basket, after costs | −0.29% a week | +0.38% a week |
| Weight traded per week | 1.03 | 0.30 |
| Cost per side at which G reaches zero | below zero even without costs | 151 bp |
| Coins held at least once | 235 | 53 |
| Worst drop | 99.9% | 94% |
| One day later: a (t) | −0.21% (−0.55) | +0.48% (1.88) |
| 10% exit penalty set to 0% / 50%: a | −0.09% / −0.09% | +0.46% / +0.47% |
| Held coins whose series ended mid-week | 3 | 1 |

- **Why an average of +0.11% a week loses 88%.** That was the basket's plain weekly average. With swings this large, losses need
  bigger gains to recover, so the compounded result is far below the average.
- 264 of the 569 pairs qualified at least once. All 334 weeks had 30 qualifying coins.

## Limits
- **H1's noise was higher than planned:** 7.3% a week beyond the market, against the assumed 3.7% to 5.0%. This test would have found a true
  1% a week edge about 76% of the time and a 0.5% edge about 26%, not the 95% and 45% in the protocol's worse case. For H2 (4.7%)
  the plan was about right.
- **Two large one-day moves have no source.** VIDT (2025-04-12) and NFP (2026-07-01) moved more than 5× in a day shortly before
  they were delisted, and no report was found (`reports/study_019_data_check.md`).
- The costs are assumptions. Spreads on these coins were not measured.
- Picks from a volume-ranked list hold coins during their busiest time. The basket is chosen the same way, so this affects both.

## Independent check
A separate agent wrote `backend/tests/study019_reference.py` from the protocol's text, without seeing the runner.
`reports/study_019/independent_check.py` applies it to the downloaded files. All 334 universes, all picks and both verdicts are
identical, and the largest difference in any weekly return is 5e-16 (`independent_check.log`).

## Decision (as written in the protocol)
- Strength and low volatility on mid-size coins join the no-edge list.
- *Suggestion, as in the protocol:* stop testing weekly signals built from past prices alone, and wait for the studies that are
  still collecting data. Study 005 can be analysed from 2026-12-25.
- Nothing changed in the paper loop, config, GUARDIAN or study 016.
- These coins' daily prices from July 2020 to November 2026 are now used. They cannot serve as a fresh test of similar signals.

Paper only. No result here supports live orders or leverage.
