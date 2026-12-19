# Draft: Study 020 — collecting the funding fee, hedged, only when it is high

> AI-written draft (Claude Code, 2026-12-19). A suggestion, not a result. Nothing on the decision path reads this file.

*For the owner to edit. A real protocol must be committed, on the owner's approval, before any code or result exists. Nothing was
computed on market data for this draft.*

## In short
- **Idea:** hold a coin and sell the same amount of its perpetual future. Price moves mostly cancel. What is left is the funding fee,
  which buyers of the future usually pay to sellers. No price prediction is needed.
- **Why it is different:** studies 002–019 looked for a signal that predicts prices, and none has a net edge that held up
  (`PROGRESS.md`, 2026-12-18). Here somebody pays for a service: the other side wants leverage and pays for it.
- **The bad news first:** it pays little today.
  - Bitcoin funding peaked at 20–40% a year in early 2024 and has fallen to about 3–5% in 2026, near or below US Treasury yields; the
    top 10 crypto futures average about 3% ([Coin Metrics, 2026-11-17](https://coinmetrics.substack.com/p/following-the-funding-the-shift-towards)).
  - Without leverage only half the money earns it, because the other half is the safety deposit for the short. So 3% becomes about
    1.5% a year: about $150 on $10,000, before costs.
- **So the rule tested here is a switch:** collect the fee only while it is high, and stay in cash otherwise.
- ***Opinion:* a realistic best case is 0.2–0.4% a week while the switch is on (20–40% a year, halved), and zero while it is off.** That
  is not close to 10% a week. I expect it to have worked in 2021 and early 2024 and to be mostly off since.

## Question
Does holding spot and shorting the same amount of the perpetual, fully collateralised, earn more than a safe 5% a year on the
money it ties up, after all costs, when it is switched on only while trailing funding is high? Is that still true since 2025?

**Why it follows from earlier results:**
- Study 015's funding rule passed on 2021–2024, but study 017 did not replicate it on 2024–2026 (`reports/study_015_results.md`,
  `reports/study_017_results.md`). Both used funding to *predict prices*. Neither measured *collecting* it.
- The 2026-12-15 research note set this idea aside because it needs a short perpetual
  (`reports/agents/ai/2026-12-15_market-research_synthesis.md`).

**Outside evidence:**
- Average crypto carry was above 10% a year and as high as 60%, and it is risky because of margin spikes and liquidations
  ([BIS Working Paper 1087](https://www.bis.org/publ/work1087.htm)).
- Gaps between perpetual and fair prices shrink over time ([He, Manela, Ross and von Wachter](https://arxiv.org/abs/2212.06888)).

## Rules of this project it touches
- **No leverage:** the short is never larger than the cash set aside for it. `allow_leverage` stays false.
- **No shorting in the system:** `allow_short = false` and GUARDIAN's `short_not_allowed` stay as they are
  (`config/default.toml`, `backend/cit/engines/guardian.py`). This study is a separate calculation on historical data. It does not touch the
  paper loop.

## Data
| What | Status |
|---|---|
| Spot 5m: `history_2020`, `history_2y`, `forward_2026q4`, 8 coins | On disk |
| Funding: `history_2020` (from 2019-12) and `history_2y` (to 2026-11-30), 8 coins | On disk |
| Perpetual candles, 1 hour, same 8 coins, 2020-12 → 2026-11 | **New.** Binance's public archive, no key. Needs one new pattern in `feeds.FILE_PATTERNS`; check one file first |

**Evaluation: 286 Monday decisions.**

| Segment | Mondays 00:00 UTC | Weeks |
|---|---|---|
| 1 | 2021-01-04 → 2024-09-09 | 193 |
| 2 | 2024-09-23 → 2026-04-20 | 83 |
| 3 | 2026-09-21 → 2026-11-23 | 10 |

- The weeks from 2026-04-27 to 2026-09-14 are left out, as in study 017: they lie in `history_2y`'s used test split
  (`reports/study_017_protocol.md`). Each segment starts and ends in cash.

**What has been seen, so this is not a clean holdout:**
- Study 015 reported typical 7-day funding of about +15 bp, and −6 bp for BNB, over 2021–2024 (`reports/study_015_results.md`). That is
  roughly 8% a year, so part of the answer for those years is known.
- The public figures above show that funding was high in early 2024 and low in 2026.
- No study has measured the profit of the hedged position, and no perpetual price history is on disk.
- *Opinion:* the years before 2025 can only confirm what is already published. The weeks from 2025 decide whether it is useful now.

## Definitions
- **A(i,t):** coin i's total funding over the 28 days before Monday t, × 365/28. Only payments already made at t count.
- **Slot:** 1/8 of the capital per coin. When on, half buys spot and half is cash collateral for an equal short. When off, the slot
  is cash earning 0%.
- **Fills:** the open of the first hour after the decision, on both legs.
- **Costs, as a share of the traded amount:** spot 13 bp per side (as in studies 015–019); perpetual 8 bp per side (5 bp fee + 3 bp assumed
  spread). In and out on both legs costs 42 bp, or 0.21% of the slot. Stress: double the spreads.
- **Weekly profit:** spot change + short change + funding received (or paid) − costs.
- **Keeping the hedge safe:** every day at 00:00 UTC, if the price has moved 25% or more since the last reset, reset both halves and
  charge the costs.
- **Liquidation:** if the perpetual's hourly high reaches +90% since the last reset, the short closes there, its collateral is lost, and the
  spot stays unhedged until the next daily check. DOGE rose several-fold within about a day in January 2021 (general knowledge), so
  this can happen.
- **Excess profit, the statistic:** weekly profit in dollars minus 5% a year on the capital that is switched on. Weeks with nothing
  on count as zero.

**Code to reuse:** `cit/archive.py` (downloads with checksums), `cit/funding.py`, `study015.nw_ols`, `study016.decision_bars`, `study011.holm`.

## Hypotheses (fixed now; no search)
1. **H1, the switch:** turn coin i on when A ≥ 15% a year, and off when A < 10%.
   - 10% is where half-invested capital earns the 5% hurdle.
   - 15% adds the 42 bp of costs, spread over about 8 weeks, rounded up.
   - Both come from this arithmetic, not from data.
2. **H2, always on:** all 8 coins, every week.

One-sided: mean weekly excess profit > 0. Newey–West errors with 8 lags. Holm at 5% across the two.

## Criteria
A hypothesis passes only if all of these hold:
- **S:** significant after Holm.
- **E:** net profit is at least 8% a year on the capital switched on (5% hurdle + 3% for exchange risk), also with doubled spreads.
- **R (recent):** excess profit from 2025-01-06 onwards is > 0.
- **L:** no week loses more than 5% of total capital, and the largest fall from a peak is under 10%, liquidations included.
- **B:** excess profit is > 0 without its best 10 weeks and without its best coin.

**Can the measure vary?** Yes: funding, the gap between the two prices, costs and liquidations all move it. If H1 is on for fewer than 52
coin-weeks since 2025, R is reported as **DORMANT** rather than failed: the rule may be sound, but there is nothing to collect now.

**Also reported, no verdict:** weeks switched on per year and per coin; income split into funding, price gap and costs; profit if the
shorts had been force-closed on the 5 days with the largest market falls (exchanges did cut hedged shorts on
[10 October 2025](https://forklog.com/en/whales-adl-and-the-end-of-the-bull-what-really-happened-on-cryptos-black-saturday/)); results with 20% and
30% reset levels.

## Decision
- **Pass:** a separate protocol for a paper-only forward test, which needs the owner's permission for a fully collateralised paper
  short. Nothing is switched on by this study.
- **Dormant:** add a read-only dashboard line showing each coin's 28-day funding and the 15% level, so it is visible when it pays again.
- **Fail:** drop the idea for these 8 coins.

## What it cannot show
- The risk of the exchange itself failing or freezing withdrawals. That is the main real-world risk of this trade, and the 3% in E is
  only a rough allowance.
- Taxes, and whether the owner may legally trade perpetuals where they live.
- Other coins or exchanges. Smaller coins pay more at times, with larger gaps and liquidation risk.

## Open questions for the owner
1. Is a short that is fully covered by cash acceptable here, on historical data and perhaps later on paper?
2. Is 5% a year the right "safe" hurdle?

**Suggestion:** run it. It is the only idea on the list with a clear reason to pay, the data is free, and the answer is useful either way.
