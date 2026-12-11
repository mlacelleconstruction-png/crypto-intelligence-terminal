# Protocol audit — study 013, second pass (committed protocol + runner)

> AI-written draft (Claude Code, 2026-12-11). A suggestion, not a result. Nothing on the decision path reads this file.

**Audited:**
- `reports/study_013_protocol.md` (committed 8244d69);
- `backend/cit/study013.py` and `backend/tests/test_study013.py`;
- the code they call: `cit/engines/guardian.toxicity_pct_288`, `cit/engines/orderflow.toxicity` and
  `toxicity_pct`, `cit/study009.clustered_ols`, `cit/study011.holm` and `p_one_sided`, and
  `cit/data/store.Panel.fingerprint`;
- the dataset manifests `data/raw/binance_spot/5m/{history_2y,forward_2026q4}/manifest.json`.

The first audit (`reports/agents/ai/2026-12-11_audit-protocol_study013.md`) reviewed the protocol
before the runner existed. Its three suggestions are all in the committed protocol and the runner:
- the inferential guardrail (`guardrail_fails`);
- the D = 1 day and episode counts, plus the UNDERPOWERED label (`MIN_D_DAYS`);
- per-asset β and `log1p(MAE)` as descriptives.

This pass checks whether the runner does what the protocol says, and what can still go wrong.

**Nothing was computed on market data.**
- One check used a synthetic random array only, to see how `toxicity_pct` handles a gap.
- The missing-bar counts below are read from the dataset manifests.
- No statistic was computed on the evaluation range (2026-12-11 → 2027-03-11).

**Overall:** the runner matches the protocol on every decision rule. Two gaps should be fixed
before 2027-03-12. Both are cheap, and both can be fixed by an amendment now, because no
evaluation statistic exists yet:
- one missing candle silently removes 31 days of D for that asset;
- the dataset fingerprint does not cover the taker-volume column that D is built from.

| # | Check | Verdict | Reason | Suggested fix |
|---|---|---|---|---|
| 1 | Causality | **PASS** | D(t) is `toxicity_pct(toxicity(panel, 288))`. Toxicity is a trailing 288-bar rolling sum, and the percentile ranks against t−8640 … t−1 (`orderflow.py`), so it uses bars ≤ t. The outcomes in `outcomes()` use `open[t+1]`, `low[t+1 … t+H]` and `close[t+H]`. `test_outcomes_use_only_bars_after_t_and_flag_only_bars_up_to_t` perturbs both sides. `WARMUP_BARS` = 8,929 (31.0 days) fits inside the 33-day warm-up, and `run()` asserts it. | — |
| 2 | Data independence | **PASS** | Unchanged from the first audit: every evaluation bar is after study 011's last bar, and no sealed or used split is involved. Note: `outcomes()` is computed over the whole panel, warm-up bars included. Only `[lo, hi)` is then used, and nothing outside it is reported, so this is harmless. | Opinion: optionally, have `analyze` mask outcomes outside `[lo, hi)`, so the "never computed before 2026-12-11" test is literally true, not just true of the output. |
| 3 | Multiple testing | **PASS** | `holm({"U1", "U2"})` per horizon. H = 12 is a separate family and decides only `R_eligible_H12`, which also requires the H = 48 pass. The incremental check is reported and never enters `pass`. Nothing is searched. | — |
| 4 | Measure can vary | **PASS** (one CONCERN on D) | `MAE` has no cap, and `HIT` is a threshold on it; neither has a floor. **But D can vanish:** `toxicity` uses `min_periods = 288`, and `toxicity_pct` needs all 8,641 values in its window. On a synthetic series, **one missing candle made D undefined for 8,928 bars, which is 31.0 days**, for that asset (it is excluded, as the protocol says). If Binance has an outage during the window, every asset loses about a month of D at once. The manifests show 0 missing bars in `history_2y` and `forward_2026q4`, so this is unlikely, but the cost would be large and it would happen silently. | Amendment (suggestion): report, per asset, the number of evaluation bars with D undefined, and say why. Decide now what happens if more than, say, 10% of evaluation bars lack D: label the result **DATA-LIMITED**, with the same consequence as UNDERPOWERED. Do not change how D is computed. It is GUARDIAN's own rule, and patching gaps would test a different rule. |
| 5 | Power | **CONCERN** | `d1_days` counts distinct UTC days with *any* D = 1 bar, pooled over 8 assets. Each asset is D = 1 about 10% of the time, by construction. A day therefore counts even if only one asset has D = 1 for a single 5-minute bar. Opinion: pooled over 8 assets, crossing 20 days is very likely, so the label will rarely fire, even when the real number of independent episodes is small. Separately, CR1 clustering by day treats days as independent. Volatility and toxicity regimes persist for several days, though, so neighbouring day-clusters are correlated. Opinion: the t-statistics will be somewhat too large, as they also were in study 011. | (a) Make the UNDERPOWERED test count **asset-days with at least 12 D = 1 bars (1 hour)**, and keep the threshold at 20. Report the old count too. (b) Add a labelled robustness line: U1 and U2 with standard errors clustered by ISO week (about 13 clusters, noisy, descriptive only) or Newey–West on daily D1−D0 differences. It is reported and does not decide the pass. |
| 6 | Baselines and placebos | **PASS** | Unchanged: within asset, D = 1 against D = 0 equals a matched random veto in expectation. Per-entry outcomes remove "trading less" as an explanation. | — |
| 7 | Decision rule | **PASS** | Mechanical:<br>• `pass` = U1 pass, U2 pass, G not failed and `d1_days ≥ 20`;<br>• U1/U2 each need β > 0, the Holm significance and the 10% economic size;<br>• G fails only when β_RET > 2 bp and p < 0.05.<br>`verdict.note` states that nothing is deployed. This matches the protocol. One gap against the protocol's text: it asks for per-asset NONE-type figures (all entries). The per-asset rows have n, n_D1, episodes and β, but not the mean MAE, HIT rate or RET over all entries. | Add per-asset means of MAE, HIT and RET over all eligible entries to `per_asset`. This is descriptive only. |
| 8 | Reproducibility | **CONCERN** | The date guard, the run-once refusal (`summary.json`) and the deterministic code are fine. **But `Panel.fingerprint()` hashes ts, OHLC and volume, and excludes `taker_buy_quote`**, as stated in `store.py`. D is built from `taker_buy_quote`, so the recorded fingerprint does not pin the main input. Minor: `run()` asserts `panel.ts[lo] == EVAL_FROM_MS`, so a missing first bar would stop the run. That is safe, because nothing is written, but a fix would be needed on the day. | Have `run()` record a second hash over `taker_buy_quote` and `quote_volume`, so `fingerprint()` and every past study's fingerprint stay as they are. A short test can check that the hash changes when taker volume changes. |

## The three most important changes (suggestions; the owner decides)
1. **Fingerprint the taker-volume input** (point 8). D is built from it, and today's fingerprint
   would not show if it changed. The cheapest fix; it touches no statistic.
2. **Pre-register what a data gap does** (point 4). Report the bars where D is undefined per
   asset, and add a DATA-LIMITED label above a fixed share. One missing candle costs 31 days of D,
   silently.
3. **Tighten the power check** (point 5). Count asset-days with at least an hour of D = 1, not
   pooled days with any D = 1 bar. Add a week-clustered or Newey–West robustness line, so
   persistence across days doesn't overstate t.

All three are an "Amendment 1" to the study 013 protocol plus small runner changes and tests, as
was done for studies 005 and 006. They are allowed now, because no statistic on the evaluation
range exists. They should be committed well before 2027-03-12.
