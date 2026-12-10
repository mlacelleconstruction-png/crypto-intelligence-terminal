# EVOLVE protocol — validated improvement proposals

Committed before EVOLVE computed any result. These rules apply to every EVOLVE cycle and are enforced in
code (`backend/cit/evolve.py`). EVOLVE is deterministic: no LLM, no randomness except seeded baselines.

## What EVOLVE may and may not do
- It **proposes**; it never deploys. It writes nothing to `config/default.toml` or the paper loop. A
  proposal that passes every gate is shown with its config diff; a person decides whether to apply it.
- It may change only allowlisted **strategy** parameters (`strategy.cost_multiple ≥ 1`, `min_edge_bps ≥ 0`,
  `hold_bars`, `stop_loss_bps`, `take_profit_bps`, `memory.calibration`, and the `[momentum]` signal
  fields). It may never change risk limits, GUARDIAN settings, execution cost assumptions,
  leverage, shorting or data settings. A search space touching anything else is refused at registration.
- It never touches the sealed test split.

## A cycle

1. **Register.** Before any evaluation, the cycle writes `reports/evolve/<cycle>/registration.json`:
   - the search space and the incumbent config;
   - the dataset fingerprint and the git commit;
   - the gates below.
   A content hash makes it tamper-evident. A cycle is never re-run; changing anything means a new
   cycle, and every cycle stays listed.
2. **Search (development split only).** Every configuration is backtested on dev with the same
   PortfolioSim, costs and GUARDIAN as the backtester. MEMORY signals are computed once per cycle, on dev
   bars only.
   - **Objective:** t-statistic of per-trade net return (bp on notional), `t = mean / (sd / √n)`.
   - **Eligible configurations:** at least 30 dev trades and dev net P&L > 0.
   - **Outcome:** the eligible configuration with the highest t is the candidate. If none is eligible,
     the cycle ends **NO_CANDIDATE** and validation is not touched.
   - **Recorded:** all configurations' dev results.
3. **Screen (validation split, one look).** An independent recomputation runs the full backtest
   pipeline (`run_pipeline`, the same code as the dashboard's runs) for the candidate and for the
   incumbent. The validation splits of the stored datasets have been viewed by earlier studies, so this
   stage is a **screen**, not proof. Every gate must pass:
   - **R0 reproduction:** the pipeline's dev net P&L equals the search's, to 1e-6 relative. Otherwise
     the verdict is **INCONSISTENT** (a bug), and nothing is proposed.
   - **S1:** at least 20 validation trades.
   - **S2:** validation net P&L > 0, and greater than the incumbent's validation net P&L.
   - **S3:** validation per-trade t ≥ z(1 − α_k). The look index k counts every screen EVOLVE has
     ever run (ledger `reports/evolve/ledger.json`), and α_k = 0.05 · 6 / (π² k²). The α_k sum to
     0.05 over all cycles, so repeated cycles cannot fish on validation (k = 1: α = 0.0304,
     z = 1.88; k = 2: z = 2.43; k = 3: z = 2.71; k = 5: z = 3.03).
     *Correction, made before any result was computed: the first commit of this protocol gave
     z = 2.22 and 2.42 for k = 2 and 3, an arithmetic slip. The formula governs.*
   - **S4:** the random-timing percentile is at least 95 (beats ≥ 95% of 20 seeded random-entry runs
     with the same trade count, exits and costs).

   Fail → **SCREEN_FAILED**. Pass → **PENDING_FORWARD**, with the forward start T0 = the screen time.
4. **Forward validation (independent, new data).** The proposal is frozen at T0. It is validated
   only on completed 5m bars that **did not exist when it was proposed** (bar open > T0), fetched
   through the public allowlisted kline feed. Earlier history is used only to seed MEMORY and
   calibration, as in paper trading. The candidate and the incumbent are simulated over the same
   forward bars.
   - **Timing:** no statistic is computed before 14 days have elapsed. `status` reports elapsed time
     only. Then there is exactly one look.
   - **INCONCLUSIVE:** fewer than 30 forward trades. Inconclusive is final for the cycle.
   - **VALIDATED:** all of F1, F2 and F3 hold:
     - F1: forward net P&L > 0;
     - F2: per-trade t ≥ 1.645 (one look, fresh data, α = 0.05);
     - F3: forward net P&L > the incumbent's.
   - **FORWARD_FAILED:** otherwise.
5. **Report.** All verdicts, including NO_CANDIDATE and failures, are recorded and shown on the
   dashboard. Only VALIDATED proposals are presented as deployable, and deployment is a human action.

## Performance analysis

`python -m cit.evolve analyze <run_id|paper>` diagnoses a backtest run or the paper ledger with fixed
rules:
- the cost share of gross P&L;
- per-asset and per-exit-reason results;
- timing vs random baselines;
- the rejection reasons breakdown;
- the sample-size adequacy.

It reports facts and their thresholds; it does not propose parameter values (only cycles do).

## Expectation stated in advance
Studies 002–007 found no candle-based signal that clears taker costs. Cycle 1 is a memory_match
exit and threshold search on the 80-day dataset, and is expected to end NO_CANDIDATE or SCREEN_FAILED.
