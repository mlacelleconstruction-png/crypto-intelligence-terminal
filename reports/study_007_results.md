# Study 007 results — ORDER FLOW: taker flow

Protocol: `reports/study_007_protocol.md` (commit `256d005`, before any result).
Data: `history_2y`, 8 assets × 210,240 5m bars, fingerprint `1dbfcec90a63a405`. Splits identical to
study 004: dev 2025-01-07 → 2025-12-01, val 2025-12-03 → 2026-04-26, **test 2026-04-28 → 2026-09-19 sealed**.
Metric: thinned long-signal return in excess of the cross-sectional mean. Outputs: `reports/study_007/`.

## Verdict

**No usable taker-flow edge. All criteria fail, the test split stays sealed.** Taker flow
behaves like the other candle signals: at most a faint reversal tendency, about 1 bp, far below the
26 bp round-trip cost.

## Part A — confirmatory (dev + val, Holm)

| Config | n | Excess mean | t | p (one-sided) | Raw mean | Result |
|---|---|---|---|---|---|---|
| A1: 1 h taker-buy pressure z ≥ 2, continue, hold 1 h | 6,860 | −1.34 bp | −2.16 | 0.985 | −3.41 bp | FAIL |
| A2: 5 min taker-sell burst z ≤ −2.5, fade, hold 30 min | 3,278 | −0.25 bp | −0.57 | 0.714 | +0.10 bp | FAIL |

A1 is the wrong sign for the hypothesis: after an hour of unusually heavy taker buying the asset
*under*-performs the market by about 1.3 bp over the next hour (t = −2.16; this would be
significant as a two-sided reversal effect, but that was not the pre-registered test).

## Part B — 54 configurations, selection on development

* Selected (max dev t, n ≥ 300): **30 min taker flow, z ≤ −2.0, reversal (buy after heavy taker
  selling), hold 2 h**. Dev: +0.98 bp, t = 1.31, n = 5,587.
* **Validation (single look):** −0.17 bp excess, t = −0.25, n = 2,601; raw −0.08 bp.
* By asset (validation excess, bp): BTC +1.25, ETH +0.19, XRP +0.08, LINK +2.93, SOL −1.07,
  BNB −2.11, DOGE −1.33, ADA −1.47 (4 of 8 positive).

| Criterion | Rule | Result |
|---|---|---|
| S1 statistical | val excess t > 1.96 | **FAIL** (−0.25) |
| S2 economic | val raw mean > 26 bp | **FAIL** (−0.08 bp; net −26.1 bp) |
| S3 breadth | ≥ 6/8 assets positive | **FAIL** (4/8) |

## All configurations

* Dev↔val t correlation across the 54 configs: **−0.07**, i.e. no persistent structure for
  selection to find.
* Median by direction: following taker flow (sign +1) dev t −1.27, val t −0.73; fading it
  (sign −1) dev t +0.11, val t −0.20. Following is mildly negative in both halves.
* Best on validation (**biased**, picked after seeing validation, reference only): 5 min
  flow z ≤ −1.5 reversal, hold 30 min: val t = 1.69 (+0.24 bp), dev t −0.29. Not significant even
  with hindsight.
* Largest validation raw mean of any config: +1.49 bp (vs 26 bp needed).

## Interpretation

* Taker flow over 5–60 minutes, normalised to the asset's last 24 h, carries no reliable
  information about the next 30 min – 2 h relative return. The one stable pattern, that heavy
  buying is followed by slight under-performance, is the same mild short-term reversal seen in
  studies 003 (MEMORY) and 004 (momentum), and is about 1 bp.
* Four studies (002–004, 007) now agree that 5m candle information, including volume
  aggressor split, gives at most ~1 bp of cross-sectional excess at these horizons. Execution
  costs, not signal discovery, are the binding constraint. That makes study 005 (measured costs)
  and study 006 (book imbalance at minute horizons) the remaining open questions.

## Caveats

* Validation reuse: this validation period also evaluated studies 003 and 004 (different
  signals). It does not change a null result.
* Taker flow is measured per 5m bar; effects shorter than that are invisible here.
* A bug in `validate` (selected config read back as floats) crashed it before any output was
  written; it was fixed and rerun once. The search output was unaffected.
