# Study 015 — Pre-registered protocol: slow, low-turnover signals on unseen 2020–2024 history

*Written on 2026-12-15 from the AI draft `reports/agents/ai/2026-12-15_propose-study_slow-signals-2020-2024.md`,
approved by the owner as written ("Commit as written"). Committed before any study 015 code exists and before
any 2020–2024 price data or funding history has been downloaded.*

Changes from the draft, made before this commit; none changes a hypothesis, parameter or criterion:
- the funding warm-up starts 2019-12-01, not 2020-01-01, so every warm-up week has a complete 7-day window;
- H2's backtest needs a rule for GUARDIAN's 4-position limit;
- missing-price and tie rules are now written out.

## Why
Every faster signal tested in this project failed against a 26 bp round trip:
- studies 002–004, 007, 008 and 010;
- EVOLVE cycle 1.

The best real effect, MEMORY on two years of data, is about 0.5 bp per signal (`reports/study_003_results.md`).
The paper loop rejected all 2,710 of its decisions up to 2026-12-15 as `edge_below_costs`.

Costs cannot be lowered at this account size: makers and takers both pay 0.10%
(`reports/2026-12-11_erratum_maker_fees.md`). The remaining route is to trade rarely, on moves far larger
than 26 bp.

This study tests four slow, weekly signals:
- two based on perpetual-futures funding, which this project records but has never studied;
- two based on multi-week trends, beyond study 008's longest setting (7-day lookback, 3-day hold).

## Data
**Spot dataset `history_2020`:**
- Binance spot 5m klines, the same 8 assets as `history_2y` (BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK).
- Fetched once: `python -m cit.cli fetch --dataset history_2020 --start 2020-09-20 --end 2024-09-20`
  (end exclusive).

**Funding dataset `history_2020`:**
- USDT-M perpetual funding prints for the same 8 assets, from 2019-12-01 to 2024-09-20.
- Source: `GET https://fapi.binance.com/fapi/v1/fundingRate` (public, no key). That path is added to the
  allowlist in `backend/cit/live/feeds.py`; requests go through `public_get` (GET only).
- Fetched once and stored with a manifest (rows, first print, sha256) under
  `data/raw/binance_futures/funding/history_2020/`.

**Never used before:**
- Every earlier dataset starts on or after 2024-09-20 (manifests under `data/raw/binance_spot/5m/`).
- No committed protocol mentions a date in 2020–2023.
- Funding history has never been fetched.
- No sealed test split is involved, and `history_2y`'s test split is not touched.

**Ranges:**
- Warm-up, used as inputs only: spot from 2020-09-20; funding from 2019-12-01.
- Evaluation: 193 weekly decisions, every Monday from 2021-01-04 to 2024-09-09. No outcome is computed
  before 2021-01-04.

**Caveat:** the owner and the AI know the broad shape of 2021–2024. A pass therefore makes a strategy a
candidate only; forward paper data is the real confirmation (see Decision).

## Definitions
All times are UTC; bar t is the 5m bar's open time.

**Timing:**
- Decision bar t_w is the bar opening each Monday at 00:00. Decisions use data up to its close.
- Entry fills at the open of t_w + 1, the start of the week.
- The holding week ends at the open of t_{w+1} + 1.

**Prices with missing bars:**
- A signal price is the close of the bar named, or failing that the last valid close up to 12 bars
  (1 hour) earlier. Otherwise the signal is missing.
- A fill price is the first valid open at or after the bar named, within 288 bars (1 day). Otherwise the
  outcome is missing.
- Missing counts are reported.

**Outcome and excess:**
- `y(a,w) = ln(fill price at the end of week w / fill price at the start of week w)`.
- `e(a,w) = y(a,w) − mean_b y(b,w)`, taken over assets with a known y.

**Trend:** `trend_L(a,t) = ln C(a,t) − ln C(a, t − 288·L)`, with L in days.

**Funding:**
- `F7(a,t)` = the sum of asset a's funding rates with funding time in [open(t) − 7 days, open(t)).
- It is defined only if the asset's first fetched print is at or before open(t) − 7 days and the window
  holds at least one print. An asset without F7 is left out of H1, and out of FB, that week.
- `FB(t)` = the mean of F7 over assets that have it.
- `pctFB(t)` = the share of the previous 52 Mondays' FB values that are strictly below FB(t). The current
  week is excluded. "Crowded" means pctFB ≥ 0.80.

**Ties** are broken by asset order: BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK.

## Hypotheses (fixed now; no search; one-sided)
**H1 — funding crowding, cross-section:**
- Each Monday, hold the 2 eligible assets with the lowest F7.
- Statistic: the mean over weeks of `x_w = mean_{a∈P_w} e(a,w)`, with a Newey–West standard error (4 lags).
- Prediction: > 0.

**H2 — funding crowding, market timing:**
- Hold the equal-weight basket; hold cash in crowded weeks.
- Statistic: d in `ȳ_w = α + d·crowded_w + ε`, where ȳ_w = mean_a y(a,w), with a Newey–West standard error
  (4 lags).
- Prediction: d < 0.

**H3 — slow trend, time series:**
- Hold asset a (weight 1/8) when trend_56(a, t_w) > 0, otherwise cash.
- Statistic: β in the pooled OLS `y(a,w) = α_a + β·s(a,w) + ε`, where s = +1 if trend_56 > 0, else −1.
  Asset intercepts; CR1 standard errors clustered by week.
- Prediction: β > 0.

**H4 — slow cross-sectional momentum:**
- Each Monday, hold the 2 assets with the highest trend_28.
- Statistic: as H1.
- Prediction: > 0.

**Correction:** Holm at a family-wise α of 0.05 over the non-degenerate hypotheses. p-values are one-sided
normal approximations.

## Success criteria
Each passing hypothesis needs **S** and **E1–E4**.

**Unit-level weekly strategy (used by E1–E4):**
- Equal weights within the strategy's capital: 1/2 for H1 and H4; 1/8 per held asset for H2 and H3.
- Cash earns 0.
- Cost each Monday = 13 bp × Σ_a |w_a(new) − w_a(drifted)|, plus 13 bp × Σ w on the final exit. That is
  26 bp per round trip (`config/default.toml`).
- **Basket:** equal weight over assets with a known y, reset weekly at no cost.

**The criteria:**
- **S:** the predicted sign, and significant after Holm.
- **E1 (profit):** net cumulative log return > 0.
- **E2 (benchmark):**
  - H1 and H4: the mean over weeks of `ln(1+r_net) − ln(1+r_basket)` > 0.
  - H2 and H3: the net annualised Sharpe (weekly mean / sd × √52) > the basket's Sharpe.
- **E3 (not one regime):** E2's quantity is positive in at least 3 of the 4 blocks 2021, 2022, 2023 and
  2024. A week belongs to the year of its decision date.
- **E4 (luck):** E2's quantity is above the 95th percentile of 1,000 random strategies, seed 15, which pay
  costs by the same rule:
  - H1 and H4: a uniformly random eligible pair each week;
  - H2: the same number of cash weeks, placed at random;
  - H3: per asset, the same number of cash weeks, placed at random.

**DEGENERATE** (no verdict, and left out of the Holm family):
- H1 or H4: the held pair changes in < 10% of weeks.
- H2: crowded weeks are < 10% or > 50% of weeks.
- H3: pooled cash asset-weeks are < 15% or > 85%.

The primary measures have no stops, targets or halts.

**GUARDIAN backtest (reported, not a criterion):**
- Each strategy runs through the existing `PortfolioSim` and `Guardian.check`, with GUARDIAN and risk
  settings unchanged.
- Candidates are made at the decision bars. The hold is 2,016 bars, with no stop or target.
- If more than 4 assets qualify, GUARDIAN's `max_positions = 4` decides which are taken in score order:
  - H3 by trend_56;
  - H2 by the 30-day quote volume before the decision bar;
  - H1 by lowest F7;
  - H4 by highest trend_28.
- Reported: net P&L, maximum drawdown, trades, rejections by reason, and any halt. An equal-weight
  buy-and-hold reference is shown alongside.

## Descriptive only (not corrected, no verdict)
For H1–H4:
- results by calendar year and by asset;
- turnover;
- weeks in cash, and how often each asset is held;
- funding distributions.

No other lookbacks, thresholds or portfolio sizes are computed.

## Decision
- **Pass (S and E1–E4):** the strategy is a *candidate* only. The owner may commit a forward protocol of at
  least 26 weeks, paper only and through GUARDIAN, before it may replace `memory_match` in the paper loop.
  Nothing changes the paper loop, config or GUARDIAN without the owner.
- **All fail or DEGENERATE:** funding crowding and slow trend join the no-edge list at this account's costs.

**Run:**
- `cd backend; python -m cit.study015 run`, once only; it refuses a second run.
- Data fingerprints and seed 15 are recorded.
- Results are written to `reports/study_015/` and `reports/study_015_results.md`.
