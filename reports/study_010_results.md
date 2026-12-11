# Study 010 — Results: walk-forward optimisation of the MOMENTUM engine

*Protocol: `reports/study_010_protocol.md`. Engine and protocol: commit e08e8a5; runner: commit
20fbd7b, both before any real-data run. Data: `history_2y`, fingerprint `1dbfcec90a63a405`.
Range: 2025-01-07 → 2026-04-26 (bars 31,536 … 168,191).*

## Verdict
**FAIL on both criteria. Re-optimising monthly made things worse, not better. The test split stays
sealed.**

| | Result |
|---|---|
| Walk-forward net P&L, 12 unseen months | **−$1,294.12** (404 trades) |
| S1: > $0 | **fail** |
| S2: above random-configuration 95th percentile (+$374.49) | **fail** — 1.8th percentile |
| Random configuration per fold: mean / 5th percentile | −$189.89 / −$956.66 |
| Fixed default configuration | $0.00 (never traded: its cost check refused every signal) |
| Equal-weight buy-and-hold, same 12 months | −$745.95 |
| Cash | $0.00 |
| Hindsight best per month (unreachable bound) | +$2,375.86 |
| Months positive / months in cash | 4 / 0 |
| Median train-vs-test rank correlation across configurations | −0.01 |

## Month by month

| Test month | Chosen (from the prior 90 days) | Training net | Test net | Buy-and-hold | Hindsight best | Configs profitable in training |
|---|---|---|---|---|---|---|
| 2025-04-07 → 05-07 | rel(48) ≥ 1.5, hold 1 day | +$194.95 | −$58.39 | +$2,618.26 | +$214.24 | 4 |
| 2025-05-07 → 06-06 | rel(48) ≥ 1.5, hold 1 day | +$356.84 | −$242.31 | +$508.13 | +$168.53 | 3 |
| 2025-06-06 → 07-06 | trend(288) ≥ 2.0, hold 1 day | +$185.30 | −$27.94 | −$107.12 | +$144.44 | 1 |
| 2025-07-06 → 08-05 | trend(288) ≥ 2.0, hold 1 day | +$150.11 | +$252.22 | +$2,503.15 | +$749.76 | 1 |
| 2025-08-05 → 09-04 | trend(288) ≥ 2.0, hold 1 day | +$395.88 | +$178.34 | +$1,121.96 | +$178.34 | 4 |
| 2025-09-04 → 10-04 | trend(288) ≥ 1.5, hold 1 day | +$890.88 | +$211.06 | +$923.80 | +$466.24 | 6 |
| 2025-10-04 → 11-03 | trend(48) ≥ 1.5, hold 1 day | +$1,320.72 | **−$888.43** | −$2,171.92 | $0.00 | 7 |
| 2025-11-03 → 12-03 | trend(288) ≥ 1.5, hold 1 day | +$314.57 | −$488.09 | −$1,510.98 | $0.00 | 3 |
| 2025-12-03 → 2026-01-02 | trend(288) ≥ 2.0, hold 1 day | +$24.42 | −$74.16 | −$924.55 | +$188.63 | 3 |
| 2026-01-02 → 02-01 | rel(48) ≥ 2.0, hold 4 h | +$42.87 | −$83.39 | −$1,705.34 | +$158.63 | 1 |
| 2026-02-01 → 03-03 | trend(288) ≥ 2.0, hold 1 day | +$257.30 | +$107.04 | −$1,620.00 | +$107.04 | 4 |
| 2026-03-03 → 04-02 | trend(288) ≥ 2.0, hold 1 day | +$291.32 | −$180.06 | −$381.34 | $0.00 | 4 |

## What happened
1. **The optimiser chased what had just worked.**
   - Every choice was a long, *continuation* signal held for a day or 4 hours. These are the
     configurations that profit in a rising market, and the 90-day training windows mostly
     contained rallies.
   - When the market turned (October–November 2025), the most recently successful configuration
     lost the most: −$888 in the month after its best training result (+$1,321).
2. **Training results carried no information about the next month.** The rank correlation
   between training and test P&L across configurations was −0.01. The optimiser was choosing on
   noise, and the noise it rewarded (recent luck in a trend) reverses.
3. **It never stayed in cash.** In every fold at least one configuration had made money in
   training, so the cash rule never fired, even though most configurations had been unprofitable
   or idle.
4. **Most of the grid is idle.** 34 of the 48 configurations never traded in any test month,
   because their own walk-forward cost check refused every signal. That is why random selection
   averages only −$190: it often picks an idle configuration. The optimiser always picked an
   active one.
5. **Selection-biased — not usable:** over the 12 test months the best single fixed configuration
   was trend(288) ≥ 2.0 with a 1-day hold, at +$575.07. It is the one the optimiser chose most
   often, but choosing it now, after seeing these months, would be selection bias. Only 1 of 48
   configurations was positive over the whole period.

## Conclusions
* Adaptive re-tuning does not rescue the MOMENTUM engine. With signals that carry no persistent
  edge, optimising on recent performance selects recent luck, which costs money.
* **Engine kept:** the walk-forward engine (`cit/wfo.py`) is reusable for any future strategy
  family. Its built-in random-selection baseline is the check that exposed this result.
* **Implication for EVOLVE:** any future automated tuning must clear the random-selection baseline
  out-of-sample, not just look good in training. EVOLVE's alpha-spent screen and forward
  validation already enforce this for single proposals.
