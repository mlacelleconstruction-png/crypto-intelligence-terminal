"""Study 013 runner: outcomes by hand, causality, planted effect vs noise, range and run-once guards.
Synthetic data only: the study's evaluation range had not happened yet when this was written."""
from datetime import datetime, timezone

import numpy as np
import pytest

from cit import study013 as s13
from conftest import make_panel
from test_toxicity import _frames, _panel

DAY = 86_400_000


def _ms(s):
    return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp() * 1000)


def test_range_constants_match_protocol():
    assert s13.EVAL_FROM_MS == _ms("2026-12-11")
    assert s13.EVAL_TO_MS == _ms("2027-03-11") and (s13.EVAL_TO_MS - s13.EVAL_FROM_MS) == 90 * DAY
    assert s13.RUN_NOT_BEFORE_MS == _ms("2027-03-12")
    assert _ms(s13.DATA["start_date"]) == s13.EVAL_FROM_MS - 33 * DAY
    assert 33 * 288 >= s13.WARMUP_BARS
    assert s13.stop_bps(48) == pytest.approx(226.27, abs=0.01) and s13.stop_bps(12) == pytest.approx(113.14, abs=0.01)


def test_outcomes_by_hand():
    T, H = 10, 3
    o = np.tile([100.0, 101.0, 99.0, 100.0], (T, 1))
    o[2] = [100.0, 101.0, 97.0, 99.0]        # bar t+1 for t=1: open 100, low 97
    o[3] = [99.0, 100.0, 98.0, 98.5]
    o[4] = [98.5, 102.5, 98.0, 102.0]         # close[t+H] for t=1 = 102
    out = s13.outcomes(make_panel({"A": o}), H)
    assert out["MAE"][1, 0] == pytest.approx((100 - 97) / 100 * 1e4)
    assert out["RET"][1, 0] == pytest.approx((102 - 100) / 100 * 1e4)
    assert out["HIT"][1, 0] == float(out["MAE"][1, 0] >= s13.stop_bps(H))
    assert np.isnan(out["MAE"][T - H, 0]) and np.isfinite(out["MAE"][T - H - 1, 0])   # needs t+H in the data
    gap = o.copy(); gap[5] = np.nan                                                    # a missing bar inside the window
    g = s13.outcomes(make_panel({"A": gap}), H)
    assert np.isnan(g["MAE"][2:5, 0]).all() and np.isfinite(g["MAE"][1, 0])


def test_outcomes_use_only_bars_after_t_and_flag_only_bars_up_to_t():
    fr = _frames(9_400, seed=7)
    p0 = _panel(fr)
    t, H = 9_300, 48
    o0, d0 = s13.outcomes(p0, H), s13.flag(p0)
    past = {k: d.copy() for k, d in fr.items()}
    for d in past.values():                                  # change bar t and everything before it
        d.loc[: t, ["open", "high", "low", "close"]] *= 1.05
    o1 = s13.outcomes(_panel(past), H)
    for k in o0:
        np.testing.assert_allclose(o0[k][t], o1[k][t])
    fut = {k: d.copy() for k, d in fr.items()}
    for d in fut.values():                                   # change everything after t
        d.loc[t + 1:, ["open", "high", "low", "close", "quote_volume", "taker_buy_quote"]] *= 1.3
    np.testing.assert_array_equal(d0[: t + 1], s13.flag(_panel(fut))[: t + 1])
    assert np.isfinite(d0[t]).all()


def _planted(T=15_000, seed=11, drop=0.0):
    fr = _frames(T, seed=seed, assets=("A", "B", "C"))
    D = s13.flag(_panel(fr))
    for j, (k, d) in enumerate(fr.items()):
        after = np.zeros(T, bool)
        for t in np.nonzero(D[:, j] == 1)[0]:
            after[t + 1: t + 49] = True
        if drop:
            d.loc[after, "low"] = d.loc[after, "close"] * (1 - drop)
    return _panel(fr)


def test_planted_effect_found_and_noise_not(monkeypatch):
    monkeypatch.setattr(s13, "MIN_D_DAYS", 3)
    lo, hi = 9_000, 15_000 - 60
    hit = s13.analyze(_planted(drop=0.03), lo, hi)
    h = hit["horizons"][48]
    assert h["U1_MAE"]["pass"] and h["U2_HIT"]["pass"] and h["pass"] and hit["verdict"]["R_eligible_H48"]
    assert 0.05 < h["baseline"]["share_D1"] < 0.2
    noise = s13.analyze(_planted(drop=0.0), lo, hi)
    assert not noise["verdict"]["R_eligible_H48"]
    assert not (noise["horizons"][48]["U1_MAE"]["pass"] and noise["horizons"][48]["U2_HIT"]["pass"])


def test_underpowered_blocks_eligibility(monkeypatch):
    lo, hi = 9_000, 15_000 - 60
    p = _planted(drop=0.03)
    monkeypatch.setattr(s13, "MIN_D_DAYS", 3)
    ok = s13.analyze(p, lo, hi)
    assert ok["verdict"]["R_eligible_H48"] and not ok["horizons"][48]["underpowered"]
    monkeypatch.setattr(s13, "MIN_D_DAYS", ok["horizons"][48]["d1_asset_days"] + 1)   # same data, one asset-day short
    res = s13.analyze(p, lo, hi)
    h = res["horizons"][48]
    assert h["underpowered"] and h["U1_MAE"]["pass"] and h["U2_HIT"]["pass"]
    assert not h["pass"] and not res["verdict"]["R_eligible_H48"]


def test_guardrail_needs_size_and_significance():
    assert not s13.guardrail_fails({"beta_D": 5.0, "p_one_sided": 0.30})    # large but noise: no fail
    assert not s13.guardrail_fails({"beta_D": 1.0, "p_one_sided": 0.001})   # significant but tiny
    assert s13.guardrail_fails({"beta_D": 5.0, "p_one_sided": 0.01})
    assert not s13.guardrail_fails({"beta_D": -9.0, "p_one_sided": 0.99})


def test_run_refuses_early_and_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(s13, "OUT", tmp_path)
    with pytest.raises(SystemExit, match="2027-03-12"):
        s13.run(now_ms=s13.RUN_NOT_BEFORE_MS - 1)
    (tmp_path / "summary.json").write_text("{}")
    with pytest.raises(SystemExit, match="once only"):
        s13.run(now_ms=s13.RUN_NOT_BEFORE_MS + 1)


# -- Amendment 1 (2026-12-11) -------------------------------------------------------------------------
def test_flow_fingerprint_covers_taker_volume():
    fr = _frames(400, seed=3)
    p0 = _panel(fr)
    ch = {k: d.copy() for k, d in fr.items()}
    for d in ch.values():
        d.loc[200, "taker_buy_quote"] *= 0.9
    p1 = _panel(ch)
    assert p0.fingerprint() == p1.fingerprint()                  # the price fingerprint cannot see it
    assert s13.flow_fingerprint(p0) != s13.flow_fingerprint(p1)  # the flow fingerprint does


def test_one_missing_candle_makes_result_data_limited(monkeypatch):
    monkeypatch.setattr(s13, "MIN_D_DAYS", 3)
    lo, hi = 9_000, 15_000 - 60
    p = _planted(drop=0.03)
    assert not s13.analyze(p, lo, hi)["verdict"]["data_limited"]
    gap = _planted(drop=0.03)
    for arr in (gap.open, gap.high, gap.low, gap.close, gap.quote_volume, gap.taker_buy_quote):
        arr[8_800, 0] = np.nan                                    # one candle of asset A, before the range
    res = s13.analyze(gap, lo, hi)
    u = res["d_undefined"]
    assert u["per_asset"]["A"]["share"] > 0.9 and u["per_asset"]["B"]["n"] == 0   # D gone ~31 days for A only
    assert u["data_limited"] and res["verdict"]["data_limited"]
    h = res["horizons"][48]
    assert h["data_limited"] and not h["pass"] and not res["verdict"]["R_eligible_H48"]


def test_power_counts_asset_days_with_an_hour_of_d(monkeypatch):
    lo, hi = 9_000, 15_000 - 60
    p = _planted(drop=0.03)
    D = s13.flag(p)[lo:hi]
    days = p.ts[lo:hi] // s13.DAY_MS
    expect = 0
    for j in range(D.shape[1]):
        for d in np.unique(days):
            expect += int(np.nansum(D[days == d, j] == 1) >= s13.MIN_D_BARS_PER_DAY)
    h = s13.analyze(p, lo, hi)["horizons"][48]
    assert 0 < h["d1_asset_days"] <= expect                       # eligible entries only: never more
    assert h["d1_asset_days"] >= expect - 3                        # labels drop only at the range end


def test_week_clustered_robustness_and_asset_means(monkeypatch):
    monkeypatch.setattr(s13, "MIN_D_DAYS", 3)
    res = s13.analyze(_planted(drop=0.03), 9_000, 15_000 - 60)
    h = res["horizons"][48]
    for k in ("MAE", "HIT"):
        w = h["week_clustered"][k]
        assert w["clusters"] < h["U1_MAE"]["clusters"] and w["se"] > 0
    assert isinstance(h["week_clustered_disagrees"], bool) and "week_clustered_disagrees" in res["verdict"]
    for row in h["descriptive"]["per_asset"]:
        assert row["MAE_mean"] > 0 and 0 <= row["HIT_rate"] <= 1 and np.isfinite(row["RET_mean"])
    assert s13.iso_week(np.array([0, 3, 4])).tolist() == [0, 0, 1]   # Thu 1970-01-01, Sun, Mon
