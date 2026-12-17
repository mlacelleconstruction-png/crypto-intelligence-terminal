# Study 017 — Pre-registered protocol: does study 015's H1 hold up on 2024–2026 data?

*Written on 2026-12-17 from the AI draft `reports/agents/ai/2026-12-17_propose-study_h1-second-period.md`,
approved by the owner as written ("Approve as written"). Committed before any study 017 code exists and before any
funding history for 2024-09-20 → 2026-12-01 has been downloaded.*

The owner's answers to the draft's open questions, both as drafted:
1. **H2 and H3** are kept, behind H1.
2. **Study 016's paper book if H1 is NOT REPLICATED:** decided then.

**Details the draft left open, fixed here before any data.** None changes a hypothesis, threshold or criterion.
- **Order of H1's verdicts.** The table is read from top to bottom. If every REPLICATED rule holds and x̄ is also
  significantly below 0.91%, the verdict is REPLICATED, with the label "smaller than in study 015".
- **Price cuts.** Segment A's panel ends before 2026-04-27 01:00, the first bar of the test split. Segment B's runs from
  2026-09-20 23:00 to 2026-12-08 00:05. B's first hour is there only for GUARDIAN's data-validity and liquidity check.
- **Segment starts.** H3's buffer starts empty in each segment. "The held set changes" is counted within segments only
  (82 + 10 = 92 week-to-week steps).
- **E3's blocks** are numbered on the joined 94-week series.
- **An evaluable week** has at least one eligible coin, a finite x and a finite basket return.
- **A degenerate H2 or H3** is left out of Holm, as in study 015.
- **Random pairs (E4).** Each segment starts with a random set. Each week, as many randomly chosen coins are swapped as
  the strategy swapped that week.
- **T's random re-orderings** shuffle the weekly picks over all evaluated weeks.
- **"Without its best weeks"** is the mean of the remaining weeks, as in study 015.
- **References** are used to full precision: 0.009092577182152872 for 0.9093%.
- **The results report** is written from the runner's output, after the run.

## Why
**H1 is the only positive net result in this project, and it rests on one period.** On 2021–2024 data
(`reports/study_015_results.md`), holding the 2 coins with the lowest 7-day funding each week:
- beat the basket by 0.91% a week gross (t 2.83);
- beat it by 0.50% a week net;
- held BNB in 153 of 193 weeks;
- owed most of its gross edge to a few weeks: 0.91% falls to 0.15% without the 10 best.

**Study 016 cannot settle it soon.** Its first look is in July 2027. A strategy with no edge at all would be
retired there only 14% of the time (`reports/study_016_protocol.md`, Power).

**A second period is available now.** Spot prices for 2024-09 → 2026-12 are on disk. Funding for those weeks has
never been downloaded. This study asks whether H1, unchanged, also works there.

## Data
**Spot (on disk, no new download):**
- `history_2y`: 2024-09-20 → 2026-09-19, no missing bars.
- `forward_2026q4`: 2026-08-19 → 2026-12-10, no missing bars.
- Source: the manifests under `data/raw/binance_spot/5m/`.

**Funding (new, fetched once, only after the protocol and the tested runner are committed):**
- `python -m cit.funding fetch --dataset history_2y --start 2023-09-01 --end 2026-12-01`
- The months before 2024-09-23 are input only. H2 needs 52 earlier Mondays.
- 2023-09-01 → 2024-09-19 overlaps study 015's funding dataset. The runner compares the two and stops, before
  computing any outcome, if any overlapping rate differs.

**Evaluation: 94 weekly decisions in two segments.**

| Segment | Decisions (Mondays 00:00 UTC) | Weeks | Last week ends |
|---|---|---|---|
| A | 2024-09-23 → 2026-04-20 | 83 | 2026-04-27 |
| B | 2026-09-21 → 2026-11-30 | 11 | 2026-12-07 |

**The 21 Mondays from 2026-04-27 to 2026-09-14 are left out.**
- They fall in `history_2y`'s test split, which study 012 used. No study may treat it as a holdout again
  (`reports/study_012_results.md`).
- The runner cuts the price panels so it cannot read an outcome there. Funding from those weeks is used only as a
  trailing input for H2.
- The cost is small: with all 115 weeks, the chance of detecting an unchanged H1 would be 70% instead of 63%.

**What has and has not been seen:**
- No funding statistic exists for these weeks. Study 015's funding ends on 2024-09-20, and the live recordings start
  on 2026-12-10.
- The prices are **not** fresh. Studies 003–012 used them at horizons up to 3 days (`CLAUDE.md`).
- The market was falling: equal-weight buy-and-hold lost $2,400–$3,300 in both of study 008's periods, between
  2025-01 and 2026-04 (`reports/study_008_results.md`).
- From general knowledge, not project data, BNB did better than most of these coins for part of this range. H1 usually
  holds BNB, so a pass could come from that alone. Criterion E5 below is there for this reason.
- A research agent reported an outside study of 30 Binance perpetuals over 2023-01 → 2026-05, which overlaps this
  range: long low-funding, short high-funding, net Sharpe 0.39 walk-forward, no significant rank correlation
  (<https://bryanvine.github.io/alpha-research/paper2.html>). It was not checked or opened for this protocol.

*Opinion:* this is weaker evidence than forward data, and stronger than no second period at all.

## Definitions
**H1 is unchanged from study 015** (`reports/study_015_protocol.md`): F7, eligibility, ties, decision bar, next-open
fill, y, e, the 1/2 weights, 13 bp per side and the free equal-weight basket.

**New for H2 — funding against the coin's own norm:**
- `R7(a,t) = F7(a,t) − median of F7(a) on the previous 52 Mondays`, current week excluded.
- A coin needs F7 now and on all 52 earlier Mondays; otherwise it is left out that week.

**New for H3 — four coins with a buffer:**
- Rank eligible coins by F7, lowest first.
- Keep a held coin while its rank is 5 or better. Fill up to 4 coins with the lowest-ranked coins not held.
- Weights are 1/4 each, reset weekly.

**Two segments:**
- Each segment starts in cash and pays its own final exit.
- The weekly series are then joined in date order for the mean and its Newey–West standard error (4 lags).

**Timing component:**
- `T = x̄ − Σ_a f_a · ē_a`, where f_a is coin a's share of the strategy's holdings and ē_a is its mean weekly excess
  over all evaluated weeks.
- The part taken away is what you would earn by holding the same coins in the same proportions all the time. T is what
  funding adds by choosing *when*.
- In study 015, published figures give about 0.26% a week from fixed holdings and 0.65% from timing
  (`reports/study_015/summary.json`, `reports/study_015/posthoc_bnb_check.txt`).

**Code to reuse:**
- `study015`: `f7_at`, `pick`, `weekly_outcomes`, `simulate`, `basket_returns`, `nw_ols`;
- `study016`: `decision_bars`, `bnb_checks`;
- `study011`: `holm`.

## Hypotheses (fixed now; no search; one-sided)
The statistic for each is x̄, the mean weekly gross excess of the held coins over the basket. The prediction is > 0.

1. **H1 (primary):** the 2 coins with the lowest F7. Tested alone at 5%.
2. **H2:** the 2 coins with the lowest R7. It removes BNB's permanently low funding.
3. **H3:** the 4-coin buffered version. It aims for lower costs and less concentration.

**Correction:** H2 and H3 get a verdict only if H1 is REPLICATED, with Holm at 5% across the two. Otherwise their
numbers are reported as descriptive. This keeps the family-wise error at 5% without weakening the H1 test: a plain Holm
over all three would cut its chance of detecting an unchanged edge from 63% to about 44%.

## Criteria and verdicts
- **S:** x̄ > 0 with one-sided p < 0.05 (Holm for H2 and H3).
- **E2 (net benefit):** the mean of `ln(1+r_net) − ln(1+r_basket)` is > 0.
- **E3 (not one stretch):** E2's quantity is positive in at least 2 of 3 blocks (weeks 1–31, 32–62, 63–94).
- **E5 (not just fixed holdings):** T > 0. This is a low bar, because 94 weeks cannot support a strict one; T's
  percentile is reported with it.

**H1 gets one of three verdicts:**

| Verdict | Rule |
|---|---|
| **REPLICATED** | S, E2, E3 and E5 all hold |
| **NOT REPLICATED** | x̄ ≤ 0, or x̄ is significantly below study 015's 0.91%: (x̄ − 0.9093%) / se < −1.645 |
| **INCONCLUSIVE** | anything else |

**H2 and H3** are SUPPORTED if S, E2, E3 and E5 hold, and FAIL otherwise. H3 must also have lower turnover than H1.

**DEGENERATE (no verdict):** the held set changes in fewer than 10% of weeks, or fewer than 80 weeks can be evaluated.
The primary measure has no stops, targets or halts, so it can vary; study 012's could not.

**Two of study 015's criteria are reported but decide nothing here:**
- **E1 (absolute profit).** A long-only strategy in a falling market can lose money while the signal works. In study 015
  every hypothesis passed E1, including the three that failed overall.
- **E4 (beating 95% of random pairs).** Random pairs vary much more than H1 does. Over 94 weeks an unchanged H1 would
  clear that bar only about 3 times in 10.
  - The percentile is still reported, seed 17, with random pairs that swap as many coins in the same weeks as the
    strategy.
  - Study 015's random pairs changed more often and so paid about 0.09% a week more in costs. That is most of H1's
    margin over the bar there (0.50% against 0.40%).

## Power
Normal approximation, 94 weeks, study 015's weekly SD of 4.47%, so a standard error of about 0.46% a week:

| True gross excess | S passes (upper limit for REPLICATED) | NOT REPLICATED |
|---|---|---|
| 0.91% a week (unchanged) | 63% | 5% |
| 0.45% a week (half) | 25% | 25% |
| 0 | 5% | 63% |

- S needs roughly x̄ > 0.76% a week. Below roughly 0.15%, H1 is NOT REPLICATED.
- If the edge has halved, INCONCLUSIVE is the most likely answer.
- This is about 3.6 times study 016's first look (94 weeks against 26).

## Descriptive only (no verdict, not corrected)
- Results by block, by segment and by coin; turnover; how often each coin is held.
- BNB checks, as in `reports/study_015/posthoc_bnb_check.txt`.
- x̄ without its 5 and 10 best weeks.
- T's percentile among 1,000 random re-orderings of the weekly picks (seed 17).
- H2 − H1 and H3 − H1, as paired weekly differences.
- A pooled 2021–2026 estimate, labelled as including the data that produced H1.
- A GUARDIAN backtest per segment with risk settings unchanged: P&L, drawdown, rejections and any halt.

No other lookbacks, pair sizes, buffers or universes are computed.

## Decision
Whatever the result, study 016's rules, thresholds and dates do not change, and H1 cannot become the headline paper
strategy before study 016's second look.

- **REPLICATED:** H1 is a stronger candidate, with evidence from two periods. If H2 or H3 is SUPPORTED, the owner may
  commit a forward protocol for it, as a separate paper book.
- **NOT REPLICATED:** recorded against H1. The owner may choose not to start study 016's book, or to stop it. Stopping it
  once it runs is reported as STOPPED EARLY, under study 016's own rules.
- **INCONCLUSIVE:** nothing changes. Study 016 remains the test.

Paper only. No result here supports live orders, leverage or a change to GUARDIAN.

## Order of work
1. This protocol is committed.
2. Write `backend/cit/study017.py` and synthetic tests, and commit them. The tests cover:
   - causality: changing later prices or funding leaves the picks unchanged;
   - changing any price in the left-out weeks leaves every result unchanged;
   - H1's picks equal study 015's code on the same inputs;
   - the 52-week median, the buffer rule and T, each checked by hand;
   - a planted edge is REPLICATED, a planted loss is NOT REPLICATED, and a planted always-winning coin adds nothing to T;
   - a second run is refused.
3. Fetch the funding once.
4. `cd backend; python -m cit.study017 run`, once only. It records data fingerprints and seed 17, and writes
   `reports/study_017/`. `reports/study_017_results.md` is then written from that output.

No date gate applies. The last price used is from 2026-12-07, before the ranges of studies 013 (from 2026-12-11), 014 and
016 begin. No order-book or execution-cost statistic is computed, so studies 005 and 006 are not affected.
