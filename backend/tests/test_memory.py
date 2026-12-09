import dataclasses

import numpy as np
import pytest

from cit.config import MemoryConfig
from cit.data.synthetic import synthetic_panel
from cit.engines.memory import MemoryEngine, summarize
from cit.evaluation import signal_quality
from cit.features import build_features


def small_cfg(**kw):
    base = dict(vol_window=50, rebuild_every_bars=37, min_bank_size=200, k=40)
    base.update(kw)
    return MemoryConfig(**base)


def test_gaussian_weights_and_frequencies_by_hand():
    cfg = MemoryConfig(bandwidth=1.0)
    d = np.array([0.0, 1.0, 2.0])
    y = np.array([0.01, -0.02, 0.03])
    st = summarize(d, y, np.array([0, 10, 20]), cfg)
    w = np.exp(-d ** 2)
    assert st.p_up == pytest.approx((w[0] + w[2]) / w.sum())
    assert st.p_down == pytest.approx(w[1] / w.sum())
    assert st.exp_ret == pytest.approx((w * y).sum() / w.sum())
    assert st.n_eff == pytest.approx(w.sum() ** 2 / (w ** 2).sum())
    assert st.mean_dist == pytest.approx(1.0)


def test_bandwidth_changes_weights():
    d = np.array([0.5, 1.5]); y = np.array([0.01, -0.01]); t = np.array([0, 100])
    a = summarize(d, y, t, MemoryConfig(bandwidth=1.0))
    b = summarize(d, y, t, MemoryConfig(bandwidth=0.5))
    assert b.p_up > a.p_up                      # narrower kernel favours the closer neighbour more


def test_classification_rules():
    t = np.arange(40) * 10
    cfg = MemoryConfig(novelty_threshold=1.4, agreement_threshold=0.12)
    near = np.full(40, 0.5)
    up = np.where(np.arange(40) < 26, 0.01, -0.01)       # 65% up  -> score 0.15 -> MATCH long
    assert summarize(near, up, t, cfg).cls == "MATCH" and summarize(near, up, t, cfg).direction == 1
    mixed = np.where(np.arange(40) < 22, 0.01, -0.01)    # 55% up  -> score 0.05 -> SPLIT
    assert summarize(near, mixed, t, cfg).cls == "SPLIT"
    dn = -up
    assert summarize(near, dn, t, cfg).direction == -1
    far = np.full(40, 1.5)                               # mean distance above 1.40 -> NOVEL
    assert summarize(far, up, t, cfg).cls == "NOVEL"


def test_effective_sample_size_and_cluster_adjustment():
    cfg = MemoryConfig(horizon_bars=6)
    d = np.zeros(10); y = np.ones(10)
    st = summarize(d, y, np.arange(10) * 100, cfg)
    assert st.n_eff == pytest.approx(10) and st.n_eff_cluster == pytest.approx(10)
    st2 = summarize(d, y, np.zeros(10, int), cfg)         # all neighbours from the same moment
    assert st2.n_eff_cluster == pytest.approx(1)


@pytest.fixture(scope="module")
def engine_setup():
    p = synthetic_panel(["A", "B", "C"], 3000, seed=11)
    cfg = small_cfg()
    fs = build_features(p, cfg)
    return p, cfg, fs


@pytest.mark.parametrize("dedupe", ["none", "asset_time", "time"])
def test_batch_search_equals_bruteforce(engine_setup, dedupe):
    p, cfg, fs = engine_setup
    cfg = dataclasses.replace(cfg, dedupe=dedupe)
    eng = MemoryEngine(fs, cfg)
    q = np.nonzero(fs.t >= 1500)[0][::17]
    mem = eng.evaluate(q)
    assert len(mem) > 50
    for row in mem.sample(40, random_state=0).itertuples():
        idx, d = eng.neighbours_bruteforce(row.fs_index)
        st = summarize(d, fs.y[idx], fs.t[idx], cfg)
        assert row.p_up == pytest.approx(st.p_up) and row.exp_ret == pytest.approx(st.exp_ret)
        assert row.mean_dist == pytest.approx(st.mean_dist)


def test_no_leakage_and_no_self_match(engine_setup):
    p, cfg, fs = engine_setup
    eng = MemoryEngine(fs, cfg)
    q = np.nonzero(fs.t >= 1000)[0][::5]
    mem = eng.evaluate(q)
    assert (mem["max_neighbour_eligible_from"] <= mem["t"]).all()
    for qi in mem["fs_index"].sample(30, random_state=1):
        idx, _ = eng.neighbours_bruteforce(qi)
        assert qi not in idx
        assert (fs.label_ready[idx] + cfg.embargo_bars <= fs.t[qi]).all()
        # No neighbour's feature window overlaps the query window for the same asset
        same = fs.asset[idx] == fs.asset[qi]
        assert (fs.t[qi] - fs.t[idx][same] >= cfg.returns_per_vector).all()


def test_signals_unchanged_when_future_prices_change():
    p = synthetic_panel(["A", "B"], 2500, seed=5)
    cfg = small_cfg()
    cut = 1800
    p2 = p.slice(0, len(p.ts))
    for arr in ("open", "high", "low", "close"):
        a = getattr(p, arr).copy()
        a[cut + 1:] *= 1.37                                # rewrite everything after the cut
        setattr(p2, arr, a)
    m1 = MemoryEngine(f1 := build_features(p, cfg), cfg).evaluate(np.nonzero(f1.t <= cut)[0])
    m2 = MemoryEngine(f2 := build_features(p2, cfg), cfg).evaluate(np.nonzero(f2.t <= cut)[0])
    assert len(m1) > 100
    cols = ["p_up", "exp_ret", "mean_dist", "cls"]
    assert m1[cols].equals(m2[cols])


def test_pooled_vs_per_asset_memory(engine_setup):
    p, cfg, fs = engine_setup
    per = MemoryEngine(fs, dataclasses.replace(cfg, pool_assets=False, min_bank_size=100))
    q = np.nonzero(fs.t >= 2000)[0][::23]
    mem = per.evaluate(q)
    for row in mem.head(10).itertuples():
        idx, _ = per.neighbours_bruteforce(row.fs_index)
        assert (fs.asset[idx] == row.asset).all()


def test_detects_planted_pattern_but_not_random_walk():
    """Sanity check of the whole method: a planted momentum-continuation pattern must be found;
    a pure random walk must not produce a directional edge."""
    cfg = small_cfg(min_bank_size=1000, rebuild_every_bars=288)
    out = {}
    for edge in (0.0, 0.0015):
        p = synthetic_panel(["A", "B", "C", "D"], 6000, seed=21, planted_edge=edge, vol=0.002)
        fs = build_features(p, cfg)
        q = np.nonzero(fs.t >= 3000)[0]
        mem = MemoryEngine(fs, cfg).evaluate(q)
        out[edge] = signal_quality(mem, fs.y[mem["fs_index"].to_numpy()], 6)
    planted = out[0.0015]["match"]
    assert planted["thinned_hit_rate_pct"] > 58 and planted["thinned_z_vs_coinflip"] > 3
    rw = out[0.0]
    if "match" in rw:
        assert abs(rw["match"]["thinned_z_vs_coinflip"]) < 3.5
