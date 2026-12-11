# Study 013 — Pre-registered redesign: does a high-toxicity entry veto avoid riskier entries?

*Written and committed on 2026-12-11. That is before any of the evaluation data exist: the
evaluation range starts today and ends on 2027-03-11. No code for this study exists yet.*

## Why a redesign
Study 012 tested GUARDIAN rule R (`risk.toxicity_veto`: no new entries while `pct_288 ≥ 0.90`).
It failed, but it could not have detected an effect (`reports/study_012_results.md`):
1. **Its measure had a floor.** Stop-losses made the worst 5% of trades identical stop-outs in
   every arm.
2. **It followed a portfolio path that halted.** Random entries hit the 15% drawdown halt after
   about 32 of 115 days.
3. **It used up `history_2y`'s only sealed test split.** A new test needs new forward data.

A further lesson: toxicity predicts volatility **relative to recent volatility** (studies 009
and 011). R is worth having only if the entries it removes are riskier in **absolute** terms.

## The rule under test (unchanged from study 012; nothing is tuned)
* **R:** veto a new long entry in asset a decided at bar t when `D(t, a) = 1`, where
  `D = pct_288(t, a) ≥ 0.90`.
  - The percentile comes from `engines/orderflow.toxicity_pct(toxicity(panel, 288))`, the code
    GUARDIAN already uses, with bars ≤ t only.
  - D is undefined, so the bar is excluded, when the percentile is unavailable.
* **No parameter of R is chosen in this study.**

## Design: per-entry outcomes, strategy-free, no stops, no portfolio
* **Unit:** a hypothetical long entry decided at the close of every 5-minute bar t, for each of
  the 8 assets.
  - Following the project's convention, it fills at the next bar's open, `O = open[t+1]`.
  - Every bar is a candidate, so no strategy and no edge are involved.
* **Outcomes**, over the intended hold of H bars (bars t+1 … t+H), computed from prices alone,
  with no stop, target or GUARDIAN halt applied:

  | Outcome | Definition |
  |---|---|
  | `MAE_H` | maximum adverse excursion in bp: `(O − min low[t+1 … t+H]) / O × 10⁴`, ≥ 0 and uncapped |
  | `HIT_H` | 1 if `MAE_H ≥ s_H`, else 0, where `s_H = 80·√(H/6)` bp is the stop distance studies 008, 010 and 012 used (226.3 bp at H = 48, 113.1 bp at H = 12). "Would this entry have been stopped out?" |
  | `RET_H` | `(close[t+H] − O) / O × 10⁴`, gross. Costs are identical with and without R, so they cancel. |

* **Horizons:** **H = 48** (4 hours) is primary, matching study 011's F2. **H = 12** (1 hour) is
  secondary.
* **Comparison:** entries the rule would veto (`D = 1`) against entries it would allow (`D = 0`),
  within asset. A random veto of the same size has the same expected outcome as all entries, so
  this comparison is equivalent to "R vs a matched placebo", without simulation noise.

## Data
* **Evaluation range:** decision bars t from **2026-12-11 00:00 UTC** (1,796,947,200,000 ms) to
  **2027-03-11 00:00 UTC** (1,804,723,200,000 ms), that is 90 days.
* **Fetch:**
  - **Source:** Binance spot public 5m klines, the same 8 assets, dataset `forward_2027q1`.
  - **Range:** 2026-11-08 00:00 UTC to 2027-03-12 00:00 UTC. The 33 days before the evaluation
    range are warm-up for the 30-day percentile (inputs only). The day after it holds the labels.
  - The fetch happens **no earlier than 2027-03-12**, and the dataset fingerprint is recorded.
  - The usual data validation applies (gaps, stale bars). Bars whose H-bar label window contains
    a missing bar are dropped, and their count is reported.
* **Independence:**
  - No study has evaluated outcomes on bars after 2026-12-10 23:55 UTC. Study 011's evaluation
    ended there.
  - Studies 005 and 006 use order-book snapshots from 2026-12-10 to about 2026-12-25. Study 006
    relates book imbalance to 1–15-minute mid returns; it never computes toxicity, D or
    multi-hour adverse excursions. Disclosed as an overlap of calendar time only.
  - The paper loop runs with R off, so it records no veto outcomes.

### Disclosure
At the time of writing, the dashboard and the rule-based agents can show live market data,
including ORDER FLOW toxicity, for days inside the evaluation range. No relation between D and
any later price outcome has been computed or viewed for this range. No such statistic may be
computed before the runner's single run.

## Hypotheses and tests
Regressions are run on all eligible (t, a) pairs in the evaluation range. They include asset
fixed effects, and standard errors are clustered by UTC day of t (CR1), as in study 011.

* **U1 (adverse excursion):** `MAE_48 ~ D + asset FE`. One-sided test that β_D > 0.
* **U2 (stop-out risk):** `HIT_48 ~ D + asset FE` (a linear probability model). One-sided test
  that β_D > 0.
* **Holm** step-down at α = 0.05 over {U1, U2}.
* **Economic size**, required as well as significance:
  - U1: β_D ≥ 10% of the mean `MAE_48` of `D = 0` entries;
  - U2: β_D ≥ 10% of the `HIT_48` rate of `D = 0` entries.
* **Guardrail G (return):** fit `RET_48 ~ D + asset FE`. G **fails** only if both hold:
  - the point estimate β_D > +2 bp;
  - a one-sided test of β_D > 0 (same clustered standard errors) has p < 0.05.

  In words: the vetoed entries earn *significantly* more than the allowed ones, so R would cost
  return. The point estimate and its 95% interval are reported either way.

  Study 012's point-estimate-only guardrail is not repeated. Four-hour returns are noisy enough
  that it would fail often with no true effect (audit:
  `reports/agents/ai/2026-12-11_audit-protocol_study013.md`).
* **Secondary (H = 12):** U1, U2 and G at H = 12, with the same Holm pair and the same economic
  criteria. Required only for recommending R at hold periods ≤ 1 hour.
* **Incremental check (pre-registered, reported; it decides the recommendation, not the pass):**
  - U1 and U2 are rerun with `log(rv_288)` as a control, where `rv_288` is the trailing 1-day
    realised volatility of 5-minute log returns (bars ≤ t).
  - If β_D stays ≥ half its uncontrolled value, R carries risk information beyond plain absolute
    volatility.
  - If not, the recommendation states that a simpler absolute-volatility rule may do the same.
    Such a rule would need its own proposal.

## Can the measures vary? (study 012's failure, checked in advance)
* **`MAE_H`** is continuous and has no cap, because no stop is applied to the measurement.
* **`HIT_H`** has a base rate of about 10–17% (the stop-exit rates seen in study 012), so it is not
  degenerate.
* **Halts and capital limits:** there is no portfolio, so none can truncate the sample. Every
  eligible bar of the 90 days counts.
* **D:** about 10% of bars are D = 1 by construction (top decile of each asset's own 30-day
  history), roughly 0.10 × 25,920 × 8 ≈ 20,700 bars.

## Effective sample (pre-registered labels)
* **Why the bar count overstates the information:** D is a 1-day percentile, so it stays on for
  hours, and 48-bar outcome windows overlap. The information lies in distinct high-toxicity
  episodes and days.
* **Reported:**
  - the number of distinct UTC days with any D = 1;
  - the number of D = 1 episodes (runs of consecutive D = 1 bars) per asset.
* **UNDERPOWERED rule:** if D = 1 occurs on fewer than **20** distinct UTC days (all assets
  pooled), the result is labelled UNDERPOWERED.
  - Pass and fail are still computed and reported.
  - A pass labelled UNDERPOWERED does **not** make R eligible; it needs a repeat on later
    forward data.

## Power (rough, stated in advance)
* **Sample:** about 90 day-clusters and about 207,000 bars per horizon.
* **Benchmark:** study 011 found +16% volatility after D = 1 over 4 hours, at t = 5.6 with 82
  day-clusters.
* **Expectation:** a 10% MAE effect of similar consistency should be detectable. The open question
  is whether a relative-volatility effect survives as an absolute one, which is what U1 and U2
  test.

## Success criteria and decision
* **Pass (R eligible at H ≥ 4 h):** U1 and U2 both pass Holm and their economic sizes, G
  holds at H = 48, and the result is not labelled UNDERPOWERED.
  - R becomes **eligible**. The code already exists with `risk.toxicity_veto = false`, and the
    owner decides whether to switch it on.
  - Switching it on also needs `live.bootstrap_days ≥ 32`, an owner-approved config change.
  - The incremental check is reported alongside, so the owner knows whether a plain volatility
    rule might serve as well.
* **Fail:** R stays off and GUARDIAN is unchanged. Toxicity remains a documented
  relative-volatility predictor with no risk use. A further risk rule would need a new proposal
  and new data.
* **Nothing is deployed by this study.**

## Requirements before the run (code written after this protocol is committed)
* `cit/study013.py`:
  - computes outcomes from prices only;
  - reuses `toxicity`/`toxicity_pct` unchanged;
  - fixes the range constants above;
  - refuses to run before 2027-03-12;
  - refuses a second run;
  - records the dataset fingerprint.
* **Tests:**
  - **Causality:** perturbing prices after t leaves D(t) unchanged, and outcomes use only
    t+1 … t+H.
  - **MAE, HIT and RET by hand** on a synthetic panel.
  - **Planted effect:** a synthetic panel where D = 1 bars are followed by wider ranges is
    detected, and pure noise is not.
  - **Range guard:** no outcome is ever computed for a bar before 2026-12-11.
* **Results:** all estimates are reported per horizon and per asset (descriptive), including
  NONE-type figures (all entries).
* **Labelled descriptives:**
  - β_D per asset, and the number of assets with β_D > 0, for U1 and U2;
  - U1 refitted on `log(1 + MAE_48)` to check robustness to scale. Pooled bp figures are dominated
    by the most volatile assets.

## Commands (once the data window has passed)
* `cd backend; python -m cit.cli fetch --dataset forward_2027q1 --start 2026-11-08 --end 2027-03-12`
* `python -m cit.study013 run` (once only; writes `reports/study_013/`)

## Amendment 1 — 2026-12-11 (safeguards and reporting; the rule R and the hypotheses are unchanged)

This amendment is committed on 2026-12-11, day 1 of the evaluation range, after an owner-approved
second audit (`reports/agents/ai/2026-12-11_audit-protocol_study013-runner.md`). At that time:
- no statistic on the evaluation range had been computed or viewed;
- the dataset `forward_2027q1` did not exist.

**Unchanged:**
- the rule R and how D is computed (GUARDIAN's own code; gaps are **not** patched);
- the outcomes, horizons, range, U1, U2, G, Holm, the economic sizes and the incremental check.

1. **Input fingerprint.** `Panel.fingerprint()` excludes taker volume, and D is built from it.
   - The run therefore also records `flow_fingerprint`, a SHA-256 over `quote_volume` and
     `taker_buy_quote` of the loaded panel.
   - `fingerprint()` itself is not changed, so earlier studies' fingerprints stay valid.
2. **Undefined D and DATA-LIMITED.** One missing candle makes D undefined for about 31 days for
   that asset, because the 30-day percentile needs a complete window.
   - **Reported:** per asset, the number and share of evaluation bars with D undefined, plus the
     pooled share over all asset-bars.
   - **DATA-LIMITED:** if more than **10%** of all evaluation asset-bars have D undefined, the
     result is labelled DATA-LIMITED.
   - **Consequence:** the same as UNDERPOWERED. Pass and fail are computed and reported, but R
     is not eligible; it needs a repeat on later forward data.
3. **Power count.** The UNDERPOWERED test changes from "distinct UTC days with any D = 1 bar,
   pooled over assets" to **asset-days with at least 12 D = 1 bars** (1 hour) among eligible
   entries.
   - The threshold stays at **20**, applied per horizon.
   - **Why:** the old count would reach 20 even with a handful of brief, isolated D = 1 bars.
   - The old count (`d1_days`) is still reported.
4. **Robustness to persistence (labelled, descriptive, never decides the pass).**
   - U1 and U2 are refitted with standard errors clustered by **ISO week** (Monday-based, UTC),
     about 13 clusters.
   - The β is identical; the standard error, t and p are reported as `week_clustered`.
   - **Why:** high-toxicity and high-volatility regimes persist for several days, so neighbouring
     day-clusters are correlated, and day-clustered t-statistics may be too large.
   - If the week-clustered p of U1 or U2 is ≥ 0.05 while the result passes, the report must say
     so next to the verdict.
5. **Per-asset descriptives.** Each per-asset row adds the mean `MAE_H`, the `HIT_H` rate and the
   mean `RET_H` over all eligible entries (the NONE-type figures the original protocol asked for).

**Pass, restated:** U1 and U2 pass Holm and their economic sizes, G holds at H = 48, and the
result is neither UNDERPOWERED (point 3) nor DATA-LIMITED (point 2).
