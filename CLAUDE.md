# CLAUDE.md — working rules for this repository

## What this is
Crypto research terminal. Python backend in `backend/cit`, Next.js dashboard in `frontend/`.
Read `ARCHITECTURE.md` before changing engines; update `PROGRESS.md` after every milestone.

## Non-negotiables
- Historical simulation / paper only. Never add exchange credentials, wallet keys, private
  endpoints or order placement. Never enable leverage (config validation rejects it).
- Never fabricate data or results. Synthetic data must carry `kind=SYNTHETIC` through to the UI.
  Unimplemented engines stay `NOT_IMPLEMENTED` in `engines/registry.py`.
- GUARDIAN vetoes are final; no AI or strategy code may bypass `Guardian.check`.
- Keep the decision path deterministic: no LLM calls inside features, MEMORY, strategies,
  Guardian or the backtester.
- Keep the final test split sealed. Use `--unseal-test` only for a pre-chosen candidate and note it
  in `PROGRESS.md`.

## Commands (PowerShell, from repo root)
- Tests: `python -m pytest`
- Fetch data: `cd backend; python -m cit.cli fetch`
- Backtest: `cd backend; python -m cit.cli backtest`
- API: `python -m uvicorn cit.api.main:app --app-dir backend --port 8000`
- Dashboard: portable Node at `%LOCALAPPDATA%\Programs\nodejs-portable\node-v26.14.0-win-x64`;
  `cd frontend; npm run dev`; type-check `npx tsc --noEmit`

- Research study: `cd backend; python -m cit.study search` (~15 min) then `python -m cit.study validate`
- Study 003 (2-year data): `python -m cit.cli fetch --dataset history_2y --start 2024-09-20 --end 2026-09-20`,
  then `python -m cit.study003 search` (~65 min, ~3 GB RAM) and `python -m cit.study003 validate`
- Score signals as excess over the cross-sectional market move; raw returns are a diagnostic only.

- Study 004 (MOMENTUM): `python -m cit.study004 search` then `python -m cit.study004 validate`
- Measured costs: `python -m cit.costs show`; switch on with `[execution] cost_model = "measured"` only after
  study 005 reports. It is a new TOML key, so restart the paper loop and the API right after.
- Study 005 (LIQUIDITY): `python -m cit.study005 status` (progress/data quality only) and, once the
  window closes (≥ 2026-12-25), `python -m cit.study005 analyze`. No interim cost statistics. Analyse 005 BEFORE 006 (006 refuses
  otherwise); both run once only (Amendment 1, 2026-12-11).
  Automatic: scheduled task "CIT studies 005 and 006 analysis" runs `python -m cit.study_timer run` hourly from 2026-12-25 00:30 local
  time until both results exist, 005 first (`status`, `uninstall`; log `state/studies/study_timer.log`). It never switches costs or opens
  006's test split.
- Study 008 (long horizons 8h/1d/3d + strategy comparison): `python -m cit.study008 search`, `validate`
  (once only), `compare`. Done 2026-12-10: no edge, test sealed.
- Study 009 (ORDER FLOW, toxicity vs volatility): `python -m cit.study009 search`, `validate` (once only).
  Done 2026-12-10: S1 pass, S2 fail, test sealed. GUARDIAN unchanged.
- Study 010 (walk-forward optimisation, `cit/wfo.py`): `python -m cit.study010 run` (once only; refuses a
  re-run). Done 2026-12-11: FAIL, test sealed.
- Study 011 (toxicity on forward data `forward_2026q4`, 2026-09-20 → 12-10): `python -m cit.study011 run`
  (once only). Done 2026-12-11: F1 and F2 pass. GUARDIAN unchanged until a separate pre-registered proposal.
- Study 012 (GUARDIAN toxicity veto): `python -m cit.study012 run` (once only). Done 2026-12-11: FAIL,
  uninformative design; it used `history_2y`'s test split, which is no longer a holdout.
  `risk.toxicity_veto` stays false unless the owner changes it.
- Study 013 (toxicity-veto redesign): protocol committed 2026-12-11; range 2026-12-11 → 2027-03-11. No statistic
  on that range before 2027-03-12; then fetch `forward_2027q1` and `python -m cit.study013 run` (once only; refuses
  earlier). Runner and tests written 2026-12-11 on synthetic data only; Amendment 1 (same day) adds
  a flow fingerprint, a DATA-LIMITED label, an asset-day power count and week-clustered robustness.
- Study 014 (vol-targeted sizing): protocol committed 2026-12-13; range 2026-12-14 → 2027-03-14. No sizing or
  volatility statistic on that range before 2027-03-15; then fetch `forward_2027q1v` and `python -m cit.study014 run`
  (once only, after study 013 has run). Runner and synthetic tests written 2026-12-13 (Amendment 1: random-entry replay; Amendment 2: extra descriptives after the audit). `[execution] sizing` stays "fixed" until it passes.
- Study 015 (weekly funding-crowding and slow-trend signals, unseen 2020–2024 data): protocol committed 2026-12-15.
  Data: `python -m cit.cli fetch --dataset history_2020 --start 2020-09-20 --end 2024-09-20` and
  `python -m cit.funding fetch --dataset history_2020 --start 2019-12-01 --end 2024-09-20` (each once only), then
  `python -m cit.study015 run` (once only; refuses a re-run). Done 2026-12-15: H1 (2 lowest-funding coins) PASS, H2–H4
  fail; fragile (BNB-heavy, a few 2021 weeks). A forward paper protocol (≥ 26 weeks) comes before H1 may replace
  `memory_match`.
- Study 016 (forward paper test of H1): protocol committed 2026-12-15. A second PAPER book `funding_pair`
  (`cit/live/funding_pair.py`, own ledger `state/paper/funding_pair/`, through GUARDIAN) runs beside `memory_match` when
  `[funding_pair] enabled = true` (restart the loop and the API). Mondays before 2027-01-04 are shakedown.
  `python -m cit.study016 status` (no return statistic); `run --look 1` from 2027-07-06 and `--look 2` from 2028-01-04
  (each once; download `forward_016a`/`forward_016b` first, commands in the protocol). No H1 change during the test.
- Study 017 (H1 on a second period, 2024-09 → 2026-12): protocol committed 2026-12-17; funding dataset `history_2y` fetched
  once; `python -m cit.study017 run` (once only; refuses a re-run). Done 2026-12-17: H1 NOT REPLICATED (−0.20 %/week gross);
  H2/H3 no verdict. Study 016's rules are unchanged; starting its book is the owner's call.
- Study 018 (Wikipedia attention, weekly, 2022-06 → 2026-12): protocol committed 2026-12-18; page views `attention_2020` fetched
  once with `python -m cit.pageviews fetch`; `python -m cit.study018 run` (once only; refuses a re-run). Done 2026-12-18: H1
  (Bitcoin timing) and H2 (2 of 5 coins) FAIL; the published effect is ruled out.
- Study 019 (weekly strength and low volatility, 30 most-traded coins outside the 8, dead coins included, 2020-07 → 2026-11): protocol
  committed 2026-12-18; daily candles `wide_2020` fetched once with `python -m cit.archive fetch` (Binance's public archive);
  `python -m cit.study019 check` (counts only), `run` (once only; refuses a re-run). Done 2026-12-18: H1 and H2 FAIL. These coins'
  prices to 2026-11-30 are used: no fresh test of similar signals on them.
- Study 020 (hedged funding carry, 8 coins, 2021-01 → 2026-11): protocol committed 2026-12-19; perpetual candles `carry_2021` and
  `carry_2021_days` fetched once with `python -m cit.perp fetch` and `fill` (Binance's public archive); `python -m cit.study020 check`
  (counts only), `run` (once only; refuses a re-run). Done 2026-12-19: H1 (only when funding is high) and H2 (always on) FAIL; nothing to
  collect since January 2025. A calculation only: `allow_short` and `allow_leverage` stay false.
- Public snapshot (GitHub Pages): `python frontend/scripts/build_snapshot.py <out>` (isolated build + GET-only export +
  review pages + privacy scan), then publish <out> to `gh-pages` keeping `.nojekyll`. Never run `next build` in `frontend/`
  while the dev server runs: it writes into `.next` and breaks it. Details: `PUBLIC_SNAPSHOT_REPORT.md`.
  Automatic: scheduled task "CIT public snapshot sync" runs `python -m cit.pages_sync run` every 3 h on mains power
  (`status`, `run --dry-run`, `set-token`, `uninstall`). It publishes nothing if any check fails; log `state/pages/sync.log`.
  The token is a fine-grained token for this repo only, in Windows Credential Manager; never print, log or commit it.
- Agents: `python -m cit.agents run | digest` (rule-based, read-only; the paper loop runs them every 15 min).
  Claude Code research skills: `/review-study`, `/propose-study`, `/audit-protocol`, `/research-review`.
  They write only to `reports/agents/ai/`, with the rules in `.claude/skills/_rules.md`.
- Study 007 (ORDER FLOW, taker flow, 2-year data): `python -m cit.study007 search` then `validate` (seconds).
- Study 006 (ORDER FLOW, book imbalance): same data window; `python -m cit.study006 analyze` after
  it closes. Never compute imbalance-vs-return statistics before then; test split stays sealed.
- EVOLVE: `cd backend; python -m cit.evolve status | analyze <run_id|paper> | search <cycle> | screen <cycle> |
  forward <cycle>`. Register a cycle (in code, with an allowlisted space) before searching. Never re-run a
  cycle, never edit `reports/evolve/ledger.json`; screens are counted and each costs future alpha.
- Paper loop: `cd backend; python -m cit.live` (`--once` for a single tick); stop via dashboard or Ctrl+C
- Storage: `state/cit.db` (event log) and `data/live/market.db` (live candles + indexed mirror of
  the JSONL recordings). The JSONL files stay the source of truth for studies 005/006; never edit
  or truncate them (the mirror syncs from byte offsets and refuses a file that shrank).
- Live data goes through `cit/live/feeds.public_get` only (GET, allowlisted public paths). Never add
  order, account or signed endpoints.

## Research protocol
- Write and commit a protocol before computing any result of a new study.
- Select on the development split only; touch validation once for the selected candidate.
- Report all configurations afterwards, including the best-on-validation one, labelled as biased.

## Conventions
- All parameters live in `config/default.toml`; add new fields to the dataclasses in `config.py`.
  A new field's code default must reproduce the behaviour before it existed (the TOML may then
  switch it on). Reproduce a saved run with `config_for_replay(summary["config"])`, never by
  merging it over today's TOML.
- Any new feature or signal needs a causality test (perturb future prices, assert unchanged).
- Bar index `t` = bar open time; a decision at bar t uses data up to its close and fills at t+1 open.
- Watchdog: Windows scheduled task "CIT paper-loop watchdog" runs `python -m cit.watchdog check` at logon, on wake
  and every 10 min. It restarts the paper loop only if its last state was "running", the heartbeat is > 3 min old
  and no loop process exists; a deliberate Stop is respected. `status` explains its decision; `uninstall` removes
  it. Log: `state/paper/watchdog.log`.
- Keep the PC plugged in while studies collect data: at critical battery Windows forces sleep, which the loop's
  keep-awake cannot prevent (2026-12-11: 61-minute gap). DATA WATCH warns when on battery.
- Adding a config field: restart the paper loop and the API right after editing the TOML. A running loop
  runs the old code, rejects the new key and stops paper ticks. This happened twice on 2026-12-11;
  DATA WATCH now raises an ALERT when it happens.
- Tests write events to a temp dir (see `tests/conftest.py`); keep it that way.
