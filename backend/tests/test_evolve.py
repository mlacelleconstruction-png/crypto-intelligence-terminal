"""EVOLVE: allowlist, pre-registration, single validation look, alpha spending, independent
reproduction, forward validation on bars newer than the proposal, deterministic analysis."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from cit import evolve
from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.data.synthetic import synthetic_frames
from cit.pipeline import run_pipeline

ASSETS = ["AAA", "BBB", "CCC", "DDD"]
STEP = 300_000


def _cfg(strategy="memory_match"):
    return load_config(overrides={
        "data": {"assets": ASSETS, "source": "synthetic"},
        "execution": {"fee_bps": 0.0, "half_spread_bps": 0.0, "slippage_bps": 0.0},   # so trades happen
        "memory": {"min_bank_size": 500, "calibration_min_samples": 500},
        "strategy": {"name": strategy}, "baselines": {"random_seeds": 3}})


def _panel(n=4000, edge=0.0, seed=3):
    fr = synthetic_frames(ASSETS, n, seed=seed, planted_edge=edge)
    last = int(fr[ASSETS[0]]["ts"].iloc[-1]) + STEP
    return build_panel(fr, STEP, KIND_SYNTHETIC, "test", now_ms=last), fr


@pytest.mark.parametrize("path,value", [("risk.max_drawdown_frac", 0.5), ("execution.fee_bps", 0.0),
                                        ("strategy.allow_short", True), ("risk.allow_leverage", True),
                                        ("data.assets", ["BTC"]), ("strategy.cost_multiple", 0.5),
                                        ("strategy.min_edge_bps", -5.0)])
def test_space_may_not_touch_risk_costs_or_loosen_hurdles(path, value):
    with pytest.raises(evolve.EvolveError):
        evolve.validate_space({path: [value]})


def test_alpha_spending_sums_to_five_percent_and_tightens():
    assert sum(evolve.alpha_k(k) for k in range(1, 100000)) == pytest.approx(0.05, abs=1e-5)
    assert evolve.z_k(1) == pytest.approx(1.875, abs=0.01)
    assert evolve.z_k(2) == pytest.approx(2.43, abs=0.01)
    assert all(evolve.z_k(k + 1) > evolve.z_k(k) for k in range(1, 20))


def test_registration_is_tamper_evident_and_bound_to_the_data(tmp_path):
    p, _ = _panel(1500)
    c = evolve.register("t", {"strategy.hold_bars": [3, 6]}, _cfg(), p, root=tmp_path)
    d = tmp_path / c
    evolve._load_reg(d, p)
    other, _ = _panel(1500, seed=9)
    with pytest.raises(evolve.EvolveError, match="dataset differs"):
        evolve._load_reg(d, other)
    reg = json.loads((d / "registration.json").read_text())
    reg["space"]["strategy.hold_bars"] = [3, 6, 12]
    (d / "registration.json").write_text(json.dumps(reg))
    with pytest.raises(evolve.EvolveError, match="modified"):
        evolve._load_reg(d, p)


def test_search_matches_the_independent_pipeline(tmp_path):
    """The search's dev numbers must equal the full backtest pipeline's (the screen's R0 gate)."""
    p, _ = _panel(4000, edge=0.0015)
    space = {"memory.calibration": ["walk_forward", "none"], "strategy.hold_bars": [3, 6]}
    c = evolve.register("t", space, _cfg(), p, root=tmp_path)
    evolve.search(tmp_path / c, p, progress=lambda m: None)
    dev = pd.read_csv(tmp_path / c / "dev_results.csv")
    assert dev["trades"].sum() > 0
    for _, r in dev.iloc[[0, 3]].iterrows():
        cfg = evolve.apply(_cfg().to_dict(), {k: evolve._py(r[k]) for k in space})
        s = run_pipeline(cfg=cfg, panel=p, runs_dir=tmp_path / "runs")
        assert s["results"]["dev"]["metrics"]["net_pnl"] == pytest.approx(r["net_pnl"], rel=1e-9, abs=1e-9)


def test_full_cycle_counts_one_look_and_never_repeats(tmp_path):
    p, _ = _panel(4000, edge=0.0015)
    c = evolve.register("t", {"strategy.hold_bars": [3, 6]}, _cfg(), p, root=tmp_path)
    d = tmp_path / c
    with pytest.raises(evolve.EvolveError, match="run search first"):
        evolve.screen(d, p)
    s = evolve.search(d, p, progress=lambda m: None)
    with pytest.raises(evolve.EvolveError, match="already ran"):
        evolve.search(d, p, progress=lambda m: None)
    assert s["verdict"] == "CANDIDATE", s                 # planted edge, zero costs
    out = evolve.screen(d, p)
    assert out["gates"]["R0_reproduced"] and out["k"] == 1
    assert out["verdict"] in ("PENDING_FORWARD", "SCREEN_FAILED")
    assert out["z_required"] == pytest.approx(evolve.z_k(1))
    with pytest.raises(evolve.EvolveError, match="already used"):
        evolve.screen(d, p)
    led = json.loads((tmp_path / "ledger.json").read_text())
    assert [x["k"] for x in led["screens"]] == [1]
    # a second cycle faces a stricter threshold
    c2 = evolve.register("t2", {"strategy.hold_bars": [3, 12]}, _cfg(), p, root=tmp_path)
    evolve.search(tmp_path / c2, p, progress=lambda m: None)
    out2 = evolve.screen(tmp_path / c2, p)
    assert out2["k"] == 2 and out2["z_required"] > out["z_required"]


def test_no_candidate_does_not_touch_validation(tmp_path):
    p, _ = _panel(4000)
    cfg = load_config(overrides={"data": {"assets": ASSETS}, "memory": {"min_bank_size": 500,
                                 "calibration_min_samples": 500}})          # real costs, pure noise
    c = evolve.register("t", {"strategy.hold_bars": [3, 6]}, cfg, p, root=tmp_path)
    s = evolve.search(tmp_path / c, p, progress=lambda m: None)
    assert s["verdict"] == "NO_CANDIDATE"
    with pytest.raises(evolve.EvolveError, match="nothing to screen"):
        evolve.screen(tmp_path / c, p)
    assert not (tmp_path / "ledger.json").exists()


def test_forward_uses_only_bars_after_the_proposal_and_looks_once(tmp_path):
    p, fr = _panel(9000, edge=0.0015)
    hist = build_panel({a: f.iloc[:3000] for a, f in fr.items()}, STEP, KIND_SYNTHETIC, "test",
                       now_ms=int(fr[ASSETS[0]]["ts"].iloc[2999]) + STEP)
    c = evolve.register("t", {"strategy.hold_bars": [3, 6]}, _cfg("momentum_engine"), hist, root=tmp_path)
    d = tmp_path / c
    t0 = int(fr[ASSETS[0]]["ts"].iloc[3000]) + 1
    (d / "search.json").write_text(json.dumps({"verdict": "CANDIDATE", "candidate": {"strategy.hold_bars": 6}}))
    (d / "screen.json").write_text(json.dumps({"verdict": "PENDING_FORWARD", "forward_t0_ms": t0}))
    early = t0 + 5 * 86_400_000
    st = evolve.forward_status(d, early)
    assert st["state"] == "collecting" and not st["ready"] and set(st) >= {"elapsed_days"} and "results" not in st
    with pytest.raises(evolve.EvolveError, match="still open"):
        evolve.forward(d, lambda *a: None, early)
    calls = []

    def fetch(sym, start, now):
        calls.append((start, now))
        f = fr[sym.removesuffix("USDT")]
        return f[(f["ts"] >= start) & (f["ts"] + STEP <= now)].reset_index(drop=True)

    now = int(fr[ASSETS[0]]["ts"].iloc[-1]) + STEP
    out = evolve.forward(d, fetch, now)
    assert out["first_bar_ts"] > t0 and out["bars"] == int((fr[ASSETS[0]]["ts"] > t0).sum())
    assert out["verdict"] in ("VALIDATED", "FORWARD_FAILED", "INCONCLUSIVE")
    with pytest.raises(evolve.EvolveError):
        evolve.forward(d, fetch, now)
    assert evolve.cycle_summary(d)["deployable"] == (out["verdict"] == "VALIDATED")


def _trades(gross, n=40):
    return pd.DataFrame({"asset": ["AAA"] * (3 * n // 4) + ["BBB"] * (n - 3 * n // 4), "notional": 1000.0, "gross_pnl": gross, "fees": 2.0,
                         "spread_slippage": 0.6, "net_pnl": gross - 2.6, "exit_reason": ["TIME", "SL"] * (n // 2),
                         "entry_ts": 1_700_000_000_000 + 300_000 * np.arange(n)})


def test_analysis_flags_costs_and_timing():
    a = evolve.analyze_trades(_trades(1.0), {"edge_below_costs": 5}, random_pct=30)
    codes = {f["code"] for f in a["findings"]}
    assert {"COSTS_EXCEED_EDGE", "TIMING_NOT_BETTER_THAN_RANDOM", "CONCENTRATION"} <= codes
    assert a["costs"] == pytest.approx(40 * 2.6) and a["trade_n"] == 40
    b = evolve.analyze_trades(_trades(-1.0, n=10))
    assert {"NO_GROSS_EDGE", "SMALL_SAMPLE"} <= {f["code"] for f in b["findings"]}
    z = evolve.analyze_trades(pd.DataFrame(), {"edge_below_costs": 9, "calibration_warmup": 1})
    assert z["findings"][0]["code"] == "NO_TRADES" and "90%" in z["findings"][0]["text"]
