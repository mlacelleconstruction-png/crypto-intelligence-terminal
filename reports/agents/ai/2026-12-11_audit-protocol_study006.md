# Protocol audit — study 006 (ORDER FLOW: book imbalance vs short-horizon excess returns)

> AI-written draft (Claude Code, 2026-12-11). A suggestion, not a result. Nothing on the decision path reads this file.

Audited:
* `reports/study_006_protocol.md` (committed in 319d69a together with the runner; no later changes);
* `backend/cit/study006.py`;
* `_thin` in `backend/cit/evaluation.py`;
* the test names in `backend/tests/test_orderflow.py`.

Nothing was computed for this audit. No imbalance figures and no returns were looked at. Window
progress comes from the rule-based STUDY CALENDAR: 1.0 of ≥14 days, earliest close 2026-12-25.

**Overall:** the design is clean. It has a sealed test split, selection on development only, and Holm
correction for Part A. Before 2026-12-25 it needs three things:
* a fixed order between studies 005 and 006, because study 006's cost hurdle depends on study 005;
* a pre-registered criterion for the sealed test;
* an honest statement that S2 is close to unpassable by design.

| # | Check | Verdict | Reason | Suggested fix |
|---|---|---|---|---|
| 1 | Causality | **PASS** | The signal is the book at the snapshot instant. The label is the mid at the first snapshot ≥ h minutes later (`forward_mid_return`), so labels are never inputs, and `test_signal_is_causal_labels_are_not_inputs` covers this. Detail: `in_split` checks `ts + h ≤ split end`, but the label snapshot can be up to 1 minute later. The 30-minute embargo absorbs that, so nothing crosses into the next split. | Optional: make `in_split` use the actual label timestamp, so the code matches the protocol's wording exactly. |
| 2 | Data independence | **PASS** (note) | No imbalance-vs-return statistic has been computed, as disclosed. It uses the same snapshots as study 005, but study 005 measures book cost and never looks at future prices. **Note:** S2's hurdle is read from study 005's `results.json` *if it exists at analysis time* (`round_trip_hurdle`). The order in which the two are analysed therefore changes S2's bar: 26 bp before study 005, the adopted median after it. That is a researcher degree of freedom. | Fix the order now: analyse study 005 first, and make `study006.analyze` refuse to run until study 005's results exist (see 8). |
| 3 | Multiple testing | **PASS** | Part A: 2 tests, Holm at α 0.05. Part B: 54 configurations, selected on development only (`select` asserts it sees no validation column), then one validation look. The best-on-validation configuration is reported and labelled BIASED. Part A uses dev + validation, and Part B's look uses validation, so validation is read by both families. That is disclosed, and the families answer different questions. | — |
| 4 | Measure can vary | **CONCERN** (S2) | The excess mean and Spearman ρ are continuous, so neither is capped. Opinion: **S2 is close to impossible by design.** It needs the selected configuration's *mean raw* return over 1–15 minutes to exceed a 26 bp round trip, and more if study 005 raises costs. The project's prior evidence is far smaller: study 003's edge was "tiny… not tradeable", and the planted-effect test is at about 1 bp. So `all_pass` is effectively decided before the data arrive, and the informative outcome is S1, plus S3 for breadth. This is not a bug, because taker costs are real, but the report should not read as if S2 might pass. A second, mild point: on low-priced assets the mid moves in half-ticks, so many 1-minute labels will be exactly 0. Spearman handles ties; the means are unaffected. | Add a sentence now, before any data are seen: "S2 is expected to fail at h ≤ 15 min; S1 is the scientific question." Report the gross mean as a fraction of the hurdle (exploratory). Do not change S2. |
| 5 | Power | **CONCERN** | The window is ≥ 14 days, so validation covers about 3.5 days and the sealed test about 3.5 days. A2 has about 10 day-clusters across dev + validation (df ≈ 9). A1 and Part B use a normal t over thinned signals pooled across 8 assets. Imbalance shocks are often market-wide, so same-round signals are correlated even after taking excess. The protocol admits this, but only A2 is clustered. A t of 1.96 over 3.5 days in one regime is fragile. | Exploratory, labelled: report A1 and the selected configuration's validation t with standard errors clustered by UTC day (or by round), next to the pre-registered normal t. |
| 6 | Baselines and placebos | **PASS** | Excess return relative to the same round's cross-asset mean removes market drift. "Trading less" does not apply; this is a prediction test, not a portfolio. Reversal configurations (sign −1) are in the grid, so direction was not assumed. | — |
| 7 | Decision rule | **CONCERN** | S1–S3 and Part A are mechanical, and a pass changes nothing without the owner. But the protocol only says S1–S3 must pass "before the sealed test may be opened". It does **not** say what the test split must show, or what follows from it. If the test is opened, its pass/fail rule would be decided after the validation result is known. | Pre-register the test criterion now, for example: the same configuration, excess t > 1.96 on the test split, and the test excess mean > 0 in ≥ 6 of 8 assets. Pre-register its consequence too: a note in ROADMAP, no deployment, and a maker-simulator study only if S2 failed. |
| 8 | Reproducibility | **CONCERN** | It is deterministic (no seeds needed). But `analyze` overwrites `reports/study_006/results.json` on every call and does not refuse a second run, and with point 2 a second run after study 005 reports would yield a different S2 bar. There is no fingerprint of the input snapshots. | Refuse a second run (as studies 010–012 do). Refuse to run before study 005's results exist. Record the hurdle source (already stored) and a hash of the window's rows. |

## The three most important changes (suggestions; the owner decides)
1. **Lock the order and make it run once.**
   - `study006.analyze` should refuse to run without study 005's results, and refuse a second run.
   - Record a fingerprint of the input data.
   - This closes the choice of the cost hurdle by the order of analysis (points 2 and 8).
2. **Pre-register the sealed-test criterion and its consequence now** (point 7), while no imbalance
   statistic exists.
3. **State in advance that S2 is expected to fail, and add clustered t as exploratory output.**
   - The stated expectation (point 4) prevents the "uninformative test" reading that study 012 got.
   - The clustered t (point 5) shows how much of any S1 t comes from correlated, market-wide moves.

All three are safeguards or reporting additions. None changes a threshold, the grid, the splits or
S1–S3. Because no study 006 statistic has been computed, they can be committed openly as a dated
protocol amendment before 2026-12-25. Whether to make them is the owner's decision.
