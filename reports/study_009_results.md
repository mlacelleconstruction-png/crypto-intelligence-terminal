# Study 009 — Results: does trade-flow toxicity predict volatility?

*Protocol: `reports/study_009_protocol.md` (commit aa264c2, before any code or result). Code:
commit fa13ed6. Data: `history_2y`, fingerprint `1dbfcec90a63a405`.*

Splits (embargo 8,928 bars):

| Split | From | To |
|---|---|---|
| Development | 2025-01-07 | 2025-12-01 |
| Validation | 2026-01-02 | 2026-04-26 |
| Test (sealed) | 2026-05-28 | 2026-09-19 |

## Verdict (as pre-registered)
**FAIL on S2. The test split stays sealed.**
- The selected configuration's effect is real: S1 passes clearly.
- It falls short of the economic bar fixed in advance: +8.2% extra volatility against the 10%
  required.

By the protocol's rule, toxicity is recorded as not established as useful beyond recent volatility
and volume. GUARDIAN is unchanged.

**However:** the full grid shows the most consistent structure any study in this project has found
(below). It deserves a follow-up with its own pre-registration and new data.

## Part A — confirmatory
**A1** (classic 4-hour VPIN: n = 48, q = 0.90, H = 48; dev + validation):
- 21,272 observations, 2,427 high-toxicity, 444 day clusters.
- c = −0.0017 (−0.2% volatility), t = −0.14, p = 0.56. **Fail.** Four-hour toxicity adds nothing
  to the controls.

## Part B — selection and the single validation check
**Selected on development:** n = 288 (1-day toxicity), q = 0.90, H = 12. In words: after the last
24 hours were more one-sided than 90% of the previous 30 days, how volatile is the next hour?

| | Development | Validation |
|---|---|---|
| Observations / high-toxicity / day clusters | 63,064 / 7,735 / 329 | 22,072 / 2,648 / 115 |
| c (log volatility) | 0.066 | 0.079 |
| Cluster-robust t | 8.93 | **4.92** |
| Extra volatility vs controls | +6.9% | **+8.2%** |
| β ln(recent vol) / β ln(volume expansion) | 0.374 / 0.148 | 0.363 / 0.130 |

| Criterion | Result |
|---|---|
| S1: validation t > 1.96 | **pass** (4.92) |
| S2: extra volatility ≥ 10% | **fail** (+8.2%) |

## All 27 configurations (transparency; not used for selection)

| n | q | H | dev t | dev extra vol | val t | val extra vol | val high-tox obs |
|---|---|---|---|---|---|---|---|
| 12 | 0.80 | 12 | −4.58 | −3.3% | −3.92 | −3.9% | 4,548 |
| 12 | 0.90 | 12 | −4.60 | −3.6% | −3.10 | −4.3% | 2,325 |
| 12 | 0.95 | 12 | −4.71 | −4.2% | −2.20 | −4.1% | 1,225 |
| 12 | 0.80 | 48 | −0.73 | −0.8% | −0.38 | −0.7% | 1,140 |
| 12 | 0.90 | 48 | −0.15 | −0.2% | 0.36 | +0.8% | 591 |
| 12 | 0.95 | 48 | −0.53 | −0.9% | 0.26 | +0.8% | 320 |
| 12 | 0.80 | 288 | 2.13 | +5.1% | 0.03 | +0.1% | 194 |
| 12 | 0.90 | 288 | 1.48 | +4.3% | 0.42 | +2.5% | 102 |
| 12 | 0.95 | 288 | 1.49 | +7.5% | 1.00 | +8.8% | 54 |
| 48 | 0.80 | 12 | −0.57 | −0.5% | −2.32 | −2.8% | 4,710 |
| 48 | 0.90 | 12 | −1.54 | −1.4% | −2.93 | −4.3% | 2,414 |
| 48 | 0.95 | 12 | −1.74 | −1.7% | −2.61 | −5.0% | 1,275 |
| 48 | 0.80 | 48 | 1.56 | +2.0% | −0.75 | −1.7% | 1,175 |
| 48 | 0.90 | 48 | −0.00 | −0.0% | −0.33 | −0.9% | 623 |
| 48 | 0.95 | 48 | 0.05 | +0.1% | −1.37 | −3.7% | 325 |
| 48 | 0.80 | 288 | 5.35 | +12.7% | 1.15 | +5.3% | 204 |
| 48 | 0.90 | 288 | 4.72 | +12.3% | 0.41 | +1.9% | 92 |
| 48 | 0.95 | 288 | 3.40 | +10.1% | 0.68 | +5.5% | 51 |
| 288 | 0.80 | 12 | 8.80 | +6.2% | 5.07 | +7.5% | 4,961 |
| **288** | **0.90** | **12** | **8.93** | **+6.9%** | **4.92** | **+8.2%** | **2,648** (selected) |
| 288 | 0.95 | 12 | 8.40 | +7.0% | 5.50 | +10.6% | 1,417 |
| 288 | 0.80 | 48 | 8.84 | +11.0% | 5.01 | +13.0% | 1,237 |
| 288 | 0.90 | 48 | 8.65 | +11.2% | 4.21 | +13.1% | 662 |
| 288 | 0.95 | 48 | 8.42 | +12.8% | 4.06 | +15.3% | 351 |
| 288 | 0.80 | 288 | 7.75 | +23.0% | 4.43 | +24.4% | 206 |
| 288 | 0.90 | 288 | 8.02 | +28.5% | 4.48 | +34.0% | 112 |
| 288 | 0.95 | 288 | 6.86 | +28.5% | 4.15 | +40.7% | 56 |

- **Development and validation agree:** the correlation of dev and validation t across
  configurations is **0.95**, against 0.14 in study 004 and −0.10 in study 008.
- **One-day toxicity works throughout:** all 9 configurations with n = 288 have validation
  t > 4. The extra volatility grows with the horizon: about +8% over the next hour, +13% over 4
  hours and +24–41% over the next day.
- **Selection-biased:** the best configuration on validation was n = 288, q = 0.95, H = 12
  (t 5.50, +10.6%). Choosing it would be selection bias, even though it clears 10%.
- **Short-window toxicity points the other way:** 1-hour toxicity (n = 12) predicts slightly
  *lower* next-hour volatility (about −4%, val t −2 to −4). One-sided bursts at that scale come
  with volatility that has already happened and then reverts, beyond what the controls capture.
- **Controls:** recent volatility (β ≈ 0.36) and volume expansion (β ≈ 0.08–0.15) are strong
  predictors themselves. The toxicity effect is measured on top of them.

## What this means
1. **Rule versus evidence:** the pre-registered single test did not clear its economic bar, so
   nothing changes in GUARDIAN or the strategies. The bar was set before seeing data; relaxing it
   afterwards would be exactly the kind of after-the-fact choice the protocol exists to prevent.
2. **Still worth following up:** the pattern is strong, consistent across splits and plausible.
   Sustained one-sided trading over a day is followed by more volatility over the next hours to
   day than recent volatility and volume predict. That is useful for **risk** (sizing, skipping
   entries, wider stops), not for direction.
3. **Next step, if wanted:** a new pre-registered study fixing one configuration in advance — for
   example, n = 288, q = 0.90, H = 288 — tested on **new data the paper loop records from today**.
   The 2-year validation period has been used five times, and this study's test split is sealed.
