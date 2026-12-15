# Study 016 — Pre-registered protocol: forward paper test of study 015's H1 (the 2 lowest-funding coins)

*Written on 2026-12-15 from the AI draft `reports/agents/ai/2026-12-15_propose-study_h1-forward-paper-test.md`,
approved by the owner as written ("Commit as written"). Committed before any study 016 code exists and before
any forward week has started.*

The owner's answers to the draft's open questions, all as drafted:
1. **Start:** the first evaluated Monday is 2027-01-04. Earlier Mondays are a shakedown.
2. **Length:** two looks, at 26 and 52 weeks.
3. **Size:** `[execution] position_fraction` per coin, 10% today.
4. **Retirement rules:** as drafted.
5. **Headline strategy:** H1 may become the headline paper strategy only after look 2.
6. **Study 014's gate:** a weekly pair's paper P&L is not a "sizing or volatility statistic" under that gate.

Changes from the draft, made before this commit. None changes a hypothesis, threshold or criterion; each
states an implementation detail the draft left open:
- the live eligibility rule;
- what happens when a funding download fails;
- the shakedown reset;
- positions held longer than the paper loop's 60-day window;
- no cost hurdle in the book;
- keeping the config switch out of the config hash;
- the exact definition of tracking;
- the reference value to full precision.

## Why
**Study 015's H1 passed every pre-registered criterion** on unseen 2020–2024 data (`reports/study_015_results.md`):
- 0.91% a week gross excess (t 2.83);
- 0.50% a week net excess over the basket;
- positive in all four years;
- the 96.5th percentile of random pairs.

**A pass makes only a candidate.** Study 015's protocol requires a forward paper test of at least 26 weeks,
through GUARDIAN, before H1 may replace `memory_match` (`reports/study_015_protocol.md`, Decision).

**The result is fragile** (post-hoc checks, `reports/study_015_results.md`):
- BNB is in the pair in 153 of 193 weeks.
- The second coin adds little.
- The edge depends on a few weeks.
- GUARDIAN's 15% drawdown halt stopped the GUARDIAN backtest on 2022-05-16.

**This study cannot confirm H1:**
- The weekly excess has a standard deviation of about 4.45% (study 015's standard error × √193).
- Over 26 weeks, the standard error of the mean is therefore about 0.87% a week.
- t ≈ 2 on a true 0.50% a week would take about 316 weeks.

**It does three jobs:**
- **Implementation:** a live paper book reproduces the study code.
- **Falsification:** H1 is retired if forward results are clearly below the backtest.
- **Risk:** how H1 behaves with GUARDIAN on live data.

## Data
**Forward range:**
- Look 1: weekly decisions every Monday at 00:00 UTC, from **2027-01-04 to 2027-06-28** (26 weeks, the last
  ending 2027-07-05).
- Look 2: the same decisions through **2027-12-27** (52 weeks, ending 2028-01-03).

**Shakedown:**
- Every Monday the book decides before 2027-01-04 (from 2026-12-21, if the book is running by then) is labelled
  SHAKEDOWN and is not evaluated.
- At the first evaluated decision, the shakedown ledger is archived to
  `state/paper/funding_pair/shakedown-<ms>.json`.
- The book then restarts with $10,000 and no positions.

**Never used:**
- Every existing dataset ends by 2026-12-11 (`CLAUDE.md`).
- No dataset or study covers 2027-01-04 or later.

**Overlap with studies 013 and 014:**
- Their ranges are 2026-12-11 → 2027-03-11 and 2026-12-14 → 2027-03-14 (`CLAUDE.md`), but they ask different
  questions.
- This study computes no toxicity, volatility or sizing statistic on those ranges before their dates.
- The paper book shows picks, fills and equity, as the `memory_match` ledger already does.

**Primary data:** downloaded once per look, after the look's date.

| Look | Spot | Funding |
|---|---|---|
| 1 | `python -m cit.cli fetch --dataset forward_016a --start 2026-12-28 --end 2027-07-06` | `python -m cit.funding fetch --dataset forward_016a --start 2026-12-01 --end 2027-07-06` |
| 2 (only if look 1 does not retire H1) | the same with `forward_016b` and `--end 2028-01-04` | the same with `forward_016b` and `--end 2028-01-04` |

Data before 2027-01-04 is input only.

**Live funding:**
- At each decision, the book downloads each coin's funding prints with funding time in
  [Monday − 8 days, Monday) from `/fapi/v1/fundingRate`.
- It uses `cit.funding.fetch_funding` through `public_get`; the path is already allowlisted, GET only
  (`backend/cit/live/feeds.py`).
- It stores the prints it used in its ledger.

## Definitions (unchanged from study 015)
Study 015's H1 exactly, with no parameter changed (`reports/study_015_protocol.md`):
- F7 is the sum of prints in [open − 7 days, open). An asset is eligible if its first print is at or before
  open − 7 days and the window holds a print.
- Ties go to asset order.
- The decision is at the close of the Monday 00:00 bar; the fill is at the next open.
- The missing-price rules, y, e and x_w are unchanged.
- The unit-level strategy is unchanged: weights 1/2, 13 bp per side × turnover, the final exit cost charged to
  the last week, and an equal-weight basket reset weekly at no cost.

**Code is reused** from `backend/cit/study015.py`: `f7_at`, `pick`, `first_valid`, `weekly_outcomes`, `nw_ols`,
`simulate`, `basket_returns`, `e2_value`, `weights_pairs` and `random_e2`.
- Live, the book applies `f7_at` to the prints it downloaded, then `pick(F7, 2, lowest=True)`.
- Downloading 8 days covers the eligibility rule even when Binance stamps prints a few milliseconds late.

## The paper book `funding_pair` (code written after this commit)
**A second paper book inside the paper loop process, beside `memory_match`:**
- its own ledger, `state/paper/funding_pair/ledger.json`, labelled PAPER;
- its own `PortfolioSim` and `Guardian`;
- its own $10,000.
- `memory_match`'s ledger, strategy key and decisions are untouched.
- An error in the book is caught and logged as an event. It never stops the main tick or data collection.

**Decision:**
- At the first fresh bar at or after Monday 00:00, within 24 hours, the book downloads funding, computes F7 as
  of Monday 00:00, and picks the pair.
- If any coin's download fails, it tries again at the next fresh bar.
- After 24 hours without a decision, the week is MISSED and the book keeps what it holds.
- A decision made after the Monday 00:00 bar is labelled LATE.

**Trading:**
- A coin that stays in the pair is kept.
- A coin that drops out is sold at the next open (a signal exit).
- A new coin is bought at the next open.

**Candidates:**
- Long, with score = −F7. `exp_ret` is 0 only because GUARDIAN requires a finite value.
- Every candidate goes through `Guardian.check` with the TOML's risk settings and the dashboard's risk
  overrides, re-read every bar.
- `memory_match`'s cost hurdle (`edge_below_costs`) is a rule of that strategy, not of GUARDIAN. It does not
  apply here: the weekly strategy's costs were tested by study 015's E1–E4.

**Exits:**
- No stop, no target, and no time exit within the test: hold 10^8 bars, stop and target at 10^9 bp, as in
  study 015's GUARDIAN backtest.
- Positions are stored by timestamp, so a coin held longer than the paper loop's 60-day candle window is
  restored correctly.

**Size:** `[execution] position_fraction` (10%) per coin. There is no weekly rebalance to 50/50; the
difference is reported as tracking.

**GUARDIAN:**
- Its vetoes are final. A drawdown halt stays until the owner starts a new book, which is reported.
- The primary measure does not depend on the paper book.

**Switch:**
- The new config section `[funding_pair] enabled` has a code default of `false`, which reproduces today's
  behaviour. The TOML switches it on.
- Code from before this section ignores it.
- It is left out of `Config.hash()`, so earlier config hashes, run hashes and the test-seal ledger are
  unchanged.
- Restart the paper loop and the API after switching it on (`CLAUDE.md`).

**Tests, before the book trades:**
- causality: changing prices or funding after the decision leaves the pick unchanged;
- the live pick equals study 015's `pick` on the same prints;
- the keep, swap, MISSED and LATE rules;
- a position held more than 60 days survives a restart;
- a disabled book leaves the paper trader exactly as before, and an enabled book never changes the
  `memory_match` ledger;
- entries go through `Guardian.check`;
- the shakedown reset.

## Hypotheses and decision rules (fixed now; no search)
**Reference values** (`reports/study_015/summary.json`, H1):
- μ_n = 0.4976% a week (`E2_value`), used to full precision;
- the gross excess is 0.91% a week (`estimate`);
- random pairs average −0.45% a week (`E4_random_mean`).

**Primary statistic:**
- m_k = the mean over forward weeks 1..k of d_w = ln(1 + r_net,w) − ln(1 + r_basket,w).
- It is unit-level, at 13 bp per side, with the final exit cost in week k, computed on the downloaded data.
- se is Newey–West with 4 lags.
- z = (m_k − μ_n) / se.

**Look 1** (k = 26; runs on or after 2027-07-06):
- **RETIRE** if z < −1.645.
- Otherwise **CONTINUE**, labelled "on track" if m_26 > 0 and "weak" otherwise.

**Look 2** (k = 52; runs on or after 2028-01-04, and only if look 1 did not retire H1):
- **RETIRE** if z < −1.645 or m_52 ≤ 0.
- Otherwise **NOT REJECTED** (not "confirmed").

**No verdict:**
- **DEGENERATE:** the pair changes in fewer than 10% of weeks, or there are fewer than 20 evaluable weeks at
  look 1 (40 at look 2). A week is evaluable when at least one coin is eligible and the basket return is known.

**Tracking (a separate gate for adoption):**
- For each forward week the book decided (not MISSED), compare the pair it chose with the study code's pick
  from the downloaded data.
- **TRACKING FAIL** if they differ in more than 10% of those weeks.
- GUARDIAN rejections are not mismatches; they are reported separately.
- A tracking fail blocks adoption until the cause is fixed and a new protocol is committed. The statistical
  verdict stands.

**Power** (normal approximation, independent weeks, weekly SD 4.45%):

| True net excess | Retired at look 1 | m_52 ≤ 0 |
|---|---|---|
| +0.50% a week | 5% | 21% |
| 0 | 14% | 50% |
| −0.45% a week | 29% | 77% |

These are weak tests, accepted knowingly. The primary measure has no stops, targets or halts, so a GUARDIAN
halt cannot freeze it. Study 012 was uninformative because stop-losses put a floor under its measure
(`reports/study_012_results.md`).

## Descriptive only (reported, no verdict, not corrected)
**Gross:** the gross excess x̄ and its t against 0 and against 0.91%.

**Is it just BNB?** Computed as in `reports/study_015/posthoc_bnb_check.txt`:
- the share of weeks with BNB in the pair;
- BNB's excess in held and in other weeks;
- the second coin against a random non-BNB coin;
- the lowest-funding non-BNB coin against the non-BNB mean.

**Luck:** the percentile of m_k among 1,000 random pairs (seed 16).

**Paper book:**
- equity, trades, fees;
- GUARDIAN rejections by reason, and any halt;
- MISSED and LATE weeks;
- the pair match rate;
- paper weekly returns against unit returns;
- live funding prints against the downloaded dataset.

**Context:**
- `memory_match` paper results and the basket over the same weeks.
- The unit result with study 005's measured per-asset costs, if study 005 has reported.

## Rules while it runs
- H1's definition, size and GUARDIAN do not change.
- Interim paper P&L is visible on the dashboard but decides nothing. The two looks are the only decision points.
- An owner stop for any other reason is reported as STOPPED EARLY, with no verdict.
- Paper only: no live orders, keys or leverage.

## Commands
- `cd backend; python -m cit.study016 status`: weeks recorded, MISSED and LATE weeks, and the decisions logged.
  It shows no return statistic.
- `python -m cit.study016 run --look 1` (from 2027-07-06) and `--look 2` (from 2028-01-04).
  - Each runs once and refuses before its date or a repeat.
  - Look 2 refuses unless look 1 ran and did not retire H1.
  - Each records data fingerprints and the seed, and writes `reports/study_016/look<k>/` and
    `reports/study_016_results.md`.

## Decision
- **RETIRE:**
  - the `funding_pair` book is switched off;
  - H1 joins the no-edge list;
  - `memory_match` stays.
- **NOT REJECTED at look 2, and tracking passes:**
  - the owner may make H1 the headline paper strategy;
  - it is paper only;
  - anything beyond paper is outside this project.
- **Otherwise:** nothing changes without the owner.
