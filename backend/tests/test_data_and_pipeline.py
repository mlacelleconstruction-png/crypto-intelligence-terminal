import json

import numpy as np
import pandas as pd

from cit.config import load_config
from cit.data.synthetic import synthetic_panel
from cit.data.validate import validate_candles
from cit.pipeline import run_pipeline
from cit.splits import make_splits


def test_validation_flags_gaps_duplicates_and_bad_ohlc():
    step = 300_000
    ts = np.arange(10, dtype="int64") * step
    df = pd.DataFrame({"ts": ts, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0,
                       "quote_volume": 100.0})
    df = df.drop(index=4)                                   # gap
    df.loc[6, "high"] = 98.0                                # high below open/close
    df = pd.concat([df, df.iloc[[0]]])                      # duplicate
    clean, rep = validate_candles(df, "X", step, now_ms=int(ts[-1] + step))
    assert rep.duplicates == 1 and rep.missing_bars == 1 and rep.ohlc_inconsistent == 1
    assert clean["close"].isna().sum() == 2                 # gap + corrupt bar masked, never repaired
    assert not rep.ok                                       # duplicates are a structural fault


def test_stale_detection():
    step = 300_000
    df = pd.DataFrame({"ts": np.arange(5, dtype="int64") * step, "open": 1.0, "high": 1.0, "low": 1.0,
                       "close": 1.0, "volume": 1.0, "quote_volume": 1.0})
    _, rep = validate_candles(df, "X", step, stale_after_minutes=15, now_ms=5 * step + 60 * 60_000)
    assert rep.stale


def test_splits_are_chronological_with_embargo():
    cfg = load_config()
    s = make_splits(23040, cfg.splits, min_start=300)
    assert s["dev"].start < s["dev"].end < s["val"].start < s["val"].end < s["test"].start < s["test"].end == 23040
    assert s["val"].start - s["dev"].end == cfg.splits.embargo_bars
    assert s["test"].start - s["val"].end == cfg.splits.embargo_bars


def test_pipeline_end_to_end_on_synthetic(tmp_path):
    cfg = load_config(overrides={"memory": {"vol_window": 100, "min_bank_size": 500},
                                 "baselines": {"random_seeds": 3}})
    panel = synthetic_panel(["A", "B", "C"], 4000, seed=9)
    s = run_pipeline(cfg=cfg, panel=panel, runs_dir=tmp_path, unseal_test=True)
    assert s["kind"] == "SYNTHETIC"
    assert s["leakage_audit"]["violations"] == 0
    assert set(s["results"]) == {"dev", "val", "test"}
    out = tmp_path / s["run_id"]
    for f in ("summary.json", "equity.json", "trades.csv", "decisions.parquet", "memory_signals.parquet"):
        assert (out / f).exists()
    seal = json.loads((tmp_path / "test_seal.json").read_text())
    assert len(seal) == 1
    m = s["results"]["val"]["metrics"]
    assert m["starting_balance"] == cfg.execution.starting_capital
    # Every opportunity is accounted for as accepted or rejected
    assert m["opportunities"] == m["accepted"] + m["rejected"]


def test_test_split_sealed_by_default(tmp_path):
    cfg = load_config(overrides={"memory": {"vol_window": 100, "min_bank_size": 500},
                                 "baselines": {"random_seeds": 0}})
    s = run_pipeline(cfg=cfg, panel=synthetic_panel(["A", "B"], 3000, seed=4), runs_dir=tmp_path)
    assert "test" not in s["results"] and not (tmp_path / "test_seal.json").exists()


def test_replay_config_uses_code_defaults_not_todays_toml():
    """A run saved before memory.calibration existed ran uncalibrated; replay must not turn it on."""
    import json
    from cit.config import ROOT, config_for_replay, load_config
    saved = json.loads((ROOT / "runs/20261209-035254-e381da4bb626/summary.json").read_text())["config"]
    assert "calibration" not in saved["memory"]
    assert load_config(None, saved).memory.calibration == "walk_forward"     # the hazard
    cfg = config_for_replay(saved)
    assert cfg.memory.calibration == "none"
    d = cfg.to_dict()
    for section, values in saved.items():                                     # nothing saved is lost
        for k, v in values.items():
            assert d[section][k] == v, (section, k)
