# CIT — External Technical Audit Package

**Prepared:** 2026-12-12 (UTC). **Code state audited:** commit `1de32be` plus this audit package.
**Who wrote it:** Claude Code (an AI assistant), from the repository, the saved runs and the live paper
ledger on the owner's PC. Every number below comes from a file in this repository or from
`reports/external_audit/`, and the script that produced them is listed in §8. Nothing is
extrapolated. If a metric does not exist, this document says **UNAVAILABLE** and gives the reason.

> **Summary.** CIT is a working, well-tested research and paper-trading platform. It uses 5-minute
> data for 8 crypto assets, tests every idea under a pre-registered protocol, and its risk controls
> are deterministic. **It has not found a profitable strategy.** Every backtested strategy loses
> after costs. The paper trader has made **0 trades in 2.5 days**, because no signal cleared the
> 26 bp round-trip cost.
>
> The main obstacle to fast in-and-out trading is economic, not technical. The best short-horizon
> edges the system has measured are about 0.5–4 bp per trade. A taker round trip at a $10k
> Binance VIP-0 account costs at least 20 bp in fees alone.
>
> The only finding that has held on data no study had seen is a **volatility** predictor
> (toxicity, study 011). It predicts how much prices will move, not which direction.

---

## 1. Hosted application: external access

**Status: a read-only snapshot of the real dashboard is online at
<https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/>** (option A below, built 2026-12-12; refreshed with data as of 2026-12-14 03:06 UTC). JavaScript-free review pages for all 11 sections: <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/review/index.html>; details in `PUBLIC_SNAPSHOT_REPORT.md`.

It is the same dashboard code and design, built as static files. Every tab reads JSON files that
were exported from the real API with GET calls at that time; an amber "READ-ONLY SNAPSHOT" badge in
the header gives the time. There is no backend behind it: buttons that would change something
(paper start/stop, risk limits, emergency stop, backtests, strategies, data refresh) are refused in
the page with "Read-only snapshot: controls are disabled", and no request leaves the browser. Labels
such as "fresh" or "running" describe the system at snapshot time. A live public link to the real
application is still not offered, for the reasons below.

The dashboard (Next.js, port 3000) and the API (FastAPI, port 8000) run only on the owner's
Windows PC. The paper loop, the 1,000-level order-book recorder and three studies that are still
collecting data (005, 006, 013) all run on that machine too.

**Blockers to exposing the real application:**

1. **The API has no authentication, and it has control endpoints.** Anyone who could reach it
   could do the following:

   | Endpoint | Effect |
   |---|---|
   | `POST /api/paper/start`, `POST /api/paper/stop` | Start or stop paper trading. Stopping it would interrupt the running studies' data collection. |
   | `PUT /api/risk`, `POST /api/risk/emergency-stop` | Change the risk limits. |
   | `POST /api/backtests` | Start CPU-heavy jobs. |
   | `POST /api/data/refresh` | Re-fetch the datasets. |
   | `POST/DELETE /api/strategies` | Create or delete saved strategies. |

   The restrictions forbid "public access to administrative controls", so exposing the current
   API as it is was rejected.
2. **The data lives on the PC.** That means 0.56 GB of market data plus live state files. A
   hosted copy would need a server, which costs money, and moving collection off the PC would
   interrupt the studies.
3. **The Claude artifact page** (the earlier review packet) is private by default. Only the owner
   can make it public, from claude.ai.

**What is provided instead (this package):**
- Screenshots of all 11 dashboard tabs, taken from the running application on 2026-12-12:
  `reports/external_audit/screenshots/`.
- Raw exports of what the dashboard displays, listed in §8.

**Secure ways to host it.** Both are free. A was approved by the owner and is live; B has not been done.

How the snapshot is made (`frontend/scripts/export_snapshot.py`, `frontend/lib/api.ts`): build with
`NEXT_PUBLIC_CIT_SNAPSHOT=1` and `NEXT_PUBLIC_CIT_BASE_PATH=/crypto-intelligence-terminal`
(`npx next build`, output in `frontend/.next-snapshot/`), then run
`python frontend/scripts/export_snapshot.py frontend/.next-snapshot` against the running local API
and push that folder to the `gh-pages` branch. The export replaces local file paths with `<local>`.
Without the variable, the normal dashboard is unchanged.

| Option | What a reviewer sees | Security | Cost | Effort |
|---|---|---|---|---|
| **A. Static snapshot on GitHub Pages** (done, live) | The real dashboard UI, reading JSON files frozen from the real API at a stated time, with a "SNAPSHOT as of …" banner | No server and no write endpoints at all | Free (public repo) | Medium: a small snapshot mode in `frontend/lib/api.ts` plus an export script. The visual design is unchanged. |
| B. Read-only proxy + Cloudflare quick tunnel | The live application while the PC is on | A proxy that forwards only an allowlist of GET routes. It still exposes the PC to the internet, and heavy GETs such as `/api/memory/snapshot` can be abused to load the machine. | Free | Small, but an ongoing risk |

---

## 2. System status

### 2.1 Architecture (functional)

```text
Binance public REST (GET only, host+path allowlist: cit/live/feeds.py)
  ├─ /api/v3/klines (5m candles)    ├─ /api/v3/depth (1,000-level book, every 60 s)
  └─ fapi /premiumIndex, /openInterest (funding, basis, OI, every 60 s)
        │
  data/raw/*.parquet (+manifest, sha256)    data/live/*.jsonl  ──► data/live/market.db (SQLite mirror)
        │
  validate_candles → Panel (T×A matrices) → features (causal)
        │
  MEMORY (KNN) / MOMENTUM / rules / ORDER FLOW features
        │ candidates (score = expected return after the cost hurdle)
  GUARDIAN.check()  ── veto is final
        │
  PortfolioSim (one simulator for both backtest and paper)  → runs/<id>/, state/paper/ledger.json
        │
  FastAPI (backend/cit/api/main.py) ──► Next.js dashboard (frontend/)
  Side processes: RADAR (read-only scan), rule-based agents (read-only), EVOLVE (offline research),
  watchdog (Windows scheduled task restarts the paper loop after a crash or sleep).
```

Details: `ARCHITECTURE.md`. Size: about 8,700 lines of Python in `backend/cit` (52 files) plus the
Next.js dashboard.

### 2.2 Engines (status from `backend/cit/engines/registry.py`, verified against the code)

| Engine | Status | What actually works | What is missing / planned |
|---|---|---|---|
| MEMORY | OPERATIONAL | Weighted KNN over 6×5m normalised return patterns, pooled across 8 assets, walk-forward KD-tree (exact), MATCH/SPLIT/NOVEL classes, walk-forward linear calibration, leakage audit (`engines/memory.py`, `calibration.py`) | Order-book and funding features; per-regime memories |
| GUARDIAN | OPERATIONAL | 16 deterministic veto rules (the toxicity veto is off) (`engines/guardian.py`, §3) | Size-dependent impact limits; per-asset measured-cost checks |
| STRATEGY LAB | OPERATIONAL | Backtester, 4 strategy types, deterministic natural-language rule parser (no LLM), baselines | Brackets in rules; long-only; no trailing exits |
| MOMENTUM | OPERATIONAL | Vectorised trend, acceleration, breakout, relative-strength, volume and volatility gates (`engines/momentum.py`) | Live ranking view |
| RADAR | OPERATIONAL (read-only) | Live scan of 8 assets every 5m bar: measured costs, trend/volatility/volume/flow state, MEMORY E[r], two rankings (`engines/radar.py`) | **Feeds no strategy**; its predictive value is untested |
| EVOLVE | OPERATIONAL (offline) | Pre-registered parameter-search cycles with alpha spending, diagnosis of runs, walk-forward optimiser (`evolve.py`, `wfo.py`) | No proposal has passed; cycle 1 found no candidate |
| LIQUIDITY | PARTIAL | Cost model (assumed 3 bp per side + 10 bp fee); live measured spreads, depth and $1k/$10k/$100k walk-the-book costs every minute | Study 005 adopts measured costs after 2026-12-25; until then backtests use the assumption |
| ORDER FLOW | PARTIAL | Taker-flow features, book imbalance recording, toxicity metric (`engines/orderflow.py`); GUARDIAN toxicity veto coded but **off** | Study 006 (book imbalance) after 2026-12-25; study 013 (veto) after 2027-03-12 |

**Planned only, no code:** live trading (forbidden by design), leverage (forbidden), shorting
(spot only, no borrowing), websocket/tick data, machine-learning models other than KNN.

### 2.3 Market data
- **Providers:** Binance spot public REST (primary, historical and live); Binance USD-M public
  REST (funding, basis, open interest; read-only); Bybit spot public klines (fallback for
  historical fetches only, `data/sources.py`). There are no keys and no account endpoints. A test
  (`tests/test_live.py`) scans the code for order or credential handling.
- **Assets monitored: 8.** BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK (USDT pairs), on 5-minute
  bars.
- **Datasets:**

  | Dataset | Period | Bars per asset | Missing bars |
  |---|---|---|---|
  | `history_2y` | 2024-09-20 → 2026-09-20 | 210,240 | 0 |
  | `forward_2026q4` | 2026-09-20 → 2026-12-10 | not stated | 0 |
  | 80-day default | 2026-09-20 → 2026-12-09 | 23,040 | not stated |

- **Live recordings:** 58,641 order-book and derivatives snapshots so far.

### 2.4 Strategies available

| Name | Logic | Result so far |
|---|---|---|
| `memory_match` (paper default) | Trade a MEMORY MATCH if its calibrated expected 30m return × direction exceeds the round-trip cost (26 bp) | Loses after costs; currently never clears the hurdle |
| `momentum_30m` | BASELINE: long if the trailing 30m return is above 26 bp | Loses (−$5,939 over 2,348 trades) |
| `momentum_engine` | MOMENTUM signal; trades if the walk-forward mean return of earlier same-kind signals beats costs | Loses or never trades |
| `rules` | User rule in English or JSON, e.g. "buy when RSI < 30 and volume spike, sell when …" | 2 rules tried; both lose or never trade |
| Random timing, buy-and-hold | Baselines only | — |

### 2.5 Paper-trading configuration (live, `config/default.toml`, ledger config hash `087416753687`)

| Setting | Value |
|---|---|
| Strategy and assets | `memory_match` on all 8 assets, long-only |
| Starting capital | $10,000 (simulated) |
| Position size | 10% of equity (cap 20%); max 4 positions; max gross exposure 50% |
| Exits | Stop 80 bp; target 120 bp; time exit after 6 bars (30 min) |
| Costs | Fee 10 bp per side; spread 1 bp + slippage 2 bp per side (assumed) → 26 bp round trip |
| Risk limits | Daily loss 3% stops new entries for the day; drawdown 15% halts new entries |
| Other GUARDIAN checks | 30-minute quote volume ≥ 50,000 USDT; stale-data guard 15 min |
| Toxicity veto | Off |
| Process | Started 2026-12-10 03:51 UTC. Restarted automatically by the watchdog (scheduled task) after a crash or sleep. |

### 2.6 Processing speed and latency (measured)

| Stage | Measured | Source |
|---|---|---|
| Bar fetch delay after close | 8 s (configured, `live.bar_delay_seconds`) | config |
| Paper tick (fetch + MEMORY + RADAR + GUARDIAN + ledger write) | **2.45–2.48 s** per new bar | `state/paper/runner.json` (`tick.seconds`) |
| Newest bar age at decision | 0.17 min | runner.json |
| Decision → fill | Next bar open, i.e. up to 5 min (by design: decide at close t, fill at open t+1) | `backtest/engine.py` |
| MEMORY batch | 119,712 queries over a 184k-vector memory in 35.3 s | run `20261209-035254` summary |
| 2-year backtest, one config | about 10 s | ARCHITECTURE decisions log |
| Order book / funding snapshots | Every 60 s, 8 assets | config |

This is a **5-minute-bar system**: it polls REST, does not stream ticks, and fills at the next bar
open. It cannot act within a bar.

### 2.7 Automated research capabilities (functional)
- Pre-registered studies (002–013), each with a runner that refuses a second run where the
  protocol requires it; sealed test splits; Holm and alpha-spending corrections.
- EVOLVE cycles: hash-locked parameter search → one validation screen → forward validation.
- Walk-forward optimiser (study 010).
- Rule-based agents (5 watchers, every 15 min): data health, study calendar, paper digest, risk,
  research ledger. They are read-only.
- Claude Code skills (`/review-study`, `/propose-study`, `/audit-protocol`, `/research-review`)
  write AI-labelled drafts only. **They are not on the decision path.**

### 2.8 Current limitations and bottlenecks
1. **Cost vs edge.** The round-trip cost is 26 bp (20 bp of it fees). Measured short-horizon
   edges are 0.5–4 bp, so every short-horizon strategy fails economically.
2. **Exit logic is minimal**: fixed stop, fixed target and time exit (§3).
3. **Long-only spot.** About half of MEMORY's MATCH signals point down and cannot be used.
4. **Sizing is fixed**: 10% of equity, regardless of volatility or edge.
5. **5-minute granularity with REST polling.** Nothing finer is possible with the current design.
6. **Single PC.** Uptime depends on the laptop. A 61-minute gap was caused by forced sleep on
   2026-12-11. Over 24 h there were 13 feed errors of the type "connection aborted", which were
   retried on the next tick.
7. **Assumed costs** until study 005 reports (≥ 2026-12-25). Measured spreads for BTC and ETH
   are about 0–0.1 bp, so the assumed 3 bp per side is pessimistic for the majors and close for
   ADA (about 4 bp). This is live monitoring only, not a study 005 result.

---

## 3. Entry and exit intelligence (as implemented)

Code: `backend/cit/strategies.py`, `backend/cit/backtest/engine.py` (`PortfolioSim.step`),
`backend/cit/engines/guardian.py`, `backend/cit/rules.py`.

| Question | Current behaviour | Status |
|---|---|---|
| Identifies opportunities | MEMORY: the 40 nearest past 30-minute patterns; MATCH if mean distance ≤ 1.40 and \|p_up − p_down\|/2 ≥ 0.12. MOMENTUM and rules: threshold signals. Each candidate needs expected return × direction > 26 bp cost hurdle. | Functional |
| Ranks opportunities | Candidates at a bar are sorted by `score` (= expected edge) and offered to GUARDIAN in that order until max positions or exposure is reached. RADAR's ranking is display-only. | Functional, simple |
| Entry timing | Decide at close of bar t; market fill at open of t+1 ± (half-spread + slippage) + fee. | Functional |
| Position size | Fixed 10% of current equity; GUARDIAN caps 20% per position, 50% gross, 4 positions, no leverage, cash check. | Functional; **no volatility or edge scaling** |
| Take-profit / stop-loss | Fixed from entry price: stop 80 bp, target 120 bp (`[strategy]`). Intrabar: stop checked first (conservative); a gap through the stop fills at the worse open. Target fills exactly at its level. | Functional |
| Protect unrealised profit | **None.** No break-even move, no partial take-profit. | **Missing** |
| Momentum deterioration | Only rule strategies can exit on a condition (`exit_any_of`, e.g. "sell when RSI > 70"), at the next open. `memory_match` and `momentum_engine` have no deterioration exit. | Partial |
| Trailing stops | **Not implemented.** | **Missing** |
| MFE / MAE | **Not recorded by the engine.** Computed for this audit from stored candles (§4.3). | **Missing in engine** |
| Stagnant trades | Time exit after `hold_bars` (6 bars = 30 min for memory_match; 12 for momentum_engine), whether the trade is moving or not | Functional, crude |
| Capital recycling | Exits happen before decisions within a bar, so freed cash is available at the same close. An open position is **never** closed to make room for a better candidate (no rotation). | Partial |

**Execution inefficiencies found:**
- Taker-only market orders. The 26 bp round trip is paid on every trade. A maker (limit-order)
  model does not exist. Per the 2026-12-11 erratum, at VIP 0 a maker saves only the spread part:
  fees are 10 bp per side either way, or 7.5 bp with a BNB discount.
- About 82% of exits in `momentum_30m` (1,920 of 2,348) and 88% in `memory_match` (215 of 245) are **TIME** exits. Trades are
  closed on the clock while their typical favourable excursion is about +31 bp. Average capture of
  that excursion is near 0% (§4.3).
- Short signals are generated and then discarded (long-only).
- The fixed 120 bp target is far beyond the typical 30-minute excursion of about 30–45 bp. It was
  hit in 4 of 245 memory_match trades.

---

## 4. Trading performance (actual results only)

### 4.1 Paper trading: live public data, simulated fills (`reports/external_audit/paper_summary.json`)

| Metric | Value |
|---|---|
| Period | 2026-12-10 03:51 → 2026-12-12 15:05 UTC (2.5 days) |
| Starting / current balance | $10,000.00 / $10,000.00 |
| Completed trades | **0** |
| Decisions logged | 1,262, all REJECTED with reason `edge_below_costs` |
| Best candidate edge | 3.81 bp (median 2.52 bp) vs the 26 bp hurdle |
| Win rate, profit factor, average win/loss, holding time, drawdown, fees, bp per trade, MFE, capture, giveback | **UNAVAILABLE**: no trades |
| Performance by strategy / asset | **UNAVAILABLE**: no trades. Decisions per asset: BNB 167, ETH 164, LINK 162, BTC 160, XRP 159, SOL 158, ADA 148, DOGE 144. |
| Closed-position reasons | **UNAVAILABLE**: no trades |

### 4.2 Historical backtests: all 12 saved runs, development and validation splits

Test splits are sealed and were never run. Source: `reports/external_audit/backtest_performance.csv`;
every trade is in `backtest_trades_all_runs.csv`.

**Runs that traded** (start balance $10,000 each):

| Run | Strategy | Data | Split | Trades | Gross P&L | Fees | Spread+slip | Net P&L | Win % | PF | Avg win / loss | Avg hold | Max DD | Avg gross / net bp |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 20261209-035254 | memory_match | 80-day | dev | 192 | −20.86 | 373.46 | 112.04 | **−506.35** | 17.2 | 0.18 | 3.47 / −3.90 | 29 min | −5.1% | −1.1 / −27.0 |
| ″ | ″ | ″ | val | 53 | −80.24 | 104.70 | 31.41 | **−216.35** | 20.8 | 0.12 | 2.59 / −5.83 | 26 min | −2.3% | −15.3 / −41.2 |
| 20261209-040236 | momentum_30m | 80-day | dev | 590 | −42.70 | 1,094.58 | 328.37 | **−1,465.65** | 21.7 | 0.22 | 3.29 / −4.08 | 29 min | −15.0% | −0.8 / −26.8 |
| ″ | ″ | ″ | val | 515 | −261.61 | 952.66 | 285.80 | **−1,500.07** | 19.6 | 0.17 | 3.07 / −4.37 | 29 min | −15.1% | −5.5 / −31.5 |
| 20261210-191431 | rules (dip-with-volume) | 80-day | dev | 11 | −65.80 | 21.84 | 6.55 | **−94.19** | 18.2 | 0.17 | 9.32 / −12.54 | 11 min | −0.9% | −60.0 / −85.9 |
| 20261210-202133 | momentum_engine (study 008 S3, 8 h–3 d) | 2y | dev | 75 | −1,093.13 | 137.27 | 41.18 | **−1,271.58** | 33.3 | 0.32 | 23.68 / −37.27 | 18 h | −13.3% | −152.7 / −178.5 |
| ″ | ″ | ″ | val | 97 | −21.62 | 190.22 | 57.07 | **−268.90** | 47.4 | 0.84 | 30.33 / −32.63 | 19 h | −9.7% | −0.2 / −26.2 |
| 20261210-205618 | momentum_30m | 2y | dev | 551 | −208.38 | 1,003.73 | 301.12 | **−1,513.23** | 27.0 | 0.32 | 4.73 / −5.52 | 26 min | −15.1% | −3.7 / −29.7 |
| ″ | ″ | ″ | val | 692 | +222.01 | 1,294.03 | 388.21 | **−1,460.22** | 24.9 | 0.32 | 4.06 / −4.15 | 28 min | −15.1% | +3.2 / −22.8 |

**Runs with 0 trades.** The cost filter rejected every candidate, so the net result was $0:

| Run | Strategy | Data |
|---|---|---|
| 042816, 042915 | memory_match, calibrated | 80-day |
| 145308 | memory_match, study 003 config | 2y |
| 042034 | momentum_engine, study 004 | 2y |
| 200735 | rules | 80-day |
| 202213 | memory_match | 2y |
| 213014 | momentum_engine, default | 2y |

**Totals over all 2,776 trades** (pooled across runs; the runs overlap in time, so this is a
descriptive sum):

| Gross P&L | Fees | Spread + slippage | Net P&L |
|---|---|---|---|
| −$1,572.33 | $5,172.48 | $1,551.74 | **−$8,296.55** |

**By strategy** (pooled; `backtest_by_strategy.csv`):

| Strategy | Trades | Gross | Net | Win % | Avg gross bp | Avg net bp |
|---|---|---|---|---|---|---|
| memory_match | 245 | −101.10 | −722.70 | 18.0 | −4.1 | −30.1 |
| momentum_30m | 2,348 | −290.69 | −5,939.17 | 23.4 | −1.3 | −27.3 |
| momentum_engine | 172 | −1,114.74 | −1,540.48 | 41.3 | −66.7 | −92.6 |
| rules | 11 | −65.80 | −94.19 | 18.2 | −60.0 | −85.9 |

**By asset** (pooled across strategies; per strategy × asset: `backtest_by_strategy_asset.csv`):

| Asset | Trades | Net P&L | Win % | Avg gross bp | Avg net bp |
|---|---|---|---|---|---|
| ADA | 537 | −1,137.9 | 28.7 | +3.1 | −22.9 |
| BNB | 174 | −595.1 | 19.5 | −10.0 | −35.9 |
| BTC | 178 | −435.6 | 19.7 | −0.2 | −26.2 |
| DOGE | 403 | −1,195.6 | 24.6 | −5.5 | −31.4 |
| ETH | 241 | −893.6 | 20.7 | −13.1 | −39.1 |
| LINK | 481 | −1,387.8 | 26.4 | −4.9 | −30.9 |
| SOL | 387 | −1,667.2 | 19.9 | −19.5 | −45.5 |
| XRP | 375 | −983.6 | 24.3 | −2.4 | −28.4 |

Every asset loses net. Gross results are near zero: the costs are the loss.

**Exit reasons** (`backtest_exit_reasons.csv`):

| Strategy | TIME | STOP | TARGET |
|---|---|---|---|
| memory_match | 215 | 26 | 4 |
| momentum_30m | 1,920 | 283 | 145 |
| momentum_engine | 117 | 48 | 7 |
| rules | 0 | 9 | 2 |

**Rejection reasons** (example, run 035254 dev): 16,428 opportunities, 192 accepted. Rejected:

| Reason | Count |
|---|---|
| `edge_below_costs` | 15,959 |
| `short_not_allowed` | 252 |
| `position_already_open` | 26 |
| `max_positions` | 1 |

Per-run counts are in `backtest_performance.csv`.

**Baselines:** equal-weight buy-and-hold returned −20.6% (80-day) and −32.6% / −24.1% (2-year
dev / val) over the same periods. Strategy percentile against random timing, from 0 (worst) to
100:

| Run | Dev | Val |
|---|---|---|
| memory_match, 80-day | 35 | 5 |
| momentum_30m, 80-day | 25 | 0 |
| momentum_30m, 2-year | 0 | 100 |
| momentum_engine S3 | 0 | 70 |

### 4.3 Excursion analysis (MFE / MAE, profit capture, giveback): computed for this audit

**How it was computed.** The engine does not record excursions, so `audit_metrics.py` (§8)
recomputed them from the stored 5-minute highs and lows. This was done only where the stored data
still matches the run's fingerprint. The window runs from the entry bar to the exit bar
inclusive, so the MFE is slightly overstated for STOP and TARGET exits.

**Definitions:**
- MFE / MAE: best and worst price excursion from entry, in bp.
- Capture: Σ gross bp ÷ Σ MFE bp, over trades with MFE > 0.
- Giveback: mean of (MFE − realised gross bp).

| Run / split | Avg MFE bp | Avg MAE bp | Capture | Avg giveback bp |
|---|---|---|---|---|
| memory_match 80-day dev / val | 30.5 / 31.1 | −29.4 / −47.9 | 0.9% / −34.3% | 31.6 / 46.1 |
| momentum_30m 80-day dev / val | 32.1 / 31.9 | −31.6 / −37.0 | 3.0% / −9.1% | 32.6 / 37.1 |
| momentum_30m 2y dev / val | 47.0 / 41.9 | −48.1 / −35.5 | −3.1% / 12.4% | 50.3 / 38.4 |
| momentum_engine S3 2y dev / val | 239.2 / 295.3 | −419.0 / −298.6 | −63.9% / 1.9% | 391.9 / 292.8 |
| rules (dip-with-volume) | **UNAVAILABLE** (its candles could not be matched to the stored data) | | | |

**Reading:** short-horizon trades typically go about 30–47 bp in favour at some point. They then
give nearly all of it back and close on the clock. This is the clearest *execution* inefficiency.

Whether a trailing or break-even exit would capture that excursion **net of 26 bp** is an open
question. It must be answered with a pre-registered study, not inferred from this table: the
excursion is symmetric (the MAE is just as large), which is what noise looks like.

---

## 5. How intelligent and autonomous is it?

| Question | Answer |
|---|---|
| Learns from historical and incoming data? | **Partly, in a narrow sense.** MEMORY is instance-based: every new labelled bar joins the pattern bank (walk-forward), and its calibration (one linear slope) is refitted every 288 bars. There is no model training beyond that. Parameters do not change by themselves. |
| Finds new patterns independently? | **No.** MEMORY matches pre-defined 30-minute return-shape features. New feature families were added by people, through studies. |
| Develops new strategies? | **No.** Strategies are written by a person (code or the English rule parser). EVOLVE searches only an allowlisted parameter grid that a person registered. |
| Backtests proposed strategies automatically? | **Yes.** Every saved strategy or EVOLVE configuration is backtested on the same simulator, with baselines and leakage audit. Studies run end-to-end from one command. |
| Recognises deteriorating performance? | **Reports it, does not act.** The paper digest and risk agents flag losses or errors. GUARDIAN halts new entries at 15% drawdown or 3% daily loss. Nothing re-tunes or switches strategy automatically (by design). |
| Adapts to changing markets? | **Minimally.** Trailing-volatility normalisation and walk-forward calibration adjust scale. There is no regime detection or switching. Monthly re-optimisation (study 010) made results worse. |
| Separates profitable opportunities from noise? | **Yes, as a filter; no edge to find.** The cost hurdle and the statistical protocol reject noise reliably: 1,262 of 1,262 paper candidates were rejected, correctly given the backtests. The system has not yet found anything profitable to let through. |

**Machine learning vs rules vs LLM:**

| Category | Components |
|---|---|
| Machine learning (non-parametric) | MEMORY weighted KNN; walk-forward linear calibration |
| Deterministic rules | MOMENTUM, ORDER FLOW features, rules engine, natural-language parser (`nl.py`, pattern matching), GUARDIAN, RADAR, EVOLVE search and statistics, the 5 agents, watchdog |
| LLM | **None in the running system.** Claude Code skills write labelled drafts for the owner, offline. |

---

## 6. Research findings to date (`reports/study_*_results.md`)

| Study | Question | Verdict |
|---|---|---|
| 002 | MEMORY tradeable at 30m–4h? | FAIL (val −1.3 bp, t −0.6) |
| 003 | MEMORY on 2 years, excess over market | Real but tiny edge, about 0.5 bp per signal (≈50× below costs). Not tradeable. |
| 004 | MOMENTUM, 360 configs | FAIL; about 1 bp short-term relative mean reversion |
| 007 | Taker order flow, 2 years | FAIL (val t −0.25) |
| 008 | 8 h – 3 day horizons, 120 configs | FAIL; test sealed |
| 009 | Toxicity → future volatility | S1 PASS (val t 4.9), S2 FAIL (+8.2% vs a 10% bar) |
| 010 | Walk-forward re-optimisation, 12 months | FAIL (−$1,294; 1.8th percentile of random) |
| **011** | **Toxicity on unseen forward data (82 days)** | **PASS**: +7.7% next-hour volatility (t 4.5), +16.1% next 4 h (t 5.6), all 8 assets |
| 012 | GUARDIAN toxicity veto | FAIL, but uninformative: its measure was capped by stops |
| EVOLVE cycle 1 | 324 memory_match exit/threshold configs | NO_CANDIDATE |
| 005 / 006 | Measured costs / book imbalance | Collecting; analysis ≥ 2026-12-25; no interim statistics by protocol |
| 013 | Redesigned toxicity veto | Collecting forward data; run ≥ 2027-03-12 |

**Research integrity notes:**
- **Corrected error:** the 2026-12-11 erratum fixed an over-optimistic "6 bp maker round trip".
  No verdict changed.
- **Spent holdout:** study 012 used `history_2y`'s test split, which therefore no longer counts as
  a holdout.

---

## 7. Test results and reproducibility

**Automated tests:** see `reports/external_audit/test_results.txt`. Result at audit time:
**205 passed, 0 failed, 0 skipped in 280 s** (2026-12-12, Python on Windows 11, commit 1de32be).

**Commit:** `1de32be3fa44eadcfdbcd94a3fd4623a79f4dab3` (code); the audit package commit is the
next one on `main`.

**Reproduce:**
```powershell
pip install -r requirements.txt
python -m pytest
cd backend
python -m cit.cli fetch                                    # 80-day dataset (public Binance data)
python -m cit.cli backtest                                 # default memory_match backtest, test sealed
python -m cit.cli fetch --dataset history_2y --start 2024-09-20 --end 2026-09-20
python -m cit.study003 search; python -m cit.study003 validate
python -m cit.study004 search; python -m cit.study004 validate
python -m cit.evolve status
python -m uvicorn cit.api.main:app --app-dir backend --port 8000   # from repo root
# dashboard: cd frontend; npm ci; npm run dev  -> http://localhost:3000
```

**How a saved run is replayed:** load `runs/<id>/summary.json`, then use
`config_for_replay(summary["config"])`. The data fingerprint is stored in each summary.

**Caveat:** fetching data again downloads current Binance history. Later exchange-side revisions
would change the fingerprint, and the stored summaries would show it.

---

## 8. Files in this package (`reports/external_audit/`)

| File | Content |
|---|---|
| `screenshots/01…11_*.png` | Every dashboard tab, captured from the running app on 2026-12-12 about 15:15 UTC |
| `paper_summary.json` | Paper ledger totals |
| `paper_trades.csv` | Paper trades (empty: none so far) |
| `paper_decisions.csv` | All 1,262 paper decisions with reason and score |
| `radar_latest_scan.json` | Latest RADAR scan (live public data, read-only) |
| `agents_latest_findings.json` | Latest rule-based agent findings |
| `event_log_recent.csv` | Last 200 events of the system event log |
| `backtest_performance.csv` | All metrics per run and split, including MFE/MAE, capture, giveback |
| `backtest_trades_all_runs.csv` | Every backtest trade (2,776), with signal metadata and computed MFE/MAE |
| `backtest_by_strategy.csv`, `backtest_by_strategy_asset.csv`, `backtest_exit_reasons.csv` | Breakdowns |
| `test_results.txt` | Full pytest output |
| `audit_metrics.py` | The script that produced the CSV/JSON files (read-only on runs, candles and the ledger) |

Excluded: `data/` (market data, 0.56 GB, re-fetchable) and `state/` (live process state). The
project uses **no credentials, keys or wallets**. A scan of the repository found none.

---

## 9. Unresolved issues

1. No profitable strategy. Costs exceed every measured short-horizon edge.
2. Exits lack trailing, break-even and deterioration logic for the main strategies. MFE and MAE
   are not recorded by the engine.
3. Sizing is fixed, not risk-based.
4. Backtests still use assumed costs (until study 005, ≥ 2026-12-25). Per-asset entry hurdles
   still use the assumed cost even under the measured model (documented in `ARCHITECTURE.md`).
5. The confirmed toxicity → volatility relationship is not used by any strategy or by GUARDIAN
   (veto off; study 013 pending).
6. No external read-only demo (§1).
7. **Dashboard bug:** the Overview "Latest backtest equity" legend says "MEMORY strategy" even when
   the latest run is another strategy. It is visible in screenshot 01. **Fixed 2026-12-13:** the
   legend now shows the run's strategy name (e.g. "momentum_engine equity").
8. Feed resilience: about 13 "connection aborted" errors in 24 h on 2026-12-11. They were
   recovered on the next tick, but there is no retry within the tick. **Fixed 2026-12-13:**
   `public_get` now retries dropped connections, 5xx and short 429s twice (0.5 s, 1.5 s); timeouts,
   bans and other 4xx are not retried. Order-book timestamps come from the successful attempt.
9. Single-machine dependency (laptop sleep or battery).

## 10. Recommended improvements (prioritised)

Each item is a suggestion for the owner. Any change to trading logic needs a pre-registered study
first (project rule).

1. **Attack the cost wall before adding speed.**
   - Adopt measured costs when study 005 reports.
   - Model the BNB fee discount (15 bp round trip).
   - Pre-register a *maker execution* study with a realistic fill and adverse-selection model.
   - Faster execution cannot help while costs exceed the edge by about 5×.
2. **Record MFE and MAE in `PortfolioSim`** and add optional exit types (trailing stop, break-even
   after +X bp, signal-decay exit) as allowlisted EVOLVE parameters. Then run one pre-registered
   cycle that tests whether they capture net excursion beyond noise.
3. **Use the one validated finding.** Volatility-scaled position sizing and stops driven by the
   toxicity forecast (study 011), as risk control rather than direction. This is in line with
   study 013.
4. **Volatility-targeted sizing** in place of the fixed 10%. **Built 2026-12-13, switched off**
   (`[execution] sizing = "vol_target"`); it needs a pre-registered study before it is used.
5. **Read-only external demo:** done, <https://mlacelleconstruction-png.github.io/crypto-intelligence-terminal/> (option A in §1). Refresh it after
   major milestones by re-running the export.
6. ~~Feed retry with backoff~~ and the Overview legend label: both done on 2026-12-13.
7. **Longer horizons and new information** only through new pre-registered studies. Short-horizon
   candle patterns have been tested exhaustively (studies 002–010) without an edge.
