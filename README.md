# CIT — Autonomous Crypto Intelligence Terminal

A research platform for short-duration (1–30 minute) cryptocurrency strategies.
**Phase 1 status: historical simulation only.** There are no exchange credentials, no wallets, no
order endpoints and no leverage anywhere in this codebase.

| Area | Status |
|---|---|
| Historical data pipeline (Binance spot public klines, 8 assets × 80 days × 5m) | working |
| MEMORY weighted-KNN engine (MATCH / SPLIT / NOVEL) | working, tested |
| GUARDIAN deterministic risk vetoes | working, tested |
| Backtesting engine + baselines + signal-quality statistics | working, tested |
| FastAPI backend + WebSocket event stream | working |
| Next.js command centre (10 views) | working |
| PAPER trading on live public data, RADAR live scan, MOMENTUM, ORDER FLOW (taker flow), LIQUIDITY collection | working, tested (see `engines/registry.py` for exact status) |
| EVOLVE: performance analysis + pre-registered, gated improvement cycles (never deploys) | working, tested |
| Natural-language rule strategies (deterministic parser, no LLM; backtest + paper) | working, tested |
| Research agents: 5 rule-based watchers (`cit/agents.py`, every 15 min) + 4 Claude Code research skills (AI-written drafts only) | working, tested |

## Quick start (Windows PowerShell)

Prerequisites: Python 3.12+ and Node.js 20+ (this machine uses a portable Node at
`%LOCALAPPDATA%\Programs\nodejs-portable\node-v26.14.0-win-x64`).

```powershell
python -m pip install -r requirements.txt
```

```powershell
cd backend; python -m cit.cli fetch; cd ..
```

```powershell
python -m pytest
```

```powershell
cd backend; python -m cit.cli backtest; cd ..
```

Launch the API (terminal 1):

```powershell
python -m uvicorn cit.api.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Launch the dashboard (terminal 2):

```powershell
$env:PATH = "$env:LOCALAPPDATA\Programs\nodejs-portable\node-v26.14.0-win-x64;$env:PATH"; cd frontend; npm install; npm run dev
```

Open http://localhost:3000.

## CLI

```text
python -m cit.cli fetch                    download public candles (config/default.toml [data])
python -m cit.cli validate                 data-quality report per asset
python -m cit.cli backtest                 dev + validation splits (final test stays SEALED)
python -m cit.cli backtest --unseal-test   also evaluate the sealed test split (logged in runs/test_seal.json)
python -m cit.cli backtest --synthetic     pipeline demo on SYNTHETIC random-walk data
python -m cit.cli backtest --strategy momentum_30m
```

Every run writes `runs/<run_id>/` with `summary.json` (config, config hash, data fingerprint, git
commit, splits, leakage audit, metrics, baselines, signal quality), `equity.json`, `trades.csv`,
`decisions.parquet` (every accepted and rejected opportunity) and `memory_signals.parquet`.

## First genuine result (2026-12-09, details in `reports/2026-12-09_first_memory_backtest.md`)

Spec-default MEMORY on 8 Binance spot assets, 5m candles, 2026-09-20 → 2026-12-09, $10,000 start,
10 bp fee + 1 bp half-spread + 2 bp slippage per side:

* Validation (out-of-sample): **−$216.35 (−2.16%)**, 53 trades, 20.8% win rate, profit factor 0.12.
* MEMORY's directional hit rate on MATCH signals is **51.9%** (thinned z = 2.0) with a realised edge of
  ~1.2 bp per 30 minutes — about 1/20 of the 26 bp round-trip cost. **No tradeable edge at these costs.**
* Against 20 random-timing runs with the same number of trades it ranked at the 5th percentile
  (validation) and 35th (development): no evidence its timing beats luck.
* The final test period is still sealed.

## Study 002 (2026-12-09, `reports/study_002_results.md`)

A pre-registered search over 648 MEMORY configurations (30 min – 4 h horizons, with/without
context features, k, bandwidth, thresholds) selected on development data found nothing better
than dev t = 1.06; on validation the selected config returned −1.28 bp per signal (t = −0.61).
All success criteria failed, so the test split remains sealed. Walk-forward calibration (now the
default) correctly reduces MEMORY's probabilities to the no-information level and stops it from
trading below costs. Run it with `cd backend; python -m cit.study search` then
`python -m cit.study validate`; results appear in the dashboard's **Research** tab.

## Study 004 — MOMENTUM (2026-12-10, `reports/study_004_results.md`)

The MOMENTUM engine (trend, acceleration, breakouts, volume/volatility gates) was tested on the
2-year data with the same pre-registered protocol. Neither textbook idea fixed in advance (4h trend
continuation, 30m reversal) was significant. The best of 360 configurations on development did
not confirm on validation (t = 1.23), and no signal came close to costs. Run with
`python -m cit.study004 search` (seconds) then `validate` (~30 min backtest).

## Paper trading (Phase 2, 2026-12-10)

`python -m cit.live` (or **Start loop** in the dashboard's Paper tab) runs MEMORY on live public
Binance candles and keeps a **PAPER** ledger. Fills are simulated with the backtester's exact
rules and every order passes GUARDIAN. The emergency stop applies on the next bar. Every minute it
also records order-book spreads/depth and perp funding/open interest to `data/live/`. No account,
API key or order endpoint exists in this codebase. Stop with **Stop loop** or Ctrl+C.

## Study 003 (2026-12-09, `reports/study_003_results.md`)

On an independent two-year sample, scored against the market's own move, MEMORY's pattern
matches do carry a **statistically real but tiny** relative edge: +0.68 bp per signal, t = 3.46,
for the configuration fixed in advance. That is about 1/40 of taker costs. The tuned config did
not confirm on validation (t = 1.30), and the calibrated strategy correctly made no trades. The
new test split stays sealed. Run with `python -m cit.study003 search` (≈65 min) then `validate`.

## Layout

```text
config/default.toml        all experimental parameters
backend/cit/               Python package (data, features, engines, backtest, api)
backend/tests/             pytest suite (maths, leakage, execution, Guardian, pipeline)
frontend/                  Next.js 15 + React 19 + Tailwind 4 command centre
runs/                      reproducible backtest outputs
reports/                   research reports
```

See `ARCHITECTURE.md`, `ROADMAP.md`, `PROGRESS.md` and `CLAUDE.md`.
