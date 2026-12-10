# EVOLVE cycle 1 — memory_match exits and thresholds: NO_CANDIDATE

- **Cycle:** `20261210-190011-memory-exits`. Registration hash, search space and all 324 dev results
  are in `reports/evolve/20261210-190011-memory-exits/`.
- **Protocol:** `reports/evolve_protocol.md`, committed (5236e88, 8b137f5) before any computation.
- **Engine:** commit 30aec6e.
- **Data:** the 80-day Binance spot 5m dataset (8 assets, 23,040 bars).
- **Split used:** development only, bars [3456, 13824).
- **Validation:** not touched. No validation look was counted, and the ledger is unchanged.
- **Test split:** sealed.

## Search space (2 × 3 × 2 × 3 × 3 × 3 = 324 configurations)
| Parameter | Values |
|---|---|
| memory.calibration | walk_forward, none |
| strategy.cost_multiple | 1.0, 1.5, 2.0 |
| strategy.min_edge_bps | 0, 10 |
| strategy.hold_bars | 3, 6, 12 |
| strategy.stop_loss_bps | 40, 80, 160 |
| strategy.take_profit_bps | 60, 120, 240 |

Costs stayed at the configured 26 bp round trip; EVOLVE may not change them.

## Result
- **Verdict:** no configuration reached the search gate (≥ 30 dev trades and dev net P&L > 0).
  **NO_CANDIDATE.**
- **Run time:** 100 s.

| Calibration | Configurations | Configurations with any trade | Max trades | Best dev net P&L | Worst |
|---|---|---|---|---|---|
| walk_forward | 162 | 0 | 0 | 0.00 | 0.00 |
| none (raw E[r]) | 162 | 135 | 196 | −2.19 (1 trade) | −513.00 |

- **Calibrated MEMORY:** never predicts an edge above costs, so it takes no trades. This matches
  studies 002 and 003 and today's paper ledger, where all 319 opportunities were rejected for
  `edge_below_costs`.
- **Raw MEMORY expectations:**
  - Trades happen, but every one of the 135 trading configurations loses after costs.
  - The median configuration's gross P&L is **0.7%** of its costs. Median per-trade net return
    is −25.8 bp, almost exactly the 26 bp round trip: no gross edge to keep.
  - Stops, targets and holding time cannot create an edge that the entry signal does not have.

## Diagnostics from `python -m cit.evolve analyze`
- **Spec-default run `20261209-035254` (raw E[r]), dev split:**
  - 192 trades; gross P&L −20.86 before costs; per-trade net −27.0 bp (t = −9.41).
  - Beat only 35% of random-timing runs.
  - MATCH signals realised +0.09 bp against 9.5–10 bp predicted. The raw expectation is about
    100× too optimistic, which is why calibration removes every trade.
- **Paper ledger:** 0 trades; 319 opportunities, all rejected for `edge_below_costs`.

## What this means
Tuning exits and thresholds cannot rescue memory_match: the signal has no gross edge at 30 minutes.
Future cycles need a different signal, not different exits. Every later cycle pays a stricter
validation threshold (alpha spending), so cycles should be spent sparingly, on ideas with an independent
reason to work, such as the order-book results of studies 005 and 006 when those windows close.
