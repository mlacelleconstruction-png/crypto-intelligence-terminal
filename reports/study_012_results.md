# Study 012 — Results: GUARDIAN high-toxicity entry veto

*Protocol: `reports/study_012_protocol.md` (commit 94c6461). Code: commit c14e8e2, with the rule off
by default; three saved runs reproduce identically. Primary data: `history_2y`'s sealed test split,
2026-05-28 → 2026-09-19 (bars 177,120 … 210,239). This was its first and only unsealing, recorded
in `runs/test_seal.json`.*

## Verdict
**FAIL as pre-registered (P1 and P2). However, the test could not have detected an effect. Its
primary measure was degenerate by construction; that design error was mine and is described
below. The rule stays OFF. GUARDIAN's behaviour is unchanged.**

## Primary results (sealed test split, 100 seeds × 2,000 random long candidates)

| | 4-hour hold (P1) | 1-hour hold (P2) |
|---|---|---|
| ES5, worst 5% of trades: NONE / R / PLACEBO | −251.93 / −251.93 / −251.93 bp | −138.91 / −138.91 / −138.91 bp |
| Δ ES5 (R − PLACEBO), bootstrap p | −0.0001 bp, p 0.997 | −0.00002 bp, p 0.80 |
| Mean trade: R vs PLACEBO | −40.95 vs −37.74 bp (**−3.2**, guardrail fails) | −28.63 vs −28.35 bp (−0.3) |
| Trade SD: R vs PLACEBO | 132.3 vs 128.7 bp | 65.1 vs 63.5 bp |
| Stop-loss exits: R vs PLACEBO | 14% vs 12% | 11% vs 10% |
| Trades: NONE / R / PLACEBO | 40,701 / 39,537 / 42,738 | 56,146 / 56,837 / 57,404 |
| Candidates in high toxicity | 10.1% | 10.1% |

The descriptive periods show the same picture:
* **Development + validation:** ES5 identical in every arm; mean difference +2.0 bp (4 h) and
  +0.4 bp (1 h).
* **Forward 2026-09-20 → 12-10:** ES5 identical in every arm; mean difference −0.5 bp and
  −0.04 bp.

All of it is in `reports/study_012/`.

## Why the test was uninformative
1. **Stop-losses put a floor under the measure.**
   - Every position has a stop: 226 bp at the 4-hour hold and 113 bp at the 1-hour hold. A
     stopped-out trade therefore loses almost exactly stop + costs: 251.9 bp and 138.9 bp.
   - More than 5% of trades are stopped out (10–17%). So the worst 5% consist **entirely** of
     identical stop-outs (100% in every arm). ES5 cannot differ between arms.
   - I should have checked this against the stop rate before pre-registering. The expected
     stop rate was knowable from earlier runs.
2. **GUARDIAN's drawdown halt cut every run short.**
   - Random long entries lose about 30–40 bp per trade after costs. Every seed reached the
     15% drawdown halt, after a median of **32 of 115 days** (40 at the 1-hour hold), and then
     stopped trading.
   - So each arm sampled only the first month or so of the split, and the arms halted at
     different times. That is also why R and PLACEBO end with different trade counts even
     though the placebo removes exactly as many candidates.

## What can still be said (descriptive, post hoc; not evidence for or against the rule)
* **Spread of trade outcomes:** at the 4-hour hold on the test split, R's trades were slightly
  *more* dispersed than the placebo's (SD 132 vs 129 bp; stops 14% vs 12%), not less.
* **A plausible reason:** studies 009 and 011 show that toxicity predicts volatility **relative
  to recent volatility**, not *absolute* volatility. Avoiding high-toxicity periods does not
  necessarily avoid volatile periods, because high toxicity often arrives when markets are
  otherwise calm. Any future risk rule should be designed around that.

## Consequences
* **Code and config:**
  - `risk.toxicity_veto` stays `false` in `config/default.toml`. The rule code and its tests
    remain in place, switched off.
  - `live.bootstrap_days` is unchanged.
* **`history_2y`'s test split is now used.** No study may treat it as an untouched holdout again.
  Any further test of a toxicity risk rule must use forward data collected after 2026-12-10.
* **What a redesigned study would need:**
  - a measure that stop-losses cannot cap, such as realised volatility or maximum adverse
    excursion over the intended hold, measured with stops off for the measurement only;
  - entries that do not run into the drawdown halt, for example measuring per-entry outcomes
    rather than a portfolio path;
  - a target defined relative to absolute volatility, not only to recent volatility.

  It would need a new pre-registration and new forward data. About 3 months of forward data
  would give a sample comparable to this test split.
