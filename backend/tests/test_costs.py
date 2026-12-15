"""Measured per-asset costs (study 005 consequence): opt-in, never below the assumption, replayable."""
import dataclasses
import json

import numpy as np
import pandas as pd
import pytest

from cit import config as C
from cit import costs
from cit.backtest.engine import run_backtest
from cit.backtest.metrics import buy_and_hold
from conftest import flat_ohlc, make_panel

ASSETS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"]


def _results(tmp_path, costs_by_asset, label="CONFIRMATORY"):
    p = tmp_path / "results.json"
    p.write_text(json.dumps({"study": "005", "label": label,
                             "primary": [{"asset": a, "adopted_cost_bps": c} for a, c in costs_by_asset.items()]}))
    return p


def _measured(cfg, m):
    return dataclasses.replace(cfg, execution=dataclasses.replace(cfg.execution, cost_model="measured",
                                                                  measured_cost_bps=m))


def cand(t, asset=0):
    return pd.DataFrame([{"t": t, "asset": asset, "direction": 1, "score": 1.0, "exp_ret": 0.01}])


def test_default_is_assumed_and_config_hash_unchanged(cfg):
    assert cfg.execution.cost_model == "assumed"
    assert cfg.execution.side_cost_bps("BTC") == cfg.execution.half_spread_bps + cfg.execution.slippage_bps
    d = cfg.to_dict()
    del d["execution"]["cost_model"], d["execution"]["measured_cost_bps"]
    del d["funding_pair"]                                  # added 2026-12-15 (study 016), same rule
    if not d["strategy"]["rules"]:
        del d["strategy"]["rules"]
    import hashlib
    assert cfg.hash() == hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]


def test_measured_requires_every_asset_and_never_below_assumption(cfg):
    with pytest.raises(ValueError, match="no study 005 cost"):
        _measured(cfg, {"BTC": 3.0}).validate()
    with pytest.raises(ValueError, match="never be below"):
        _measured(cfg, {a: (2.0 if a == "ETH" else 4.0) for a in ASSETS}).validate()
    _measured(cfg, {a: 4.0 for a in ASSETS}).validate()
    bad = dataclasses.replace(cfg, execution=dataclasses.replace(cfg.execution, cost_model="guess"))
    with pytest.raises(ValueError, match="cost_model"):
        bad.validate()


def test_load_config_copies_study005_costs_and_replay_needs_no_file(tmp_path, monkeypatch):
    m = {a: 3.0 + i for i, a in enumerate(ASSETS)}
    monkeypatch.setattr(costs, "RESULTS", _results(tmp_path, m))
    cfg = C.load_config(overrides={"execution": {"cost_model": "measured"}})
    assert cfg.execution.measured_cost_bps == m and cfg.execution.side_cost_bps("LINK") == 10.0
    monkeypatch.setattr(costs, "RESULTS", tmp_path / "gone.json")
    replay = C.config_for_replay(cfg.to_dict())                 # saved run carries its own numbers
    assert replay.execution.measured_cost_bps == m and replay.hash() == cfg.hash()


def test_measured_without_study005_results_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(costs, "RESULTS", tmp_path / "missing.json")
    with pytest.raises(ValueError, match="study 005"):
        C.load_config(overrides={"execution": {"cost_model": "measured"}})
    p = _results(tmp_path, {**{a: 4.0 for a in ASSETS}, "ADA": None})
    with pytest.raises(ValueError, match="ADA"):
        costs.study005_costs(p)


def test_simulator_charges_each_asset_its_own_cost(cfg):
    T = 40
    p = make_panel({"BTC": flat_ohlc(T, 100.0), "ETH": flat_ohlc(T, 100.0)})
    cfg = dataclasses.replace(cfg, data=dataclasses.replace(cfg.data, assets=["BTC", "ETH"]))
    cfg = _measured(cfg, {"BTC": 3.0, "ETH": 12.0})
    c = pd.concat([cand(10, 0), cand(10, 1)])
    tr = run_backtest(p, c, cfg, 5, T).trades.set_index("asset")
    for a, bps in (("BTC", 3.0), ("ETH", 12.0)):
        k = bps / 1e4
        assert tr.loc[a, "entry_eff"] == pytest.approx(100 * (1 + k))
        assert tr.loc[a, "exit_eff"] == pytest.approx(100 * (1 - k))
    assert tr.loc["ETH", "net_pnl"] < tr.loc["BTC", "net_pnl"]


def test_assumed_backtest_identical_to_scalar_behaviour(cfg):
    T = 60
    rng = np.random.default_rng(0)
    px = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, (T, 2)), axis=0))
    ohlc = {a: np.c_[px[:, j], px[:, j] * 1.001, px[:, j] * 0.999, px[:, j]] for j, a in enumerate(("BTC", "ETH"))}
    p = make_panel(ohlc)
    c = pd.concat([cand(10, 0), cand(12, 1), cand(30, 0)])
    k = (cfg.execution.half_spread_bps + cfg.execution.slippage_bps) / 1e4
    tr = run_backtest(p, c, cfg, 5, T).trades
    assert len(tr) and np.allclose(tr["entry_eff"] / tr["entry_px"], 1 + k, rtol=0, atol=1e-15)


def test_buy_and_hold_accepts_per_asset_costs():
    T = 30
    p = make_panel({"A": flat_ohlc(T, 100.0), "B": flat_ohlc(T, 100.0)})
    scalar = buy_and_hold(p, 0, T, 10_000, 10.0, 3.0)
    vec = buy_and_hold(p, 0, T, 10_000, 10.0, np.array([3.0, 3.0]))
    assert vec["net_pnl"] == scalar["net_pnl"]
    assert buy_and_hold(p, 0, T, 10_000, 10.0, np.array([3.0, 20.0]))["net_pnl"] < scalar["net_pnl"]
