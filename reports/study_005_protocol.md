# Study 005 — LIQUIDITY: measured execution costs vs the backtest assumption

**Pre-registered 2026-12-10, committed before any data used by this study existed.** The data
is recorded live by the upgraded collector (v2) shipped in the same commit. Code: `cit/study005.py`;
tests: `tests/test_liquidity.py`.

## Question

Every backtest so far charges, per side, the 10 bp taker fee plus an **assumed 3 bp** of
spread and slippage (half_spread 1 bp + slippage 2 bp), i.e. 26 bp per round trip. The 3 bp has
never been measured. Is it realistic for the position size the backtests trade (10 % of
$10,000 = **$1,000**), per asset, and does it hold at the volatile moments when signals tend to fire?

The fee is the exchange's published taker rate and is not part of this study.

## Data

* Source: Binance spot public L2 order book (`/api/v3/depth`, GET, no key), **1,000 levels per side**,
  one snapshot per asset per minute, 8 assets (BTC ETH SOL XRP BNB DOGE ADA LINK / USDT),
  recorded by the paper loop (`cit/live/__main__.py` → `data/live/orderbook/*.jsonl`).
* Per snapshot the collector computes and stores (it does not store the levels):
  * `cost_{buy,sell}_{1k,10k,100k}_bps`: cost of a market order of that quote notional
    against **mid**, from walking the visible book to its volume-weighted price (positive = worse than mid);
    `None` if the visible book cannot fill it (**censored**).
  * Spread, and depth within 5/10/25 bp (`None` when the snapshot does not reach that far).
* Only snapshots with `collector >= 2` are used. **Excluded:** the v1 snapshots of 2026-12-10
  03:51–16:37 UTC, which kept 100 levels and no impact costs. In v1 the book spanned only ~3 bp for BTC and ~8.5 bp for ETH,
  so its 10/25 bp depth was truncated.
* 5m public candles for the window (fetched at analysis time) give the volatility state.

### Disclosure of what was seen before this protocol
From v1 data: one ADA spread reading (7.7 bp, Phase 2 check), the dashboard's per-asset v1
spread medians, and the per-asset book span used to diagnose the truncation. No impact cost
had been measured before this protocol. v1 is excluded from every confirmatory number.

## Window (mechanical)

* Start: the first collector-v2 snapshot.
* End: the first UTC midnight ≥ start + 14 days at which **every asset has ≥ 10,080 v2
  snapshots** (7 days' worth at one per minute; gaps happen when the machine is off).
* If that has not happened by the 28th day (that midnight), the window closes anyway and all
  results are labelled **UNDERPOWERED**.
* `python -m cit.study005 status` reports progress and data quality only (coverage, gaps,
  levels, book span). `analyze` refuses to run before the window is complete. **No interim
  cost statistics, no early stop, no rule changes.**
  * The live dashboard table of measured costs is operational monitoring. It is allowed only because
    every rule and threshold below is fixed now, and no parameter of this study is chosen from data.

## Primary analysis (per asset)

Pool the buy and sell `cost_*_1k_bps` of all window snapshots for the asset. Censored
values count as +∞ (worst case). Quantiles are empirical with no interpolation (inverted CDF).

| Verdict | Rule |
|---|---|
| **ADEQUATE** | p90 ≤ 3 bp |
| **BORDERLINE** | median ≤ 3 bp < p90 |
| **OPTIMISTIC** | median > 3 bp |

## H2 — costs at volatile moments (per asset)

* rx = volatility-expansion ratio of the **last 5m bar completed before the snapshot** (study 004
  definition: std of the last 12 five-minute log returns ÷ std of the prior 288).
* High-vol = rx ≥ 1.5. ratio = median $1k cost (high-vol) ÷ median $1k cost (rx < 1.5).
* **Material** if ratio > 1.5 and ≥ 200 high-vol snapshots.

## Consequence (decided now)

* Each asset gets an **adopted per-side cost** = max(3 bp, p75 of its $1k cost). If H2 is
  material for that asset, the p75 of its high-vol $1k cost is also included in the max.
* The adopted cost **never goes below the 3 bp assumption.** Measurement can only make
  backtests more conservative.
* After the study, a config option (default: off = today's behaviour) will let backtests use the
  adopted per-asset costs. Future studies state which cost model they use.
* Studies 002–004 are **not re-opened**. They failed at 3 bp, and higher costs cannot rescue them.
  Their reports get a note if any asset is OPTIMISTIC.

## Exploratory (reported, labelled, no decisions)

$10k and $100k costs and censoring rates; spread; depth within 5/10/25 bp; $1k median cost by UTC
hour; mild caveats on regime (one 2–4 week window in Dec 2026; liquidity changes over years,
so applying it to 2024–26 backtests is a modelling assumption, not a measurement).

## Limitations stated in advance

* A snapshot is taken once a minute. Fills in a backtest happen at the next 5m open, which is
  not necessarily when the snapshot was taken.
* Visible book only: hidden liquidity, queue dynamics and the book's reaction to our own order are ignored. At $1k this is
  immaterial for these assets. At $100k it is not, which is why $100k is exploratory only.
* One venue (Binance spot).

## Amendment 1 — 2026-12-11 (safeguards and reporting only; no rule changes)

Committed on day 1 of the window, before any study 005 result exists, after an owner-approved
protocol audit (`reports/agents/ai/2026-12-11_audit-protocol_study005.md`). **Unchanged:** the
window rule, data, thresholds, verdict table, H2 rule and the adopted-cost formula.

1. **Run once.** `analyze` refuses to run when `reports/study_005/results.json` exists.
2. **Fingerprint.** The results record a SHA-256 of the window's input rows (`asset`, `ts` and the
   six cost columns), and one of the 5m candles used for rx.
3. **H2 reporting.** Every H2 row also reports the absolute difference of the medians (high-vol −
   normal, bp), the number of distinct UTC days with high-vol snapshots, and `decision_relevant`.
   That flag is true only if H2 actually raised the asset's adopted cost. A "material" ratio that
   cannot move the adopted cost is reported as not decision-relevant.
4. **Uncertainty (exploratory, labelled).** For each asset, a day-block bootstrap 90 % interval of
   the $1k median and p90 (1,000 resamples of UTC days, seed 5). It is reported next to the
   verdict and never changes it.
5. **Disclosure.** The results will state that live measured costs were visible on the dashboard
   during the window (operational monitoring, allowed by the original protocol).
6. **Order.** Study 005 is analysed before study 006, whose cost hurdle depends on it (study 006,
   Amendment 1).

## Amendment 2 — 2026-12-19 (code corrected to the rules above, and safeguards; no rule changes)

Committed on day 9 of the window, before any study 005 result exists. Two reviews on made-up data led to it: a second
implementation written from this protocol's text (`backend/tests/study005_reference.py`) and a failure review of the scheduled run.
**Unchanged:** data, window, thresholds, verdict table, H2 rule and the adopted-cost formula.

1. **H2 with an unfillable median.** Censored costs count as +∞ (see "Primary analysis"). If the median high-vol $1k cost is
   +∞ and the normal median is not, the ratio is +∞, which is > 1.5: **material**. The code had treated an infinite ratio as not
   material, which is less conservative than the rule. Each H2 row now also says whether that median was censored.
2. **Candle coverage.** If the 5m candles do not reach from the start of the warm-up to the last bar completed before the
   last snapshot, `analyze` stops with an error and saves nothing. Before, the last known rx would have been carried forward silently.
3. **Saving.** `results.json` is written whole or not at all, and never over an existing one.
4. **Schedule.** The analysis is started by a scheduled task from 2026-12-25 00:30 local time (`cit/study_timer.py`), hourly until it
   has succeeded. A failed attempt saves nothing and reports no statistic.
