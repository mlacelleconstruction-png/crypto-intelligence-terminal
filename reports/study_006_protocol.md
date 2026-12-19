# Study 006 — ORDER FLOW: does order-book imbalance predict short-horizon excess returns?

**Pre-registered 2026-12-10.** This protocol was committed about an hour after the collector-v2 data stream began
and roughly two weeks before its window closes. No statistic relating imbalance to future
prices has ever been computed in this project. Code: `cit/study006.py`; tests:
`tests/test_orderflow.py` (including a synthetic planted-effect check: an effect of about 1 bp is found, noise is not).

## Question

Order-book imbalance is the only information source not yet tested (studies 002–004 used candles only). When resting bids
outweigh resting asks near the price, does that asset beat the cross-section of assets over
the next 1–15 minutes? And is any such effect large enough to trade after costs?

## Data

* The collector-v2 order-book snapshots described in the study 005 protocol: Binance spot, 8 assets, one snapshot
  per asset per minute, 1,000 levels. **Same window and window rule as study 005:**
  * start: the first v2 snapshot (2026-12-10 16:44 UTC);
  * end: the first UTC midnight ≥ 14 days later with ≥ 10,080 snapshots per asset, at the latest
    after 28 days, in which case the result is labelled UNDERPOWERED.
  * Earliest 2026-12-25, latest 2027-01-08.
* Signal: `imbalance_{d}bp = (bid − ask) / (bid + ask)` quote depth within d bp of mid, at the
  snapshot instant. d ∈ {5, 10, 25}.
* Label (evaluation only): ln(mid at the first snapshot of the same asset ≥ h minutes later) −
  ln(mid now), h ∈ {1, 5, 15}. Missing if that snapshot is > 1 minute late (collection gap).
  **Excess** = label − mean label of all assets in the same snapshot round.
* Price is the snapshot **mid**. A trader pays the spread and fees; criterion S2 below deals with that.

### Disclosure
The dashboard has displayed each asset's *mean* imbalance (v1 and v2), and one raw v1 row
(BTC imbalance 0.10) was printed while inspecting the file format. No relation to returns has
been computed or viewed. `status` reports coverage only.

## Splits (by time inside the window)

Development: first 50 %. Validation: next 25 %. Test: last 25 %, **sealed**. 30-minute embargo
between splits. An event belongs to a split only if its label ends inside it.

## Part A — confirmatory (development + validation, no tuning)

* **A1:** long when imbalance_10bp ≥ 0.5, h = 5 min. Mean thinned excess (at most one signal per
  asset per 5 min) > 0. One-sided t-test (normal approximation).
* **A2:** Spearman correlation between imbalance_10bp and 5-min excess over all snapshots,
  computed per UTC day. One-sided t-test across days that the mean correlation is > 0.
* Holm correction at α = 0.05 over {A1, A2}.

## Part B — exploratory search with a single validation look

* Grid: depth {5, 10, 25} × threshold {0.3, 0.5, 0.7} × h {1, 5, 15} × sign {+1 long when bids dominate,
  −1 long when asks dominate (reversal)} = **54 configurations** (long-only, as in spot).
* Statistic: thinned excess mean and t (one signal per asset per h).
* Selection on **development only**: maximum t among configs with ≥ 300 thinned signals; ties go
  to the smaller h. The code asserts that selection sees no validation column.
* Then a single validation look for the selected config. All 54 are reported afterwards, including the
  best-on-validation config, which is labelled **biased**.

## Success criteria (all three before the sealed test may be opened)

* **S1 statistical:** selected config's validation excess t > 1.96.
* **S2 economic:** its validation **raw** mean > round-trip taker cost
  = 2 × (10 bp fee + per-side cost). The per-side cost is the median across assets of study 005's adopted costs if
  study 005 has reported, otherwise 3 bp (→ 26 bp).
* **S3 breadth:** validation excess mean > 0 in ≥ 6 of the 8 assets.

If S1 passes and S2 fails, the conclusion is "real but not tradeable as a taker", the same as study 003.
A maker (limit-order) strategy would need its own simulator with queue and fill modelling. That would be
a new study, not a re-reading of this one.

## Limitations stated in advance

* About two weeks of data in one market regime, December 2026.
* One-minute snapshot cadence. Imbalance effects that decay within seconds are invisible, and so are
  effects that only a co-located trader could capture.
* Mid-price labels: the spread is not earned; S2 charges full taker costs.
* The 8 assets move together, so thinned signals are not fully independent across assets. The
  A2 test is made at the daily level partly for this reason.

## Amendment 1 — 2026-12-11 (safeguards, test-split rule, reporting; no rule changes)

Committed on day 1 of the window, before any imbalance-vs-return statistic exists, after an
owner-approved protocol audit (`reports/agents/ai/2026-12-11_audit-protocol_study006.md`).
**Unchanged:** data, window, signal and label definitions, splits and embargo, Part A, the Part B
grid and selection rule, and S1–S3.

1. **Order and run once.** `analyze` refuses to run until study 005 has reported
   (`reports/study_005/results.json`). S2's hurdle is therefore always 2 × (10 bp + the median of
   study 005's adopted per-asset costs). The "otherwise 3 bp" branch can no longer be taken, so
   the order of analysis cannot change the bar. `analyze` also refuses when its own
   `results.json` exists.
2. **Fingerprint.** The results record a SHA-256 of the window's input rows (`asset`, `ts`, `mid`,
   the three imbalance columns).
3. **Expectation stated in advance.** S2 is expected to fail at h ≤ 15 min. The hurdle is ≥ 26 bp,
   while earlier evidence and the planted-effect check are at about 1 bp. Accordingly:
   - **S1 is the scientific question**, and S3 tests its breadth.
   - A result of S1 pass with S2 fail will be reported as "imbalance predicts, but not enough to
     pay taker costs", as the original protocol already says. It is not an uninformative test.
4. **Sealed test split, fixed now.** The test is opened only if S1, S2 and S3 all pass, and only
   for the selected configuration (recorded in `runs/test_seal.json`). It passes if both hold:
   - the excess t on the test split is > 1.96, and the raw mean is > the same hurdle;
   - the excess mean is > 0 in ≥ 6 of 8 assets.

   A pass leads to a ROADMAP note and a separate pre-registered paper-trading proposal. Nothing is
   deployed without the owner. If S1–S3 do not all pass, the test split stays sealed.
5. **Exploratory, labelled:**
   - A1's t and the selected configuration's validation t, recomputed with standard errors
     clustered by UTC day (CR1), next to the pre-registered normal t;
   - the selected configuration's validation raw mean as a fraction of the hurdle.

## Amendment 2 — 2026-12-19 (code corrected to the rules above, and safeguards; no rule changes)

Committed on day 9 of the window, before any imbalance-vs-return statistic exists. It follows a second implementation written from
this protocol's text (`backend/tests/study006_reference.py`) and compared with the code on made-up data only.
**Unchanged:** data, window, signal and label definitions, splits and embargo, Part A, the Part B grid and selection rule, S1–S3 and the
sealed test's rule.

1. **Order of snapshots.** Thinning sorted by clock minute only. When an asset has two snapshots in one minute, which came first depended on
   the processor. They are now taken in time order.
2. **Labels end inside their split**, as "Splits" says. The code had tested `ts + h`, but the label's snapshot can be up to a minute later.
   Such labels ended in the embargo, never in the test split.
3. **No rounding before a comparison.** S1–S3 and the selection now use unrounded numbers.
4. **S2's hurdle.** If study 005 finds an asset's cost unmeasurable (infinite), it counts as infinite in the median. It had been dropped, which
   would have lowered the bar. The "otherwise 3 bp" branch cannot be reached once study 005 has results.
5. **Details the text leaves open, as the code has always done them:** a new snapshot round starts after 20 s without a snapshot; A2
   skips days with 50 pairs or fewer and needs 3 days; equal t at equal h goes to the first configuration in grid order.
6. **Saving and schedule.** `results.json` is written whole or not at all and never over an existing one. The scheduled task runs this
   study right after study 005 (`cit/study_timer.py`).

**Still open, for the owner to settle before the window closes:** "at most one signal per asset per h minutes". The code counts one-minute
clock slots, so two signals 4 min 1 s apart can both count at h = 5. Elapsed time would need a full 5 minutes. On made-up data the choice
changed a decision in 4 of 32 cases. Without a decision the code's reading stands.

## Amendment 3 — 2026-12-19 (owner's decision on the open point above)

Committed on day 9 of the window, before any imbalance-vs-return statistic exists.

1. **"At most one signal per asset per h minutes" means elapsed time.** After a signal, the same asset's next one counts only if it comes at
   least h × 60 s later. This replaces the code's clock-minute count everywhere signals are thinned: A1, all 54 configurations, S1–S3, the
   day-clustered figures and the sealed test if it is ever opened. A2 uses all snapshots and is not affected.
2. **Consequence.** The next counted signal cannot start before the snapshot that ends the last one's label, so counted labels of one asset
   never overlap.
3. **What was looked at.** Only the recordings' timestamps, after the decision: the most signals that could be counted falls by about 8 % at
   h = 1 and by under 1 % at h = 5 and 15. No imbalance or price was used.

Nothing else changes.
