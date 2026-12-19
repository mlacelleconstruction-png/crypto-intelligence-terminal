# Study 019 — Pre-registered protocol: do weekly signals work on a much wider set of coins?

*Written on 2026-12-18 from the AI draft `reports/agents/ai/2026-12-18_propose-study_wider-coins.md`, approved by the owner as
written ("Approve as written"). Committed before any study 019 code exists and before any price file has been downloaded into this
project. Only file names in Binance's public archive were counted, and the format of four stablecoin files was checked.*

The owner's answers to the draft's open questions, all as drafted:
1. **Run it, given the odds:** yes, once.
2. **H2** is kept.
3. **20 and 30 basis points per side** are kept.

**The fixed list of pairs** is `reports/study_019_pairs.csv`: all 794 pairs, with first and last month, missing months, and the
reason for every exclusion. The runner uses the 569 marked `yes` and no others.

**Details the draft left open, fixed here before any data.** None changes a hypothesis, threshold or criterion.

*Data*
- **Files.** Months 2020-01 to 2026-11 of each listed pair: 25,392 files. The first candle needed is 2020-01-07.
- **A valid day** has a candle with positive, finite prices, high and low that contain open and close, and dollar volume above zero.
  Any other day counts as missing.
- **Jumps.** A day that opens strictly above 2× or strictly below ½ of the previous close starts a new series on that day.
- **Failed files.** A file that fails its checksum or format check is downloaded again. If it still fails, no dataset is written
  and the study stops until an amendment is committed.
- **Archive-wide gaps.** If one calendar day is missing for more than half of the pairs that traded the day before and the day
  after, that is a fault in the archive, not in the coins. The study stops until an amendment is committed.

*Signals and picks*
- **Volatility** is the sample standard deviation (n − 1) of the 180 log returns between the last 181 closes.
- **Order of the rules:** unbroken series, then the 1% volatility floor, then $1 million of volume, then the 30 highest. Volume
  ties also go by ticker.

*Returns*
- **A coin held for the week** earns next Monday's open over this Monday's open, if its series is unbroken up to and including
  next Monday. Otherwise it earns its last close before the break, minus 10%, over this Monday's open.
- **"Does not trade on Monday"** means the coin's series does not continue into Monday: no valid candle, or a jump at the open.
- **The 10% penalty** is part of the return before costs. The trading fee on that sale is charged as a cost in the same week.
- **Costs** are the cost per side times the sum of all changes in weights, after the week's price moves (study 015's method).
- **Cash weeks.** Going to cash is charged to the last evaluated week, and so is the final sale.

*Statistics*
- **b in G** comes from the regression before costs: over the whole period for C and K, and inside each stretch for B.
- **Criterion K.** A coin's contribution is the mean over all evaluated weeks of weight × (its return before costs − b × the
  basket's return). K holds if G at 20 basis points minus the largest contribution is above zero. A coin is a ticker here.
- **Label on a FAIL.** The top of the one-sided range is a + 1.645 standard errors. If a is significant but another criterion
  fails, the label rule is applied unchanged.
- **"Picks unchanged"** is counted between neighbouring evaluated weeks.

*Descriptive*
- **One day later** means buying and selling at Monday's close instead of Monday's open.
- **Random sequences** are drawn from the qualifying coins with `study017.random_picks` and compared on G at 20 basis points,
  with b fitted for each sequence.
- **"Without its best weeks"** is the mean of r_net − b × basket over the remaining weeks, with b unchanged.

## Amendment 1 (2026-12-18, before any price file was downloaded)
Written after a check of the runner on made-up data. It adds data checks and reporting only. No hypothesis, signal, threshold or
criterion changes.

1. **Unit changes inside one day.** The jump rule compares a day's open with the previous close, so it misses a coin that changes
   its unit partway through a day. The data check lists the pair and date, without the size, of every day after the first in a
   series that moves more than 5× between open and close. Each is looked up before the run. If an announcement documents a unit
   change or coin swap for that pair on that date, the day counts as not valid. Otherwise it is a real move and stays.
   The list of days set this way is committed before the run.
2. **Holes in the archive.** The study also stops for an amendment if 10 or more pairs lose their candles after the same day and
   have them again within 7 days. Coins that were really delisted do not come back that fast. The check also lists the days after
   which the most pairs stop.
3. **Reported in addition:** the plain weekly difference from the basket, and the names of the criteria that failed.
4. **Second implementation.** `backend/tests/study019_reference.py` was written from this protocol's text alone, without seeing the
   runner. The final result is recomputed with it from the downloaded files.

## Amendment 2 (2026-12-18, during the download, before any price was used)
The download stopped as the rules require: 2 of the 25,392 files (`AXSUSDT` 2026-02 and `UMAUSDT` 2026-07) contain one day twice.
Both files match their published checksums. In both, the two rows are identical in all 12 columns (2026-02-10 and 2026-07-15).

**Rule added:** a row that repeats the row before it exactly counts once. A day that appears twice with different contents is
still a failed file. No other file is affected, because all others passed the stricter check. No return, signal or ranking had
been computed when this was written.

## Question
Each Monday, buy 6 of the 30 most-traded coins outside this project's 8. Does picking them by recent strength (H1) or by low
volatility (H2) beat holding all 30, after realistic costs?

**Why this follows from earlier results:**
- The only signal that had passed here, buying the 2 coins with the lowest funding, did not repeat on a second period
  (`reports/study_017_results.md`). Wikipedia attention failed (`reports/study_018_results.md`).
- Every study so far used the same 8 coins or fewer. Choosing 2 coins from 8 gives noisy answers.
- Most published coin-picking results use hundreds or thousands of coins. They have never been tested fairly here.

## Read this first: the evidence conflicts
**For strength (momentum):**

| Source | Finding | Caveat |
|---|---|---|
| Liu, Tsyvinski & Wu, 2019 draft (<https://cowles.yale.edu/sites/default/files/2022-10/LiuTsyvinskiWu2019%20COMMON%20RISK%20FACTORS.pdf>, Table 4 and section on size) | Coins with the best past 3 weeks earned 4.3% the next week, against 0.1–2.0% for the other four groups. Stronger in larger coins: best minus worst 4.2% a week, against 0.6% in smaller ones | 2014–2018, before costs. Three weeks was the best of the look-backs they tried |
| Begušić & Kostanjčar (<https://arxiv.org/pdf/1904.00890>) | Momentum was significant only in the most liquid coins | 2015 to January 2019 |
| Fieberg et al., JFQA 2025 (<https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/trend-factor-for-the-cross-section-of-cryptocurrency-returns/4C1509ACBA33D5DCAF0AC24379148178>, Table 9) | A trained trend score worked in the 100 largest coins: the best fifth earned 3.78% a week, 3.38% after costs | April 2015 to May 2022. Disputed, see below |

**Against it:**

| Source | Finding |
|---|---|
| Study 015, H4 (`reports/study_015_results.md`) | 28-day strength on this project's 8 coins: −0.25% a week, t = −0.55. FAIL |
| Pang & Wang, 2026 (<https://arxiv.org/html/2611.01951>) | After fixing errors in the trend-score study, its best-minus-worst return in the 100 largest coins falls to 1.00% a week (t 0.80), or 0.10% after costs. Leaving out one coin with doubtful price data lifts it to 2.50% (t 3.28), so the answer hangs on one coin. Whole sample ends in June 2022 |
| Ammann et al., 2022 (<https://alexandria.unisg.ch/handle/20.500.14171/108037>, abstract) | No positive link between one-week momentum and returns once dead coins are included |
| Han, Kang & Ryu (<https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf>) | Evidence for picking coins by momentum is weak. *Search summary only; the paper refused to open* |

**For and against low volatility:**
- Kaya & Mostowfi 2022 (<https://digitalcollection.zhaw.ch/bitstream/11475/23853/3/2022_Kaya-Mostowfi_Low-volatility-strategies-cryptocurrencies_frl.pdf>,
  Table 1) found the steadiest coins did best with 6 to 12 months of history and long holding periods. With 6 months of history
  and a one-month hold, their t values were only 1.09 to 1.24. Their 35 coins were chosen by size on 2017-01-01.
- Liu, Tsyvinski & Wu found no significant effect from volatility.

*Opinion:* the chance of a pass is low. The case for running it is that this is the fairest test left of the most-cited idea in
crypto research, the data is free, and even half the published effect would be seen clearly.

## Data
**Source (new, fetched once, only after this protocol and the tested code are committed):** Binance's public archive,
`data.binance.vision`, monthly files of daily spot candles. No key or account. Each file has a checksum.

**Coins that died are included.** This matters a great deal: leaving them out inflated equal-weight crypto returns by about 62%
a year in one study of 3,904 coins (Ammann et al., abstract). The archive keeps delisted pairs.

| Pairs against USDT in the archive, counted from file names on 2026-12-18 | Count |
|---|---|
| All | 794 |
| Left out by name (list below) | 91 |
| First file in June 2026 or later, so never old enough to qualify (includes the tokenized stocks) | 125 |
| Other: no files (4), ended before 2020 (4), name not in Latin letters (1, listed January 2026) | 9 |
| **Left to download** | **569** |
| … of which no longer trading by November 2026 | 190 |

That is about 25,400 small files.

**Pairs old enough to qualify,** before the volume rule:

| July 2020 | July 2021 | July 2022 | July 2023 | July 2024 | July 2025 | July 2026 |
|---|---|---|---|---|---|---|
| 77 | 176 | 293 | 302 | 340 | 342 | 382 |

**Left out by name, fixed now:**
- **This project's 8 coins:** BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK. Earlier studies have seen their returns.
- **Currencies and pegged coins (27):** AEUR, AUD, BFUSD, BKRW, BUSD, DAI, EUR, EURI, FDUSD, GBP, KGST, PAX, RLUSD, RWUSD, SUSD,
  TUSD, U, USD1, USDC, USDE, USDP, USDS, USDSB, USDSOLD, UST, USTC, XUSD.
- **Wrapped or staked coins and gold (6):** BETH, WBETH, BNSOL, WBTC, PAXG, XAUT.
- **Leveraged tokens (50):** every ticker ending in UP, DOWN, BULL or BEAR, except JUP and SYRUP, which are ordinary coins.

The full list is in `reports/study_019_pairs.csv`, committed with this protocol, so it cannot drift.

**Evaluation: 334 weekly decisions, Mondays 2020-07-06 → 2026-11-23.** The last result ends at Monday 2026-11-30's open.

| Block | Decisions | Weeks | Published before? |
|---|---|---|---|
| 1 | 2020-07-06 → 2022-05-30 | 100 | Mostly covered by the trend-score study |
| 2 | 2022-06-06 → 2024-08-26 | 117 | After the samples listed above whose dates are known (one ends in June 2022) |
| 3 | 2024-09-02 → 2026-11-23 | 117 | Same |

**What has been seen:** no study here has used any coin outside the 8 (checked in
`config/default.toml`, the code, the reports and the price folders). The market's overall direction in these years *is* known from studies 015, 017 and 018. Both tests therefore measure
only what is left after the market's move.

**Known traps in the files, with the rule for each:**

| Trap | Rule |
|---|---|
| One ticker, two coins: `LUNAUSDT` holds the collapsed LUNA and its 2022 replacement | A missing or zero-volume day ends the series. The coin must qualify again from scratch |
| Coins re-issued at a new unit, such as 1,000 old for 1 new | A day that opens above 2× or below ½ of the previous close also ends the series |
| Timestamps change from milliseconds to microseconds in January 2025 (seen in the files) | Convert and check every file's dates |
| A pegged coin missing from the list would be picked by H2 | A coin whose 180-day daily volatility is below 1% cannot qualify |

## Definitions (only past data)
**Timing:** signals use daily candles up to Sunday's close. Trades fill at Monday's open, and the result runs to the next
Monday's open.

**Who qualifies on a Monday:**
1. Not on the list above, with an unbroken series of at least 181 daily closes.
2. Median daily dollar volume over the last 30 days of at least $1 million.
3. Among the 30 highest by that volume. If fewer than 30 pass rule 2, all of them count.

A week with fewer than 20 qualifying coins is spent in cash and not evaluated.

**Signals:**
- **H1, strength:** `ln(last close / close 21 days earlier)`. Hold the 6 highest. Three weeks is the paper's main definition.
- **H2, low volatility:** standard deviation of the last 180 daily log returns. Hold the 6 lowest.

Each pick gets 1/6 of the money. Ties go by ticker. No other look-back, number of coins or universe size is tried.

**Basket:** all qualifying coins in equal parts, re-balanced weekly, with no costs charged. That makes the comparison harder for
the strategy.

**When a held coin's series ends mid-week:** it is sold at the last close **minus 10%**. The basket is treated the same way. If a
coin does not trade on Monday, its share stays in cash.

**Weekly returns are simple returns, not logs** as in study 015. With coins this different in volatility, logs would flatter the
calm ones and favour H2 for no real reason.

**Costs:** 20 basis points (0.20%) per side, so 0.40% for a round trip.
- That is 10 for Binance's standard fee, plus an *assumed* 10 for spread and slippage. This project assumes 13 in total for the 8
  large coins.
- The harder case is 30 per side, the rate Fieberg et al. use for buying.
- No spread is measured here, because execution-cost statistics belong to study 005.

**Code to reuse:** `study015.nw_ols`, `study011.holm`, `study017.random_picks`.

**New code:** a small archive fetcher and `backend/cit/study019.py`. The download allowlist gains one host, limited to daily spot
candle files. `public_get` reads only JSON today, so it needs a file version with the same checks (GET only, no credentials).

## Hypotheses (fixed now; no search; one-sided)
For each strategy, regress its weekly return before costs on the basket's: `r = a + b × basket + error`, Newey–West with 4 lags.
`a` is what the picking adds beyond the market's move.

- **H1:** the 6 strongest coins have a > 0.
- **H2:** the 6 steadiest coins have a > 0.

**Correction:** Holm at 5% across the two.

**The opposite sign is not a fallback.** If weak coins beat strong ones, that is descriptive and cannot pass here.

**Why not other ideas:**
- *Funding* on more coins: it failed its repeat in study 017.
- *The trained trend score:* 28 indicators combined by a fitted model, and the published result depends on one coin.
- *Market timing* on this basket: it moves with the 8 coins already studied, so it would not be a fresh test.

## Criteria and verdicts
`G` = the strategy's mean weekly return after costs − b × the basket's mean weekly return.

| Criterion | Must hold |
|---|---|
| **S** (significance) | a > 0 after Holm |
| **C** (covers costs) | G > 0 at 20 **and** at 30 basis points per side |
| **B** (not one stretch) | G > 0 in at least 2 of the 3 blocks, **and** over blocks 2 and 3 together |
| **K** (not one coin) | G > 0 after removing what its best coin added beyond the market |
| **M** (makes money) | Compounded return after costs, at 20, is above zero over the whole period |

S uses returns before costs. The others use returns after costs, at 20 basis points unless stated; B fits `b` inside each stretch.
M is new: a buy-only account could beat a falling basket and still lose money.

**Verdicts:**
- **SUPPORTED:** every criterion holds.
- **FAIL:** anything else, with a label:
  - **"too small to matter"** if the top of the one-sided 95% range for a is below 0.5% a week;
  - **"not settled"** otherwise.
- **DEGENERATE** (no verdict, left out of Holm): fewer than 250 evaluable weeks, fewer than 10 different coins ever held, or H1's
  picks unchanged in more than 90% of weeks.

There are no stops, targets or halts in these measures, so both can vary. Study 012's could not.

## Power
Normal approximation for criterion S, 334 weeks, strictest Holm step (2.5%). The weekly noise is an *assumption*: 3.7% if each coin's
own weekly movement is about 10%, and 5.0% if it is about 14%. A simulation on made-up numbers, with large jumps and coins that
move in groups, gave similar figures.

| True edge before costs, per week | Found, if noise is 3.7% | Found, if noise is 5.0% |
|---|---|---|
| 1.0% | about 100% | 95% |
| 0.75% | 96% | 78% |
| 0.5% | 69% | 45% |
| 0.25% | 23% | 15% |
| 0 | 2.5% | 2.5% |

If there is no edge at all, the "too small to matter" label appears 80% or 57% of the time.

**In plain words:** this would almost surely find an edge half the published size, and would often miss one under 0.5% a week.
The other criteria make a pass harder still.

**Size of the prize:**
- In the published tables, the best group beat the average of all five groups by about 2.7% a week (Liu et al.) and 1.9% (Fieberg
  et al., 100 largest), before costs. *Calculated here from their tables.*
- If two thirds of the coins change each week, as in Fieberg et al., costs take about 0.27% a week at 20 basis points, or 0.40%
  at 30.
- At half of Fieberg's figure, that leaves about 0.7% a week above the market. **That is nowhere near 10% a week,** and it comes
  with the full ups and downs of smaller coins.

## Descriptive only (no verdict, not corrected)
- Results by year and block; turnover; the cost per side at which G reaches zero; the 10 coins that added and cost the most.
- Filling one day later. The 10% exit penalty set to 0% and to 50%.
- Percentile against 1,000 random pick sequences with the same number of swaps, seed 19.
- Both without their 5 and 10 best weeks. The worst drawdown, for the strategy and the basket.
- Number of series breaks, delistings while held, and qualifying coins per week.

There is no GUARDIAN backtest. Its settings were made for 5-minute bars on the 8 coins.

## Decision
- **SUPPORTED:** a candidate only. Study 015's H1 also passed once and then failed. The next step would be a forward paper protocol
  of at least 26 weeks, committed by the owner. The paper system would need live data for these coins first.
- **FAIL:** strength and low volatility on mid-size coins join the no-edge list. *Suggestion:* stop testing weekly signals built
  from past prices alone, and wait for the studies that are still collecting data.
- Either way, nothing changes in the paper loop, config, GUARDIAN or study 016.

After the run, these coins' daily prices from July 2020 to November 2026 are used, and cannot serve as a fresh test of similar
signals.

Paper only. No result here supports live orders or leverage.

## Order of work
1. This protocol and the list of pairs are committed.
2. Write the fetcher, `study019.py` and synthetic tests, and commit them. The tests cover:
   - causality: changing any price after Sunday's close leaves that Monday's signals and picks unchanged;
   - series breaks, a reused ticker, a mid-week delisting and the 10% penalty, each checked by hand;
   - a planted edge is SUPPORTED, a planted opposite edge is FAIL, and no edge passes about as often as it should;
   - an edge from a single coin fails K, and an edge only in block 1 fails B;
   - the allowlist still refuses every other path, and a second run is refused.
3. Download once, check every checksum, and report only counts: files, gaps and breaks. No returns.
4. Run once. It records data fingerprints and seed 19. The results report is written from that output.

No date gate applies. The last price used is from 2026-11-30, before the ranges of studies 013, 014 and 016 begin. No order-book or
execution-cost statistic is computed, so studies 005 and 006 are not affected.
