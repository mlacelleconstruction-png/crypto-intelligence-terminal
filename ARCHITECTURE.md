# Architecture

## Principles

1. **Fast path is deterministic.** Signals, risk checks and simulated execution are NumPy/Python
   arithmetic. No LLM call sits on the decision path. Research agents (rule-based watchers and Claude Code
   skills) run asynchronously and only report or draft; any change they suggest still needs a
   pre-registered study and the owner.
2. **No look-ahead, provably.** Every stage is causal and audited (see "Leakage controls").
3. **Nothing fabricated.** Every displayed number comes from stored market data or a saved run.
   Synthetic data is labelled `SYNTHETIC` end-to-end. Unimplemented engines report `NOT_IMPLEMENTED`.
4. **Guardian has the last word.** Orders exist only if `Guardian.check()` returned no reasons.

## Data flow

```text
Binance public klines ──► data/raw/<source>/5m/*.parquet + manifest.json (sha256, validation)
        │
        ▼
validate_candles ─ duplicates / misaligned / gaps / NaN / OHLC consistency / stale  → invalid bars = NaN
        │
        ▼
Panel (T × A aligned matrices) ──► features.build_features ──► FeatureSet (X, y, label_ready)
        │                                                          │
        │                                                          ▼
        │                                    MemoryEngine.evaluate (walk-forward KD-tree)
        │                                                          │  MATCH/SPLIT/NOVEL, p_up, E[r], n_eff
        ▼                                                          ▼
run_backtest  ◄──── strategies.memory_match (cost hurdle) ◄────────┘
   │  close t: Guardian.check → approved orders → fill at open t+1
   ▼
metrics + baselines (buy&hold, naive momentum, random timing) + signal_quality
   ▼
runs/<run_id>/ ──► FastAPI (/api/*, /ws/events) ──► Next.js command centre
```

## Package map (`backend/cit`)

| Module | Responsibility |
|---|---|
| `config.py` | TOML → dataclasses, validation (mode, leverage, split sums), config hash |
| `data/sources.py` | Binance (primary) and Bybit (fallback) public kline fetchers |
| `data/validate.py` | Data-quality checks, masks invalid bars, staleness |
| `data/store.py` | Parquet storage, manifest, `Panel`, optional date trimming |
| `data/synthetic.py` | Labelled synthetic fixtures (random walk, optional planted pattern) |
| `features.py` | Return vectors, trailing-vol normalisation, forward labels |
| `engines/memory.py` | MEMORY weighted KNN |
| `engines/guardian.py` | GUARDIAN vetoes |
| `engines/registry.py` | Honest engine status for the UI |
| `strategies.py` | memory_match, momentum_30m baseline, random baseline |
| `backtest/engine.py` | Bar-by-bar portfolio simulation |
| `backtest/metrics.py` | Performance statistics, buy & hold |
| `evaluation.py` | Signal hit rate, thinned z-score, calibration |
| `splits.py` | Chronological splits, embargo, test-seal log |
| `pipeline.py` | Reproducible end-to-end run |
| `events.py` | Append-only event log (state/events.jsonl) + in-memory buffer |
| `api/main.py` | FastAPI app |

## MEMORY engine

At the close of bar *t* for asset *a*:

* `r_i = ln(C_i / C_{i-1})`; scale `s_t = std(r_{t-288} … r_{t-1})` (past only).
* `x_t = [r_{t-5} … r_t] / s_t` (6-D, 30-minute pattern), label `y_t = ln(C_{t+6} / C_t)`.
* A memory *i* is eligible for query *q* iff `t_i + 6 (label known) + embargo(6) ≤ q`.
* K = 40 nearest eligible memories by Euclidean distance, pooled across assets, de-duplicated so at
  most one memory per (asset, 3-bar bucket) — limits near-identical overlapping windows.
* `w = exp(−d²/h²)`, h = 1.0 (computed as `exp(−(d² − d_min²)/h²)` — identical ratios, no underflow).
* `p_up`, `p_down`, `E[r]`, mean distance, Kish `n_eff`, and a cluster-adjusted `n_eff` that merges
  neighbours from the same 30-minute window across assets.
* NOVEL if mean distance > 1.40; else MATCH if |½(p_up − p_down)| ≥ 0.12; else SPLIT.

Speed: a KD-tree over memories eligible at each 288-bar block start, plus brute force over memories
that became eligible inside the block; candidates beyond the tree's k-th distance are discarded and
the search widened if needed, so the result is **exactly** the brute-force answer (tested).
120k queries over a 184k-vector memory take ≈35 s on an i5-13420H.

## Leakage controls

| Risk | Control | Test |
|---|---|---|
| Future data in features | rolling/shift only; scale from bars < t | `test_features_are_causal_under_future_perturbation` |
| Premature labels | eligibility `label_ready + embargo ≤ q`; per-run audit column `max_neighbour_eligible_from ≤ t`, run aborts otherwise | `test_no_leakage_and_no_self_match`, pipeline audit |
| Self-matching / overlapping windows | implied by eligibility (≥ 12 bars gap) | same |
| Normalisation leakage | trailing per-bar scale, no global fit | perturbation tests |
| End-to-end causality | changing every price after bar 1800 leaves all signals ≤ 1800 unchanged | `test_signals_unchanged_when_future_prices_change` |
| Overlapping observations | thinned hit-rate & z-score, cluster n_eff, neighbour de-dup | `test_effective_sample_size_and_cluster_adjustment` |
| Execution look-ahead | decide at close t, fill at open t+1, stop-before-target | backtest tests |
| Test-set reuse | test split sealed unless `--unseal-test`; every unseal logged with config hash | `test_test_split_sealed_by_default` |

## Splits

Chronological: development 60% (first 25% = memory warm-up, no trading) → 12-bar embargo →
validation 20% → 12-bar embargo → sealed test 20%. Memory is walk-forward: a query may use any
earlier memory whose label is known, including memories from earlier splits.

## Backtester

Signal at close *t* → Guardian → fill at open *t+1* ± (half-spread + slippage) + fee. Exits: stop
(checked first, gaps fill at the worse open), target (exact), time exit at close of bar
`entry + hold − 1`, forced exit at period end. Equity marked to market each close. Long-only by
default (spot, no borrowing).

## Storage

Local files now: Parquet for candles/decisions/signals, JSON for summaries/state, JSONL for events.
Migration path: candles → PostgreSQL/TimescaleDB when live ingestion starts; events and job state →
Redis streams when multiple workers exist. All access goes through `data/store.py`, `events.py`
and the API, which keeps that migration local.

## Decisions log

* **2026-12-08** Binance spot klines chosen as primary historical source: Kraken OHLC returns only
  the latest 720 candles and Hyperliquid `candleSnapshot` only the latest 5000 (~17 days at 5m),
  both verified live; neither covers 80 days. Bybit kept as fallback.
* **2026-12-08** Pooled cross-asset memory by default (more history per query); per-asset mode
  available via `memory.pool_assets = false`.
* **2026-12-08** Trailing-volatility normalisation (causal) instead of a dev-period global scale, so
  thresholds like 1.40 keep their meaning across volatility regimes.
* **2026-12-09** Random-timing baseline matched to the strategy's accepted trade count.
* **2026-12-09** Final test split left sealed after the first run: validation showed no edge, so
  spending the hold-out would only add a multiple-testing burden.
* **2026-12-09** Research studies are pre-registered (protocol committed before results), select on
  development only (`study.select` asserts it never sees validation columns) and touch validation
  once. Study 002 failed all criteria; test split still sealed.
* **2026-12-09** Walk-forward calibration (`calibration.py`) is the default: refit every 288 bars on
  labels eligible by the block start; audited like neighbours (`cal_max_label_eligible ≤ t`).
  Strategies use the calibrated E[r] for the cost hurdle; blocks without enough history do not trade.
* **2026-12-09** Signals are scored as **excess over the cross-sectional mean** forward return of
  assets with a known label (evaluation only, never a feature), so market direction cannot pose as
  skill. Datasets are named (`data/raw/<source>/<interval>/<dataset>`); the 2-year dataset has its
  own sealed test split (2026-04-27 → 2026-09-20).
* **2026-12-11** Per-asset execution costs (`execution.cost_model`, `cit/costs.py`).
  - **Default `assumed`:** half_spread + slippage for every asset, the old behaviour. The field is
    left out of the config hash, so earlier hashes are unchanged.
  - **`measured`:** `load_config` copies study 005's adopted per-asset costs into
    `execution.measured_cost_bps`.
    - Each saved run therefore carries its own numbers; `config_for_replay` never reads the
      results file.
    - Validation rejects a missing asset or a cost below the assumption.
  - **What uses it:** `PortfolioSim` (backtest and paper fills and exits) and the buy-and-hold
    baseline charge each asset its own cost.
  - **What does not:** strategy entry hurdles (`edge_below_costs`) still use the assumed round
    trip.
    - Under the measured model a strategy may therefore enter trades whose real cost is higher
      than its hurdle.
    - The simulator charges the real cost, so results stay honest. Per-asset hurdles would be a
      strategy change, made separately.
* **2026-12-11** Research agents.
  - **Rule-based (`cit/agents.py`):** five deterministic watchers over files the system already writes.
    - Inputs: the paper heartbeat and ledger, market.db, the event log, `reports/` and
      `runs/test_seal.json`. Studies 005/006 are read through their own progress-only `status()`.
    - Output: `state/agents/latest.json`.
    - Newly raised ACTION/WARN/ALERT findings go to the event log, de-duplicated by agent, key and
      level.
    - Run by the paper loop every `live.agents_every_minutes` (code default 0 = off; TOML 15),
      `GET /api/agents` (recomputes when older than 20 min), and `python -m cit.agents`.
  - **AI (`.claude/skills/*`):** Claude Code skills that write labelled drafts to
    `reports/agents/ai/`. The API only lists them; nothing on the decision path reads them.
* **2026-12-11** GUARDIAN `risk.toxicity_veto` (default off).
  - Rejects entries while `pct_288 >= 0.90`, with reason `high_toxicity`.
  - pct is computed once per panel, keyed by its length and first/last bar, and cached on it.
  - If the percentile is unavailable, the rule never vetoes.
  - Study 012 runner: random entries; the R arm is compared with a placebo matched per asset.
* **2026-12-11** Study 011 (`cit/study011.py`).
  - Re-uses study 009's evaluator, features, outcome and clustered OLS unchanged; a test asserts
    identical arrays and estimates.
  - Range: an explicit evaluation range on the new `forward_2026q4` dataset. Warm-up bars serve
    as trailing inputs only.
  - Statistics: Holm step-down across the two pre-registered hypotheses.
* **2026-12-11** Walk-forward optimiser (`cit/wfo.py`).
  - **Folds:** train [s − W, s), test [s, s + S), stepping by S.
  - **Each fold:** backtest every configuration on the training window, pick the best training net
    P&L (or CASH if none is positive), and trade it on the test window.
  - **Candidates:** computed once per configuration over the whole range. This is valid because
    the MOMENTUM walk-forward estimates are causal; a test proves that fold choices are unchanged
    when every later bar is perturbed.
  - **What may vary:** EVOLVE's allowlist plus the `rel` family. Costs, risk, sizing and data must
    be identical across configurations.
  - **Baselines:** fixed base, buy-and-hold, random configuration per fold (distribution) and
    hindsight best (bound). Supports `momentum_engine` only.
* **2026-12-10** Embedded storage (`cit/db.py`, SQLite WAL, standard library).
  - **Event log:** `state/cit.db`. The paper loop and API are separate processes; before this the
    API read `events.jsonl` only at startup and never saw later paper-loop events. The old file was
    imported once and is no longer written.
  - **Market store:** `data/live/market.db`.
    - `snapshots` is a mirror of `data/live/<kind>/*.jsonl`, synced after every append from
      per-file byte offsets (complete lines only), so it can always be rebuilt from the files.
      `recorder.load` (JSONL) is what the pre-registered studies use; `recorder.load_indexed`
      (mirror) is what the dashboard uses. Verified equal on the real recordings.
    - `candles` holds every completed live candle the paper loop fetches
      (`PaperTrader(candle_store=...)`; off by default, so tests and replays write nothing).
  - **Why not DuckDB / PostgreSQL:** DuckDB allows only one process to open a file for writing, with
    no concurrent readers in other processes. The loop writes while the API reads, which SQLite WAL
    supports. Historical research datasets stay in parquet.
* **2026-12-10** Study 008: long horizons.
  - `momentum_features(extra=((family, param), ...))` adds trend 288/2016, breakout 2016 and the
    new `rel` family (relative strength vs the cross-sectional mean) only when asked; the default
    set is unchanged. `features_for(panel, cfg.momentum)` is what the strategy and pipeline use.
  - `split_embargo` for `momentum_engine` adds lookback + horizon when the lookback exceeds the
    volatility window or the horizon exceeds 24 bars (unchanged for the study 004 range).
  - New statistic for long horizons: excess t clustered by non-overlapping H-bar calendar blocks.
* **2026-12-10** OR conditions and rule exits.
  - **Spec:** `any_of` (entry) and `exit_any_of` (exit) are OR-lists of AND-groups. The old
    `conditions` form is still accepted as one group, so saved strategies and runs are unchanged.
  - **Exit timing:** an exit rule true at the close of bar u closes an open position at u+1 open
    (reason `RULE`), before that bar's stop/target. Stop, target and the maximum hold still apply.
    `PortfolioSim.step(exit_assets=…)`; pending exits are saved in the paper ledger.
  - **Expected return:** each earlier signal is measured to its own exit (first exit signal within
    the hold, else the time exit) and counted only once that exit is known. Without an exit rule
    this equals the previous estimate exactly (test).
  - **Parser:** text after the first "sell/exit/close when" is the exit clause; each standalone "or"
    starts a new alternative in its clause. An "or" or "sell when" with no condition after it blocks
    saving.
* **2026-12-10** Paper loop runs a saved strategy.
  - **Selection:** `state/paper/selection.json`, written by `POST /api/paper/start {strategy_id}`
    only while the loop is stopped.
  - **What carries over:** only `[strategy]`, `[memory]` and `[momentum]`. Costs, sizing, risk and data
    always come from the TOML and the risk overrides (`trader_overrides`).
  - **Assets:** the loop's panel, data collection and RADAR keep every configured asset. A rule trades
    its own assets, computed on `Panel.select_assets` so the walk-forward estimate pools exactly the
    assets its backtest pooled.
  - **MEMORY:** kept current for RADAR (`radar_memory`) even when the strategy does not use it.
  - **Ledger:** carries `strategy_key`. A different key archives the ledger to `state/paper/archive/`
    instead of mixing strategies. Ledgers written before this change resume when the strategy name
    matches.
  - **Tie-breaks:** candidates with equal scores are now ordered stably (by asset) in both the
    backtester and paper. Two saved runs were re-run and reproduce exactly.
* **2026-12-10** Natural-language strategies.
  - **Parser:** `cit/nl.py` is a deterministic, pattern-based reader with no LLM. It turns text into a
    JSON rule spec stored in `[strategy] rules` with `name = "rules"` (`cit/rules.py`). It reports
    every matched phrase, every assumed default, every unrecognised word (which blocks saving) and
    every refusal (leverage, short, real money, sizing, risk or GUARDIAN changes).
  - **Features:** all causal (perturbation tests); conditions are ANDed.
  - **Expected return:** the walk-forward mean H-bar return of earlier signals of the same rule (same
    method as `momentum_engine`). It must beat the cost hurdle unless the user turns the cost filter
    off.
  - **Pipeline:** MEMORY is computed only when a rule uses it. The split embargo is the rule lookback
    plus the hold time.
  - **Config hash:** `Config.hash()` drops an empty `rules` field, so every earlier hash is unchanged.
* **2026-12-10** EVOLVE (`cit/evolve.py`, protocol `reports/evolve_protocol.md`). A cycle is a
  hash-locked registration (allowlisted strategy parameters only, plus the incumbent config and the
  data fingerprint). It runs search → screen → forward:
  - **Search:** dev only; MEMORY signals computed once, then every configuration is backtested with
    the same PortfolioSim.
  - **Screen:** one look, recomputed independently by `run_pipeline`. The dev numbers must reproduce
    exactly (gate R0). The threshold z(1 − α_k) uses α_k = 0.05·6/(π²k²) over every screen ever run;
    the ledger is `reports/evolve/ledger.json`, and the look is counted before computing.
  - **Forward:** only bars that opened after the proposal was frozen, fetched via the public feed,
    with no statistics before 14 days.
  EVOLVE writes only `reports/evolve/` and run folders; it never edits config or the paper loop.
* **2026-12-10** RADAR (`engines/radar.py`) runs in the paper loop after each new bar and after the
  minute's order-book snapshot. It is a pure, read-only function of the live panel, the latest book and
  funding snapshots, and MEMORY's latest reading: it never changes decisions or the ledger.
  Opportunity = MEMORY calibrated E[r] in signal direction − 2 × (fee + measured $1k cost);
  tradeable rows rank first. Activity = max over features of each feature's percentile against the asset's own
  history, raised to the k-th power so an ordinary bar scores ~0.5. Output: `state/radar/latest.json`
  (dashboard) and `data/live/radar/*.jsonl` (every scan, for later evaluation).
* **2026-12-10** The paper loop holds an idle-sleep block while it runs (`live.keep_awake`), and
  its status write tolerates a locked `runner.json` (Windows readers block `os.replace`).
* **2026-12-10** Order-book collector v2 (study 005): 1,000 levels; per snapshot the cost vs mid
  of $1k/$10k/$100k market orders from walking the book (`None` = book too thin, censored);
  depth beyond the visible book is `None`, not a truncated number. Levels are not stored.
  v1 (100 levels) spanned ~3 bp for BTC, so its 10/25 bp depth was understated.
* **2026-12-10** GUARDIAN's stale-data check reads only its look-back window. `Panel.valid` is a
  computed property over the whole panel; calling it per candidate made 2-year backtests take
  29 min instead of 10 s. Avoid `Panel.valid` in per-bar code.
* **2026-12-10** The paper loop is an independent process. On Windows the API starts it via WMI
  (`Win32_Process.Create`, `pythonw`), so restarting or killing the API server's process tree
  cannot stop paper trading (an earlier child-process launch died with the API). "Running" means
  a heartbeat under 120 s **and** a live pid, checked without signalling it. The loop writes a
  `starting` heartbeat before its ~1 min history bootstrap.
* **2026-12-10** MOMENTUM engine (`engines/momentum.py`) computes all signals as (T, A) arrays from
  trailing windows. Its strategy has no fitted model: the expected return of a candidate is the
  walk-forward mean of earlier same-kind signals whose labels were known, so the cost check is
  causal and parameter-free. Momentum runs use a 312-bar split embargo (longest lookback +
  horizon) and skip the MEMORY search.
* **2026-12-10** Phase 2 live layer (`cit/live`). Public GET-only feeds behind a host/path
  allowlist; a test scans `cit/` for order endpoints and credential handling. Paper trading
  drives the backtester's own `PortfolioSim`, so paper and historical results follow identical
  rules (verified trade-for-trade). Live decisions happen only on the newest completed bar with a
  fresh feed. Bars missed while offline are replayed for exits only. The ledger persists by
  timestamp because bar indices shift as the live window rolls. REST polling (not websockets)
  was chosen: 5-minute decisions don't need tick latency, and polling is simpler to make
  restart-safe.
* **2026-12-09** Split embargo is max(config, H + L) so no label or pattern window straddles splits.
* **2026-12-15** Study 016 `funding_pair` paper book (`cit/live/funding_pair.py`).
  - **Separate book:** a second `PortfolioSim` + `Guardian` with its own ledger (`state/paper/funding_pair/`),
    driven from `PaperTrader.tick` after the main ledger is saved. It never writes the main ledger (test: byte
    identical) and any exception is caught there, so it cannot stop paper trading or data collection.
  - **Signal:** study 015's `f7_at` and `pick` on funding prints downloaded at decision time from
    `/fapi/v1/fundingRate` ([Monday − 8 d, Monday)); decision at the first fresh bar within 24 h of Monday 00:00.
  - **Holding:** signal exits for coins that drop out, new candidates for coins that join; no stop, target or time
    exit (hold 10^8 bars). `BookSim.load_state` maps timestamps to bar indices arithmetically, because a weekly hold
    can outlive the 60-day live candle window, where `PortfolioSim.load_state`'s lookup would fail.
  - **No cost hurdle:** `edge_below_costs` belongs to `memory_match`; the weekly strategy's costs were tested by
    study 015. GUARDIAN checks all apply.
  - **Config:** `[funding_pair] enabled` is a new top-level section, which code from before ignores, and it is
    excluded from `Config.hash()`.

