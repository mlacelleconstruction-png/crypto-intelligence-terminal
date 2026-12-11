# Study 011 — Results: 1-day toxicity still predicts volatility on unseen data

*Protocol: `reports/study_011_protocol.md` (commit f5630e5, before the data was downloaded). Runner:
commit 69ca21c, which reuses study 009's code unchanged; a test proves identical features and
estimates. Data: new dataset `forward_2026q4`, fingerprint `0872782ea8c7e32b`, 8 assets, 32,832
bars each.*

**Evaluation range:** 2026-09-20 00:00 → 2026-12-10 23:55 UTC (82 days, bars 9,216 … 32,831). No
earlier study has used these bars. The warm-up bars (2026-08-19 → 09-19) were used only as trailing
inputs. `history_2y`'s test split stays sealed.

## Verdict (as pre-registered)
**F1 PASS and F2 PASS.** This is the first pre-registered hypothesis in this project to hold on
data no study had seen.

| | F1 replication (next hour) | F2 economic (next 4 hours) |
|---|---|---|
| Configuration | n = 288, q = 0.90, H = 12 | n = 288, q = 0.90, H = 48 |
| Observations / high-toxicity / day clusters | 15,736 / 1,967 / 82 | 3,928 / 495 / 82 |
| c (log volatility) | 0.074 (se 0.016) | 0.149 (se 0.027) |
| Cluster-robust t | 4.49 | 5.59 |
| One-sided p | 3.5 × 10⁻⁶ | 1.1 × 10⁻⁸ |
| Extra volatility beyond the controls | **+7.7%** | **+16.1%** (bar: ≥ 10%) |
| Holm-significant at 0.05 | yes | yes |
| β ln(recent vol) / β ln(volume expansion) | 0.357 / 0.174 | 0.216 / 0.119 |

**In plain words:** when the last 24 hours of trading in an asset were more one-sided than 90% of
its previous 30 days, the next 4 hours were on average 16% more volatile than recent volatility
and volume alone predicted.

## How it compares with study 009 (same configuration)

| | Development 2025 | Validation 2026 H1 | **Forward 2026 Q4** |
|---|---|---|---|
| F1 (H = 12) extra volatility | +6.9% (t 8.93) | +8.2% (t 4.92) | **+7.7% (t 4.49)** |
| F2 (H = 48) extra volatility | +11.2% (t 8.65) | +13.1% (t 4.21) | **+16.1% (t 5.59)** |

The effect is stable across three separate periods spanning almost two years.

## Descriptive only (not used for the verdict; no multiple-testing correction)
**Per asset** (each asset alone, day-clustered):

| Asset | F1 extra vol (t) | F2 extra vol (t) |
|---|---|---|
| BTC | +14.8% (4.63) | +33.7% (4.88) |
| ETH | +3.0% (0.70) | +9.5% (1.26) |
| SOL | +3.9% (1.74) | +9.7% (2.01) |
| XRP | +7.6% (2.41) | +19.6% (3.42) |
| BNB | +6.7% (2.16) | +7.3% (1.46) |
| DOGE | +9.6% (3.36) | +21.7% (3.82) |
| ADA | +8.2% (2.92) | +14.9% (2.94) |
| LINK | +9.7% (3.54) | +19.6% (3.85) |

All 8 assets have a positive sign. ETH and BNB are individually weak.

**All 27 study 009 cells on the forward data** (`reports/study_011/grid_descriptive.csv`):
* Every 1-day-toxicity cell (n = 288) is positive with t between 3.5 and 5.6. Extra volatility is
  +6–8% at 1 hour, +13–16% at 4 hours and +29–33% at 1 day (the 1-day cells have only 47–155
  high-toxicity observations).
* Short-window toxicity (n = 12, 48) adds nothing or is slightly negative, exactly as in study 009.

## What this does and does not mean
* **It is a volatility forecast, not a direction or a profit.** Studies 007 and 009 found no
  directional information in taker flow. Nothing here makes a strategy profitable.
* **Its possible use is risk control:**
  - **in GUARDIAN:** smaller positions, or no new entries, while 1-day toxicity is high;
  - **in the cost model:** wider stops or a higher expected cost during those periods.

  That would need its own pre-registered proposal, with a backtest showing that it reduces
  drawdown or losses without simply trading less. **GUARDIAN is unchanged by this study.**
* **Caveats:**
  - 82 days and 82 day-clusters is a short window, mostly from one market regime.
  - The controls are simple: recent volatility and volume expansion. A richer volatility model,
    such as GARCH or the daily range, might absorb part of the effect. That should be part of
    any GUARDIAN proposal's baseline.
