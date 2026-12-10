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
