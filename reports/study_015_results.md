# Study 015 — Results: slow, low-turnover signals on unseen 2020–2024 history

**Run:** 2026-12-15, once, with `python -m cit.study015 run` (`reports/study_015_run.log`).

**Order of events:**
- Protocol: `reports/study_015_protocol.md`, committed 333a2a8 (GitHub 67488ee) before any code or data.
- Runner and synthetic tests: committed 7e12bc9 (GitHub d157715) before any data.
- Data was fetched after that.

**Data:**

| Dataset | What it contains | Fingerprint |
|---|---|---|
| Spot `history_2020` | 420,768 5m bars, 2020-09-20 → 2024-09-19; each asset is missing the same 287 bars (exchange maintenance) | `1230dc4f3366db36` |
| Funding `history_2020` | 4,477–5,265 prints per asset from 2019-12-01; no gap over 8 h; every asset has a full window from the first decision | `a02a8a3690124445` |

**Evaluation:**
- 193 weekly decisions, 2021-01-04 → 2024-09-09.
- The last week ends 2024-09-16.
- No outcome, trend or funding value was missing.
- `history_2y`'s test split was not touched.

## Verdict

**H1 PASSES every pre-registered criterion. It is the first hypothesis in this project to do so. H2, H3 and
H4 fail. None was DEGENERATE.**

| | Statistic | Estimate | t | One-sided p | Holm | S | E1 | E2 | E3 | E4 | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **H1** funding crowding, cross-section | mean weekly excess of the lowest-funding pair | **+0.91 % / week** | **2.83** | **0.0024** | ✓ (< 0.0125) | ✓ | ✓ | ✓ | ✓ 4/4 | ✓ | **PASS** |
| H2 funding crowding, timing | d: basket return, crowded minus other weeks | +1.65 % (wrong sign) | 0.93 | 0.82 | – | – | ✓ | – | – | – | FAIL |
| H3 56-day trend | β on sign(trend_56) | +0.56 % / week | 0.91 | 0.18 | – | – | ✓ | ✓ | – (0/4) | – | FAIL |
| H4 28-day cross-sectional momentum | mean weekly excess of the top-2 pair | −0.25 % / week | −0.55 | 0.71 | – | – | ✓ | – | – | – | FAIL |

**Reading the table:**
- Holm's first threshold is 0.0125. Only H1 is below it. The next p-value (H3, 0.18) stops the procedure.
- "E1 ✓" for every strategy says little on its own, because the equal-weight basket rose about elevenfold
  (log return 2.42) over these years.

### H1 in numbers (unit level, net of 26 bp round trips)
**Returns over the period:**

| | Gross | Net of costs | Equal-weight basket |
|---|---|---|---|
| Log return | 3.59 | **3.38** | 2.42 |
| Multiple | | about ×29 | about ×11 |

- Costs took 0.21 in log terms.
- Average turnover was 0.82 of capital a week (the pair changed in 72% of weeks), so costs averaged about
  0.11% a week.

**E2:** the net excess over the basket averages **+0.50% a week** in log terms. Net Sharpe is 1.42,
against the basket's 1.18.

**E3:** the net excess is positive in every year:

| Year | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|
| Net excess (% a week) | +0.29 | +0.33 | +0.67 | +0.78 |

**E4:** H1 sits at the **96.5th percentile** of 1,000 random pairs (seed 15). The bar was the 95th
percentile, at 0.40% a week. The random pairs average −0.45% a week, because of costs and the variance
drag of holding only 2 assets.

### The other three
- **H2:** the 42 crowded weeks (21.8%) had *higher* basket returns than the other weeks. The prediction
  was the opposite.
- **H3:**
  - Over the whole period, its Sharpe is marginally above the basket's (1.204 against 1.179).
  - Yet within each calendar year it is below the basket.
  - The prediction coefficient is not significant, and it sits at the 85.6th percentile against random
    cash weeks.
- **H4:** weekly momentum over 28 days does not continue for these 8 assets. The estimate is slightly
  negative.

## GUARDIAN backtest (reported; not a criterion)
Settings:
- `PortfolioSim` with `Guardian.check`, risk settings unchanged;
- 10% of equity per position, at most 4 positions;
- held one week, no stop or target, 26 bp round trips.

| | Net P&L | Max drawdown | Trades | Fees | 15% drawdown halt began |
|---|---|---|---|---|---|
| H1 | **+$7,232.76** | 21.3% | 142 | $502.75 | **2022-05-16** (LUNA crash) |
| H2 | +$4,547.69 | 22.0% | 32 | $90.16 | 2021-05-24 |
| H3 | +$4,440.06 | 36.8% | 16 | $38.58 | 2021-02-01 (DOGE fell back after its January spike) |
| H4 | +$2,480.92 | 20.6% | 50 | $124.31 | 2021-06-28 |

For comparison, equal-weight buy-and-hold of all 8 assets, fully invested with no costs, made **+$104,617**.

**All four tripped GUARDIAN's `max_drawdown_frac = 0.15` halt and stayed in cash for the rest of the
period.** GUARDIAN worked as designed and is not changed.

The consequence: weekly crypto positions at 10% of equity can produce a 15% drawdown in a sharp sell-off.
H1, for example, peaked at $20,768 and then lost more than 15% of that. The halt dates come from
reproducing the same runs (`reports/study_015/posthoc_bnb_check.txt`).

## Post-hoc robustness (NOT pre-registered; does not change the verdict)
These checks reuse the study's own code and data and search no new parameters. Output:
`reports/study_015/posthoc_bnb_check.txt`.

**BNB dominates the pair.**
- BNB is in the H1 pair in **153 of 193 weeks**.
- Its perpetual funding is structurally lower than the others' (7-day median −6 bp, against about +15 bp
  for the rest), so it usually ranks lowest.

**The signal does time BNB.**
- BNB beat the basket by 1.32% a week in the weeks H1 held it. Over all weeks, its edge was 0.59%.
- In the 40 weeks H1 left it out, it underperformed the basket by about 2.2% a week.

**The second coin adds little.** In BNB weeks, the funding-chosen second coin beat a random non-BNB coin
by only 0.38% a week (plain t 0.60).

**Without BNB the effect is fragile.**
- Among the 7 non-BNB coins, the lowest-funding coin beat their mean by 0.90% a week (Newey–West t 1.69).
- Without its 5 best weeks, that drops to 0.04% a week; without its 10 best, to −0.44%.

**H1 itself is concentrated.** Its gross 0.91% a week falls to 0.45% without its 5 best weeks and to
0.15% without its 10 best. Those best weeks are mostly SOL and DOGE in 2021.

*Opinion:*
- The pre-registered test passed, and the result is not a statistical accident in the narrow sense.
- But a large share of it is "hold BNB, except in the weeks when its funding is not the lowest", plus a
  few very large weeks in 2021.
- That is a fragile basis for expecting the same edge in the future.

## What this means
**H1 is a candidate, not an established strategy** (Decision, `reports/study_015_protocol.md`).

**Before it may replace `memory_match`:**
- The owner must commit a forward protocol: at least 26 weeks, paper only, through GUARDIAN.
- Nothing has been changed in the paper loop, config or GUARDIAN.

**A 26-week forward test cannot statistically confirm an edge this size.**
- H1's weekly excess has a standard deviation of about 4.5%. Over 26 weeks, the standard error of the
  mean would be about 0.9% a week, larger than the edge itself.
- Confirming +0.5% a week at t ≈ 2 would take roughly 300 weeks.
- *Suggestion:* a forward test can catch a clear failure. It cannot prove success. The forward protocol
  should say in advance what result would retire the strategy.

**GUARDIAN interaction:** at 10% per position, the 15% drawdown halt is likely to stop a weekly strategy
in a sharp sell-off, as it did in every backtest here. The owner decides the position size; GUARDIAN stays
unchanged.

**H2, H3 and H4** (funding-based market timing, the 56-day trend and 28-day momentum) join the no-edge
list at this account's costs.

## Files
- `reports/study_015/summary.json` — all statistics, criteria, descriptive tables and the GUARDIAN backtest.
- `reports/study_015/weekly.csv` — per-week pairs, crowding and net returns.
- `reports/study_015/posthoc_bnb_check.txt` — the post-hoc checks above.
- Fetch logs: `reports/study_015_fetch_spot.log` and `reports/study_015_fetch_funding.log`.
