# Study 018 — Pre-registered protocol: does public attention (Wikipedia page views) predict next week's returns?

*Written on 2026-12-18 from the AI draft `reports/agents/ai/2026-12-18_propose-study_attention.md`, approved by the owner as
written ("Approve as written"). Committed before any study 018 code exists and before any page-view data has been downloaded
into this project.*

The owner's answers to the draft's open questions, both as drafted:
1. **Run it, given the thesis:** yes, once.
2. **H2** is kept.

**Details the draft left open, fixed here before any data.** None changes a hypothesis, threshold or criterion.
- **Units.** `y` is a log return, as in study 015. ATT is divided by its own standard deviation over the evaluated weeks, so b is
  the log return per standard deviation and is compared with 0.0184. The scaling does not change t, p or any position.
- **H1's returns in G** are simple weekly returns: the strategy's after costs, BTC's without costs.
- **An evaluable week** has, for H1, an ATT for BTC and a BTC outcome; for H2, at least one coin with an ATT, a finite x and a
  finite basket return. G, f, b and every criterion use evaluable weeks only. A week without an ATT for BTC is spent in cash.
- **The basket** in H2 is the five coins of this study, not the project's eight.
- **Segments.** Each starts in cash and pays its own exit. H2's pair changes are counted within segments
  (115 + 82 + 10 = 207 steps). The regressions and blocks use the joined series, as in study 017.
- **Price cuts.** A: 2022-06-19 23:00 → 2024-09-17 00:10. B: 2024-09-20 00:00 → 2026-04-27 01:00, the first bar of the used test
  split. C: 2026-09-20 23:00 → 2026-12-08 00:10. Each ends early enough that only its own outcomes can be read. The thesis-period
  check reads 2020-09-20 00:00 → 2022-06-28 00:10. All ends are exclusive.
- **"The previous week's return"** is ln(close at the decision bar / close 7 days earlier), with study 015's rule for missing
  closes. Weeks without 7 earlier days in their segment are dropped from that check (expected: the first week of B and of C).
- **H1's random sequences** are circular shifts of the joined hold/cash series by a random 1 to 209 weeks. Only 209 differ, so the
  percentile is approximate.
- **"Without its best weeks"** is the mean of the remaining weeks: of r_net − f·r_BTC for H1 (f unchanged), of x for H2.
- **Label on a FAIL.** If b is positive and significant but another criterion fails, the label rule is applied unchanged.
- **The results report** is written from the runner's output, after the run.

*Numbering: the 2026-12-15 research plan called this idea "study 020". It takes the next free number, 018.*

## Read this first: the odds are lower than the research plan suggested
**The closest published test found nothing for Bitcoin.** A 2026 Essex PhD thesis tested almost exactly this idea: weekly
Wikipedia views of "Bitcoin" against the next week's return
(<https://repository.essex.ac.uk/44058/1/OnculOral_Meryem_PhD_Thesis_2026.pdf>, Table 1.7).

| Period | Effect on next week's Bitcoin return | t |
|---|---|---|
| 2017–2022 | 0.01 | 1.60 |
| 2017–2020 | 0.01 | 1.55 |
| 2020–2022 | 0.00 | 0.23 |

- For Ethereum's next-week return it also found nothing, though it did find a link with returns over 4 to 8 weeks.
- Google searches did predict Bitcoin at some horizons in 2017–2020, but not in 2020–2022 (same thesis, section 1.3.3).

**The other evidence is mixed:**

| Source | Finding | Caveat |
|---|---|---|
| Liu & Tsyvinski (2021) | More Google searches → higher Bitcoin return the next week: +1.84% or +2.50% per standard deviation, depending on the version | The paper could not be opened (HTTP 403). The numbers come from search summaries |
| Hoang & Vo (2024) | Coins with unusually high Google searches earn more afterwards, more so among larger coins (<https://ideas.repec.org/a/eee/beexfi/v44y2024ics2214635024001060.html>) | Abstract only; the sample period is not stated there |
| ElBahrawy et al. (2019) | The *opposite* trade on Wikipedia views (sell after a rise, daily) worked from July 2015 to January 2018 (<https://arxiv.org/abs/1902.04517>) | No fees included, and "not successful since January 2018" |

*Opinion:* the chance of a pass is low. The case for running it is that it is cheap, it would settle the news-and-attention
question for this project, and no study found so far covers Wikipedia views after June 2022.

## Why now
- Study 017 removed the only strategy that had passed after costs (`reports/study_017_results.md`). No price, volume,
  order-flow or funding signal tested here has earned a profit after costs that held up (`PROGRESS.md`, `ROADMAP.md`).
- Attention is a new kind of input. No study here has used page views or search data.
- Other news types were set aside in the research plan: mostly they predict volatility, not direction, or have no free data
  (`reports/agents/ai/2026-12-15_market-research_synthesis.md`, section 2).

## Data
**Page views (new, fetched once, only after the protocol and the tested runner are committed):**
- Daily views of English Wikipedia articles, agent type `user`, all devices, from Wikimedia's public API. No key; the data is
  CC0 (<https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/access-policy.html>).
- Range: 2020-08-01 → 2026-11-29.
- The five coins whose article kept one title through the evaluation:

| Coin | Article | First day with data |
|---|---|---|
| BTC | Bitcoin | 2015-07-01 |
| ETH | Ethereum | 2015-07-01 |
| DOGE | Dogecoin | before 2018 |
| ADA | Cardano (blockchain platform) | 2021-04-28 |
| SOL | Solana (blockchain platform) | 2021-09-10 |

- **Left out:** XRP (its article moved to a new title), LINK (data only from 2024-12-11) and BNB (no article of its own with
  real traffic).
- **What was checked on 2026-12-18, before this protocol:** first days, gaps (none for these five) and each year's median
  views. No attention signal and no return was looked at.

**Prices (on disk, no new download):** Binance spot 5m bars from `history_2020`, `history_2y` and `forward_2026q4`. The bar for
every weekly fill is present for all five coins (timestamps checked, prices not read).

**Evaluation: 210 weekly decisions in three segments.**

| Segment | Decisions (Mondays 00:00 UTC) | Weeks | Price dataset |
|---|---|---|---|
| A | 2022-06-27 → 2024-09-09 | 116 | `history_2020` |
| B | 2024-09-23 → 2026-04-20 | 83 | `history_2y` |
| C | 2026-09-21 → 2026-11-30 | 11 | `forward_2026q4` |

- **Why it starts in June 2022:** the thesis's data ends on 2022-06-26. Everything after that is new for this question, as far
  as could be found.
- **Left out:** the week of 2024-09-16, which falls across two datasets, and the 21 Mondays in `history_2y`'s test split,
  which study 012 used.
- Each price panel is cut so that no outcome outside its segment can be read, as in study 017.

**What has been seen:** these prices are **not** fresh. Studies 015 and 017 computed weekly outcomes on most of these weeks
for other signals, and earlier studies used parts of them at shorter horizons. No attention statistic has been computed on any
of them.

**Known problems with the page-view data:**
- **Publication delay.** Daily counts usually load within a few hours but "can take 24 hours or more"
  (<https://doc.wikimedia.org/generated-data-platform/aqs/analytics-api/documentation/troubleshooting.html>). The signal
  therefore stops at Friday midnight, 48 hours before the decision.
- **New bot filter in October 2026.** Wikimedia planned it for 2026-10-26, with daily data restated back to 2026-06-20
  (<https://wikitech.wikimedia.org/wiki/KAPOW_(bot_detection_system)>). The restatement task was closed as done on 2026-12-02
  (<https://phabricator.wikimedia.org/T442233>). The break falls inside the left-out weeks, and segment C's first input day is
  2026-08-15, so no signal there mixes both methods.
- **Two bot surges inside segment B** (Wikimedia's "Data Issues" pages on wikitech):
  - Views were corrected back to 2025-03-20, and again back to 2025-12-01. November 2025 could not be corrected.
  - Around those dates a signal can mix two filters. That adds noise, with no obvious link to returns.
  - Those weeks stay in. Both tests are also reported without every week whose 35 input days include 2025-03-20 or any day from
    2025-11-01 to 2025-12-01.
- **Earlier bot filter (April 2020).** It is before the first day fetched.
- **Counts as of today, not as of then.** Past values may have been corrected since. The API keeps no history of that.

## Definitions
Timing, fills, missing-price rules, y, e, 13 bp per side and the free equal-weight basket are unchanged from study 015
(`reports/study_015_protocol.md`).

**Attention:**
- `V(a,w)` = total views of coin a's article over the 7 days ending on the Friday before decision Monday w (Saturday to Friday).
- `ATT(a,w) = ln V(a,w) − ln( mean of V(a) over the 4 previous weeks )`.
- The 4-week comparison is the one the thesis attributes to Liu & Tsyvinski. No other window is tried.
- If any of the 35 days is missing, the coin has no ATT that week.

**Code to reuse:**
- `study015`: `first_valid`, `weekly_outcomes`, `pick`, `simulate`, `basket_returns`, `nw_ols`;
- `study016`: `decision_bars`;
- `study017`: `Segment`, `cut_panel`, `simulate_segments`, `timing_component`, `random_picks`;
- `study011`: `holm`.

**New code:** `backend/cit/pageviews.py`, going through `public_get` (GET only).
- The allowlist gains one host, `wikimedia.org`, limited to the per-article page-view path.
- It sends a generic client name and no contact details, and waits between requests. The availability check was rate-limited
  after five quick calls.

## Hypotheses (fixed now; no search; one-sided)
**H1 — market timing (Liu & Tsyvinski's effect, on Wikipedia):**
- When attention to Bitcoin is above its recent level, Bitcoin does better the next week.
- Statistic: b in `y(BTC,w) = α + b·ATT(BTC,w) + ε`, Newey–West with 4 lags. Prediction: b > 0.
- Strategy: hold BTC when ATT > 0, otherwise cash.

**H2 — choosing between coins (Hoang & Vo's effect, on Wikipedia):**
- Each Monday, hold the 2 of the 5 coins with the highest ATT, at 1/2 each.
- Statistic: x̄, the mean weekly gross excess over the 5-coin basket, Newey–West with 4 lags. Prediction: x̄ > 0.

**Correction:** Holm at 5% across the two. Neither is put ahead of the other, because they are separate effects and the
published case for H1 is the weaker one.

**The opposite sign is not a fallback.** If attention predicts *lower* returns, as in ElBahrawy et al., that is reported as
descriptive. It cannot pass here.

## Criteria and verdicts
| Criterion | H1 | H2 |
|---|---|---|
| **S** (significance) | b > 0 after Holm | x̄ > 0 after Holm |
| **E2** (net benefit) | G > 0 | mean of `ln(1+r_net) − ln(1+r_basket)` > 0 |
| **E3** (not one stretch) | G > 0 in at least 2 of 3 blocks | E2's quantity > 0 in at least 2 of 3 blocks |
| **E5** (not just fixed holdings) | built into G | T > 0, as in study 017 |

- `G` = the strategy's mean net weekly return − f × BTC's mean weekly return, where f is the share of weeks in BTC. It measures
  what the timing adds over simply holding that much BTC all the time. In E3, f is computed inside each block.
- The blocks are weeks 1–70, 71–140 and 141–210 of the joined series.

**Verdicts:**
- **SUPPORTED:** every criterion holds.
- **FAIL:** anything else. For H1, a FAIL is also labelled:
  - **"published effect ruled out"** if b is significantly below 1.84% per standard deviation of ATT
    ((b − 1.84%) / se < −1.645);
  - **"not settled"** otherwise.
- **DEGENERATE (no verdict, left out of Holm):**
  - fewer than 170 evaluable weeks;
  - H1 in BTC for less than 15% or more than 85% of weeks;
  - H2's pair changing in fewer than 10% of weeks.

There are no stops, targets or halts in either measure, so both can vary; study 012's could not.

## Power
Normal approximation, 210 weeks.

**H1,** assuming Bitcoin's weekly standard deviation is about 8% (*an assumption*; the thesis's Table 1.2 implies about 9% for
2017–2022). The standard error is then about 0.55%.

| True effect per standard deviation | S passes (strictest Holm step, 2.5%) | Published effect ruled out |
|---|---|---|
| 1.84% (published) | 92% | 5% |
| 0.92% (half) | 38% | 51% |
| 0.46% (quarter) | 13% | 80% |
| 0 | 2.5% | 95% |

**H2,** assuming a weekly standard deviation of 3.6% (H1's in study 017):

| True gross excess | S passes (strictest Holm step) |
|---|---|
| 1.0% a week | 98% |
| 0.5% a week | 52% |
| 0.25% a week | 17% |

**In plain words:** the test would very likely find the published Bitcoin effect if it were still there, and would probably
miss a small one.

**Size of the prize:** at the full published effect, H1's on/off rule would add about 0.7% a week before costs over holding the
same average amount of BTC. At half the effect, it would add about 0.4%. Neither is near 10% a week.

## Descriptive only (no verdict, not corrected)
- **Check against the thesis:** H1 and the same test on ETH over the 92 Mondays 2020-09-21 → 2022-06-20, which overlap the
  thesis's last period. They are kept apart because the answer is already published.
- H1's statistic for ETH, SOL, DOGE and ADA, each on its own article, over the evaluation weeks.
- **Is it just momentum?** H1 with the previous week's return added. The thesis finds that returns drive Google searches for
  Bitcoin, so attention could simply be echoing the price.
- H1 net profit and Sharpe ratio against holding BTC; H2 net profit against its basket.
- Percentiles against 1,000 random strategies, seed 18: H1's hold/cash sequence shifted in time; H2's random pairs with the same
  swaps, as in study 017.
- Results by segment, year and coin; turnover; both without their 5 and 10 best weeks.
- A GUARDIAN backtest per segment, risk settings unchanged.

No other windows, lags, languages, articles, thresholds or holding periods are computed.

## Decision
- **H1 or H2 SUPPORTED:** a candidate only. Study 015's H1 also passed once and then failed on a second period. The next step
  would be a forward paper protocol of at least 26 weeks, committed by the owner.
- **FAIL:** attention joins the no-edge list. *Suggestion:* no further attention or news study on these 8 coins
  without a new kind of data.
- Either way, nothing changes in the paper loop, config, GUARDIAN or study 016.

Paper only. No result here supports live orders or leverage.

## Order of work
1. This protocol is committed.
2. Write `backend/cit/pageviews.py`, `backend/cit/study018.py` and synthetic tests, and commit them. The tests cover:
   - causality: changing later prices, or any views after the Friday cut-off, leaves the signals unchanged;
   - changing any price in the left-out weeks leaves every result unchanged;
   - ATT, G and the missing-day rule, each checked by hand;
   - a planted effect is SUPPORTED, a planted opposite effect is FAIL, and no effect passes about as often as it should;
   - the allowlist still refuses every other path;
   - a second run is refused.
3. Fetch the page views once: `python -m cit.pageviews fetch --dataset attention_2020 --start 2020-08-01 --end 2026-11-30`
   (end exclusive).
4. `cd backend; python -m cit.study018 run`, once only. It records data fingerprints and seed 18, and writes `reports/study_018/`.
   `reports/study_018_results.md` is then written from that output.

No date gate applies. The last price used is from 2026-12-07, before the ranges of studies 013, 014 and 016 begin. No order-book
or execution-cost statistic is computed, so studies 005 and 006 are not affected.
