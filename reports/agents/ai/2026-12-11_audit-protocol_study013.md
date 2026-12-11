# Protocol audit — study 013 (toxicity-veto redesign, draft)

> AI-written draft (Claude Code, 2026-12-11). A suggestion, not a result. Nothing on the decision path reads this file.

Audited:
* `reports/study_013_protocol.md` (uncommitted draft);
* `reports/study_012_protocol.md` and `reports/study_012_results.md`;
* the toxicity code it names (`engines/orderflow.toxicity`/`toxicity_pct`, used by GUARDIAN since
  commit c14e8e2).

Nothing was computed. The evaluation data do not exist yet.

**Overall:** the redesign removes study 012's two failure modes. Its measure has no stop floor,
and there is no portfolio path that can halt. One new flaw should be fixed before committing:
the return guardrail would fail often by noise alone.

| # | Check | Verdict | Reason | Suggested fix |
|---|---|---|---|---|
| 1 | Causality | **PASS** | D(t) uses bars ≤ t (the GUARDIAN code, already causality-tested). Outcomes start at the open of t+1. The 33-day warm-up exceeds the 31 days the 1-day toxicity and its 30-day percentile need, and it is inputs only. | — |
| 2 | Data independence | **PASS** | Every evaluation bar is after the last bar any study evaluated (study 011 ended 2026-12-10). Study 006 overlaps in calendar time only, with a different measure and horizon; this is disclosed. No sealed or used split is involved. | — |
| 3 | Multiple testing | **PASS** | Primary: Holm over {U1, U2}. H = 12 is a separate, secondary family. The incremental check is reported and never decides the pass. Nothing is searched. | — |
| 4 | Measure can vary | **PASS** (note) | `MAE_H` is continuous and has no cap, because no stop is applied to the measurement. `HIT_H` has a base rate of roughly 10–17%. That estimate comes from study 012's period; a calm quarter could be lower, but it is still far from 0 or 1. No halt is possible. Note: MAE in bp scales with each asset's volatility, so the pooled β_D is driven mainly by the volatile assets (DOGE, SOL and the like). | Add, as labelled descriptive output: β_D per asset, the count of assets with β_D > 0, and U1 on `log(1 + MAE_48)` as a scale-robustness check. |
| 5 | Power | **CONCERN** | "About 207,000 bars" overstates the information. D is a 1-day percentile, so it stays on for hours, and 48-bar outcome windows overlap. The effective sample is the number of distinct high-toxicity **episodes** and **days**, perhaps a few per asset per month. Day-clustering is right, but the protocol does not say what happens if D = 1 occurs on few days. | Report the number of distinct UTC days with any D = 1 and the number of D = 1 episodes (runs of consecutive D = 1 bars) per asset. Pre-register a label: if D = 1 occurs on fewer than 20 distinct days, the result is **UNDERPOWERED**. |
| 6 | Baselines and placebos | **PASS** | Comparing D = 1 with D = 0 within asset is equivalent in expectation to a placebo veto of the same size, without simulation noise. "Trading less" cannot explain anything, because outcomes are per entry. Market drift is irrelevant to MAE and HIT, and RET only enters the guardrail. | — |
| 7 | Decision rule | **FAIL** (guardrail G) | Pass and fail are mechanical, and a pass only makes R *eligible*, with the owner deciding. **But G uses a point estimate.** RET over 4 hours has a standard deviation in the order of 100 bp. With overlapping windows and day-clustering, the standard error of β_D is plausibly several bp. If the true β_D is 0, the estimate exceeds +2 bp with a substantial probability (opinion: roughly 30–40%). The test could then fail for no reason other than noise. Study 012 used the same point-estimate guardrail, but it pooled 100 seeds over the same days, which hid the issue rather than solving it. | Make G inferential: G fails only if β_D > +2 bp **and** a one-sided test of β_D > 0 has p < 0.05 (same clustered SE). In words: "the vetoed entries earn significantly more". Report the point estimate and its CI either way. |
| 8 | Reproducibility | **PASS** | Fixed range constants, a date guard (≥ 2027-03-12), refusal of a second run and a dataset fingerprint. Everything is deterministic, so no seeds are needed. Public klines do not change after the fact. | — |

## The three most important changes (suggestions; the owner decides)
1. **Make guardrail G inferential** (point 7). As written, a rule with no return cost could fail
   on noise.
2. **Pre-register the effective sample:** the D = 1 day and episode counts, plus an UNDERPOWERED
   label if D = 1 covers fewer than 20 distinct days (point 5).
3. **Add scale-robustness and breadth as labelled descriptives:** per-asset β_D, the count of
   assets with β_D > 0, and `log(1 + MAE)` (point 4). This keeps the pooled bp figure from
   reflecting only the most volatile assets.

All three can go into the protocol before it is committed, since no evaluation data exist.
