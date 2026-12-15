# Draft: Study 016 — forward paper test of study 015's H1 (hold the 2 lowest-funding coins)

> AI-written draft (Claude Code, 2026-12-15). A suggestion, not a result. Nothing on the decision path reads this file.

*This is a draft for the owner to edit. It is not a protocol. The owner must commit a real protocol before
any study 016 code or result exists. Nothing in this draft changes the paper loop, config or GUARDIAN.*

## Why
**H1 passed its tests.** Study 015's H1 passed every pre-registered criterion on unseen 2020–2024 data
(`reports/study_015_results.md`):
- Each Monday it holds the 2 coins with the lowest 7-day perpetual funding.
- It beat the basket by 0.91% a week gross (t 2.83, p 0.0024).
- After costs it beat the basket by 0.50% a week, positive in all four years.
- It ranked at the 96.5th percentile of random pairs.

**A pass makes only a candidate.** The protocol requires a forward paper test of at least 26 weeks, through
GUARDIAN, before H1 may replace `memory_match` (`reports/study_015_protocol.md`, Decision).

**The result is fragile** (post-hoc checks, labelled as such in `reports/study_015_results.md`):
- BNB is in the pair in 153 of 193 weeks.
- The second, funding-chosen coin adds little (plain t 0.60).
- The gross edge falls from 0.91% to 0.15% a week without its 10 best weeks.
- GUARDIAN's 15% drawdown halt stopped the GUARDIAN backtest on 2022-05-16.

**The paper loop has made no trades.** All 539 decisions in the last 24 hours were rejected as
`edge_below_costs` (`python -m cit.agents run`, 2026-12-15 22:44 UTC).

**What a short forward test can and cannot show:**
- H1's weekly excess has a standard deviation of about 4.45%. That is study 015's Newey–West standard
  error of 0.32% × √193, from `reports/study_015/summary.json`.
- Over 26 weeks, the standard error of the mean is therefore about 0.87% a week, larger than the edge.
- Reaching t ≈ 2 on a true +0.50% a week would take about 316 weeks.
- *Opinion:* this study therefore cannot confirm H1. It can do three things:
  1. check that a live paper book reproduces what the study code does;
  2. retire H1 if forward results are clearly worse than the backtest;
  3. show how H1 behaves with GUARDIAN on live data.

## Data
**Forward range:**
- Weekly decisions every Monday at 00:00 UTC, from **2027-01-04 to 2027-06-28**: 26 weeks, the last
  ending 2027-07-05.
- An optional, pre-registered second look extends this to **2027-12-27**: 52 weeks, ending 2028-01-03.
- *Suggestion:* if the code is ready, treat the Mondays 2026-12-21 and 2026-12-28 as a shakedown.
  They are labelled SHAKEDOWN and are not evaluated.

**This range has never been used:**
- `history_2020` ends 2024-09-20 (`reports/study_015_protocol.md`).
- `forward_2026q4` ends 2026-12-11 (`CLAUDE.md`, study 011).
- No dataset or study covers dates from 2027-01-04 on.

**Overlap with studies 013 and 014:**
- Their forward ranges are 2026-12-11 → 2027-03-11 and 2026-12-14 → 2027-03-14 (`CLAUDE.md`). They ask
  different questions (toxicity veto, volatility-targeted sizing).
- This study computes no toxicity, volatility or sizing statistic on those ranges before their dates.
- During the test, the paper book shows only picks, fills and equity, as the `memory_match` ledger already
  does.

**Primary data:** downloaded once at each look, with the commands study 015 used:
- Look 1:
  - spot: `python -m cit.cli fetch --dataset forward_016a --start 2026-12-28 --end 2027-07-06`;
  - funding: `python -m cit.funding fetch --dataset forward_016a --start 2026-12-01 --end 2027-07-06`.
- Look 2 (only if look 1 does not retire H1): the same commands with `forward_016b` and `--end 2028-01-04`.
- The funding warm-up from 2026-12-01 gives every coin a full 7-day window before the first decision. Data
  before 2027-01-04 is used as input only.

**Live funding:**
- At each decision, the paper book fetches funding prints from `/fapi/v1/fundingRate` through
  `public_get`. That path is already allowlisted, GET only (`backend/cit/live/feeds.py`).
- It stores the prints it used in its ledger, so they can be compared with the downloaded dataset.

## Definitions (unchanged from study 015)
**Everything is study 015's H1, with no parameter changed:**
- F7: the sum of funding prints in [open − 7 days, open).
- Eligibility, and ties broken by asset order.
- Timing: decision at the close of the Monday 00:00 bar; fill at the next open.
- The rules for missing prices.
- The outcome y, the excess e and x_w.
- The unit-level strategy: weights 1/2, turnover cost 13 bp per side, a final exit cost, and an
  equal-weight basket reset weekly (`reports/study_015_protocol.md`).

**Code is reused, not rewritten,** from `backend/cit/study015.py`: `decision_bars`, `weekly_outcomes`,
`crowding` (only its F7 output is used), `pick`, `nw_ols`, `simulate`, `basket_returns`, `e2_value` and
`random_e2`. The live book calls the same `pick` on the same F7 definition.

## Paper-loop change (written only after the protocol is committed)
**A new paper book, `funding_pair`, runs beside `memory_match`:**
- It has its own ledger, `state/paper/funding_pair/ledger.json`.
- It has its own `PortfolioSim` and `Guardian` instance, with risk settings unchanged from the TOML.
- It starts with its own $10,000.
- `memory_match`'s ledger, `strategy_key` and decisions are untouched.

*Why beside it and not instead of it:* a different strategy key archives the current ledger
(`ARCHITECTURE.md`, 2026-12-10 "Paper loop runs a saved strategy"). It would also end `memory_match`'s live
decision record, which the agents' PAPER DIGEST reads (`backend/cit/agents.py`).

**When it trades:**
- It is driven by the existing tick (`backend/cit/live/paper.py`, `PaperTrader.tick`) on the same panel.
- It decides only on a fresh Monday 00:00 bar and fills at the next open.

**How it holds:**
- A coin that stays in the pair is kept; it is not sold and rebought.
- A coin that drops out is sold, and the new coin is bought.
- There is no stop or target, and no maximum hold within the test.
- This matches study 015's unit model, which charges turnover only. Study 015's GUARDIAN backtest instead
  sold and rebought every week (`reports/study_015_protocol.md`).
- The one known difference: the paper book does not rebalance to 50/50 each week. It is reported as
  tracking.

**Size:** `[execution] position_fraction` per coin. That is 10% today, so 20% of equity is invested.
GUARDIAN is unchanged (see open question 3).

**Missed Monday:**
- If the Monday 00:00 bar is not processed while fresh, the book decides at the first fresh bar within
  24 hours.
- It uses F7 as of Monday 00:00 and fills at the next open.
- After 24 hours the week is skipped and the book keeps what it holds.
- Each case is counted as a deviation.
- The primary measure is computed from downloaded data, so a missed Monday does not change the verdict.

**GUARDIAN:**
- Every entry goes through `Guardian.check`.
- If the 15% drawdown halt fires, the book stays halted: GUARDIAN's vetoes are final (`CLAUDE.md`).
- The primary measure is not affected.
- Only the owner may start a new book. That is reported.

**Config:**
- A new `[funding_pair] enabled` field whose code default is `false`, which reproduces today's
  behaviour; the TOML switches it on.
- Restart the paper loop and the API right after (`CLAUDE.md`).

**Tests, before the protocol date:**
- causality: perturbing prices and funding after the decision leaves the picks unchanged;
- the live pick equals `study015.pick` on the same inputs;
- the keep and swap logic;
- the `memory_match` ledger is unchanged byte for byte;
- the GUARDIAN path;
- the missed-Monday rule.

## Hypotheses and decision rules (fixed in advance; no search)
**Reference values from study 015** (`reports/study_015/summary.json`):

| Quantity | Value per week |
|---|---|
| Gross excess | +0.91% |
| Net excess over the basket (E2) | +0.50% |
| Average net excess of random pairs (E4) | −0.45% |

The random pairs are negative because they pay costs and hold only 2 coins.

**Primary statistic:**
- m_k is the mean over the first k forward weeks of d_w = ln(1 + r_net,w) − ln(1 + r_basket,w).
- It is unit-level, at 13 bp per side, computed on the downloaded data.
- Its standard error is Newey–West with 4 lags, as in study 015.
- z = (m_k − 0.50%) / se.

**Look 1** (k = 26; run on or after 2027-07-06):
- **RETIRE** if z < −1.645: the forward result is significantly below the backtest (one-sided, 5%).
- Otherwise **CONTINUE** to look 2. The label is "on track" if m_26 > 0 and "weak" otherwise. Labels change
  nothing.

**Look 2** (k = 52; run on or after 2028-01-04):
- **RETIRE** if z < −1.645, or if m_52 ≤ 0. The second condition is a rule, not a test: no positive net
  excess over the basket after a year.
- Otherwise **NOT REJECTED**. This is not "confirmed".

**No verdict:**
- **DEGENERATE:** the pair changes in fewer than 10% of weeks (study 015's rule), or fewer than 20
  evaluable weeks at look 1 (40 at look 2).
- **TRACKING FAIL:** in more than 10% of the weeks it decided, the paper book held a different pair from the
  study code. H1 then cannot be adopted until the cause is fixed and a new protocol is committed; the
  statistical verdict still stands.

**Multiple testing:** there is one primary statistic with two looks fixed in advance. The power figures
below include both looks. Nothing else decides.

**Power** (normal approximation, independent weeks, weekly SD 4.45%):

| True net excess | Retired at look 1 | m_52 ≤ 0 (retired at look 2) |
|---|---|---|
| +0.50% a week (as in the backtest) | 5% | 21% |
| 0 | 14% | 50% |
| −0.45% a week (no better than a random pair) | 29% | 77% |

*Opinion:*
- These retirement rules are weak but honest.
- By week 52 they usually catch a strategy that loses like a random pair, and catch a zero-edge one half the
  time.
- They also retire a genuinely good one about a fifth of the time.
- A stricter rule retires more good strategies (open question 4).

**Can the measure vary?**
- The primary statistic is unit-level, with no stops, targets or halts. A GUARDIAN halt of the paper book
  cannot freeze it. Study 012 was uninformative because stop-losses put a floor under its measure
  (`reports/study_012_results.md`).
- In study 015 the pair changed in 72% of weeks (`reports/study_015/summary.json`), so the degeneracy guard
  is unlikely to fire. It is still checked.

## Descriptive only (reported, no verdict, not corrected)
**Gross:** the gross excess x̄ and its t, against 0 and against 0.91%.

**Is it just BNB?** Fixed now, so these are no longer post-hoc:
- the share of weeks with BNB in the pair;
- BNB's excess in weeks held and in weeks not held;
- the second coin against a random non-BNB coin;
- the lowest-funding coin among the 7 non-BNB coins.

**Luck:** the percentile against 1,000 random pairs (seed 16, a new stream).

**Paper book:**
- equity, trades, fees;
- GUARDIAN rejections by reason, and any halt;
- missed Mondays;
- tracking, both the pair match rate and paper returns against unit returns;
- whether the live funding prints match the downloaded dataset.

**Context:**
- `memory_match` paper results and the basket over the same weeks.
- The unit result with study 005's measured per-asset costs, if study 005 has reported.

## Rules while it runs
- H1's definition, its size and GUARDIAN do not change during the test.
- Interim paper P&L is visible on the dashboard but carries no weight. The two looks are the only decision
  points.
- An owner stop for any other reason is reported as **STOPPED EARLY — no verdict**.
- Paper only: no live orders, keys or leverage (`CLAUDE.md`).

## Commands (proposed)
- `python -m cit.study016 status`: weeks recorded, missed Mondays and tracking. It gives no statistic beyond
  the ledger.
- Look 1, from 2027-07-06: download `forward_016a`, then `python -m cit.study016 run --look 1`.
- Look 2, from 2028-01-04: download `forward_016b`, then `python -m cit.study016 run --look 2`.
- Each look runs once. It refuses before its date, refuses a repeat, and records the data fingerprints and
  seed.

## Decision
- **RETIRE:**
  - the `funding_pair` book stops;
  - H1 joins the no-edge list;
  - `memory_match` stays the paper strategy.
- **NOT REJECTED at look 2, and tracking passes:**
  - the owner may make H1 the headline paper strategy (`[live] strategy`);
  - it is still paper only;
  - anything beyond paper is outside this project (`CLAUDE.md`, non-negotiables).
- **Otherwise:** nothing changes without the owner.

## Open questions for the owner
1. **Start.** Is the first evaluated Monday 2027-01-04? *Suggestion:* yes, with shakedown Mondays on
   2026-12-21 and 2026-12-28 if the code is ready.
2. **Length.** 26 weeks with a pre-registered second look at 52, or 26 only? *Suggestion:* both looks. At
   26 weeks alone, a zero-edge strategy is retired only 14% of the time.
3. **Size.**
   - Option A: 10% per coin, 20% invested (today's config). *Suggestion:* this one.
   - Option B: a larger size for this book. That tracks the unit strategy more closely, but makes
     GUARDIAN's 15% drawdown halt more likely. At 10% per position, the halt stopped the study 015 backtest
     on 2022-05-16 (`reports/study_015_results.md`).
4. **Retirement rule.**
   - Option A: as drafted.
   - Option B: stricter. For example, also retire at look 1 if m_26 ≤ −0.45%, the random-pair level.
5. **Timing.** May H1 become the headline paper strategy at look 1 if it is "on track", or only after look 2?
6. **Study 014's gate.** Do you agree that a weekly pair's paper P&L over 2026-12-14 → 2027-03-14 is not a
   "sizing or volatility statistic" under study 014's date gate (`CLAUDE.md`)?
