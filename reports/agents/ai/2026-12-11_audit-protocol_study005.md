# Protocol audit — study 005 (LIQUIDITY: measured execution costs)

> AI-written draft (Claude Code, 2026-12-11). A suggestion, not a result. Nothing on the decision path reads this file.

Audited:
* `reports/study_005_protocol.md` (committed in b0bb30b together with the collector and runner;
  no later changes);
* `backend/cit/study005.py`;
* the test names in `backend/tests/test_liquidity.py`.

No cost statistic was computed for this audit. Only the protocol and the code were read, plus the
progress shown by the rule-based STUDY CALENDAR: 1.0 of ≥14 days, earliest close 2026-12-25.

**Overall:** sound. Two things need fixing before 2026-12-25: the runner, so it cannot be run
twice, and H2's reporting. Neither changes a confirmatory rule.

| # | Check | Verdict | Reason | Suggested fix |
|---|---|---|---|---|
| 1 | Causality | **PASS** | `snapshot_rx` uses the last bar *completed* before each snapshot (`bar open + step <= snapshot ts`), and `test_snapshot_uses_only_completed_bars` covers it. Costs are measured in the same snapshot, so there is no forward outcome to leak. The 3-day candle warm-up (`_rx_for`) covers rx's 300-bar need. | — |
| 2 | Data independence | **PASS** (note) | v1 snapshots are excluded and their use is disclosed. All v2 data postdates the protocol commit. Note: the dashboard has shown live measured $1k costs as "operational monitoring" (commit eb6a79f). The protocol allows this because every threshold was fixed in advance, so these looks cannot have shaped any rule. | Results should state that interim values were visible on the dashboard. |
| 3 | Multiple testing | **PASS** | No hypothesis tests or p-values. Per-asset verdicts come from fixed thresholds (3 bp), and the consequence can only *raise* costs (`max(3 bp, p75)`), so a false "OPTIMISTIC" or "material" only makes backtests more conservative. | — |
| 4 | Measure can vary | **PASS** for the primary analysis, **CONCERN** for H2 | Primary: $1k cost is continuous and censoring is +∞, so there is no cap or tie that pins the quantiles. H2 is a ratio of two medians. For very liquid assets both medians may be a small fraction of a basis point (opinion: likely for BTC and ETH at $1k), and then a trivial absolute difference can give ratio > 1.5 and mark H2 "material". That cannot change the adopted cost, because max(3 bp, …) still wins, but the report would read as "costs rise materially in volatile moments" when the rise is economically nil. | Report the absolute difference (high-vol median − normal median, in bp) next to every ratio. Label a "material" ratio whose high-vol p75 is still ≤ 3 bp as *not decision-relevant*. Both are reporting-only. |
| 5 | Power | **CONCERN** (mild) | About 20,000 cost values per asset (2 sides × ≥10,080 snapshots), but minute snapshots are strongly autocorrelated; the effective sample is closer to days (14+) than to snapshots. Opinion: verdicts far from 3 bp are safe either way. An asset whose p90 or median lands near 3 bp could flip from one sample to another. For H2, "≥ 200 high-vol snapshots" can be met by a handful of volatile episodes, because rx is constant for the 5 snapshots in a bar and high-vol periods last hours. | Exploratory, labelled: a day-block bootstrap interval for each asset's median and p90, and the number of distinct high-vol episodes (or UTC days) behind each H2 row. |
| 6 | Baselines and placebos | **PASS** | This is a measurement study, not a signal test, so "trading less" and "market drift" do not apply. H2's comparison group (rx < 1.5) is defined from the same snapshots. | — |
| 7 | Decision rule | **PASS** | The verdict table, H2 rule and adopted-cost formula are mechanical. Their use in backtests sits behind a config option that defaults off, studies 002–004 are explicitly not re-opened, and the owner decides whether to switch it on. | — |
| 8 | Reproducibility | **CONCERN** | `analyze()` overwrites `reports/study_005/results.json` on every call and does not refuse a second run, unlike the runners for studies 010–012. It records the window but no fingerprint of the input snapshots. Candles are re-fetched at analysis time; public klines are immutable, so that is acceptable. | Make `analyze` refuse when `results.json` exists. Record a fingerprint of the window's rows (row count plus a hash of `ts, asset` and the cost columns) and the candle panel fingerprint. These are runner changes, not rule changes. |

## The three most important changes (suggestions; the owner decides)
1. **Runner: run once and record a fingerprint.**
   - Refuse a second `analyze`, and store a hash of the window's input rows and candles in
     `results.json`.
   - Commit this before 2026-12-25 with a one-line protocol note: "implementation safeguard, no
     rule change".
2. **H2 reporting: show the absolute difference beside the ratio.**
   - Mark "material" ratios that cannot move the adopted cost as not decision-relevant.
   - This avoids an over-claim when both medians are tiny. The confirmatory rule stays as written.
3. **Uncertainty as labelled exploratory output.**
   - A day-block bootstrap interval for each asset's median and p90, and the number of distinct
     high-vol episodes behind H2.
   - This lets a verdict near the 3 bp line be read with its real precision.

All three are additions to reporting and safeguards. None changes a threshold, window rule or
consequence. Because no study 005 result exists yet, they can be committed openly now. Whether to
make them is the owner's decision.
