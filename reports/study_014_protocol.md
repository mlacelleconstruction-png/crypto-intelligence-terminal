# Study 014 — Pre-registered protocol: does volatility-targeted sizing make position risk steadier?

*Written and committed on 2026-12-13. That is before any of the evaluation data exist: the
evaluation range starts on 2026-12-14. The runner `cit/study014.py` does not exist yet.*

## Why
`[execution] sizing = "vol_target"` (built 2026-12-13, off by default) scales each new position by
`m = clip(15 bp / σ, 0.5, 2.0)`, where σ is the asset's recent 5-minute volatility. Its purpose is
**risk control, not alpha**: each position should carry a similar amount of risk whatever the asset
and whatever the market's mood. Studies 008 and 010 found no strategy edge, so this study does not
ask whether sizing raises returns. It asks whether the rule does what it claims: make the risk a
position actually takes steadier than fixed 10% sizing does.

That works only if recent volatility predicts the volatility of the holding period well enough.
Sizing by a poor forecast adds noise rather than removing it (in the terms below, the slope of
future on trailing log volatility must exceed 0.5).

## The rule under test (as built; nothing is tuned)
* `σ(t, a) = realized_vol_bps(panel, t, a, lookback = 288, min_valid = 0.8)` from
  `cit/backtest/engine.py`: the std in bp of 5-minute log returns over the 288 closes up to and
  including the decision bar t. Inputs are bars ≤ t only.
* `m(t, a) = clip(15 / σ, 0.5, 2.0)`. Position fraction: fixed `0.10`; vol-targeted `0.10 · m`.
  The cap `risk.max_position_fraction = 0.20` equals `0.10 × 2.0`, so it never binds further.
* σ undefined (under 80% of the window finite) ⇒ no entry under vol-targeting
  (`vol_unavailable`). Such bars are excluded from both arms and counted.
* **The parameters (15 bp, 288, 0.5, 2.0, 0.8) are the code defaults of 2026-12-13.** The 15 bp
  target came from descriptive volatility levels on `history_80d`'s dev split; no return or P&L was
  computed. No parameter is chosen in this study.

## Design: per-entry risk, strategy-free, no stops, no portfolio
Following study 013's lessons (stops and halts can make a measure constant):
* **Unit:** a hypothetical long entry decided at the close of bar t for each of the 8 assets,
  filled at the next open, held H bars. One entry per asset every H bars (`t ≡ 0 mod H`), so
  holding windows do not overlap within an asset. No strategy, stop, target or GUARDIAN halt.
* **Realised holding-period volatility:** `RV_H(t, a) = √(Σ_{i=t+1…t+H} r_i²) × 10⁴` bp, where
  `r_i = ln(close_i / close_{i−1})`.
* **Position risk** in bp of equity: fixed `R_f = 0.10 · RV_H`; vol-targeted `R_v = 0.10 · m · RV_H`.
* **Holding return** (for the tail and descriptives): `RET_H = (close[t+H] − open[t+1]) / open[t+1]`
  in bp, gross. Per-entry P&L in bp of equity: `0.10 · RET_H` (fixed), `0.10 · m · RET_H` (vol).
* **Horizons:** **H = 6** (30 minutes, the `[strategy] hold_bars` default) is primary.
  H = 12 (the `[momentum]` horizon) and H = 48 (4 hours) are secondary.

## Data
* **Evaluation range:** decision bars t from **2026-12-14 00:00 UTC** (1,797,206,400,000 ms) to
  **2027-03-14 00:00 UTC** (1,804,982,400,000 ms), that is 90 days.
* **Fetch:** Binance spot public 5-minute klines, the same 8 assets, new dataset `forward_2027q1v`,
  range 2026-12-12 00:00 UTC to 2027-03-15 00:00 UTC. The 2 days before the range are warm-up for
  σ (inputs only); the day after holds the last holding windows. Fetched **no earlier than
  2027-03-15**; the dataset fingerprint is recorded. Usual validation (gaps, stale bars); entries
  whose holding window contains a missing bar are dropped and counted.
* **Order:** the runner refuses to run before study 013 has run (`reports/study_013/` exists), so
  nothing computed here can inform study 013, whose range overlaps this one in calendar time.
* **Independence:**
  - No study has computed any outcome on bars after 2026-12-10 23:55 UTC except study 013, which
    will have run first and measures adverse excursions against toxicity, not sizing.
  - `history_2y` and `forward_2026q4` are **not used**: studies 009 and 011 regressed future
    volatility on trailing volatility there (their controls), which is close to the question here.
    `history_2y`'s test split is also no longer a holdout (study 012).
  - Studies 005 and 006 overlap in calendar time (order-book snapshots, about 2026-12-10 to 12-25)
    but compute costs and imbalance, never sizing or holding-period volatility.
  - The paper loop runs with `sizing = "fixed"`, so it records nothing about vol-targeted sizing.

### Disclosure
At the time of writing, the dashboard shows live prices and volatility for the current day, and
the author knows in general that short-horizon crypto volatility is persistent (the reason the rule
was built). No statistic relating trailing σ to later volatility or returns has been computed on
the evaluation range, and none may be before the runner's single run.

## Hypotheses and tests (H = 6)
Inference uses a **day-block bootstrap**: resample UTC days of t with replacement, 2,000 draws,
seed 14; all statistics recomputed per draw; one-sided p = share of draws with the statistic ≤ 0.

* **V1 (pooled risk steadiness):** `ρ_pool = 1 − Var(ln R_v) / Var(ln R_f)` over all eligible
  (t, a). One-sided test ρ_pool > 0. Captures both cross-asset levels (ADA vs BTC) and changes over
  time. The scale factor 0.10 cancels, so "trading smaller or larger" cannot explain it.
* **V2 (within-asset steadiness, the harder test):** the same ratio after removing each asset's
  mean from `ln R_f` and from `ln R_v`. One-sided test ρ_within > 0. Asks whether *time-varying*
  sizing helps, beyond simply giving calm coins larger fixed sizes.
* **Holm** step-down at α = 0.05 over {V1, V2}.
* **Economic size** (point estimates), required as well as significance:
  V1: ρ_pool ≥ **0.15**; V2: ρ_within ≥ **0.05**.
* **Guardrail T (tail loss, exposure-matched).** Scale the vol arm by
  `k = mean(0.10) / mean(0.10 · m)` so both arms have the same average notional. Let
  `Q = q99(loss_v · k) / q99(loss_f)`, the ratio of 99th-percentile per-entry losses
  (loss = −P&L). T **fails** only if Q > 1.0 **and** its bootstrap one-sided p for Q > 1 is < 0.05,
  i.e. vol-targeting makes the worst losses significantly larger at equal exposure. Q, its 95%
  interval and the 97.5% expected shortfall ratio are reported either way.
* **Secondary horizons:** V1, V2 and T at H = 12 and H = 48 with the same Holm pair and economic
  sizes. Reported; they do not decide the pass.

## Can the measures vary? (checked in advance)
* `ln R` is continuous and uncapped; no stop or halt is applied. RV_H = 0 (six flat bars) cannot be
  logged: such entries are dropped from both arms and counted.
* m is clipped at 0.5 and 2.0; the share of entries at each clip is reported. If more than half of
  entries sit at a clip, the rule is mostly constant and that is stated next to the verdict.
* No portfolio, so no capital limit or drawdown halt can truncate the sample.

## Sample, power and labels
* **Sample:** about 90 days × 288 / 6 × 8 ≈ 34,500 entries at H = 6 (about 4,300 per asset),
  90 day-clusters.
* **Rough expectation (reasoning, not data):** with `ln m ≈ −ln σ`,
  `ρ = (2·Cov(ln RV, ln σ) − Var(ln σ)) / Var(ln RV)`. A 30-minute RV is a noisy 6-return estimate,
  which inflates Var(ln RV) and shrinks ρ; that is why the within-asset bar is set low (0.05). The
  pooled test also gains from the large, stable differences between assets.
* **DATA-LIMITED:** if more than **5%** of evaluation asset-bars have σ undefined or a holding
  window with a missing bar, the result is labelled DATA-LIMITED. Pass and fail are still computed,
  but the rule is not eligible; it needs a repeat on later data.
* **Week-clustered robustness (descriptive, never decides the pass):** V1 and V2 p-values from an
  ISO-week block bootstrap (about 13 blocks). If either is ≥ 0.05 while the result passes, the
  report says so next to the verdict.

## Placebo and descriptives (reported, labelled, no verdict)
* **Placebo:** m permuted across time within each asset (seed 14). Same size distribution per asset,
  no link to current volatility. Its ρ_pool and ρ_within are reported; a real forecasting effect
  should beat it clearly.
* **Forecast slope:** per asset, the OLS slope of `ln RV_H` on `ln σ`. The rule reduces risk
  variance only where the slope exceeds about 0.5.
* **Per asset:** ρ, mean m, clip shares, Q.
* **Mean P&L per unit of exposure** (both arms, exposure-matched), with a clear label: random long
  entries; this is market drift weighted by size, **not** a test of edge.
* **Strategy replay:** the paper strategy as configured on the run date, backtested on the
  evaluation range with `sizing = "fixed"` and `"vol_target"` (via `config_for_replay`, everything
  else equal): return, max drawdown, daily P&L std, trade count, `vol_unavailable` count. Labelled
  descriptive: one path, no inference, and the strategy has shown no edge.

## Success criteria and decision
* **Pass (vol-targeting eligible):** V1 and V2 pass Holm and their economic sizes at H = 6, T
  holds at H = 6, and the result is not DATA-LIMITED.
  - The code already exists with `sizing = "fixed"`. The owner decides whether to switch it on.
  - Switching it on is a new active TOML key: restart the paper loop and the API right after.
  - The paper loop needs at least 1 day of 5-minute history per asset at start (it already loads
    more; `vol_unavailable` decisions are logged if not).
* **Partial (V1 passes, V2 fails):** the gain comes from asset-level size differences only. The
  report says so; any fixed per-asset sizing would need its own proposal. Sizing stays fixed.
* **Fail:** sizing stays fixed. The feature remains in the code, off.
* **Nothing is deployed by this study.** GUARDIAN is unchanged either way.

## Requirements before the run (code written after this protocol is committed)
* `cit/study014.py`:
  - reuses `realized_vol_bps` and the sizing constants from the config dataclass defaults, unchanged;
  - fixes the range constants above;
  - refuses to run before 2027-03-15, or before `reports/study_013/` exists;
  - refuses a second run; records the dataset fingerprint.
* **Tests (synthetic data only):**
  - **Causality:** perturbing prices after t leaves σ(t) and m(t) unchanged; outcomes use only
    bars t+1 … t+H.
  - **By hand:** RV_H, R_f, R_v, RET_H, ρ and Q on a small panel.
  - **Planted effect:** a panel with persistent volatility regimes gives ρ_within > 0; a panel with
    volatility independent of the past gives ρ_within ≤ 0 (sizing by a useless forecast adds
    noise).
  - **Range guard:** no outcome is computed for a decision bar before 2026-12-14.

## Commands (once the data window has passed and study 013 has run)
* `cd backend; python -m cit.cli fetch --dataset forward_2027q1v --start 2026-12-12 --end 2027-03-15`
* `python -m cit.study014 run` (once only; writes `reports/study_014/`)

## Amendment 1 — 2026-12-13 (descriptive replay only; the tests and the decision are unchanged)

Committed on 2026-12-13 with the runner, before the evaluation range starts (2026-12-14). No data for
the range exist.

**Changed:** the "Strategy replay" descriptive. The paper strategy is `memory_match`, which needs
months of history to build its memory; the 2-day warm-up of `forward_2027q1v` cannot supply that, so
it cannot be replayed on this range. Instead:
- **Portfolio replay:** 20 seeds (14000 … 14019) of 2,000 random long entries each over the range,
  through the real `PortfolioSim`: stops, targets, costs, GUARDIAN and halts as in the TOML on the run
  date, `sizing = "fixed"` vs `"vol_target"`, everything else equal.
- **Reported** per sizing as medians over seeds: trades, return, max drawdown, daily P&L std, and the
  number of `vol_unavailable` decisions. Per-seed rows are kept.
- Labelled descriptive: random entries, one path per seed, no inference. It never decides the pass.

**Unchanged:** the rule, the range, V1, V2, T, Holm, the economic sizes, DATA-LIMITED, the placebo,
the per-asset descriptives and the run guards.

**Implementation notes** (consistent with the protocol, stated for the record): σ is computed
vectorised and tested equal to `realized_vol_bps`; the sizing constants are the `ExecutionConfig`
code defaults, not the TOML on the run date; DATA-LIMITED counts H = 6 entries with σ undefined or a
gap in the holding window.

## Amendment 2 — 2026-12-13 (reporting additions after an audit; the tests and the decision are unchanged)

Committed on 2026-12-13, before the evaluation range starts (2026-12-14), after the protocol audit
`reports/agents/ai/2026-12-13_audit-protocol_study014.md`. No data for the range exist.

**Unchanged:** the rule, the range, V1, V2, T, Holm, the economic sizes, DATA-LIMITED, the verdicts
and the run guards. All three additions are labelled descriptive and never decide the pass.

1. **Replay config recorded.** The portfolio replay (Amendment 1) reads the TOML on the run date, which
   may differ by March (measured costs after study 005, the toxicity veto after study 013). The full
   config of each arm, its hash and the active `cost_model` and `risk.toxicity_veto` settings are saved
   in `summary.json` and stated in the report.
2. **Exposure-matched P&L variance ratio.** Per horizon, `VR = Σ (k·m·RET)² / Σ RET²` over eligible
   entries, with k the exposure match of guardrail T, plus a 95% day-block bootstrap interval (the same
   draws as V1/V2). VR < 1 means less per-entry P&L variance at the same average position size.
   **Why:** V1 and V2 measure how *steady* risk is; VR shows whether it is also *lower*.
3. **Floored-RV robustness row.** Per horizon, V1 and V2 are recomputed with `ln R_f` floored at each
   asset's 1st percentile over its eligible entries, the same floor in both arms. Point estimates,
   95% intervals and one-sided p are reported. **Why:** near-flat holding windows give very small RV,
   whose logs add noise equally to both arms and pull ρ toward 0. This row shows how much.
