# Progress log

## 2026-12-19 — Study 020 (hedged funding fee, only when it is high): FAIL
- Owner: "Approve study 020". Protocol, then code and made-up-data tests, then the download, then one run.
- **H1 (on at 15 % a year, off below 10 %): FAIL.** +$2,651 on $10,000 over 286 weeks, 21.8 % a year on the money in use. Not significant after
  the correction for two tests (p 0.044, limit 0.025), and nothing earned since January 2025, when it was last on.
- **H2 (always on): FAIL.** 5.0 % a year, exactly the safe hurdle.
- 85 % of H1's profit is from 2021, and about $594 of it is luck with DOGE's liquidations.
- New data: hourly perpetual prices of the 8 coins (`carry_2021`, `carry_2021_days`). Amendment 1 filled five days missing from the
  archive's monthly files, before any result.
- The second version agrees to 2e-16. Nothing in the paper loop, GUARDIAN or the settings changed. Report: `reports/study_020_results.md`.

## 2026-12-19 — Study 006 Amendment 3: signals wait the full elapsed time
- Owner's decision on the point left open earlier today: "at most one signal per asset per h minutes" counts elapsed time, not clock
  minutes. Counted labels of one asset can no longer overlap.
- From the recordings' timestamps alone: at most 8 % fewer possible signals at 1 minute, under 1 % at 5 and 15.
- The code now agrees with the separately written version on this rule without any switch.

## 2026-12-19 — Studies 005/006: checked before the run, code corrected, Amendment 2 (no rule changes)
- Owner asked for agents in parallel. Two wrote second versions of the studies from the protocols' text
  (`backend/tests/study005_reference.py`, `study006_reference.py`); one tried to break the scheduled run. Made-up data only.
- **Study 005:** an unfillable high-volatility median order now counts as material, as the protocol says; a price download that is cut
  short stops the run instead of reusing old volatility.
- **Study 006:** two snapshots in one minute are taken in time order (the result had depended on the processor); labels must end inside
  their split; no rounding before a comparison; an unmeasurable cost raises S2's hurdle instead of dropping out.
- **Both:** results are saved whole or not at all and never replaced. Amendment 2 in both protocols.
- **Timer:** two runs cannot overlap; a failure shows on the dashboard.
- **Dashboard:** the Paper tab would have crashed between the window's close and study 005's results. Fixed, and the study calendar no
  longer says "ready to analyse" once results exist. The running paper loop has the old calendar text until its next restart.
- The fixed code agrees with both second versions, at full size too (largest difference in study 006's 54 configurations 4e-15).
- **Open for the owner, before 2026-12-25:** study 006's "at most one signal per asset per h minutes" counts clock minutes; elapsed time
  would be the literal reading. It changed a decision in 4 of 32 made-up cases. Without a decision the code's reading stands.

## 2026-12-19 — Study 006 added to the timer
- Owner: "Add study 006". `cit/study_timer.py` now runs study 005 and then 006, whose cost hurdle is 005's result. If 005 fails, 006
  is not tried; if only 006 fails, only 006 is retried. 006's test split stays sealed whatever the result.
- The Windows task is now "CIT studies 005 and 006 analysis" (same times); the 005-only task was removed. Triggered once: "waiting".
- Both studies rehearsed together at full size on made-up books (29 s): right order, 54 configurations, second runs refused.
- `study005.py`, `study006.py` and both protocols are unchanged by this step.

## 2026-12-19 — Study 005 set to run by itself on 2026-12-25
- Owner: "Set it up". New `cit/study_timer.py` and the Windows task "CIT study 005 analysis": first run 2026-12-25 00:30 local time
  (the window closes 2026-12-25 00:00 UTC), then hourly until the results exist; Windows deletes the task after 2027-01-10.
- `study005.py` and the protocol are unchanged. Its own checks still refuse an open window and a second run. The timer
  logs no cost figure, and a failed attempt saves nothing, so an hourly retry is still the study's one run.
- Rehearsed at full size on made-up costs with public candles from November, in a temp folder (25 s). The real task was triggered
  once: "waiting", nothing computed. 9 new tests.
- Data so far: day 8.9 of 14; every coin is past the 10,080 snapshots it needs.
- Not automatic: writing up the result, study 006, and switching backtests to measured costs.

## 2026-12-18 — Study 019: weekly strength and low volatility on a wider set of coins: FAIL
- Protocol and the fixed list of 794 pairs committed before code or prices (0da75fe), from the AI draft, owner: "Approve as
  written". Runner, downloader, tests and Amendment 1 (data checks, after a pre-run audit) committed before the download (797fc74).
  Amendment 2 (625213b): an exactly repeated archive row counts once (2 files). Data check committed (8f2d1f0). Run once.
- New: `cit/archive.py` (daily candles from Binance's public archive, checksums verified, no key) and `feeds.public_get_file`, limited to
  those files. `public_get` is unchanged. Nothing in the paper loop uses either.
- 334 weekly decisions (2020-07-06 → 2026-11-23), 569 pairs including 190 that stopped trading, 30 qualifying coins each week.
- **H1 (6 strongest over 21 days) FAILS:** −0.09 %/week beyond the market (t −0.23), −98 % after costs. It worked only up to May 2022,
  the years the published studies cover.
- **H2 (6 steadiest over 180 days) FAILS:** +0.46 %/week beyond the market (t 1.84, p 0.033 against 0.025), positive in all three
  blocks, but −32 % after costs (the basket: −88 %). Mostly LTC and TRX, and gone without its 10 best weeks.
- Recomputed from the files with an implementation written separately from the protocol's text: identical.
- No strategy in this project has a net edge that has held up. Nothing changed in the paper loop, config, GUARDIAN or study 016.
  Details: `reports/study_019_results.md`.

## 2026-12-18 — Study 018: Wikipedia attention and next-week returns: FAIL
- Protocol committed before code or data (0a063cd), from the AI draft, owner: "Approve as written". Runner, page-view fetcher
  and 24 synthetic tests committed before the download (8e937f7). Run once.
- New: `cit/pageviews.py` (daily views of English Wikipedia articles, no key). The public GET allowlist gains one Wikimedia path
  pattern; every other path stays refused. Loaded by the paper loop only at its next restart; nothing there uses it.
- 210 weekly decisions (2022-06-27 → 2026-11-30, `history_2y`'s used test split left out), 5 coins.
- **H1 (Bitcoin timing) FAILS:** +0.02 % per standard deviation of attention (t 0.05). The published +1.84 % is ruled out
  (z −4.59). The on/off rule's +0.17 %/week gain is within luck (83rd percentile) and gone without its 5 best weeks.
- **H2 (2 of 5 coins with the highest attention) FAILS:** −0.01 %/week gross (t −0.05), −0.22 %/week net.
- Recomputed from the raw files by separate code (`reports/study_018/independent_check.py`): identical.
- No strategy in this project has a net edge that has held up. Nothing changed in the paper loop, config, GUARDIAN or study 016.
  Details: `reports/study_018_results.md`.

## 2026-12-17 — Study 017: H1 on a second period (2024–2026): NOT REPLICATED
- Protocol committed before code or data (25ba818), from the AI draft, owner: "Approve as written". Runner and 21 synthetic
  tests committed before the funding download (29724bf). Run once.
- 94 weekly decisions (2024-09-23 → 2026-04-20 and 2026-09-21 → 2026-11-30); `history_2y`'s used test split left out.
- **H1 fails every criterion:** −0.20 %/week gross against the basket (t −0.60), −0.43 %/week net, negative in all 3
  blocks, z −3.30 against study 015's +0.91 %. H2 (own-norm funding) and H3 (4 coins, buffer) get no verdict and did not
  beat the basket after costs either (−0.30 % and −0.03 % a week net).
- Recomputed from the raw files by separate code (`reports/study_017/independent_check.py`): identical.
- Study 015's pass was probably luck, or an effect that has gone. No strategy in this project has a net edge that has held
  up in a second period. Nothing changed in the paper loop, config, GUARDIAN or study 016's rules.
- Owner's call: whether to start study 016's paper book anyway (needed before 2027-01-04). Details:
  `reports/study_017_results.md`.

## 2026-12-15 — Study 016: forward paper test of H1 (protocol, book and runner)
- Protocol `reports/study_016_protocol.md` committed before any code (6fca770), from the AI draft, owner: "Commit as
  written". Weeks from Monday 2027-01-04; looks at 26 weeks (from 2027-07-06) and 52 weeks (from 2028-01-04) with
  fixed retirement rules; the primary measure is unit-level on downloaded data, so a GUARDIAN halt cannot freeze it.
- New PAPER book `funding_pair` (`cit/live/funding_pair.py`): study 015's `f7_at`/`pick` on funding downloaded at
  each Monday through `public_get`; keeps a coin that stays, sells one that drops out, buys the new one; every entry
  through `Guardian.check`; own sim, GUARDIAN and ledger; errors never stop the main tick. Positions are restored by
  timestamp, so holds longer than the 60-day candle window survive restarts.
- `[funding_pair] enabled` (code default false, TOML false) is outside `Config.hash()`; today's hash is unchanged
  (50df8a0e8627 under old and new code). Runner `cit/study016.py` (`status`, `run --look 1|2`, date-gated, once).
- 20 synthetic tests (`tests/test_study016.py`), including: the main ledger is byte-identical with the book on.
- Not yet on: switching it on needs `enabled = true` and a restart of the paper loop and the API (owner's call).

## 2026-12-15 — Study 015: weekly funding and slow-trend signals on unseen 2020–2024 data
- Protocol committed before code or data (333a2a8). Runner and 14 synthetic tests committed before data (7e12bc9).
  New: `cit/funding.py` (funding history via `public_get`); `/fapi/v1/fundingRate` added to the public allowlist.
- Data: `history_2020` spot (420,768 bars, 287 missing per asset), funding from 2019-12-01; 193 weekly decisions.
- **H1 PASSES all pre-registered criteria** (first in this project): holding the 2 lowest-funding coins beat the basket
  by +0.91 %/week gross (t 2.83, p 0.0024), +0.50 %/week net of 26 bp round trips, positive in all 4 years, 96.5th
  percentile vs random pairs. H2, H3, H4 fail.
- Caveats (post-hoc, labelled): BNB is in the pair 153/193 weeks; the funding-chosen second coin adds little
  (t 0.60); the edge falls to 0.15 %/week without its 10 best weeks. GUARDIAN's 15 % drawdown halt stopped all four
  backtests (H1 on 2022-05-16). Nothing changed in the paper loop, config or GUARDIAN.
- Next (owner): a forward paper protocol (≥ 26 weeks) before H1 may replace `memory_match`. 26 weeks can catch a
  failure but cannot confirm an edge this size. Details: `reports/study_015_results.md`.

## 2026-12-15 — Public site: hydration error and stale-cache chunk errors fixed
- React error #418 on the public site: event times were formatted with the build PC's locale and time zone
  ("9:30:14 a.m.", Toronto), so a visitor's browser rendered different text. In the snapshot, times are now
  UTC ("14:30:14Z") and numbers use a fixed locale; the local dashboard still shows local time.
- Publishing deleted the previous build's script files while browsers may cache the old HTML for 10 minutes,
  so a reload just after a publish failed (ChunkLoadError, 404). gh-pages now keeps earlier script files
  (content-hashed, no clashes), and `cit.pages_sync` carries the previous publish's `_next/static` forward.
- Deployed as gh-pages `dbdb469` + `9e96f46` (snapshot 2026-12-15 02:52 UTC). All 11 live pages load with no
  console errors. Trading logic, GUARDIAN, the paper loop and studies untouched.

## 2026-12-14 — Public site pre-rendered with snapshot data (all 11 sections)
- ChatGPT still saw "API offline / 0 events": the main URL's HTML held only the pre-load state.
  Snapshot builds now pre-render every section from the export (one URL per section) and revalidate
  the JSON (10-minute browser cache had shown an older timestamp).
- Deployed as gh-pages `ab004be` (snapshot 13:55 UTC). Verified without JavaScript on all 11 URLs, by an
  independent external fetch, and in a browser (github.io requests only, no console errors). The local
  dashboard is unchanged. Details: `PUBLIC_SNAPSHOT_REPORT.md`.

## 2026-12-14 — Automatic public snapshot sync (option A)
- `backend/cit/pages_sync.py` and the scheduled task "CIT public snapshot sync": every 3 h, on mains power
  only, rebuild the snapshot (isolated build, GET-only export, review pages, privacy scan) and publish it
  to `gh-pages` as one fresh commit. Any failed check publishes nothing and is logged.
- Token: fine-grained, this repository only, in Windows Credential Manager (`set-token`); classic tokens
  refused. Waiting for the owner to store it; until then each run logs "no token stored".
- Dry run OK (93 data files, 2026-12-14 04:38 UTC). 9 new tests (push tested against a local bare
  repository); full suite 247 passed. Trading logic, GUARDIAN, the paper loop and studies untouched.

## 2026-12-14 — Public snapshot readable without JavaScript
- **Cause:** external readers that do not run JavaScript (e.g. ChatGPT's fetcher) saw only the
  dashboard's empty pre-load state ("API offline", "no dataset"). The export itself was complete
  (94 JSON files, all served).
- **Fix:** `frontend/scripts/build_review.py` renders the snapshot JSON as plain-HTML review pages,
  one per tab (`/review/`). A snapshot-only `<noscript>` notice links them. Snapshot-only labels now
  say "static snapshot" and "frozen at snapshot time" instead of "online" / "live". Layout and the
  local dashboard are unchanged.
- **Found and fixed:** `next build` writes into `frontend/.next` even with the snapshot distDir, which
  broke the running dev server (chunk 404s). The dev server was restarted. The new
  `frontend/scripts/build_snapshot.py` builds in a temporary copy, exports, builds review pages and
  privacy-scans; verified to leave `.next` untouched.
- **Published:** snapshot 2026-12-14 03:06 UTC. Report with sync and hosting options:
  `PUBLIC_SNAPSHOT_REPORT.md` (automatic sync and hosting not implemented; need owner approval).

## 2026-12-13 — Study 014 audit and Amendment 2
- **Audit:** `reports/agents/ai/2026-12-13_audit-protocol_study014.md` (self-check by the same session
  that wrote the protocol). No FAIL; CONCERNs on power (V1 near-certain from asset levels, V2 bar low)
  and on the replay's config not being saved.
- **Amendment 2 (before any range data exist), reporting only:** replay config, hash and active
  cost/veto settings saved; exposure-matched P&L variance ratio with a day-bootstrap interval; V1/V2
  recomputed with RV floored at each asset's 1st percentile. Tests and decision unchanged.
- **Tests:** `tests/test_study014.py` now 13.

## 2026-12-13 — Study 014 runner and Amendment 1
- **Runner:** `backend/cit/study014.py` implements the protocol: V1/V2 (variance of log position risk,
  pooled and within asset), Holm, economic bars, tail guardrail T, day- and week-block bootstrap
  (2,000 draws, seed 14), placebo, per-asset slopes and clip shares, DATA-LIMITED label. Refuses to
  run before 2027-03-15, before study 013's summary exists, or a second time.
- **Amendment 1 (before any range data exist):** the paper strategy `memory_match` cannot be replayed
  with a 2-day warm-up, so the descriptive replay uses 20 seeds of random long entries through the
  real `PortfolioSim`, fixed vs vol-targeted sizing. Tests and decision unchanged.
- **Tests:** `tests/test_study014.py` (12, synthetic only): σ equals `realized_vol_bps` (with gaps),
  causality, outcomes and statistics by hand, a planted persistent-volatility effect passes, a useless
  forecast does not, range and run guards. Full suite 237 passed.

## 2026-12-13 — Study 014 pre-registered (volatility-targeted sizing)
- **Protocol:** `reports/study_014_protocol.md`, committed before any evaluation data exist.
- **Question:** does `sizing = "vol_target"` make each position's realised risk steadier than fixed
  10% sizing? A risk-control claim, not an edge claim (studies 008/010 found no edge).
- **Design:** strategy-free long entries every H bars (H = 6 primary), no stops or portfolio.
  V1 pooled and V2 within-asset reduction in Var(ln position risk), Holm, economic bars 15% / 5%,
  exposure-matched 99% tail-loss guardrail, day-block bootstrap, permutation placebo.
- **Data:** new forward range 2026-12-14 → 2027-03-14 (dataset `forward_2027q1v`). `history_2y` and
  `forward_2026q4` are excluded because studies 009/011 already related future to trailing
  volatility there. Fetch and run no earlier than 2027-03-15, and only after study 013 has run.
- **Not done yet:** runner `cit/study014.py` and its synthetic-data tests. Sizing stays fixed.

## 2026-12-13 — Volatility-targeted sizing (built, switched off)
- **What:** `[execution] sizing = "vol_target"` sizes each new position as
  `position_fraction × equity × clip(vol_target_bps / σ, 0.5, 2.0)`, capped at
  `risk.max_position_fraction`. σ = std of the asset's 5m log returns over the last 288 closes up
  to the decision bar. With under 80% of that window available there is no trade (decision reason
  `vol_unavailable`, source `SIZING`), never a guessed size. GUARDIAN still checks every sized order.
- **Default:** `sizing = "fixed"` reproduces the old 10% exactly; the TOML only has a commented
  example, so the running paper loop and API are unaffected and were not restarted. Saved runs
  replay unchanged. Paper strategies cannot switch it on (execution settings never carry over).
- **Target:** 15 bp = cross-asset median of daily-window 5m std on `history_80d`'s dev split
  (BTC/BNB ≈ 10.5, ADA ≈ 24). Descriptive only; no return or P&L was computed.
- **Not validated.** Switching it on is a strategy change: it needs a pre-registered study
  (dev/validation, test sealed) and the owner's decision.
- **Tests:** `tests/test_vol_sizing.py` (11), including a causality test. Full suite 225 passed.

## 2026-12-13 — Feed retry with backoff
- **Why:** about 13 "connection aborted" errors a day; each lost that fetch until the next cycle.
- **What:** `cit/live/feeds.public_get` retries transient faults twice with fixed delays
  (0.5 s, 1.5 s): dropped or refused connections, HTTP 5xx, and 429 with Retry-After ≤ 5 s.
  Timeouts (already waited 10 s), 418 bans and other 4xx are never retried. The allowlist check
  still runs before any request. `order_book` takes its timestamp at the successful attempt, so
  a retry never back-dates a book snapshot (studies 005/006 data unchanged in meaning;
  `COLLECTOR_VERSION` unchanged).
- **Settings:** module constants `RETRY_DELAYS_S`, `MAX_RETRY_AFTER_S` (network plumbing, not a
  trading parameter; no TOML key, so no config-restart trap).
- **Tests:** `tests/test_feed_retry.py` (9). Full suite 214 passed.
- **Deployed:** paper loop restarted 2026-12-13 ~14:30 UTC (about 10 s gap); same strategy and
  ledger; first round fetched 8/8 books and derivatives with no errors. The API does not use the
  feed module and was not restarted.

## 2026-12-13 — Overview legend fix
- The "Latest backtest equity" legend said "MEMORY strategy" for every run; it now shows the run's
  strategy (from the run's headline). Display only; snapshot on GitHub Pages rebuilt.

## 2026-12-12 — Read-only dashboard snapshot on GitHub Pages
- **Live at:** <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/> (data as of 2026-12-12 20:53 UTC).
- **How:** a snapshot build mode (`NEXT_PUBLIC_CIT_SNAPSHOT=1`) in `frontend/lib/api.ts` reads
  exported JSON instead of the API and refuses every write. `frontend/scripts/export_snapshot.py`
  exports the dashboard's GET calls from the local API. Steps in `EXTERNAL_AUDIT.md` §1.
- **Unchanged:** the normal dashboard (no visual change without the variable), trading, risk,
  studies. The only snapshot-only addition is an amber "read-only snapshot" header badge.
- **Checked:** all 11 tabs load with no failed requests; emergency stop and save-limits are refused
  with no request sent; no local paths or personal data in the export; `tsc` clean.

## 2026-12-12 — External audit package (for an independent review)
- **What:** `EXTERNAL_AUDIT.md` plus `reports/external_audit/`.
  - Screenshots of all 11 dashboard tabs.
  - Exports: paper decisions, RADAR scan, agent findings, the event log, and every backtest
    trade with MFE/MAE computed from the stored candles.
  - Metrics per run and split; the full pytest output (205 passed).
- **Read-only:** no trading, risk or config code changed. Test splits stay sealed; studies
  005/006/013 untouched (no interim statistics).
- **Findings:**
  - Paper: 0 trades in 2.5 days; all 1,262 candidates `edge_below_costs`, best 3.8 bp vs 26 bp.
  - Backtests: −$8,297 net over 2,776 trades. Costs were $6,724 and gross −$1,572.
  - Short-horizon trades reach about +30–47 bp MFE and close on time with near-zero capture.
- **Not done:** a public live demo. The API has unauthenticated control endpoints. A static
  GitHub Pages snapshot is recommended, pending the owner's approval.
- **Repository:** published to GitHub (public), with commit emails replaced by the owner's
  no-reply address.

## 2026-12-11 — Study 013 Amendment 1 (after a second protocol audit)
- **Why:** an owner-approved second audit of the runner
  (`reports/agents/ai/2026-12-11_audit-protocol_study013-runner.md`) found three gaps.
- **When:** committed on day 1 of the range. No statistic on the range existed, and `forward_2027q1`
  had not been fetched.
- **Unchanged:** the rule R, D, the outcomes, U1/U2/G, Holm and the economic sizes.
- **What changed:**
  - **Flow fingerprint.** `Panel.fingerprint()` leaves taker volume out, and D is built from it.
    The run now also records a hash of `quote_volume` and `taker_buy_quote`.
  - **DATA-LIMITED label.** One missing candle makes D undefined for about 31 days for that asset.
    Undefined-D bars are now reported per asset. If more than 10% of evaluation asset-bars lack D,
    the result is labelled DATA-LIMITED, which blocks eligibility like UNDERPOWERED. Gaps are
    not patched.
  - **Power count.** UNDERPOWERED now counts asset-days with at least 1 hour of D = 1, threshold
    still 20. The old pooled any-bar day count would almost always reach 20; it is still reported.
  - **Robustness.** U1 and U2 are refitted with week-clustered standard errors, descriptive only.
    The report flags it if they disagree with a pass.
  - **Per-asset figures.** Each asset's row adds mean MAE, HIT rate and mean RET.
- **Tests:** 4 new study 013 tests; full suite 205 passed.

## 2026-12-11 — Paper-loop watchdog (auto-restart of data collection)
- **What it is:** `cit/watchdog.py`, plus the Windows scheduled task "CIT paper-loop watchdog".
  - It runs at logon, on wake from sleep and every 10 minutes.
  - It is limited to the owner's account, with no stored password and no admin rights.
- **Restart rule:** it restarts the loop only if all of these hold:
  - the last state was "running", which a crash or reboot leaves behind;
  - the heartbeat is more than 3 minutes old;
  - no `-m cit.live` process exists. Two loops would duplicate study snapshots, and if the process
    list cannot be read it never starts one.
  - A deliberate Stop writes "stopped" and is respected.
- **Start method:** it starts the loop through WMI, exactly as the dashboard does.
  - The first version launched it as a plain child process. Under Task Scheduler that failed, because
    the task's job object refused the break-away flag.
  - A simulated crash (hard-killing the loop) exposed this. Collection was down for about 4.5
    minutes until it was restarted from the dashboard.
  - The WMI launch was then proven under a temporary task: the launched process outlived its task.
- **Not covered:** a PC that is asleep or off collects nothing. That still needs power, see the
  battery warning.
- **Tests:** 5 new tests.

## 2026-12-11 — Erratum: the 6 bp maker upper bound was too optimistic
- **Fee check:** before designing a maker-execution study, Binance's live fee schedule was checked.
  A regular (VIP 0) account pays 0.100% maker and 0.100% taker (0.075% with BNB).
- **Consequence:** the "maker upper bound" of 6 bp per round trip in studies 002–004, 007 and 008
  needed VIP 6 or higher (≥ $400M per month). At this account size a maker round trip is ≥ 15–20 bp
  in fees.
- **Verdicts:** none change, because every study failed at the taker cost and its effects were far
  below 6 bp.
- **Details:** `reports/2026-12-11_erratum_maker_fees.md`.
- **Decision:** the owner dropped the proposed maker-execution study. Nothing was built or recorded,
  and the roadmap notes it.

## 2026-12-11 — Study 013 runner; data-collection outage on battery
- **Study 013 runner (`cit/study013.py`):** implements the committed protocol exactly.
  - It reuses GUARDIAN's own `toxicity_pct_288`, so D is the rule's own flag.
  - It refuses to run before 2027-03-12 and refuses a second run.
- **7 tests, synthetic data only:**
  - outcomes by hand, including gaps;
  - causality both ways;
  - a planted effect is found and pure noise is not;
  - the UNDERPOWERED label blocks eligibility;
  - the guardrail needs both size and significance;
  - the range constants match the protocol.
- **Outage:**
  - The laptop was on battery from 16:08 UTC, hit critical battery at 17:14 and was forced to
    sleep until 18:14. The loop's keep-awake cannot prevent this.
  - Collection gap: 61 minutes in the study 005/006 snapshots, the same for all 8 assets.
  - This invalidates nothing. The window rule needs ≥ 10,080 of about 20,160 possible snapshots;
    the gap only delays reaching that count.
  - DATA WATCH now WARNs when the PC is on battery, and ALERTs below 20%.

## 2026-12-11 — Study 013 pre-registered (roadmap: GUARDIAN high_toxicity veto)
- **Protocol:** `reports/study_013_protocol.md`, committed before any evaluation data exist.
  - Range: 2026-12-11 → 2027-03-11. Fetch and run from 2027-03-12.
- **Design**, fixing study 012's failure:
  - Per-entry outcomes from prices only: maximum adverse excursion, would-be stop-out and return
    over the hold.
  - No stops, no portfolio, no drawdown halt.
  - Comparison: D=1 vs D=0 within asset, day-clustered.
- **Audited with `/audit-protocol` before committing**, and three fixes applied:
  - the return guardrail is now inferential (as a point estimate it would have failed by noise);
  - an UNDERPOWERED label applies below 20 D=1 days;
  - per-asset and log-scale descriptives were added.
- **Runner:** not written yet; it can be written any time before 2027-03-12.
- **Agents:** STUDY CALENDAR now tracks study 013.

## 2026-12-11 — Measured per-asset costs: mechanism ready (roadmap: use measured costs in backtests)
- **Status:** every open roadmap item waits on data, so this one was built ahead of its data, as
  the study 005 protocol prescribes: a config option, default off.
- **Setting:** `[execution] cost_model = "measured"`.
  - It copies study 005's adopted per-asset costs (spread + slippage per side) into the config.
  - Validation rejects a missing asset or a cost below the 3 bp assumption.
  - It refuses to load before study 005 reports (`python -m cit.costs show` explains why).
- **Where it applies:**
  - It changes the simulator (backtest and paper) and the buy-and-hold baseline.
  - Strategy entry hurdles stay on the assumed cost; this is documented in ARCHITECTURE.
- **Default unchanged:**
  - The key is not active in the TOML (comment only), so the running paper loop needed no restart.
  - Config hashes are unchanged.
  - Saved runs 42370612531e, da4fe76dd0a6 and a3a1659bb710 replay identically.
- **To finish after 2026-12-25:** run study 005 `analyze`, check `python -m cit.costs show`, set
  `cost_model = "measured"`, restart the loop and the API, then tick the roadmap item.

## 2026-12-11 — Studies 005/006: Amendment 1 (safeguards; no rule changes)
- **Why:** the owner approved the AI protocol audits in `reports/agents/ai/`. The amendment was
  committed on day 1 of the window, before any study 005/006 statistic existed.
- **Unchanged:** thresholds, window, grid, splits, verdicts and S1–S3.
- **Both studies:**
  - `analyze` runs once only.
  - Input data are fingerprinted (SHA-256).
- **Study 005:**
  - Each H2 row also reports the absolute difference, the number of high-vol days and
    `decision_relevant`.
  - Exploratory day-block bootstrap 90 % intervals, seed 5.
  - The results will disclose that live costs were visible on the dashboard.
- **Study 006:**
  - It refuses to run until study 005 has reported, so the S2 hurdle no longer depends on the
    order of analysis.
  - The sealed test's pass rule and its consequence are pre-registered.
  - S2 is stated in advance as expected to fail (S1 is the question).
  - Exploratory day-clustered t and raw mean / hurdle.
- **Tests:** 7 new tests on synthetic data; no real-data statistic computed.

## 2026-12-11 — Research agents (roadmap: specialised research agents)
- **Owner's choice:** free options only, rule-based + Claude Code. No paid API and no local model
  (16 GB RAM with integrated graphics is too weak for a useful local model).
- **Rule-based (`cit/agents.py`):** DATA WATCH, STUDY CALENDAR, PAPER DIGEST, RISK WATCH and
  RESEARCH LEDGER.
  - Run by the paper loop every 15 min, in the new Agents tab, by `GET /api/agents` and by
    `python -m cit.agents run|digest`.
  - 7 tests on temp fixtures.
- **Claude Code skills:** `review-study`, `propose-study`, `audit-protocol` and `research-review`
  under `.claude/skills/`, with shared hard limits in `_rules.md`. Drafts go to
  `reports/agents/ai/`, labelled as AI-written.
- **Incident found while building DATA WATCH:**
  - Adding `risk.toxicity_veto` to the TOML (study 012) made the running loop, on old code, reject
    the config.
  - Paper ticks and RADAR failed from 13:55 to 15:54 UTC. Order-book and derivatives snapshots
    (studies 005/006) were unaffected.
  - Fixed by restarting; the same happened briefly with `agents_every_minutes` and was restarted
    at once.
  - CLAUDE.md now has the restart rule, and DATA WATCH raises an ALERT for it.
- **Tests:** 174 passed; dashboard type-checks.

## 2026-12-11 — Study 012 run: GUARDIAN high-toxicity veto FAILS; the test was uninformative
- **Code (c14e8e2):**
  - `risk.toxicity_veto` added to GUARDIAN, default off.
  - 6 tests: default changes nothing, causality, placebo matching, expected shortfall.
  - Saved runs 42370612531e, da4fe76dd0a6 and a3a1659bb710 reproduce identically.
- **Test split unsealed once** (`history_2y`, 2026-05-28 → 09-19; recorded in
  `runs/test_seal.json`).
- **Verdict FAIL:**
  - ES5 was identical in every arm (−251.93 bp at 4 h, −138.91 bp at 1 h).
  - Mean trade return: R −3.2 bp vs the placebo at the 4-hour hold, which fails the guardrail.
- **My design error:**
  - Stop-losses cap each loss at stop + costs, and more than 5% of trades stop out, so the worst
    5% are identical stop-outs in every arm.
  - Every seed also hit the 15% drawdown halt after about 32 of 115 days.
- **Outcome:** the rule stays off. The `history_2y` test split is now used. A redesign needs a
  stop-free measure, per-entry outcomes and forward data (see `reports/study_012_results.md`).
- **Tests:** 167 passed.

### Earlier the same day — Study 012 pre-registered
- **Proposal:** `reports/study_012_protocol.md`. Rule R: veto new entries while
  `pct_288 >= 0.90`, behind `risk.toxicity_veto`, which defaults to false.
- **Test design:**
  - Strategy-free: random long entries, 100 seeds, holds of 4 h (primary) and 1 h.
  - R is compared with a placebo that removes the same number of entries at random.
  - Primary measure: the 5% expected shortfall of trade returns, with a day-block bootstrap.
    Guardrail: mean trade return not worse by more than 2 bp.
- **Data:** uses `history_2y`'s sealed test split once (2026-05-28 → 09-19). No code written and
  nothing run yet.

## 2026-12-11 — Study 011: toxicity confirmed on unseen data (ORDER FLOW follow-up)
- **Setup:**
  - The protocol was committed before the data was downloaded (f5630e5).
  - New dataset `forward_2026q4`: 8 assets × 32,832 bars, fingerprint `0872782ea8c7e32b`.
    Evaluation covers 2026-09-20 → 12-10; no study had used these bars.
  - The runner (69ca21c) reuses study 009's code unchanged; a test proves identical estimates.
- **Result: F1 PASS, F2 PASS (Holm).**
  - After a day of trading more one-sided than 90% of the previous 30 days, volatility was
    +7.7% above the controls over the next hour (t 4.49) and +16.1% over the next 4 hours (t 5.59).
  - All 8 assets were positive, and every 1-day-toxicity cell had t > 3.5.
  - The effect is stable against study 009's development and validation periods.
- **Scope:** a volatility forecast, not direction or profit. GUARDIAN is unchanged; using it needs a
  separate pre-registered proposal. `history_2y`'s test split stays sealed.
- **Tests:** 161 passed.

## 2026-12-11 — Study 010: walk-forward optimisation (roadmap: automated optimisation)
- **Setup:**
  - `cit/wfo.py` re-picks a configuration every 30 days from the prior 90 days (or holds cash) and
    trades it on the unseen month. Tests: fold geometry, allowlist, no look-ahead, cash rule.
  - Protocol, engine and runner were committed before the real-data run (e08e8a5, 20fbd7b).
- **Result: FAIL.**
  - 48 MOMENTUM configurations, 12 months (2025-04-07 → 2026-04-02): −$1,294.12 out of sample.
  - That is the 1.8th percentile of random selection (mean −$190, 95th percentile +$374).
    Buy-and-hold lost $746; the fixed default never traded.
  - The train/test rank correlation was −0.01: the optimiser chased recent luck in trends and lost
    $888 in the October 2025 turn. Test sealed.
- **Tests:** 158 passed.

## 2026-12-10 — Study 009: trade-flow toxicity (ORDER FLOW)
- **Setup:** protocol aa264c2, code fa13ed6, results `reports/study_009_results.md`.
- **Part A failed:** 4-hour VPIN adds nothing beyond recent volatility and volume (t −0.14).
- **Selected on dev:** 1-day toxicity in the top 10% predicts next-hour volatility. Validation
  t 4.92 (S1 pass), but +8.2% extra volatility against the 10% bar (S2 fail). Test sealed;
  GUARDIAN unchanged.
- **Exploratory:** dev and validation t correlate at 0.95 across 27 configurations. Every 1-day
  toxicity configuration is significant, reaching +24–41% extra volatility over the next day. This
  is the most consistent structure found so far.
- **Follow-up proposed:** one configuration fixed in advance, tested on new data (the paper loop now
  stores live candles with taker volume).

## 2026-12-10 — Embedded storage (SQLite, no servers)
- **Owner's choice:** an embedded database instead of PostgreSQL/Timescale + Redis.
- **Engine:** SQLite in WAL mode rather than DuckDB, because DuckDB cannot be written by the paper
  loop while the API reads it from another process.
- **Event log** (`state/cit.db`): fixes the API never seeing paper-loop events after its own start.
  The old JSONL log was imported once.
- **`data/live/market.db`:** an indexed mirror of the JSONL recordings, verified equal on the real
  recordings (7.7k order-book, 7.7k derivatives and 232 RADAR rows). Last-hour queries are 3–6×
  faster. It also holds completed live candles. The JSONL files stay the source of truth for
  studies 005/006.
- **Tests:** 149 passed (+5 storage, +5 toxicity tests are in the study 009 commit).

## 2026-12-10 — Study 008: longer horizons and strategy comparison
- **Setup:** protocol e240915, code 8f1fdb5, results `reports/study_008_results.md`.
- **No edge at 8 h – 3 days:**
  - Part A: 1-day relative reversal t 0.37; 7-day relative momentum t −0.78.
  - Selected on dev: 1-day trend reversal. Validation block t 0.87 (S1 fail); S3 net −$268.90
    (fail). Test sealed.
  - Dev/val t correlation across the 120 configurations: −0.10.
- **Part C (fixed comparison on 2 years):**
  - MEMORY and the default MOMENTUM engine never trade; their cost checks refuse every opportunity.
  - momentum_30m loses about $1,500 per split, with costs 6–8× the gross.
  - None beats holding cash. Buy-and-hold lost more in this falling period.

## 2026-12-10 — OR conditions and rule-based exits

### Completed
- **Language:** entries and exits are OR-lists of AND-groups (`any_of`, `exit_any_of`). Old specs
  (`conditions`) load unchanged as one group.
- **Parser:** "buy when A and B or C, sell when D" → entry (A AND B) OR C, exit D. An "or" or
  "sell when" with nothing after it blocks saving. "or"/"sell when" are no longer refused.
- **Exit timing:** decided at a bar's close, filled at the next open (reason `RULE`), before that
  bar's stop/target. Stop, target and maximum hold still apply. Same simulator in backtest and paper.
  Pending exits survive a paper restart.
- **Cost filter:** each earlier signal is measured to its own exit and counted once that exit is
  known. Without an exit rule it equals the old estimate exactly.
- **Reproduction:** saved runs `…e381da4bb626` (MEMORY) and `…a3a1659bb710` (rule) re-run to
  identical dev and val P&L.
- **Tests:** 139 passed (+5):
  - OR is the union of its groups; old specs still load;
  - rule exits fill at the next open after the first exit signal, within the hold;
  - the exit-aware estimate is causal and matches the old estimate without exits;
  - parser OR / sell-when, and blocking of dangling clauses;
  - paper trades with OR entries and rule exits equal the backtest bar for bar, across a restart.
- **Real-data check:** saved "dip or oversold, sell on rebound" from the dashboard: BUY when
  (30m return < −1.5% AND volume ≥ 2×) OR RSI(14) < 20; SELL when RSI(14) > 55; ETH, SOL; max hold
  1 h; stop 1%. Run `20261210-200735-964dffa9497a`: 0 trades on dev and val; the cost filter
  rejected every signal (dev: 102 edge below costs, 79 warm-up; val: 153 edge below costs).
  - Dev-only diagnostics with the cost filter off (not a selection, val untouched by them):
    81 trades, net −$350.48 (gross −$143.85, costs $206.64). The RSI > 55 exit never fired; RSI
    peaked at 53.9 while positions were open. With RSI > 45 instead: 10 RULE exits, net −$343.84.

## 2026-12-10 — Rule strategies in the paper loop

### Completed
- **Choosing a strategy:** the Paper tab lists the configured default and every saved strategy. The
  choice applies when the loop starts, and the API refuses a switch while the loop runs (HTTP 409,
  verified).
- **What a saved strategy may change in paper:** only its signal settings. Fees, spread, slippage,
  sizing, risk limits and data always come from the configuration and the Risk tab. A strategy saved
  from a zero-fee backtest still pays 10 bp in paper.
- **Assets:** a rule trades only its assets, and its expected return pools the same assets as its
  backtest. Data collection (studies 005 and 006) and RADAR keep all 8 assets, and RADAR still gets
  MEMORY.
- **Separate ledgers:** a strategy switch archives the old ledger to `state/paper/archive/`.
- **Tie-break fix:** equal-score candidates were ordered differently in paper and backtest; both now
  use a stable sort. Saved runs `…e381da4bb626` and `…da4fe76dd0a6` re-run to identical dev and val P&L.
- **Verified live:**
  - The loop restarted on the new code and resumed the existing memory_match ledger: same start, all
    331 decisions, no archive.
  - A one-off tick of the saved rule "dip with volume" ran on live public candles in a temporary
    folder: newest bar 0.7 min old, ETH and SOL only, 10 bp fees. The rule fired on 204 asset-bars in
    30 days, not at the current bar.
- **Tests:** 134 passed (+4):
  - paper rule trades equal the backtest bar for bar (asset subset included);
  - a strategy switch archives the ledger, and old ledgers resume;
  - saved strategies cannot change costs, risk or data in paper;
  - a MEMORY-based rule runs in paper.

## 2026-12-10 — STRATEGY LAB: natural-language rule strategies (OPERATIONAL)

### Completed
- **`cit/rules.py`:** a long-only rule language over causal features:
  - N-minute return, RSI(n), trend z, volume and volatility vs normal;
  - breakout above the prior N-bar high, taker-flow z, hour of day;
  - MEMORY MATCH up, and MEMORY calibrated E[r].

  **Cost filter:** a signal trades only if the walk-forward mean return of earlier signals of the same
  rule beats costs. The filter can be switched off explicitly; costs are always charged.
- **`cit/nl.py`:** a deterministic English parser with no LLM and no network. It covers:
  - assets; rises and drops over a window; RSI, oversold and overbought;
  - volume and volatility levels; trend; breakouts; buyer pressure; MEMORY; hours and sessions;
  - hold time, stop loss and take profit; the cost filter.

  It shows each phrase's meaning and any assumed default, for example "volume spikes" → ≥ 2× normal.
  Unknown words block saving, because nothing is guessed. It refuses leverage, shorting, real money,
  position sizing, risk or GUARDIAN changes, and OR.
- **Pipeline:** new strategy `rules`. MEMORY is computed only when needed; the embargo covers the rule
  lookback plus the hold. `strategy.name` is now validated, and existing config hashes are unchanged.
- **API:** `POST /api/strategies/natural-language` interprets text; `.../save` re-parses on the
  server and saves only clean interpretations.
- **Strategy Lab UI:** interpret → review → save → one-click backtest, with dev and val results,
  costs and the random-timing comparison.
- **Verified in the browser:**
  - "…using 5x leverage" was refused, and saving was blocked.
  - Without the leverage clause, "Buy SOL and ETH when the price drops more than 1.5% in
    30 minutes and volume spikes, hold for 1 hour with a 1% stop loss" was saved and backtested
    (run `20261210-191431-a3a1659bb710`).
    - Dev: 11 trades, net −$94.19, gross −$65.80, beat 0% of random timing.
    - Val: 0 trades; the cost filter rejected all 113 signals.
- **Tests:** +22, covering:
  - causality of every feature;
  - RSI and breakout checked by hand;
  - the walk-forward estimate uses only known outcomes;
  - spec and config validation;
  - the hash is unchanged;
  - the pipeline is deterministic and keeps the test split sealed;
  - the parser: a full sentence, six refusals, no guessing, assumptions reported.

## 2026-12-10 — EVOLVE engine (OPERATIONAL); cycle 1: NO_CANDIDATE

### Completed
- **Protocol** `reports/evolve_protocol.md`, committed before any EVOLVE computation (5236e88). An
  arithmetic slip in its example z values was corrected openly in 8b137f5, before results; the formula
  was unchanged.
- **`cit/evolve.py`.**
  - **Performance analysis:** fixed-rule diagnosis of a run or the paper ledger — cost share, gross
    edge, per asset, exit and hour, timing vs random, and the rejection breakdown.
  - **Improvement cycles:**
    1. Registration: hash-locked and bound to the dataset. Only allowlisted strategy parameters may
       vary; risk, GUARDIAN, costs, leverage, shorting and data are refused.
    2. Dev search.
    3. One validation screen: an independent `run_pipeline` recomputation that must reproduce the
       dev numbers, with alpha spending across all cycles.
    4. Forward validation, using only bars that opened after the proposal was frozen.
  - **Deployment:** never automatic. A validated proposal is shown as a TOML snippet for a person
    to apply.
- **Cycle 1** (`20261210-190011-memory-exits`): 324 memory_match exit and threshold configurations,
  80-day dataset, dev only. Result: **NO_CANDIDATE**; validation untouched, no look spent.
  - Calibrated MEMORY never trades.
  - With raw E[r], all 135 configurations that traded lost; median gross P&L was 0.7% of costs.
  - See `reports/evolve_cycle1_results.md`.
- **API and dashboard:** `GET /api/evolve` and `GET /api/evolve/analyze/{run_id|paper}`. The new
  **Evolve** tab shows cycles, stages, gates, the look ledger, the next required z, the best traded
  configurations, and the analysis selector.
- **Tests:** +14 EVOLVE tests:
  - the allowlist refuses risk, cost, leverage and short changes, and looser hurdles;
  - alpha spending sums to 5%;
  - registration is tamper-evident and bound to its data;
  - search reproduces the independent pipeline exactly;
  - one look per cycle, with a stricter threshold for the next;
  - NO_CANDIDATE spends no look;
  - forward uses only post-proposal bars and looks once;
  - the analysis rules.

### Next
- Spend future cycles only on ideas with an independent reason to work, such as the order-book results
  of studies 005 and 006 after 2026-12-25. Every screen raises the bar for the next.

## 2026-12-10 — RADAR engine: live multi-asset scan (OPERATIONAL)

### Completed
- `engines/radar.py`. Each completed 5m bar, each asset is scored on data health, measured $1k
  execution cost (fresh order book, else the 3 bp assumption, labelled), market state (4 h trend z,
  volatility and volume expansion, taker-flow z, book imbalance, funding, basis), and MEMORY's
  calibrated expected return.
  - **Opportunity ranking:** edge after measured costs. Tradeable rows come first, and every row
    states why it is not tradeable.
  - **Activity ranking:** how unusual vs the asset's own history. Labelled descriptive, not a forecast.
- Runs inside the paper loop after each bar; read-only (cannot alter decisions or the ledger).
  Failures are caught so they never stop the loop. Every scan is appended to `data/live/radar/`.
- Dashboard: the Scanner tab is now **Radar**: live scan, opportunity and activity tables, flags
  (stale data, thin book, volatility spike, volume surge, extreme funding, wide basis). The stored
  historical scanner remains below as a fallback.
- Two flaws caught by tests and the first live run, both fixed:
  - an untradeable short outranked a tradeable long;
  - the max-of-4 percentile made every asset look ~80% "unusual". It is now max^k, so an
    ordinary bar scores ~0.5 (a test on noise confirms).
- First live scans: all 8 assets have measured costs (round trip 20–28 bp). Best edge after
  costs is −18 bp, a short that spot cannot take. Nothing is tradeable.
- Tests: **94 passed** (+7 RADAR: causality, read-only, measured vs assumed costs, tradeability
  rules, ranking, activity by hand and calibration on noise).

## 2026-12-10 — Study 007 (ORDER FLOW: taker flow) — no usable edge; test sealed

### Completed
- **Repository fix:** `.gitignore`'s `data/` also matched the source package `backend/cit/data`
  (store, sources, validate, synthetic), so those modules had never been committed and a fresh
  clone could not run. Rules anchored to the root; package committed (`dbcaef5`). Verified: a
  clean export of HEAD passes all 87 tests.
- Panel now carries Binance taker-buy quote volume (optional; data fingerprint unchanged).
  `engines/orderflow.py`: taker flow over 5/30/60 min, z-scored against the asset's previous 24 h.
- Protocol committed first (`256d005`); same 2-year panel and splits as study 004.
- Part A fails: following 1 h taker buying t = −2.16 (wrong sign); fading 5 min selling bursts
  t = −0.57. Part B selected "buy after heavy 30 min taker selling, hold 2 h" (dev t 1.31);
  validation t = −0.25. **S1–S3 fail; test sealed.** Dev↔val t correlation −0.07.
  Report: `reports/study_007_results.md`. Research tab shows study 007.
- Tests: **87 passed** (+7).

### Next priorities
1. ≥ 2026-12-25: studies 005 then 006 (the remaining open questions: costs, and book imbalance at
   minute horizons).

## 2026-12-10 — Study 006 (ORDER FLOW: book imbalance) pre-registered

### Completed
- Protocol `reports/study_006_protocol.md` committed (`319d69a`) about an hour into the v2 data
  stream, before any imbalance-vs-return statistic existed. It uses the same data window as study 005
  (earliest analysis 2026-12-25).
  - Part A: imbalance_10bp ≥ 0.5 long at 5 min, and daily Spearman(imbalance, 5-min excess),
    Holm-corrected.
  - Part B: 54 configs (depth × threshold × horizon × sign), dev-only selection, one validation
    look, test sealed.
  - S1 val t > 1.96; S2 raw mean > taker round trip (study 005 cost); S3 ≥ 6/8 assets positive.
- `cit/study006.py` + 8 tests (labels and gaps by hand, round grouping, causality under future
  perturbation, embargoed splits, selection blind to validation). An end-to-end synthetic check
  finds a planted ~1 bp/min effect (val t ≈ 10) and correctly finds nothing in noise.
- Registry: ORDER FLOW NOT_IMPLEMENTED → PARTIAL (data + pre-registered study; no strategy uses it).

### Next priorities
1. ≥ 2026-12-25: run study 005, then study 006 (006's cost hurdle uses 005's result).

## 2026-12-10 — Study 005 (LIQUIDITY) started

### Completed
- Found the v1 order-book snapshots unusable for cost measurement: 100 levels spanned only ~3 bp
  (BTC) / ~8.5 bp (ETH), so 10/25 bp depth was truncated (the dashboard showed those
  understated numbers), and no impact cost was recorded.
- Collector v2: 1,000 levels; per snapshot the cost of $1k/$10k/$100k market buys and sells vs
  mid (censored if the book cannot fill); unknown depth reported as unknown. Recording since
  2026-12-10 16:44 UTC; thinnest median book now spans 71.5 bp.
- Protocol `reports/study_005_protocol.md` committed (`b0bb30b`) before the first v2 snapshot:
  per-asset verdict for the backtest's 3 bp per-side assumption at $1k (ADEQUATE / BORDERLINE /
  OPTIMISTIC), cost at volatile moments (rx ≥ 1.5), and an adopted per-asset cost that can only
  be ≥ 3 bp. Window: ≥ 14 days and ≥ 10,080 snapshots per asset; earliest analysis
  2026-12-25, forced by 2027-01-08.
- `cit/study005.py` (status / analyze; analyze refuses before the window closes), 8 tests incl.
  hand-computed book walks, censoring, window rule, and causality of the volatility state.
  Tests: **71 passed**.
- Paper tab: measured $1k cost (median / p90) per asset next to the 3 bp assumption, and study
  progress. That table is live monitoring; the verdicts use only the full window.

- Keep-awake: the paper loop asks Windows not to idle-sleep while it runs
  (`SetThreadExecutionState`, `live.keep_awake = true`). No power setting is changed; it ends when
  the loop stops. Lid close or an explicit Sleep still sleeps.
- Fixed a crash: the loop's status write (`os.replace`) raised `PermissionError` when a reader
  had `runner.json` open, and that killed the loop. It now retries and skips a heartbeat
  rather than crash (+1 test). Collection lost ~5 min to this on 2026-12-10, around 16:55 UTC.
  Tests: **72 passed**.

### Next priorities
1. Keep the paper loop running (machine on and plugged in; gaps lower coverage).
2. 2026-12-25 or later: `python -m cit.study005 analyze`, write `reports/study_005_results.md`.
3. Then: optional measured per-asset cost model in backtests (default off).

## 2026-12-10 — Backtester speed-up

### Completed
- Profiling showed 98% of backtest time in GUARDIAN's stale-data check: `Panel.valid` rebuilt
  the whole T × A validity matrix (~8 ms on 2-year data) for every candidate just to read a
  6-bar window. Guardian now checks only that window (`_window_valid`).
- Study 004's 2-year backtest: **1,725 s → 10.5 s**; validation-split momentum_30m baseline
  545 s → 2.5 s. 80-day runs are now dominated by the MEMORY search (≈ 40 s).
- Verified identical outputs: rerun of the study 004 run matches its saved results, equity,
  decisions and trades exactly; A/B on the same code with and without the change is
  byte-identical for memory_match and momentum_30m runs that trade and run random baselines.
- Tests: **63 passed** (+1: window check equals `Panel.valid` on every window with random gaps;
  +1: replay config, below).
- Investigated why the 2026-12-09 memory_match run seemed not to reproduce: **no code drift.**
  Its saved config predates `memory.calibration`; rebuilding it by merging over today's TOML
  turned on walk-forward calibration (TOML default since study 002), giving 0 trades instead
  of 192. With `config_for_replay` (missing fields take code defaults = pre-feature behaviour)
  equity, all 23,291 decisions and the trade log match exactly, and every saved summary value
  is unchanged (30 metric fields added by study 003 are new). No reported result was affected:
  nothing in the app replays saved configs. Rule added to CLAUDE.md.

### Next priorities
1. Order-book imbalance / funding study once ≥ 2 weeks of snapshots exist.
2. LIQUIDITY study: measured vs assumed spreads.

## 2026-12-10 — MOMENTUM engine + study 004

### Completed
- Protocol committed first (`a6e5c78`). `engines/momentum.py`: trend(L), accel(L), breakout(N),
  volume expansion, volatility expansion, with exact definitions in the protocol.
  `momentum_engine` strategy (walk-forward cost check) in pipeline and paper trader; the
  pipeline skips MEMORY for momentum runs.
- Tests: **61 passed** (+8: definitions, perturbation causality of every signal, gates/signs,
  walk-forward estimate uses only known labels, strategy causality, config validation,
  pipeline run).
- Study 004 on the 2-year data: Part A (4h trend continuation t = −0.29; 30m reversal t = 0.89)
  fails. Part B selected "buy after a 4h downside breakout, hold 2h" (dev t = 2.04); validation
  t = 1.23. **S1–S3 fail, test split sealed.** Backtest took 0 trades (estimate never cleared
  costs). Report: `reports/study_004_results.md`.
- Finding: reversal families are mildly positive on validation and continuation mildly negative,
  at about 1 bp. This is consistent with study 003 and far below costs.

### Next priorities
1. Once ≥ 2 weeks of order-book/funding snapshots exist, pre-register a study of book imbalance
   and funding as signals (the only information not yet tested).
2. LIQUIDITY study: measured vs assumed spreads.
3. ~~Speed up long backtests~~ (done, see above).

## 2026-12-10 — Phase 2: live public data, paper trading, measured liquidity

### Completed
- `backtest.engine.PortfolioSim`: the backtester's per-bar logic as a reusable class. Regression
  check: the momentum backtest reproduces its earlier result to the cent (dev −$1,465.65,
  val −$1,500.07).
- `cit.live.feeds`: public GET-only client with a host/path allowlist (klines, depth, perp
  premium index, open interest); refuses order/account endpoints and auth parameters.
- `cit.live.paper.PaperTrader`: incremental driver of PortfolioSim on live completed candles.
  Decisions only on the newest bar when the feed is fresh. Missed bars are replayed for exits
  only. Risk overrides (emergency stop) are re-read every bar, and the ledger persists by
  timestamp (`state/paper/ledger.json`, kind=PAPER).
- `cit.live.recorder`: order-book metrics and perp funding/basis/OI every minute →
  `data/live/<kind>/<day>.jsonl` (LIQUIDITY history that Binance does not provide).
- Runner `python -m cit.live` (start/stop also from the dashboard); API `/api/paper`,
  `/api/paper/start|stop`, `/api/liquidity`; new **Paper** tab.
- Tests: **53 passed** (+10): the paper trader matches the backtester trade-for-trade on a
  1,200-bar replay; live MEMORY signals equal the historical engine; stale feed blocks
  decisions; missed bars never trigger decisions; the emergency-stop file blocks orders;
  restarts resume positions; no order/credential code exists anywhere in `cit/`.
- First live tick: 30-day bootstrap, calibrator fit on 64,616 labelled signals (E[r] slope
  0.032), and the first MATCH signals rejected as below costs. One snapshot shows ADA's
  spread at 7.7 bp, ~4× the backtest's 2 bp assumption.

### Next priorities
1. Let the recorder accumulate ≥ 2 weeks, then a pre-registered LIQUIDITY study: measured vs
   assumed costs per asset; feed measured spreads into backtests.
2. Order-book imbalance and funding as candidate features (pre-registered, excess-over-market).
3. MOMENTUM engine; RADAR live ranking view.

## 2026-12-09 — Study 003: two years of history, excess over market drift

### Completed
- Protocol committed first (`e545b17`). Named datasets (`data.dataset`) and date-ranged fetch:
  `python -m cit.cli fetch --dataset history_2y --start 2024-09-20 --end 2026-09-20`
  (8 × 210,240 bars, 0 missing).
- Excess-over-drift evaluation (`evaluation.cross_sectional_mean`, `long_match_thinned_excess`,
  short-side diagnostic) in every pipeline run; `python -m cit.study003 search|validate`;
  Research view now switches between studies 002 and 003 (`/api/studies/{id}`).
- Tests: **43 passed** (+5: forward-return matrix, missing-asset handling, drift removal, named datasets).
- Part A (pre-specified, no tuning): MEMORY's relative edge is **significant but tiny**
  (study-002 config +0.68 bp, t = 3.46, n = 19k; spec defaults +0.20 bp, t = 1.83; both pass Holm).
- Part B: 243 configs; selected 1 h / k=100 (dev excess t = 2.34); validation +0.55 bp, t = 1.30.
  **S1, S2, S3 fail → new test split (2026-04-27 → 2026-09-20) stays sealed.**
  Dev↔val t correlation across configs: 0.04. Report: `reports/study_003_results.md`.

### Next priorities
1. Treat MEMORY's excess score as a weak feature, not a strategy; explore low-turnover
   market-neutral baskets as a research diagnostic.
2. Phase 2 data: order-book imbalance, funding/open interest, live public feeds + paper trading.

## 2026-12-09 — Phase 1.5: study 002 (calibration, context, horizons)

### Completed
- Pre-registered protocol committed first (`5f259f9`), then:
- Causal context features (vol regime, volume z, time of day, BTC return), walk-forward
  calibration (isotonic P(up), shrunk E[r]), neighbour-matrix export, split embargo ≥ H + L,
  `python -m cit.study search|validate`, Research view in the dashboard (`/api/studies/002`).
- Tests: **38 passed** (+8: context causality, calibration causality, prefix-exact neighbours,
  selection blind to validation, pipeline with context + calibration).
- Study: 648 configs (30 min–4 h, ±context, k, h, novelty, agreement). Selected on dev:
  30 min / returns / k=100 / h=1.0 (dev t = 1.06). Validation: −1.28 bp, t = −0.61.
  **S1, S2, S3 all fail → test split stays sealed.** Full write-up: `reports/study_002_results.md`.
- Calibration brings Brier to the no-information benchmark and stops trading below costs
  (0 trades vs −$216). `memory.calibration = "walk_forward"` is now the default.

### Findings to carry forward
- MEMORY long signals mostly track market drift (validation fell ~20%); at 30 min the excess
  over an unconditional long is ≈ +1–2 bp, far below 6–26 bp costs.
- Context features made no measurable difference.

### Next priorities
1. Evaluate excess-over-drift (and research-only shorts) so market direction cannot pose as skill.
2. Longer history (Binance archives) and order-book snapshots — new data, not more tuning.
3. Phase 2 live public data + paper trading (with calibration and Guardian on by default).

## 2026-12-08 / 09 — Phase 1 delivered

### Completed
- Environment: Windows 11, i5-13420H, 15.6 GB RAM, Python 3.13.9 (numpy 2.4.1, pandas 3.0.0,
  scikit-learn 1.8.0), Git 2.56 (installed via winget), Node v26.14.0 (portable, SHA-256 verified;
  the winget Node MSI was waiting on an admin prompt).
- Data: 80 days × 8 assets × 5m from Binance spot (23,040 bars each, 0 gaps, 0 invalid bars).
- MEMORY engine, GUARDIAN, backtester, baselines, signal-quality evaluation, test-seal log.
- Test suite: **30 passed** (`python -m pytest`, ~10 s).
- First genuine backtest `20261209-035254-e381da4bb626`: validation −2.16% (53 trades), MATCH hit
  rate 51.9%, realised edge ~1 bp vs 26 bp costs. Reproduced exactly on re-run.
- Baseline run from the dashboard `20261209-040236-da4fe76dd0a6` (momentum_30m): validation −15.0%,
  stopped by the Guardian drawdown halt.
- FastAPI service (`/api/*`, `/ws/events`) and Next.js 15 dashboard with 7 views; type-check clean.

### Unresolved issues / caveats
- Spread (1 bp) and slippage (2 bp) are assumptions; no historical order-book data yet.
- MEMORY probabilities are poorly calibrated (see report 001).
- Annualised Sharpe/Sortino from 16-day splits are unstable; read them as descriptive only.
- `winget install OpenJS.NodeJS.LTS` may still complete if the admin prompt is approved; the
  portable Node is what the launch commands use.
- Scanner is a snapshot of the stored dataset, not a live feed (refresh button re-downloads).

### Next priorities
1. Calibration + parameter study on validation only (test stays sealed).
2. Context features and longer horizons.
3. Phase 2 live public data ingestion and paper trading.
