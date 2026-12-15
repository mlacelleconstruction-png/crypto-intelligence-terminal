"""Configuration loading. TOML file -> nested dict -> typed dataclasses."""
from __future__ import annotations

import copy
import hashlib
import json
import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "default.toml"
ALLOWED_MODES = {"historical_simulation", "paper"}


@dataclass
class DataConfig:
    source: str = "binance_spot"
    interval: str = "5m"
    days: int = 80
    quote: str = "USDT"
    assets: list[str] = field(default_factory=lambda: ["BTC", "ETH"])
    data_dir: str = "data"
    stale_after_minutes: int = 15
    start_date: str = ""      # optional ISO date (UTC) to trim the stored dataset, e.g. "2026-10-01"
    end_date: str = ""        # optional ISO date (UTC), exclusive
    dataset: str = ""         # named dataset sub-folder ("" = the original 80-day dataset)


@dataclass
class MemoryConfig:
    returns_per_vector: int = 6
    horizon_bars: int = 6
    k: int = 40
    bandwidth: float = 1.0
    novelty_threshold: float = 1.40
    agreement_threshold: float = 0.12
    normalization: str = "trailing_vol"
    vol_window: int = 288
    embargo_bars: int = 6
    pool_assets: bool = True
    dedupe: str = "asset_time"
    min_neighbor_separation_bars: int = 3
    rebuild_every_bars: int = 288
    min_bank_size: int = 2000
    feature_set: str = "returns6"          # returns6 | returns6+context
    context_weight: float = 1.0
    calibration: str = "none"              # none | walk_forward
    calibration_min_samples: int = 2000


@dataclass
class SplitConfig:
    dev_frac: float = 0.6
    val_frac: float = 0.2
    test_frac: float = 0.2
    embargo_bars: int = 12
    warmup_frac: float = 0.25


@dataclass
class StrategyConfig:
    name: str = "memory_match"
    allow_short: bool = False
    cost_multiple: float = 1.0
    min_edge_bps: float = 0.0
    hold_bars: int = 6
    stop_loss_bps: float = 80.0
    take_profit_bps: float = 120.0
    rules: str = ""                  # JSON rule spec (cit/rules.py) used when name = "rules"


@dataclass
class ExecutionConfig:
    starting_capital: float = 10_000.0
    fee_bps: float = 10.0
    half_spread_bps: float = 1.0
    slippage_bps: float = 2.0
    position_fraction: float = 0.10
    max_positions: int = 4
    # Study 005 consequence (added 2026-12-11). "assumed": half_spread + slippage for every asset
    # (behaviour before this field existed). "measured": per-asset spread+slippage per side from
    # study 005's adopted costs, copied into `measured_cost_bps` when the config is loaded, so every
    # saved run carries the exact numbers it used and replays without reading the results file.
    cost_model: str = "assumed"
    measured_cost_bps: dict = field(default_factory=dict)
    # Position sizing (added 2026-12-13). "fixed": position_fraction x equity for every trade
    # (behaviour before this field existed). "vol_target": position_fraction x equity x
    # clip(vol_target_bps / sigma, vol_min_mult, vol_max_mult), sigma = std of the asset's 5m log
    # returns over the last vol_lookback_bars closes up to the decision bar (causal), capped at
    # risk.max_position_fraction x equity. No estimate (under vol_min_valid of the window) -> no trade.
    # vol_target_bps = 15 is the cross-asset median of daily-window 5m std on history_80d's dev
    # split (BTC/BNB ~10.5, ADA ~24). Untested: not validated by any study.
    sizing: str = "fixed"
    vol_target_bps: float = 15.0
    vol_lookback_bars: int = 288
    vol_min_mult: float = 0.5
    vol_max_mult: float = 2.0
    vol_min_valid: float = 0.8

    @property
    def assumed_side_cost_bps(self) -> float:
        return self.half_spread_bps + self.slippage_bps

    def side_cost_bps(self, asset: str) -> float:
        """Spread + slippage per side for one asset (fee excluded)."""
        if self.cost_model == "assumed":
            return self.assumed_side_cost_bps
        if asset not in self.measured_cost_bps:
            raise ValueError(f"cost_model = measured but no measured cost for {asset!r}")
        return float(self.measured_cost_bps[asset])

    def side_costs_bps(self, assets) -> np.ndarray:
        return np.array([self.side_cost_bps(a) for a in assets], dtype=float)

    @property
    def round_trip_cost_bps(self) -> float:
        """Assumed round trip; strategy entry hurdles use this in every cost model (see ARCHITECTURE)."""
        return 2.0 * (self.fee_bps + self.half_spread_bps + self.slippage_bps)


@dataclass
class RiskConfig:
    max_gross_exposure: float = 0.5
    max_position_fraction: float = 0.2
    max_daily_loss_frac: float = 0.03
    max_drawdown_frac: float = 0.15
    min_quote_volume_30m: float = 50_000.0
    emergency_stop: bool = False
    allow_leverage: bool = False
    toxicity_veto: bool = False       # study 012: no new entries while 1-day toxicity pct_288 >= 0.90


@dataclass
class BaselineConfig:
    random_seeds: int = 20


@dataclass
class MomentumConfig:
    """MOMENTUM engine strategy settings (definitions: reports/study_004_protocol.md)."""
    family: str = "trend"          # trend | accel | breakout | rel (study 008)
    param: int = 48                # L: trend 6/12/48/288/2016, accel 6/12/48, rel 48/288/2016; N: breakout 48/288/2016
    threshold: float = 1.5         # z threshold (ignored for breakout)
    gate: str = "none"             # none | volume | volatility
    gate_level: float = 1.5
    sign: int = 1                  # +1 continuation, -1 reversal
    horizon_bars: int = 12         # hold / label horizon
    min_history: int = 200         # past labelled signals needed before the cost check can pass
    vol_window: int = 288


@dataclass
class LiveConfig:
    """Phase 2 public live data + paper trading. Public GET endpoints only, never credentials."""
    strategy: str = "memory_match"        # memory_match | momentum_30m (paper ledger only)
    bootstrap_days: int = 30              # recent history fetched at start-up to seed MEMORY
    max_history_days: int = 60            # trailing window kept in memory
    bar_delay_seconds: float = 8.0        # wait after a bar closes before fetching it
    snapshot_every_seconds: float = 60.0  # order-book / funding snapshot cadence
    book_limit: int = 100                 # order-book levels per side (TOML: 1000 since study 005)
    derivatives: bool = True              # record public perp funding / open interest (read-only)
    keep_awake: bool = False              # Windows: block idle sleep while the loop runs (TOML: on)
    agents_every_minutes: float = 0.0     # run the rule-based agents (cit/agents.py) this often; 0 = off


@dataclass
class FundingPairConfig:
    """Study 016 (reports/study_016_protocol.md): a second PAPER book that holds study 015's H1 pair
    (the 2 lowest-funding coins, rebalanced each Monday) beside the main paper strategy. Paper only.
    Off by default; left out of Config.hash() so backtest and run hashes do not change."""
    enabled: bool = False


@dataclass
class ProjectConfig:
    name: str = "Autonomous Crypto Intelligence Terminal"
    mode: str = "historical_simulation"


@dataclass
class Config:
    project: ProjectConfig = field(default_factory=ProjectConfig)
    data: DataConfig = field(default_factory=DataConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    splits: SplitConfig = field(default_factory=SplitConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    baselines: BaselineConfig = field(default_factory=BaselineConfig)
    live: LiveConfig = field(default_factory=LiveConfig)
    momentum: MomentumConfig = field(default_factory=MomentumConfig)
    funding_pair: FundingPairConfig = field(default_factory=FundingPairConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def hash(self) -> str:
        d = self.to_dict()
        del d["funding_pair"]                   # added 2026-12-15: a paper-only book, never part of a run's identity
        if not d["strategy"]["rules"]:          # added 2026-12-10: keep every earlier config hash unchanged
            del d["strategy"]["rules"]
        if d["execution"]["cost_model"] == "assumed" and not d["execution"]["measured_cost_bps"]:
            del d["execution"]["cost_model"], d["execution"]["measured_cost_bps"]   # added 2026-12-11, same reason
        blob = json.dumps(d, sort_keys=True).encode()
        return hashlib.sha256(blob).hexdigest()[:12]

    def validate(self) -> None:
        if self.project.mode not in ALLOWED_MODES:
            raise ValueError(f"mode {self.project.mode!r} not allowed; only {sorted(ALLOWED_MODES)}")
        if self.risk.allow_leverage:
            raise ValueError("Leverage is disabled in this system and cannot be enabled by config.")
        s = self.splits
        if abs(s.dev_frac + s.val_frac + s.test_frac - 1.0) > 1e-9:
            raise ValueError("split fractions must sum to 1")
        m = self.memory
        if m.k < 1 or m.bandwidth <= 0 or m.returns_per_vector < 1 or m.horizon_bars < 1:
            raise ValueError("invalid memory parameters")
        if m.normalization not in {"trailing_vol", "none"}:
            raise ValueError("normalization must be trailing_vol or none")
        if m.dedupe not in {"none", "asset_time", "time"}:
            raise ValueError("dedupe must be none, asset_time or time")
        if m.feature_set not in {"returns6", "returns6+context"}:
            raise ValueError("feature_set must be returns6 or returns6+context")
        if m.calibration not in {"none", "walk_forward"}:
            raise ValueError("calibration must be none or walk_forward")
        if not 1 <= self.live.book_limit <= 5000:
            raise ValueError("live.book_limit must be 1..5000 (Binance public depth limit)")
        if self.live.strategy not in {"memory_match", "momentum_30m", "momentum_engine", "rules"}:
            raise ValueError("live.strategy must be memory_match, momentum_30m, momentum_engine or rules")
        if self.live.strategy == "rules" and self.strategy.name != "rules":
            raise ValueError("live.strategy = rules needs strategy.name = rules and a strategy.rules spec")
        mo = self.momentum
        if mo.family not in {"trend", "accel", "breakout", "rel"} or mo.gate not in {"none", "volume", "volatility"} \
                or mo.sign not in (1, -1) or mo.horizon_bars < 1:
            raise ValueError("invalid [momentum] settings")
        allowed = {"trend": (6, 12, 48, 288, 2016), "accel": (6, 12, 48), "breakout": (48, 288, 2016),
                   "rel": (48, 288, 2016)}[mo.family]
        if mo.param not in allowed:
            raise ValueError(f"momentum.param for {mo.family} must be one of {allowed}")
        if self.live.bootstrap_days > self.live.max_history_days:
            raise ValueError("live.bootstrap_days must be <= live.max_history_days")
        if self.strategy.name not in {"memory_match", "momentum_30m", "momentum_engine", "rules"}:
            raise ValueError("strategy.name must be memory_match, momentum_30m, momentum_engine or rules")
        if self.strategy.name == "rules":
            from .rules import parse_spec
            parse_spec(self.strategy.rules)
        ex = self.execution
        if ex.cost_model not in {"assumed", "measured"}:
            raise ValueError("execution.cost_model must be assumed or measured")
        if ex.cost_model == "measured":
            missing = [a for a in self.data.assets if a not in ex.measured_cost_bps]
            if missing:
                raise ValueError(f"cost_model = measured: no study 005 cost for {missing} "
                                 "(study 005 must report first; see cit/costs.py)")
            low = {a: v for a, v in ex.measured_cost_bps.items()
                   if not (np.isfinite(v) and v >= ex.assumed_side_cost_bps - 1e-12)}
            if low:
                raise ValueError(f"measured costs may never be below the assumed {ex.assumed_side_cost_bps} bp "
                                 f"(study 005 protocol): {low}")
        if ex.sizing not in {"fixed", "vol_target"}:
            raise ValueError("execution.sizing must be fixed or vol_target")
        if not (ex.vol_target_bps > 0 and ex.vol_lookback_bars >= 12 and 0 < ex.vol_min_mult <= ex.vol_max_mult
                and 0 < ex.vol_min_valid <= 1):
            raise ValueError("invalid vol_target sizing parameters")
        if self.execution.position_fraction > self.risk.max_position_fraction + 1e-12:
            raise ValueError("position_fraction exceeds risk.max_position_fraction")


_SECTIONS = {
    "project": ProjectConfig, "data": DataConfig, "memory": MemoryConfig, "splits": SplitConfig,
    "strategy": StrategyConfig, "execution": ExecutionConfig, "risk": RiskConfig, "baselines": BaselineConfig,
    "live": LiveConfig, "momentum": MomentumConfig, "funding_pair": FundingPairConfig,
}


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def from_dict(d: dict[str, Any]) -> Config:
    kwargs = {}
    for name, cls in _SECTIONS.items():
        section = d.get(name, {}) or {}
        known = {f.name for f in fields(cls)}
        unknown = set(section) - known
        if unknown:
            raise ValueError(f"unknown keys in [{name}]: {sorted(unknown)}")
        kwargs[name] = cls(**section)
    cfg = Config(**kwargs)
    cfg.validate()
    return cfg


def config_for_replay(saved: dict[str, Any]) -> Config:
    """Rebuild the config of a saved run (`summary.json["config"]`) to reproduce it.

    Do NOT layer it over today's TOML: a run saved before a setting existed would silently pick up
    the current file's value (e.g. memory.calibration = walk_forward) instead of the behaviour it
    actually ran with. Missing fields take the code defaults, which are the pre-feature behaviour."""
    return from_dict(saved)


def load_config(path: Path | str | None = None, overrides: dict | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    merged = deep_merge(raw, overrides or {})
    ex = merged.get("execution", {})
    if ex.get("cost_model") == "measured" and not ex.get("measured_cost_bps"):
        from .costs import study005_costs
        merged = deep_merge(merged, {"execution": {"measured_cost_bps": study005_costs()}})
    return from_dict(merged)
