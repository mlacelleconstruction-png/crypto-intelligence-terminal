# Study 012 — Pre-registered GUARDIAN proposal: veto new entries during high 1-day toxicity

*Written and committed on 2026-12-11, before any code for the rule exists and before any backtest
with it has been run.*

## Background
Studies 009 and 011 established a **volatility** forecast. After a day of unusually one-sided
trading (1-day toxicity in the top 10% of the asset's previous 30 days), the next hours are more
volatile than recent volatility and volume predict. On unseen data the excess was +7.7% over the
next hour and +16.1% over the next 4 hours, positive in all 8 assets.

The forecast carries no direction. Its only legitimate use is **risk control**. This proposal tests
one specific rule. It deploys nothing: a passing result makes the rule *eligible*, and the owner
decides whether to switch it on.

## The proposed rule (fixed now; nothing is tuned)
**R — `high_toxicity` veto.** GUARDIAN rejects a new entry in asset a at decision bar t when
`pct_288(t, a) ≥ 0.90`.
* This is exactly study 011's D with n = 288 and q = 0.90, computed by
  `engines/orderflow.toxicity_pct(toxicity(panel, 288))`, using bars ≤ t only.
* **Exits are never affected.** Open positions keep their stop, target, rule exits and time exit.
* **When pct is unavailable** (less than 30 days + 1 day of history), R does not fire. The reason is
  not logged as a veto; the count of such bars is reported.
* **Config:**
  - Implemented as `risk.toxicity_veto` (bool) in `[risk]`. Its code default is `false`, so every
    existing run reproduces unchanged.
  - Like every GUARDIAN rule, it sits inside `Guardian.check`, and no strategy or AI can override
    it.
  - Turning it off is a risk change, so `EVOLVE` and `wfo` may not vary it; it is not on their
    allowlists.

Size-down variants (for example, half size while toxicity is high) are **not** tested here. They
would need a sizing hook GUARDIAN does not have, and their own proposal.

## The problem this design must solve
None of this project's strategies has an edge. Any rule that removes entries from a losing
strategy "improves" it just by trading less. So:
1. **The test is strategy-free.** Entries are random: random times, random assets, long only. The
   only thing R can change is *which* risk is taken, not whether an edge is captured.
2. **R is compared with a placebo veto that removes the same number of entries at random.**
   - For every seed and asset, let M_a be the number of candidates R vetoes. The placebo removes
     M_a of that asset's candidates chosen uniformly at random (seed `10_000 + seed`).
   - Both arms therefore trade the same amount and differ only in *when*.

R is useful only if its trades have less tail risk than the placebo's.

## Data
* **Primary: `history_2y`'s sealed test split**, 2026-05-28 → 2026-09-19.
  - The test split is `make_splits` with study 009's embargo (8,928 bars). This is its only
    unsealing, recorded with `record_test_unseal` and noted in `PROGRESS.md`.
  - It is a legitimate use under the project's rules: R is a single, pre-chosen candidate with no
    free parameters. Study 009's protocol anticipated exactly this ("the sealed test may be
    proposed for a single confirmation run").
  - No study has computed toxicity outcomes or traded on these bars.
* **Descriptive only (not independent: toxicity was studied there):**
  - `history_2y` development + validation (2025-01-07 → 2026-04-26);
  - `forward_2026q4` (2026-09-20 → 2026-12-10).

## Procedure
* **Two holding horizons:**
  - **H = 48** (4 hours), the primary horizon, matching F2;
  - **H = 12** (1 hour), secondary.

  Stop and target are 80·√(H/6) bp and 120·√(H/6) bp, as in studies 008 and 010.
  `strategy.hold_bars = H`.
* **Everything else** is the default configuration: costs (26 bp round trip), 10% of equity per
  position, at most 4 positions, and all other GUARDIAN rules.
* **Entries:** `strategies.random_candidates`, long only, n = 2,000 candidates per seed over the
  range, seeds 0 … 99 (K = 100).
* **Arms per seed, same candidates:**
  - **NONE:** R off.
  - **R:** `risk.toxicity_veto = true`.
  - **PLACEBO:** R off, with the matched random removal.
* Each arm is a full `run_backtest` (PortfolioSim + GUARDIAN) over the range, starting from
  $10,000.

## Outcome measures
Per-trade net return in bp on notional, pooled over the 100 seeds within an arm.
* **Primary (T1):** expected shortfall `ES5`, the mean of the worst 5% of trade returns (a
  negative number). The statistic is **Δ = ES5(R) − ES5(PLACEBO)**; positive means R's bad trades
  are less bad.
* **Inference:**
  - Block bootstrap over UTC days, keyed by trade entry day: 2,000 resamples, seed 0, the same
    resampled days for both arms.
  - The one-sided p-value is the fraction of resamples with Δ ≤ 0.
* **Guardrail (G):** R's mean per-trade net return must not be worse than the placebo's by more
  than 2 bp (point estimate). A rule that cuts tails by giving up average return fails.
* **Descriptive:**
  - stop-loss exit rate;
  - standard deviation of per-trade returns;
  - mean and 95th percentile of per-seed max drawdown;
  - share of candidates vetoed;
  - trades per arm;
  - NONE-arm figures;
  - per-asset ES5.

## Success criteria (primary data)
* **P1 (H = 48):** Δ > 0 with bootstrap p < 0.05, **and** ES5 improves by at least 10% of the
  placebo's magnitude (Δ ≥ 0.10 · |ES5(PLACEBO)|), **and** G holds.
* **P2 (H = 12):** the same criteria. P2 is reported, and it is required only for recommending R
  at hold periods ≤ 1 hour.

## Decision
* **If P1 passes:**
  - R becomes *eligible*. The code ships with `risk.toxicity_veto = false`.
  - The owner decides whether to set it `true` in `config/default.toml`.
  - Before it can run live, the paper loop's `live.bootstrap_days` must be ≥ 32 so the percentile
    exists at start-up. That too is a config change the owner approves.
* **If P1 fails:** the rule code may stay, switched off, with the result recorded. GUARDIAN's
  behaviour does not change. Toxicity stays a documented volatility predictor with no risk use yet.
* In either case `history_2y`'s test split counts as **used**. Later studies on this dataset have
  no untouched holdout and must use forward data.

## Requirements before the run
* **Causality test:** perturbing bars after t leaves R's decision at t unchanged.
* **Default test:** with `toxicity_veto = false`, saved runs reproduce bit-for-bit.
* **Placebo test:** matched counts per seed and asset; the seeds are independent of R's.
* The runner refuses a second run.

## Commands
`cd backend; python -m cit.study012 run` (once only; writes `reports/study_012/`).
