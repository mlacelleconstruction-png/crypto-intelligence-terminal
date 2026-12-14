# Protocol audit — study 014 (volatility-targeted sizing)

> AI-written draft (Claude Code, 2026-12-13). A suggestion, not a result. Nothing on the decision path reads this file.

Audited:
* `reports/study_014_protocol.md` (committed 8364912, Amendment 1 in 88707e3);
* the runner `backend/cit/study014.py` and `backend/tests/test_study014.py`;
* the sizing code it names (`realized_vol_bps`, `position_notional` in `backend/cit/backtest/engine.py`);
* the overlapping study 013 (`reports/study_013_protocol.md`, `backend/cit/study013.py`) and the
  volatility controls of studies 009 and 011 (`reports/study_011_protocol.md`, `reports/study_011_results.md`).

Nothing was computed. The evaluation range starts on 2026-12-14 and no data for it exist.

Caveat: the same AI session wrote this protocol and its runner, so this is not an independent audit.
Opinion: treat it as a self-check and weigh it accordingly.

**Overall:** the design avoids study 012's and 013's known failure modes: no stops, no halts, a
measure that cannot be constant, and fresh data. No check fails. Three points could make the result
more useful or easier to read. None blocks the study.

| # | Check | Verdict | Reason | Suggested fix |
|---|---|---|---|---|
| 1 | Causality | **PASS** | σ(t) uses closes t−288 … t (`realized_vol_bps`; the vectorised copy is tested equal, including gaps). Outcomes use r_{t+1} … r_{t+H}; r_{t+1} contains close_t, which is known at the decision and is an outcome input, not a feature. RET starts at open[t+1]. The 2-day warm-up exceeds the 1 day σ needs and is inputs only; the runner asserts `lo ≥ 288`. | — |
| 2 | Data independence | **PASS** (note) | No study has evaluated outcomes after 2026-12-10 except study 013, which runs first and overlaps in calendar time. 013's incremental check uses `log rv_288` as a control on these days, but `fit()` reports only β_D (`study013.py`), so the trailing-vs-future volatility relation is never shown. `history_2y` and `forward_2026q4` are excluded for the right reason (011's volatility controls, `reports/study_011_results.md`). No sealed or used test split is involved. | Keep 013's report as it is. Adding the `log rv_288` coefficient to it would leak 014's question before 014 runs. |
| 3 | Multiple testing | **PASS** | One family: Holm over {V1, V2} at H = 6. T is a guardrail. H = 12 and 48, the placebo, the week-clustered p and per-asset rows are labelled and never decide. Nothing is searched; every parameter is a code default pinned by `test_range_constants_match_protocol`. | — |
| 4 | Measure can vary | **PASS** (note) | ln R is continuous and uncapped, and there is no portfolio. Clip shares are reported. **Note:** a 30-minute RV built from 6 returns has a heavy left tail in logs: quiet half-hours with one or two tick moves give very small RV. Exact zeros are dropped; near-zeros stay. They add the same amount to Var(ln R_f) and Var(ln R_v), so they push ρ toward 0. This makes the test conservative, not biased toward a pass, but it costs power, mainly for V2. | Add a labelled robustness descriptive: V1 and V2 at H = 6 with RV floored at its 1st percentile, per asset, in both arms. H = 12 (already reported) is a second check. |
| 5 | Power | **CONCERN** (two-sided) | About 34,500 entries and 90 day-clusters (protocol). **V1 is close to a foregone conclusion:** the pooled statistic gains from fixed level differences between assets (dev-split medians: BTC/BNB ≈ 10.5 bp, ADA ≈ 23.7 bp; `PROGRESS.md`, 2026-12-13), so a pass says little on its own. The protocol anticipates this with V2 and the "Partial" verdict. **V2's bar of 5%** is low. Opinion: a 5% steadier log risk is barely noticeable in practice. With the left-tail effect in point 4, V2's point estimate could still land near the bar. | Opinion only, no change required: report V2 next to the placebo and per-asset slopes, so the owner can judge size as well as significance. Raising the bar now is possible (no data exist) but would be a judgement call, not a correction. |
| 6 | Baselines and placebos | **PASS** (note) | "Trading less or more" cannot explain V1 or V2: the 0.10 and the k scale drop out of a variance of logs. T is exposure-matched. Market drift is irrelevant to risk, and the mean P&L is labelled "not a test of edge". The time-permuted placebo is reported. **Note:** the primary statistic measures *steadiness* of risk per entry, not *total* risk. A pass does not show that a portfolio would draw down less at the same exposure. The replay is the only place that shows that, and it is one path per seed. | Add a labelled descriptive: the exposure-matched ratio of per-entry P&L variance, `E[(k·m·RET)²] / E[RET²]`, with its day-bootstrap interval. It directly answers "less risk at the same average size?" and costs nothing extra. |
| 7 | Decision rule | **PASS** | Pass, Partial and Fail are mechanical (`analyze()` verdict). A pass only makes sizing *eligible*; switching it on is the owner's TOML change, with the restart rule stated. DATA-LIMITED blocks eligibility. Note: the bootstrap p is a percentile p ("share of draws ≤ 0"), not a null-distribution p. That is standard and adequate here with 90 clusters. | — |
| 8 | Reproducibility | **CONCERN** (replay only) | Range constants, the date guard (≥ 2027-03-15), the study-013-first guard, run-once refusal, seeds (14; 14000–14019) and the panel fingerprint are all in place and tested (`test_run_guards`). **But the Amendment 1 replay reads the TOML on the run date and does not save it.** By March that TOML may differ: `cost_model = "measured"` after study 005, or `risk.toxicity_veto` if study 013 passes and the owner switches it on. The replay would then be unreproducible and hard to interpret. | Record the replay's full config (`asdict(cfg)`) in `summary.json`, and state in the report which risk and cost settings were active. |

## The three most important changes (suggestions; the owner decides)
1. **Save the replay's config in the summary** (point 8). This is cheap, and without it the descriptive
   replay can't be reproduced if the TOML changes before March.
2. **Add the exposure-matched P&L-variance ratio as a labelled descriptive** (point 6). The tests show
   steadier risk; this shows whether there is also less risk at the same average size, which is what
   an owner deciding to switch it on will ask.
3. **Add a floored-RV robustness row for V1 and V2** (point 4), so a V2 near its 5% bar can be read
   with the near-zero-RV effect in mind.

All three are reporting additions. None changes V1, V2, T, Holm, the economic sizes or the decision.
The evaluation range begins 2026-12-14. Opinion: an Amendment 2 committed before any data are read is
consistent with the protocol rules, as study 013's Amendment 1 was (`reports/study_013_protocol.md`).
