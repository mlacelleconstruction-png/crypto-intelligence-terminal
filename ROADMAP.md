# Roadmap

## Phase 1 — Foundation ✅ (2026-12-09)
- [x] Environment inspection, repository, dependencies
- [x] Historical data pipeline with validation (Binance spot, Bybit fallback)
- [x] MEMORY weighted-KNN engine with leakage controls
- [x] Backtesting engine, GUARDIAN, baselines, signal-quality statistics
- [x] Synthetic fixtures and test suite
- [x] First reproducible genuine backtest (validation: −2.16%, no edge — see reports/)
- [x] FastAPI + Next.js command centre showing calculated results

## Phase 1.5 — Research hygiene ✅ (2026-12-09, study 002: no edge, test sealed)
- [x] Probability calibration for MEMORY (walk-forward isotonic + E[r] shrinkage) — now default
- [x] Pre-registered parameter study (648 configs, selection on dev, single validation check)
- [x] Context features: volatility regime, volume z-score, time-of-day, BTC return (no benefit)
- [x] Cost scenarios: taker 26 bp vs maker 6 bp upper bound
- [ ] Measured spreads (needs order-book snapshots → Phase 2)
- [x] Excess-over-drift evaluation and research-only short diagnostics (study 003)
- [x] Longer history: 2-year independent sample (study 003: tiny real edge, not tradeable)

## Phase 2 — Live public data & paper trading
- [x] Live 5m completed-candle ingestion (Binance public REST), stale-data guard (2026-12-10)
- [x] Order-book snapshots → measured spreads/depth for LIQUIDITY (recording since 2026-12-10)
- [x] Perp funding / basis / open-interest recording (public, read-only)
- [x] MOMENTUM engine: trend, acceleration, breakout, volume & volatility expansion (study 004: no tradeable edge)
- [x] RADAR continuous multi-asset scanning and ranking (live, every bar, measured costs; 2026-12-10)
- [x] Paper-trading loop driven by the same Guardian and simulator; PAPER ledger separate from backtests
- [ ] Study 005 LIQUIDITY: measured $1k/$10k/$100k execution costs (pre-registered; collecting
      2026-12-10 → earliest 2026-12-25, latest 2027-01-08). Runs by itself on 2026-12-25 (`cit/study_timer.py`).
- [ ] Use measured per-asset costs in backtests (rule fixed in the study 005 protocol).
      - Mechanism built 2026-12-11: `[execution] cost_model = "measured"` (`cit/costs.py`), default off.
      - It is switched on only after study 005 reports (≥ 2026-12-25); this item is done then.
- [x] Additional forecast horizons and strategy comparisons (study 008, 2026-12-10: 8 h – 3 days, no edge, test sealed)
- [x] Persistent storage for continuous ingestion (2026-12-10): embedded SQLite instead of
      PostgreSQL/Timescale + Redis (owner's choice: no servers; data is ~100 MB). Event log shared
      across processes, indexed mirror of the live recordings, live candle archive.

## Phase 3 — Research intelligence
- [ ] ORDER FLOW: book imbalance (study 006 pre-registered 2026-12-10, runs by itself ≥ 2026-12-25, after 005),
      taker flow (study 007, 2026-12-10: no usable edge, test sealed), trade-flow toxicity (study 009,
      2026-12-10: 1-day toxicity predicts +8% next-hour volatility, t 4.9 on validation, below the
      pre-registered 10% bar; test sealed. Study 011, 2026-12-11: confirmed on 82 unseen days, +7.7% next hour
      t 4.5, +16.1% next 4 h t 5.6, all 8 assets positive)
- [ ] GUARDIAN `high_toxicity` entry veto. Study 012 (2026-12-11): FAIL, but the test was uninformative,
      because stop-losses made its loss measure identical in every arm. The rule is coded and OFF. The
      history_2y test split is now used. Redesign pre-registered as study 013 (2026-12-11): per-entry outcomes
      with no stops or portfolio, on forward data 2026-12-11 → 2027-03-11; runner `cit/study013.py` ready,
      run from 2027-03-12. Amendment 1 (2026-12-11, after a second audit): data-gap and power safeguards.
- [x] Study 015 (2026-12-15): weekly signals on unseen 2020–2024 data. H1 (hold the 2 lowest-funding coins) passed
      every pre-registered criterion: +0.50 %/week net of costs. It is fragile: mostly BNB, and a few 2021 weeks.
      Funding timing, 56-day trend and 28-day momentum failed.
- [x] H1 forward paper test, set up (2026-12-15): study 016 protocol, `funding_pair` paper book and runner. Not yet
      switched on (`[funding_pair] enabled`).
- [x] Study 017 (2026-12-17): H1 on 94 weeks of 2024–2026 data. NOT REPLICATED: −0.20 %/week gross, −0.43 %/week net
      against the basket. Own-norm funding and a 4-coin buffered version did not beat the basket after costs either.
- [x] Study 018 (2026-12-18): Wikipedia attention as a weekly signal, 210 weeks of 2022–2026. FAIL for Bitcoin timing (t 0.05;
      the published effect is ruled out) and for picking coins (−0.22 %/week net).
- [x] Study 019 (2026-12-18): 21-day strength and 180-day low volatility on the 30 most-traded coins outside the 8, 334 weeks of
      2020–2026, dead coins included. FAIL for both: strength −0.09 %/week (t −0.23), low volatility +0.46 %/week (t 1.84, just
      short) but −32 % in money terms. Suggestion: no more weekly signals built from past prices alone.
- [x] Study 020 (2026-12-19): collecting the perpetual funding fee with a fully covered short (historical calculation only), 286 weeks of
      2021–2026. FAIL: good in 2021, modest in 2024, nothing to collect since January 2025. Always on it earns 5.0 % a year, the same
      as the safe hurdle. Dropped for the 8 coins.
- [ ] Study 016 look 1 (from 2027-07-06) and look 2 (from 2028-01-04, only if look 1 does not retire H1).
- [ ] Optional: show the `funding_pair` book on the dashboard (read-only API + a card; a visual change, owner's call).
- [x] EVOLVE: automated research proposals gated by out-of-sample validation (2026-12-10; dev search →
      alpha-spent validation screen → forward validation on new data; never deploys)
- [x] Natural-language strategy creation (text → validated StrategyDoc → mandatory backtest; deterministic
      parser, no LLM; 2026-12-10)
- [x] Rule strategies in the paper loop (2026-12-10)
- [x] OR conditions; rule-based exits (2026-12-10)
- [x] Automated strategy optimisation with walk-forward validation (2026-12-11: `cit/wfo.py`; study 010:
      monthly re-optimisation of MOMENTUM lost $1,294 out-of-sample, worse than random selection; test sealed)
- [x] Specialised research agents, asynchronous and never on the decision path (2026-12-11). Owner's choice:
      free options only.
      - Five rule-based watchers (`cit/agents.py`: data, study calendar, paper, risk, research ledger), run by
        the paper loop every 15 min, shown in the Agents tab.
      - Four Claude Code skills (`.claude/skills/`) that write AI-labelled drafts to `reports/agents/ai/`
        on the owner's Claude plan; no paid API.

Considered and dropped (2026-12-11, owner's decision): a maker (limit-order) execution study.
- At this account size Binance charges 0.10% maker and taker alike (`reports/2026-12-11_erratum_maker_fees.md`).
- Limit orders could save only the ~6 bp spread/slippage part of a round trip, which is far from
  rescuing the ~1 bp effects found so far.

Live order execution is not on this roadmap. It would require a separate security design,
exchange-key isolation and explicit owner approval.
