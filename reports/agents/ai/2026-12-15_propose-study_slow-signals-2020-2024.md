# Draft protocol: Study 015 — slow, low-turnover signals on unseen 2020–2024 history

> AI-written draft (Claude Code, 2026-12-15). A suggestion, not a result. Nothing on the decision path reads this file.

**Status:** draft for the owner to edit. It is not a protocol. A real `reports/study_015_protocol.md`
must be written and committed by the owner **before any study 015 code exists and before any
2020–2024 data or funding history is downloaded**. Everything below can change until then.

**Owner's goal (2026-12-15):** a strategy that trades profitably in the paper loop after costs.

---

## Why this study, and why this design

**Every faster signal has failed against a 26 bp round trip:**
- MEMORY at 30 min–4 h: validation mean −1.28 bp, t −0.61 (`reports/study_002_results.md`).
- On two years of data, MEMORY has a real edge of about 0.5 bp per signal. That is about 50 times smaller
  than costs (`reports/study_003_results.md`).
- No momentum or reversal signal clears costs (`reports/study_004_results.md`).
- Taker flow shows at most about 1 bp (`reports/study_007_results.md`).
- 8-hour to 3-day trend, relative-strength and breakout signals failed validation
  (`reports/study_008_results.md`).
- Monthly re-optimisation lost $1,294 out of sample (`reports/study_010_results.md`).
- EVOLVE cycle 1: the median configuration's gross P&L was 0.7% of its costs
  (`reports/evolve_cycle1_results.md`).

**The paper loop agrees.**
- Since it started on 2026-12-10 it has made 2,710 decisions, all rejected as `edge_below_costs`.
- Its largest predicted move was 8.7 bp. Its calibrator slope is 0.05.
- Sources: `state/paper/ledger.json` and the agent digest of 2026-12-15.

**Costs cannot be lowered at this account size.**
- The round trip is 2 × (10 bp fee + 1 bp half-spread + 2 bp slippage) = 26 bp (`config/default.toml`).
- At this size Binance charges 0.10% to makers and takers alike. A limit-order strategy saves only the
  spread and slippage part, not the fees (`reports/2026-12-11_erratum_maker_fees.md`).
- Study 005 will measure real spreads, but fees alone are at least 15 bp per round trip, even with the
  BNB discount.

**Opinion: the only route left is to trade much less often, on moves much larger than 26 bp.**
- A weekly rebalance that changes half its positions pays about 13 bp a week.
- Typical weekly moves in these assets are hundreds of basis points.
- Study 008 stopped at a 7-day lookback and a 3-day hold (`reports/study_008_protocol.md`). Lookbacks of
  4–8 weeks with weekly holds are untested here.

**One kind of information has never been studied: perpetual-futures funding rates.**
- They are a direct measure of how crowded leveraged long positions are.
- The project records them live (`data/live/derivatives/`, first file 2026-12-10), but no study has
  used them.

**Toxicity is not a profit source.** It predicts volatility, not direction (`reports/study_011_results.md`).
It is handled by studies 013 and 014, and this draft does not touch it.

## Data

### Spot prices: new dataset `history_2020`
- Binance spot 5m klines, the same 8 assets as `history_2y`, fetched once with existing code:
  `python -m cit.cli fetch --dataset history_2020 --start 2020-09-20 --end 2024-09-20`
  (`backend/cit/cli.py` supports `--dataset/--start/--end`).
- The end date is exclusive, so the data stops exactly where `history_2y` begins.

### Funding history (new)
- USDT-M perpetual funding prints for the same 8 assets, from 2020-01-01 to 2024-09-20.
- Source: `GET https://fapi.binance.com/fapi/v1/fundingRate`, which is public and needs no key.
- **This needs one path added to the allowlist in `backend/cit/live/feeds.py`.** Today it allows only
  `/fapi/v1/premiumIndex` and `/fapi/v1/openInterest`. The new path is GET-only and public, but adding it
  is a code change and the owner's decision (open question 1).
- The fetch log records each asset's first funding print. An asset with no funding history at a
  decision date is left out of H1 and H2 at that date.

### Proof that this range is unseen
Every earlier study's data starts on or after 2024-09-20:

| Dataset | `requested_start_ms` | Start (UTC) |
|---|---|---|
| `history_2y` | 1726790400000 | 2024-09-20 |
| `forward_2026q4` | 1787097600000 | 2026-08-19 |
| Base 80-day dataset | 1789875600000 | 2026-09-20 |

- These figures come from the dataset manifests (`data/raw/binance_spot/5m/manifest.json`, `history_2y/` and
  `forward_2026q4/`).
- No committed protocol mentions any date in 2020–2023 (`reports/*protocol*.md`).
- Funding history has never been fetched.
- The new range is therefore fresh for both price outcomes and funding.
- No sealed test split is involved. `history_2y`'s used test split (`runs/test_seal.json`) is not touched.

### Honest caveat: the researchers already know this period (opinion)
- The owner and the AI both know the broad shape of 2021–2024: the 2021 bull market and the 2022 crash.
- The lookbacks below were picked from general knowledge of the crypto-momentum literature, not from these
  data. Even so, a trend filter that "obviously" sidestepped 2022 is partly hindsight.
- **That is why a pass here only makes a strategy a candidate. The real confirmation is forward paper
  data** (see Decision).

### Ranges
- **Warm-up (inputs only):** spot from 2020-09-20 to 2020-12-31 (the longest lookback is 56 days);
  funding from 2020-01-01 to 2020-12-31 (for H2's trailing 52-week percentile).
- **Evaluation:** 193 weekly decisions, every Monday from 2021-01-04 to 2024-09-09. The last hold ends
  2024-09-16, inside the dataset.
- No outcome is computed before 2021-01-04.

## Definitions (causal: a decision at bar t uses only data up to the close of t)
- **Decision bar t_w:** the 5m bar opening each Monday at 00:00 UTC. The decision is taken at its close.
  The entry fills at the open of t_w + 1, as the project convention requires (`CLAUDE.md`).
- **Weekly outcome:** `y(a,w) = ln(O(a, t_{w+1}+1) / O(a, t_w+1))`, open to open from one fill to the
  next. Positions are held for exactly one week, with no stops or targets.
- **Basket:** the equal-weight mean over the 8 assets. Excess return: `e(a,w) = y(a,w) − mean_b y(b,w)`.
- **Trend:** `trend_L(a,t) = ln C(a,t) − ln C(a, t − 288·L)`, where L is in days.
- **Funding:** `F7(a,t)` = the sum of asset a's funding rates with funding time in [t_open − 7 d,
  t_open). That is the funding a long perp position paid over the previous 7 days.
  - The window is strictly before the decision bar opens, which leaves a safety margin.
  - A sum is used so that changes in the funding interval do not distort it.
- **Basket funding:** `FB(t) = mean_a F7(a,t)`. `pctFB(t)` = its percentile among the previous 52
  Mondays' values. The current week is excluded.
- **Code to reuse:**
  - `cit.cli fetch` and its validation;
  - the fixed-seed random baselines from the backtester (`ARCHITECTURE.md`, decisions 2026-12-09);
  - study 008's block statistics (`cit/study008.py`);
  - study 013's runner pattern, which refuses a second run.
- **New code** (after the protocol is committed):
  - a funding fetcher;
  - a weekly-rotation strategy class that goes through `Guardian.check`;
  - a causality test for every new feature that perturbs future prices and funding and asserts the
    decision is unchanged (`CLAUDE.md`).

## Hypotheses (fixed in advance; no search; one-sided)
| | Signal | Portfolio each Monday | Primary statistic | Prediction |
|---|---|---|---|---|
| **H1** funding crowding, cross-section | F7 | Hold the 2 assets with the **lowest** F7 | Mean weekly excess of the pair, `mean_{a∈P} e(a,w)` | > 0 |
| **H2** funding crowding, market timing | pctFB ≥ 0.80 marks a "crowded" week | Hold the basket, or cash in crowded weeks | Coefficient d in `y_basket(w) = α + d·crowded(w)` | d < 0 |
| **H3** slow trend, time series | sign of trend_56 | Hold asset a when trend_56 > 0, else cash | β in pooled `y(a,w) = α_a + β·sign(trend_56)` | β > 0 |
| **H4** slow cross-sectional momentum | trend_28 | Hold the 2 assets with the **highest** trend_28 | Mean weekly excess of the pair | > 0 |

- **Standard errors:**
  - H1, H2 and H4 use Newey–West with 4 lags over the weekly series.
  - H3 clusters by week (CR1), with asset intercepts.
  - Because α_a removes each asset's average drift, H3 tests predictability, not "crypto went up".
- **Multiple testing:** Holm at a family-wise α of 0.05 over the four tests. The smallest p-value must be
  below 0.0125, then 0.0167, 0.025 and 0.05.
- **Fixed parameters, not chosen from these data:**
  - the 7-day funding window;
  - top or bottom 2 of 8;
  - the 80th percentile;
  - lookbacks of 56 and 28 days;
  - weekly holds.

  Nothing is searched. Every other choice appears only as a descriptive breakdown (below).

## Success criteria
A hypothesis **passes** only if all of the following hold.

- **S (statistical):** significant in the predicted direction after Holm.
- **E1 (profit):** the weekly long-only strategy has net cumulative log return > 0 over 2021-01-04 to
  2024-09-16, after costs.
  - Cost per week = 13 bp × Σ_a |w_a(new) − w_a(old)|, i.e. 26 bp per round trip, from
    `config/default.toml`. Weights are equal shares of the strategy's capital.
- **E2 (beats the honest benchmark):**
  - H1 and H4: net mean weekly excess over the equal-weight basket > 0. The basket is buy-and-hold and
    pays no costs.
  - H2 and H3: net annualised Sharpe above the buy-and-hold basket's Sharpe.
  - *Opinion:* E1 alone means little when the market rose several-fold over the period.
- **E3 (not one regime):** E2's quantity is positive in at least 3 of the 4 calendar blocks: 2021, 2022,
  2023 and 2024 (January to September).
- **E4 (beats luck):** the net result is above the 95th percentile of 1,000 random strategies with the
  same structure (fixed seed 15).
  - H1 and H4: a random pair each week.
  - H2 and H3: random cash weeks in the same proportion as the strategy.
- **Guardian backtest (reported):** the same strategy run through the existing backtester with GUARDIAN
  unchanged.
  - Its net P&L and drawdown are reported next to E1–E4.
  - Where GUARDIAN's `max_positions = 4` binds (H3 can want all 8), it holds the 4 largest trend_56 values.
  - GUARDIAN vetoes stay final.

### Can the measure actually vary?
Study 012's measure was constant by construction (`reports/study_012_results.md`). A hypothesis whose
signal barely changes is labelled **DEGENERATE**, gets no verdict, and its p-value is excluded from Holm.
- **H1 and H4:** the held pair must change in at least 10% of weeks.
- **H2:** crowded weeks must be between 10% and 50% of evaluation weeks.
- **H3:** pooled, assets must sit in cash in between 15% and 85% of asset-weeks.
- The primary measures have no stops, targets or halts, so a risk rule cannot pin them to one value.

### Power (opinion, rough)
- H1, H2 and H4 have 193 weekly values. H3 has about 1,544 asset-weeks in 193 week-clusters.
- If a 2-asset weekly excess has a standard deviation of about 5–8%, its standard error is about 0.4–0.6%
  a week.
- At Holm's first threshold with 80% power, only effects of about 1.2–1.8% a week are reliably detectable.
- The economic hurdle is far lower, about 13–26 bp a week.
- **So a small but profitable effect could be missed, and a FAIL here does not prove there is no edge.**
  Fewer hypotheses would raise power a little (open question 2).

## Descriptive only (reported, not used for any verdict, not corrected)
- Each of H1–H4 by calendar year and by asset, and its turnover.
- The share of weeks in cash or with each asset held.
- Funding distributions per asset.
- No other lookbacks, thresholds or portfolio sizes are computed.
  - *Suggestion:* a descriptive grid invites cherry-picking later.

## Decision
- **If a hypothesis passes S and E1–E4:** it becomes a **candidate**, nothing more.
  - The owner may then commit a short forward protocol: at least 26 weeks of new data with the expected
    weekly numbers fixed beforehand.
  - During that time it could run in the paper loop as a labelled candidate. It stays paper only and
    goes through GUARDIAN.
  - The paper loop runs one strategy at a time. Switching archives the `memory_match` ledger
    (`ARCHITECTURE.md`, "Paper loop runs a saved strategy").
  - **Nothing changes the paper loop, config or GUARDIAN without the owner.**
- **If all fail or are DEGENERATE:** funding crowding and slow trend join the no-edge list at this
  account's costs.
  - What remains is study 005's measured costs (≥ 2026-12-25) and the forward studies 013 and 014.
  - *Opinion:* at that point "no strategy" should be accepted as the honest result. More searching on
    used data would mostly find noise.
- **Reproducibility:**
  - Data fingerprints for both datasets are recorded.
  - Fixed seed 15.
  - `python -m cit.study015 run` runs once and refuses a second run.
  - Results go to `reports/study_015_results.md`.

## Open questions for the owner
1. **Funding endpoint:** may `/fapi/v1/fundingRate` (public, GET-only) be added to the allowlist? Without
   it, drop H1 and H2 and keep H3 and H4.
2. **How many hypotheses:** four costs power under Holm. Dropping to two, for example H1 and H3, lowers
   the first threshold from 0.0125 to 0.025.
3. **Fixed parameters:** are 56 and 28 days, top or bottom 2, and the 80th percentile acceptable as fixed
   values? Change them before committing, never after.
4. **GUARDIAN:** H3 sometimes wants more than 4 positions. Is "the 4 strongest" the right translation,
   with GUARDIAN unchanged?
5. **Forward test:** if something passes, should its forward test replace `memory_match` in the paper
   loop, and for at least 26 weeks?
6. **Expectations:**
   - *Opinion:* the chance that any of the four passes everything is low to moderate.
   - Even a pass trades rarely: about one change a week per position. The paper loop would show a
     handful of trades a month, not dozens a day.
