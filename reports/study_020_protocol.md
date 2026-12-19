# Study 020 — Pre-registered protocol: collecting the funding fee, hedged, only when it is high

*Written on 2026-12-19 from the AI draft `reports/agents/ai/2026-12-19_propose-study_funding-carry.md`, approved by the owner
("Approve study 020"). Committed before any study 020 code exists and before any perpetual price has been downloaded into this project.*

The owner's answers to the draft's open questions, both as drafted:
1. **A short that is fully covered by cash** is acceptable on historical data. A paper version would need a separate approval.
2. **The safe hurdle** is 5% a year.

Nothing here touches the paper loop, GUARDIAN or any setting. `allow_short` and `allow_leverage` stay false.

## Question
Does holding a coin and shorting the same amount of its perpetual future, fully covered by cash, earn more than a safe 5% a year on the
money it ties up, after all costs, when it is switched on only while trailing funding is high? Is that still true since 2025?

**Why:** studies 002–019 tried to predict prices and left no net edge that held up. This trade predicts nothing: buyers of the
future pay a fee for leverage, and the hedged seller collects it. Studies 015 and 017 used funding to pick coins. Neither measured
collecting it.

## Data
| What | Source |
|---|---|
| Spot, 5 minutes, 8 coins | On disk: `history_2020`, `history_2y`, `forward_2026q4` |
| Funding, 8 coins | On disk: `history_2020` (segment 1), `history_2y` (segments 2 and 3) |
| Perpetual candles, 1 hour, same 8 coins | **New:** dataset `carry_2021`, Binance's public archive, no key, with published checksums |

**Evaluation: 286 Monday decisions (00:00 UTC) in three segments.**

| Segment | First and last decision | Weeks | Last week ends |
|---|---|---|---|
| 1 | 2021-01-04 → 2024-09-09 | 193 | 2024-09-16 |
| 2 | 2024-09-23 → 2026-04-20 | 83 | 2026-04-27 |
| 3 | 2026-09-21 → 2026-11-23 | 10 | 2026-11-30 |

- The weeks from 2026-04-27 to 2026-09-14 are left out, as in study 017. They lie in `history_2y`'s used test split, whose first bar opens
  at 2026-04-27 01:00. The last price read in segment 2 is the one at 00:00 that day.
- **Files:** months 2021-01 → 2026-04 and 2026-09 → 2026-11, 67 months × 8 coins = 536 files. The draft also named 2020-12 and the
  months in between. No evaluated week needs them, so they are not downloaded.
- **Format check:** one file outside the evaluation, `BTCUSDT` 2020-12, is read to check the format. It is not part of the dataset.

**What has been seen, so this is not a clean holdout:**
- Study 015 reported typical 7-day funding of about +15 bp (BNB −6 bp) over 2021–2024, roughly 8% a year.
- Published figures show high funding in early 2024 and about 3% a year in 2026 (links in the draft).
- The spot prices were used by earlier studies.
- No study has measured the profit of the hedged position, and no perpetual price history is in the project.
- *Opinion:* the years before 2025 can only confirm what is published. The weeks from 2025 decide whether it is useful now.
- *Expectation, stated in advance:* good in 2021 and early 2024, mostly switched off since. DORMANT or FAIL is more likely than PASS.

## The rules
**When a coin is on**
- **A(i,t)** = the sum of coin i's funding rates with payment time in [t − 28 days, t) × 365/28. Payment times are rounded to the nearest
  hour. The payment at t itself does not count.
- A coin whose payments in that window start later than t − 28 days + 8 h, or have a gap above 9 hours, is off that week.
- **H1, the switch:** off → on when A ≥ 15%; on → off when A < 10%; otherwise unchanged. Every segment starts with all coins off.
- **H2, always on:** all 8 coins in every week.
- 10% is where half-invested capital earns the 5% hurdle. 15% adds the 42 bp of costs over about 8 weeks, rounded up. Both come from
  this arithmetic, not from data. There is no search.

**The position**
- **Slot:** S = 1/8 of the starting capital per coin, always. Profit is not reinvested and losses are topped up, so that every week counts the
  same.
- **Opening** at time u: q = (S/2) / max(spot price, perpetual price). Buy q coins and short q perpetuals. So neither the coins nor the
  short is ever larger than S/2 when opened or reset, and the other half covers the short.
- **Prices:** spot is the open of the 5-minute bar at that hour; the perpetual is the open of its 1-hour candle. A decision at Monday 00:00 uses
  funding before 00:00 and trades at the opens at 00:00, right after it.
- **Costs per traded amount:** spot 13 bp (10 fee + 3 spread and slippage, as in studies 015–019), perpetual 8 bp (5 fee + 3). In and out
  on both legs is 42 bp of S/2, or 0.21% of S. **Doubled spreads:** 16 and 11 bp.
- **Funding:** each payment adds rate × q × perpetual price at that hour (open; if that candle is missing, the last close before it).
- **Daily check,** every day at 00:00 while on: if the perpetual has moved 25% or more from its price at the last opening or reset, up or
  down, both legs are reset to the opening size at the current prices. Costs are charged on the amounts traded.
- **Liquidation:** if a perpetual candle's high reaches 1.9 × the price at the last opening or reset, the short is gone. Its loss since then
  is the whole S/2, whatever had been marked before. The coins stay unhedged until the next daily check, which then resets both legs.

**Order at one moment:** funding for the position held until then, then Monday's decision or the daily check, then that hour's high.

**Weeks**
- A week runs from Monday 00:00 to the next. Funding paid at its end belongs to it. So does the cost of closing there, because the
  position was held in that week. The cost of opening or resetting belongs to the week that starts.
- **Weekly profit** p = price changes of both legs + funding − costs, as a share of the starting capital.
- **Weekly excess** x = p − 5% × 7/365 × (coins on) / 8. Weeks with nothing on are zero.
- Each segment ends in cash.

**Missing or odd data**
- **Valid candles** have positive, finite prices, and a high and low that contain open and close. A perpetual candle also needs volume.
- A missing spot or perpetual price at a Monday 00:00 that is used stops the study until an amendment is committed.
- On any other day the check and the mark are skipped for that coin. Missing hours are not tested for liquidation.
- The data check lists every used 00:00 where the two prices differ by more than 10%, without the size. Each is looked up before
  the run. It stays unless it is a documented data fault, which needs an amendment.
- A file that fails its checksum or format three times stops the study; no dataset is written.

## Hypotheses and test
One-sided for H1 and H2: the mean of x over the 286 weeks is above zero. Newey–West errors with 8 lags on the joined series
(`study015.nw_ols`), normal approximation, Holm at 5% across the two.

## Criteria
| | Holds if |
|---|---|
| **S** | significant after Holm, with a positive mean |
| **E** | Σp / Σ(coins on / 8) × 365/7 is at least 8% a year (5% hurdle + 3% for exchange risk), also with doubled spreads |
| **R** | Σx over the decisions from 2025-01-06 on is > 0 |
| **L** | no weekly profit is below −5% of the capital, and the largest fall of the running profit from its earlier peak, at the daily 00:00 prices, is under 10% of the capital |
| **B** | Σx without its 10 best weeks is > 0, and Σx without the coin that adds most is > 0 |

**Verdicts, read from top to bottom:**
1. **PASS:** all five hold, and for H1 the switch was on for at least 52 coin-weeks from 2025-01-06 on.
2. **DORMANT** (H1 only): S, E, L and B hold, but it was on for fewer than 52 coin-weeks since then, whatever R says. The rule may be sound, but
   there has been too little to collect.
3. **FAIL:** anything else.

## Also reported, no verdict
- Weeks on per year and per coin; profit per year; funding level of each coin at the last decision.
- Profit split into funding, price gap (both legs together), liquidation losses and costs.
- Yearly return on the capital switched on and on all the capital.
- Number of resets and liquidations, and results with 20% and 30% reset levels.
- **Forced closing:** on the 5 days with the largest falls of the 8 coins' average spot price (00:00 to 00:00, inside evaluated weeks), every
  short is closed at that day's first price and the coins fall unhedged until the next daily check. This is a worst case.

## Decision
- **PASS:** a separate protocol for a paper-only forward test, which needs the owner's permission for a fully covered paper short.
  Nothing is switched on by this study.
- **DORMANT:** a read-only dashboard line with each coin's 28-day funding and the 15% level.
- **FAIL:** the idea is dropped for these 8 coins.

## Order of work
1. This protocol is committed.
2. The runner, the downloader and tests on made-up data are committed. They include a causality test and a second, plain version of the
   calculation written from this text (`backend/tests/study020_reference.py`). The same AI writes both, so it guards against coding slips, not
   against a shared misreading.
3. One format check, the download (once), the data check (counts and dates only).
4. `python -m cit.study020 run`, once only. It refuses a second run. The second version then recomputes the result from the same files.

## What it cannot show
- The risk of the exchange failing or freezing withdrawals. That is the main real-world risk of this trade. The 3% in E is a rough
  allowance.
- Taxes, and whether the owner may legally trade perpetuals where they live.
- Other coins or exchanges.
- Costs are assumed, not measured.

## Amendment 1 — 2026-12-19 (missing days in the archive's monthly files; before any result)
The data check stopped the study, as "Missing or odd data" requires. No profit, funding level or return had been calculated.

1. **What is missing.** The monthly files of SOL and XRP lack five whole days: 2022-02-26, 02-27, 02-28, 04-01 and 04-02. One of them is a decision
   Monday. All other Mondays have both prices for all coins.
2. **Where the prices come from.** The same archive also publishes daily files with the same candles and checksums. Those five days are read from there
   for both coins (dataset `carry_2021_days`, fetched once). They only add hours that the monthly files lack.
3. **Control.** The day 2022-03-01, which both kinds of file have, is read as well. If any candle on it differs between the two, the
   study stops again. It also stops if a daily file does not exist or is not valid.
4. **The one pair of prices more than 10% apart,** SOL on 2022-11-10, was looked up. The gap lasted 19 hours, always with the perpetual below spot,
   while SOL's funding was the lowest of the whole period. That is the week FTX collapsed. No data fault is documented, so it stays.

No rule, threshold, hypothesis or criterion changes.
