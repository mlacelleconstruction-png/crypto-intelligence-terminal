"""Strategy Lab rules + natural-language parser: causal features, honest cost filter, no guessing,
refusal of anything outside spot paper research."""
import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from cit import rules
from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel
from cit.data.synthetic import synthetic_frames
from cit.nl import parse
from cit.pipeline import run_pipeline

ASSETS8 = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK"]
STEP = 300_000


def _panel(n=1500, seed=1, assets=("AAA", "BBB", "CCC")):
    fr = synthetic_frames(list(assets), n, seed=seed)
    for f in fr.values():
        f["taker_buy_quote"] = f["quote_volume"] * np.random.default_rng(seed).uniform(0.3, 0.7, len(f))
    return build_panel(fr, STEP, KIND_SYNTHETIC, "test", now_ms=int(fr[assets[0]]["ts"].iloc[-1]) + STEP)


ALL_CONDS = [{"feature": "return_pct", "param": 60, "op": "<", "value": 0.0},
             {"feature": "rsi", "param": 14, "op": "<", "value": 60},
             {"feature": "trend_z", "param": 12, "op": ">", "value": -5},
             {"feature": "volume_ratio", "op": ">", "value": 0.1},
             {"feature": "volatility_ratio", "op": ">", "value": 0.1},
             {"feature": "breakout", "param": 12, "op": "<", "value": 0.5},
             {"feature": "taker_flow_z", "param": 6, "op": ">", "value": -9},
             {"feature": "hour_utc", "op": ">=", "value": 0}]


@pytest.mark.parametrize("cond", ALL_CONDS, ids=lambda c: c["feature"])
def test_every_feature_is_causal(cond):
    p = _panel()
    spec = rules.validate_spec({"conditions": [cond]})
    t = 1200
    before = rules.feature_array(p, cond["feature"], spec["any_of"][0][0]["param"])[: t + 1].copy()
    for arr in (p.close, p.open, p.high, p.low, p.quote_volume, p.taker_buy_quote):
        arr[t + 1:] *= 1.9
    after = rules.feature_array(p, cond["feature"], spec["any_of"][0][0]["param"])[: t + 1]
    np.testing.assert_array_equal(before, after)


def test_rsi_and_breakout_by_hand():
    c = pd.DataFrame({"x": [10, 11, 12, 11, 13, 12, 14, 15, 14, 16.0]})
    n = 3
    d = c["x"].diff()
    up, dn = [], []
    au = ad = None
    for i in range(1, len(d)):                           # Wilder smoothing, seeded like pandas ewm(adjust=False)
        g, l = max(d[i], 0), max(-d[i], 0)
        au = g if au is None else au + (g - au) / n
        ad = l if ad is None else ad + (l - ad) / n
        up.append(au); dn.append(ad)
    want = 100 - 100 / (1 + au / ad)
    assert rules._rsi(c, n)[-1, 0] == pytest.approx(want)
    p = _panel(300)
    b = rules.feature_array(p, "breakout", 12)
    t, a = 250, 1
    assert b[t, a] == float(p.close[t, a] > p.high[t - 12:t, a].max())


def test_walk_forward_cost_filter_uses_only_known_outcomes():
    p = _panel(1500)
    cfg = load_config(overrides={"strategy": {"name": "rules", "hold_bars": 6, "rules": json.dumps(
        {"conditions": [{"feature": "return_pct", "param": 5, "op": ">", "value": 0.0}], "min_history": 20})}})
    bars = np.arange(400, 1500)
    cands, rej = rules.rules_strategy(p, bars, cfg)
    allrows = pd.concat([cands, rej])
    mask = rules.rule_mask(p, rules.parse_spec(cfg.strategy.rules))
    tt, aa = np.nonzero(mask)
    lc = np.log(p.close)
    row = allrows[allrows["reasons"] == "edge_below_costs"].iloc[50]
    t0 = int(row["t"])
    earlier = (tt + 6 <= t0) & (tt + 6 < len(p.ts))
    want = np.mean(lc[tt[earlier] + 6, aa[earlier]] - lc[tt[earlier], aa[earlier]])
    assert row["exp_ret"] == pytest.approx(want)
    assert len(cands) == 0 and set(rej["reasons"]) <= {"edge_below_costs", "estimate_warmup"}  # noise never beats 26 bp


def test_spec_validation_and_config():
    with pytest.raises(rules.RuleError):
        rules.validate_spec({"conditions": [{"feature": "astrology", "op": ">", "value": 1}]})
    with pytest.raises(rules.RuleError):
        rules.validate_spec({"conditions": [{"feature": "trend_z", "param": 7, "op": ">", "value": 1}]})
    with pytest.raises(ValueError):
        load_config(overrides={"strategy": {"name": "rules", "rules": "{not json"}})
    with pytest.raises(ValueError):
        load_config(overrides={"strategy": {"name": "astrology"}})
    cfg = load_config()                                   # the new field must not change earlier hashes
    d = cfg.to_dict()
    del d["strategy"]["rules"]
    del d["execution"]["cost_model"], d["execution"]["measured_cost_bps"]   # added 2026-12-11, same rule
    del d["funding_pair"]                                  # added 2026-12-15 (study 016), same rule
    assert cfg.hash() == hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]


def test_rules_strategy_runs_in_the_pipeline_deterministically(tmp_path):
    fr = synthetic_frames(["AAA", "BBB", "CCC", "DDD"], 4000, seed=2)
    p = build_panel(fr, STEP, KIND_SYNTHETIC, "test", now_ms=int(fr["AAA"]["ts"].iloc[-1]) + STEP)
    spec = {"conditions": [{"feature": "return_pct", "param": 30, "op": "<", "value": -0.3}], "cost_filter": False}
    cfg = load_config(overrides={"data": {"assets": ["AAA", "BBB", "CCC", "DDD"]}, "baselines": {"random_seeds": 2},
                                 "strategy": {"name": "rules", "rules": json.dumps(spec)}})
    a = run_pipeline(cfg=cfg, panel=p, runs_dir=tmp_path)
    b = run_pipeline(cfg=cfg, panel=p, runs_dir=tmp_path)
    assert a["memory"]["queries"] == 0                    # no memory condition -> MEMORY not computed
    assert a["results"]["dev"]["metrics"]["total_trades"] > 0
    assert a["results"]["val"]["metrics"]["net_pnl"] == b["results"]["val"]["metrics"]["net_pnl"]
    assert not a["test_unsealed"] and "test" not in a["results"]


# ----------------------------------------------------------------------------- natural language
def test_parses_a_full_sentence_with_exits_and_assets():
    r = parse("Buy BTC and ETH when the price drops more than 2% in 1 hour and RSI is below 30, "
              "hold for 2 hours with a 1.5% stop loss and take profit at 3%", ASSETS8)
    assert r["ok"], r
    assert r["assets"] == ["BTC", "ETH"]
    assert r["exits"] == {"hold_bars": 24, "stop_loss_bps": 150.0, "take_profit_bps": 300.0}
    conds = {(c["feature"], c["op"], c["value"], c["param"]) for g in r["spec"]["any_of"] for c in g}
    assert conds == {("return_pct", "<", -2.0, 60), ("rsi", "<", 30.0, 14)}
    assert any(u["assumption"] == "period not given: assumed 14" for u in r["understood"])
    cfg = load_config(overrides=r["overrides"])            # what it produces is a valid config
    assert cfg.strategy.name == "rules" and cfg.data.assets == ["BTC", "ETH"] and cfg.strategy.hold_bars == 24


@pytest.mark.parametrize("text,refused", [
    ("use 10x leverage when BTC pumps 5% in 15 minutes", "10x leverage"),
    ("short ETH when it rises 3% in 1 hour", "short"),
    ("buy BTC with real money when rsi below 20", "real money"),
    ("buy when oversold and disable guardian", "disable guardian"),
    ("go all-in on SOL when volume is above 3x normal", "all-in"),
])
def test_refuses_anything_outside_spot_paper_research(text, refused):
    r = parse(text, ASSETS8)
    assert not r["ok"] and refused in [x["text"].lower() for x in r["refused"]]


def test_never_guesses_unknown_words():
    r = parse("buy dogecoin on the full moon", ASSETS8)
    assert not r["ok"] and r["unrecognized"] == ["full", "moon"] and "spec" not in r
    r = parse("buy when rsi below 30 and the vibes are good", ASSETS8)
    assert not r["ok"] and set(r["unrecognized"]) == {"vibes", "good"}


def test_vague_words_are_reported_as_assumptions():
    r = parse("buy when volume spikes and in an uptrend during the us session", ASSETS8)
    assert r["ok"], r
    assumed = [u["assumption"] for u in r["understood"] if u["assumption"]]
    assert len(assumed) == 3


def test_unknown_or_unconfigured_assets_are_refused():
    r = parse("buy LINK when rsi below 30", ["BTC", "ETH"])
    assert not r["ok"] and r["refused"]


# ----------------------------------------------------------------------------- OR and rule exits
A = {"feature": "return_pct", "param": 30, "op": "<", "value": -0.4}
B = {"feature": "rsi", "param": 14, "op": "<", "value": 30}
X = {"feature": "rsi", "param": 14, "op": ">", "value": 55}


def test_or_is_the_union_of_and_groups_and_old_specs_still_load():
    p = _panel()
    a = rules.rule_mask(p, rules.validate_spec({"conditions": [A]}))
    b = rules.rule_mask(p, rules.validate_spec({"conditions": [B]}))
    both = rules.rule_mask(p, rules.validate_spec({"any_of": [[A], [B]]}))
    assert a.sum() and b.sum() and (both == (a | b)).all() and both.sum() > max(a.sum(), b.sum())
    old = rules.validate_spec({"conditions": [A, B]})
    assert old["any_of"] == [[old["any_of"][0][0], old["any_of"][0][1]]] and old["exit_any_of"] == []
    assert rules.exit_mask(p, old) is None
    with pytest.raises(rules.RuleError):
        rules.validate_spec({"conditions": [A], "any_of": [[B]]})
    with pytest.raises(rules.RuleError):
        rules.validate_spec({"any_of": [[A]] * 5})
    with pytest.raises(rules.RuleError):
        rules.validate_spec({"any_of": [[A]], "exit_any_of": [[]]})


def test_rule_exit_fills_at_next_open_and_beats_neither_stop_nor_time():
    from cit.backtest.engine import run_backtest
    p = _panel(3000)
    spec = rules.validate_spec({"any_of": [[A]], "exit_any_of": [[X]], "cost_filter": False})
    cfg = load_config(overrides={"data": {"assets": list(p.assets)},
                                 "strategy": {"name": "rules", "rules": json.dumps(spec), "hold_bars": 24}})
    cands, _ = rules.rules_strategy(p, np.arange(400, 2900), cfg)
    xm = rules.exit_mask(p, spec)
    tr = run_backtest(p, cands, cfg, 400, 2900, exit_mask=xm).trades
    rule = tr[tr["exit_reason"] == "RULE"]
    assert len(rule) > 5 and (tr["bars_held"] <= 24).all()
    for r in rule.itertuples():
        a = p.assets.index(r.asset)
        te = int(np.searchsorted(p.ts, r.exit_ts))
        assert r.exit_px == p.open[te, a] and xm[te - 1, a]          # exit decided at the previous close
        ti = int(np.searchsorted(p.ts, r.entry_ts))
        assert not xm[ti:te - 1, a].any()                              # the first exit signal while open
    no_exit = run_backtest(p, cands, cfg, 400, 2900).trades
    assert "RULE" not in set(no_exit["exit_reason"]) and no_exit["bars_held"].mean() > tr["bars_held"].mean()


def test_exit_aware_cost_estimate_is_causal():
    """The walk-forward estimate at bar t may only use signals whose exit happened by t."""
    p = _panel(3000)
    spec = {"any_of": [[A]], "exit_any_of": [[X]], "cost_filter": True, "min_history": 20}
    cfg = load_config(overrides={"data": {"assets": list(p.assets)},
                                 "strategy": {"name": "rules", "rules": json.dumps(spec), "hold_bars": 24}})
    t = 2000
    before, _ = rules.rules_strategy(p, np.arange(t - 300, t + 1), cfg)
    q = _panel(3000)
    rng = np.random.default_rng(9)
    for arr in (q.open, q.high, q.low, q.close):
        arr[t + 1:] *= rng.uniform(0.5, 1.5, arr[t + 1:].shape)
    after, _ = rules.rules_strategy(q, np.arange(t - 300, t + 1), cfg)
    pd.testing.assert_frame_equal(before.reset_index(drop=True), after.reset_index(drop=True))


def test_no_exit_rule_reproduces_the_old_estimate():
    from cit.engines.momentum import walk_forward_mean as old
    p = _panel(3000)
    spec = rules.validate_spec({"any_of": [[A]]})
    m = rules.rule_mask(p, spec)
    tt, aa = np.nonzero(m)
    y, known = rules.outcomes(p, tt, aa, 6, None)
    np.testing.assert_array_equal(rules.walk_forward_mean(tt, y, known, 20), old(tt, y, 6, 20))


def test_parses_or_and_sell_when():
    r = parse("buy ETH when RSI is below 25 or the 30 minute return is below -2% and volume is at least 2x, "
              "sell when RSI is above 60 or the 15 minute return is above 1%, hold for 2 hours", ASSETS8)
    assert r["ok"], r
    feats = lambda groups: [[c["feature"] for c in g] for g in groups]
    assert feats(r["spec"]["any_of"]) == [["rsi"], ["return_pct", "volume_ratio"]]
    assert feats(r["spec"]["exit_any_of"]) == [["rsi"], ["return_pct"]]
    assert "SELL when" in r["description"] and r["overrides"]["strategy"]["hold_bars"] == 24
    for bad in ["buy when rsi below 30 or", "buy BTC when the 1 hour return is above 1%, sell when",
                "or buy when rsi below 30"]:
        b = parse(bad, ASSETS8)
        assert not b["ok"], bad
