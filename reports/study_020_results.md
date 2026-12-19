# Study 020 — Results: collecting the funding fee, hedged, only when it is high

**Run:** 2026-12-19, once, with `python -m cit.study020 run`. Historical calculation only; no position was opened anywhere, on paper or
otherwise. Every number is in `reports/study_020/summary.json`.

**Order of events:**
1. Protocol committed (937e9f4), before any code or futures price.
2. Runner, downloader, second version and tests on made-up data committed (3bf8939), before the download.
3. 536 monthly files downloaded. The data check then stopped the study: SOL and XRP lacked five days of 2022, one of them a decision Monday.
4. Amendment 1 committed (f163c2c): those days come from the same archive's daily files, with a control day that matched exactly. No rule
   changed and no result existed.
5. The run. The second version then gave the same weekly numbers, criteria and verdicts (largest difference 2e-16).

## Verdict

**Both hypotheses FAIL.** Collecting the fee paid well in 2021, modestly in 2024, and has paid nothing since January 2025.

| | H1: only when the fee is high | H2: always on |
|---|---|---|
| Profit on $10,000 over 286 weeks | **+$2,651** | +$2,744 |
| Yearly return on the money in use | 21.8% | 5.0% |
| Yearly return on all the money | 4.8% | 5.0% |
| Weekly excess over the safe 5% a year | +0.071% (t 1.71) | 0.000% (t 0.00) |
| Verdict | **FAIL** | **FAIL** |

Money that is switched off counts as earning nothing.

| Criterion | H1 | | H2 | |
|---|---|---|---|---|
| S (significance, Holm) | p = 0.044, limit 0.025 | fails | p = 0.50 | fails |
| E (at least 8% a year on the money in use; doubled spreads) | 21.8%; 21.5% | passes | 5.0%; 4.9% | fails |
| R (excess since 2025) | −0.04% of the capital | fails | −6.2% | fails |
| L (worst week; largest fall) | −0.08%; −4.5% | passes | −2.6%; −6.2% | passes |
| B (without 10 best weeks; without best coin) | +5.0%; +12.5% | passes | −15.5%; −4.1% | fails |

**How close was H1?** It missed the significance limit because two hypotheses were tested. Alone at 5% it would have passed S, and the
verdict would have been DORMANT, not PASS: it was on for 3 coin-weeks since 2025, where 52 were required. Either way there is nothing to collect now.

## The switch (H1)

| Year | Coin-weeks on | Profit on $10,000 | Typical (median) funding, a year |
|---|---|---|---|
| 2021 | 301 of 416 | **+$2,248** | 27.7% |
| 2022 | 9 | +$3 | 2.1% |
| 2023 | 24 | +$47 | 6.5% |
| 2024 | 170 | +$353 | 10.3% |
| 2025 | 3 | $0 | 3.8% |
| 2026 (26 weeks) | 0 | $0 | 3.1% |

- **It has been off since 13 January 2025.** At no decision evaluated since then did a coin's 28-day funding reach 15%; the highest was
  10.6%. At the last decision
  (2026-11-23) the 8 coins were between 1.2% and 6.6% a year.
- **85% of the profit came from 2021.**
- **About $594 of the $2,651 was luck.** DOGE rose so fast in January 2021 that its short was wiped out twice in 12 hours. The coins were
  unhedged in between and kept rising, so they gained more than the lost cover. It could as easily have gone the other way. The
  fee itself brought in $2,195, and costs took $154.
- **While on, it earned about 0.4% a week on the money in use.** That is what the draft expected, and far from 10% a week.

## Always on (H2)
It earned exactly what the safe 5% would have paid, with more risk. It lost money in 2022 and in the 26 evaluated weeks of 2026.
BNB and SOL lost money over the whole period.

## Risks the table does not show
- **Forced closing.** If the exchange had closed the shorts at the start of the 5 worst days, H1's worst week would have been −15.1% instead of
  −0.08%, and its total profit $1,151 instead of $2,651. This is a deliberate worst case, but exchanges have closed hedged shorts in crashes.
- **Liquidations:** 3 for H1 and 4 for H2, all DOGE.
- **The exchange itself** failing or freezing withdrawals is not in any number here.
- **Reset level:** with 20% and 30% instead of 25%, H1 made $3,267 and $2,448. The result does not hang on this choice.

## Data notes
- SOL on 2022-11-10 is the only used midnight where the two prices were more than 10% apart. It is real: the gap lasted 19 hours in the
  week FTX collapsed.
- The weeks from 2026-04-27 to 2026-09-14 were not evaluated and their futures prices were not downloaded, except for the rest of
  April and September that come with the monthly files. Those hours are dropped when the files are read.

## Decision
As fixed in the protocol: **the idea is dropped for these 8 coins.** No setting, paper book or GUARDIAN rule changes.

*Opinion:* the rule is not broken. It is paid by other people's appetite for leverage, and that has been low since January 2025. If
typical funding goes back above 15% a year, the question could be asked again with a new protocol on new data.
