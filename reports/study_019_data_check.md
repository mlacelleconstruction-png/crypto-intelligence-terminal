# Study 019 — Data check before the run (counts only, no returns)

*2026-12-18. Written and committed before the run. Output: `reports/study_019_check.log`; download: `reports/study_019_fetch.log`.*

- **Files:** all 25,392 downloaded, every checksum verified. 569 pairs, 762,690 daily candles, 2020-01-01 → 2026-11-30.
- **Gaps:** 13 pairs have missing days inside their life (561 days in total). 2 candles have no volume. No opening jumps beyond the
  2× and ½ limits.
- **Archive-wide holes:** none. The largest group to stop on one day is 14 pairs after 2025-04-16, none of which came back. That matches
  Binance's notice delisting 14 coins that day (<https://www.binance.com/en/support/articles/fac9c3e401da4cc8b604566fd261d70c>).

## Days that moved more than 5× between open and close (Amendment 1)
Each was looked up. **No announcement of a unit change or coin swap on any of these dates was found, so all nine stay as real moves.**
`UNIT_DAYS` stays empty.

| Pair and day | What was found |
|---|---|
| LUNA 2022-05-11, 05-12, 05-13 | The Terra collapse. A separate new coin was issued later that month; the old one was renamed, not re-issued (<https://en.wikipedia.org/wiki/Terra_(blockchain)>) |
| UNFI 2022-06-07 | Reported rally of over 200% around an upgrade announcement that day (<https://nairametrics.com/2022/06/08/crypto-focus-unifi-protocol-dao-is-up-over-200-today>) |
| OM 2025-04-13 | The 90% crash that Binance put down to forced selling (<https://crypto.news/om-90-price-crash-binance-and-okx-responds-to-om-crash/>) |
| HIFI 2025-09-12 | Reported 600% surge before its delisting (<https://beincrypto.com/hifi-price-derivatives-volume-soars-as-delisting-nears>) |
| DEXE 2026-07-21 | Reported 80% crash in 24 hours (<https://invezz.com/news/2026/07/22/dexe-price-crashes-80-in-24-hours-as-alleged-team-sell-off-sparks-panic/>) |
| VIDT 2025-04-12 | Four days before its delisting (same Binance notice as above). **No report of this day's move was found**, and no swap near that date |
| NFP 2026-07-01 | Nine days before its delisting. **No report of this day's move was found.** Its only swap was 1:1, in March 2024 (<https://www.binance.com/en/support/articles/427ee973d5924e0dbd43827a0a4a3a41>) |
