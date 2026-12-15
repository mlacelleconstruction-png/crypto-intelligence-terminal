"""Study 016 (reports/study_016_protocol.md): the funding_pair paper book and the look runner.

Synthetic data only. The book is driven through PaperTrader exactly as the live loop drives it, with a fake
public funding endpoint."""
import json

import numpy as np
import pandas as pd
import pytest

from cit import study015 as s15
from cit import study016 as s16
from cit.backtest.engine import PortfolioSim
from cit.config import load_config
from cit.data.synthetic import synthetic_frames
from cit.live import funding_pair as fp
from cit.live.paper import PaperTrader

from conftest import make_panel

STEP = 300_000
H8 = 8 * 3_600_000
DAY = 86_400_000
ASSETS = ["BTC", "ETH", "SOL", "BNB"]
M0 = 1_797_811_200_000            # Monday 2026-12-21 00:00 UTC (shakedown)
M1 = M0 + 7 * DAY                 # Monday 2026-12-28 (shakedown)
M2 = M1 + 7 * DAY                 # Monday 2027-01-04 (first evaluated decision)
BASE_RATE = {"BTC": 1e-4, "ETH": 2e-4, "SOL": -1e-4, "BNB": -2e-4}      # lowest two: BNB, SOL


class Replay:
    def __init__(self, frames):
        self.frames = {f"{a}USDT": f for a, f in frames.items()}
        self.now = 0

    def fetch(self, symbol, start_ms, now_ms):
        f = self.frames[symbol]
        return f[(f["ts"] >= start_ms) & (f["ts"] + STEP <= now_ms)].reset_index(drop=True)


class FakeFunding:
    """Binance-like /fapi/v1/fundingRate: prints every 8 h (stamped 3 ms late), inclusive endTime, limit."""

    def __init__(self, rate=None, fail=0, ignore_end=False):
        self.rate = rate or (lambda a, t: BASE_RATE[a])
        self.fail, self.ignore_end, self.calls = fail, ignore_end, 0

    def __call__(self, url, params, timeout=30.0):
        assert url.endswith("/fapi/v1/fundingRate")
        self.calls += 1
        if self.fail > 0:
            self.fail -= 1
            raise ConnectionError("simulated outage")
        a = params["symbol"][:-4]
        lo, hi = int(params["startTime"]), int(params["endTime"])
        top = hi + 3 * DAY if self.ignore_end else hi
        grid = np.arange((lo // H8) * H8, top + 1, H8) + 3
        out = [{"symbol": params["symbol"], "fundingTime": int(t), "fundingRate": f"{self.rate(a, int(t)):.8f}"}
               for t in grid if lo <= t and (self.ignore_end or t <= hi)]
        return out[:params["limit"]]


def _cfg(enabled=True, **live):
    ov = {"data": {"assets": ASSETS}, "live": {"strategy": "momentum_30m", "bootstrap_days": 2,
                                                "max_history_days": 10, **live},
          "funding_pair": {"enabled": enabled}}
    return load_config(overrides=ov), ov


def _replay(seed=5, scale_after=None):
    frames = synthetic_frames(ASSETS, 18 * 288, seed=seed, start_ms=M0 - 3 * DAY)
    if scale_after is not None:
        for f in frames.values():
            m = f["ts"] > scale_after
            f.loc[m, ["open", "high", "low", "close"]] *= 1.5
    return Replay(frames)


def _trader(tmp_path, rp, funding, enabled=True):
    cfg, ov = _cfg(enabled)
    return PaperTrader(cfg, rp.fetch, now_ms=lambda: rp.now, state_dir=tmp_path, base_overrides=ov, funding_get=funding)


def at(tr, rp, ts):
    rp.now = int(ts + STEP + 5_000)                 # 5 s after the bar opening at ts closed
    return tr.tick()


def _ledger(tmp_path):
    return json.loads((tmp_path / "paper" / "funding_pair" / "ledger.json").read_text())


def _week(tmp_path, monday):
    return next(w for w in _ledger(tmp_path)["weeks"] if w["monday_ms"] == monday)


def _pos(tr):
    return {ASSETS[a]: (p.entry_ts, p.qty) for a, p in tr.book.sim.positions.items()}


# ---------------------------------------------------------------- protocol constants and config
def test_constants_match_protocol():
    assert pd.Timestamp(fp.EVAL_START_MS, unit="ms") == pd.Timestamp("2027-01-04") and s16.FIRST_MS == fp.EVAL_START_MS
    assert pd.Timestamp(fp.EVAL_START_MS, unit="ms").day_name() == "Monday"
    assert pd.Timestamp(s16.LOOKS[1]["not_before_ms"], unit="ms") == pd.Timestamp("2027-07-06")
    assert pd.Timestamp(s16.LOOKS[2]["not_before_ms"], unit="ms") == pd.Timestamp("2028-01-04")
    assert (s16.LOOKS[1]["weeks"], s16.LOOKS[2]["weeks"]) == (26, 52)
    assert (s16.LOOKS[1]["dataset"], s16.LOOKS[2]["dataset"]) == ("forward_016a", "forward_016b")
    h1 = json.loads((s16.ROOT / "reports" / "study_015" / "summary.json").read_text())["hypotheses"]["H1"]
    assert s16.MU_N == h1["E2_value"] and s16.GROSS_REF == h1["estimate"]
    assert (s16.Z_CRIT, s16.SEED, s16.N_RANDOM, s16.TRACK_MAX, s16.DEGEN_CHANGE) == (1.645, 16, 1000, 0.10, 0.10)
    assert s16.MIN_WEEKS == {1: 20, 2: 40} and s15.PAIR == 2
    assert fp.FETCH_BACK_MS == 8 * DAY and fp.DECIDE_WITHIN_MS == DAY
    assert fp.monday_of(M0 + 3 * DAY + 123) == M0 and fp.monday_of(M0) == M0 and fp.monday_of(M0 - 1) == M0 - 7 * DAY


def test_switch_is_off_by_default_and_outside_the_config_hash():
    base = load_config()
    assert base.funding_pair.enabled is False
    on = load_config(overrides={"funding_pair": {"enabled": True}})
    assert on.hash() == base.hash()
    with pytest.raises(ValueError):
        load_config(overrides={"funding_pair": {"enable": True}})


def test_disabled_book_is_absent_and_enabled_book_never_changes_the_main_ledger(tmp_path):
    ticks = [M0 - 3600_000, M0 - STEP, M0, M0 + STEP, M0 + 2 * STEP, M0 + 3 * DAY, M1, M1 + STEP]
    ledgers = {}
    for enabled in (False, True):
        d = tmp_path / str(enabled)
        rp = _replay()
        tr = _trader(d, rp, FakeFunding(), enabled)
        assert (tr.book is not None) == enabled
        for ts in ticks:
            st = at(tr, rp, ts)
            assert ("funding_pair" in st) == enabled
        ledgers[enabled] = (d / "paper" / "ledger.json").read_bytes()
    assert ledgers[True] == ledgers[False]
    assert not (tmp_path / "False" / "paper" / "funding_pair").exists()
    assert [w["pair"] for w in _ledger(tmp_path / "True")["weeks"]] == [["BNB", "SOL"], ["BNB", "SOL"]]


# ---------------------------------------------------------------- decisions
def test_monday_decision_is_study015s_pick_and_fills_at_the_next_open(tmp_path):
    rp, fund = _replay(), FakeFunding()
    tr = _trader(tmp_path, rp, fund)
    at(tr, rp, M0 - STEP)                               # Sunday 23:55: no decision yet
    assert _ledger(tmp_path)["weeks"] == []
    at(tr, rp, M0)
    w = _week(tmp_path, M0)
    assert w["status"] == "DECIDED" and w["late"] is False and w["phase"] == "SHAKEDOWN"
    prints = {a: (np.array([p[0] for p in w["prints"][a]], "int64"), np.array([p[1] for p in w["prints"][a]]))
              for a in ASSETS}
    f7 = s15.f7_at(prints, ASSETS, np.array([M0], "int64"))[0]
    assert w["pair"] == [ASSETS[a] for a in s15.pick(f7, 2, lowest=True)] == ["BNB", "SOL"]
    assert all(min(t for t, _ in w["prints"][a]) >= M0 - 8 * DAY and max(t for t, _ in w["prints"][a]) < M0
               for a in ASSETS)
    assert [g["status"] for g in w["guardian"]] == ["ACCEPTED", "ACCEPTED"]
    at(tr, rp, M0 + STEP)
    assert {a: e for a, (e, _) in _pos(tr).items()} == {"BNB": M0 + STEP, "SOL": M0 + STEP}
    assert fund.calls == len(ASSETS)                    # one download per coin, once per week
    at(tr, rp, M0 + 2 * STEP)
    assert fund.calls == len(ASSETS)


def test_kept_coin_stays_dropped_coin_is_sold_and_new_coin_is_bought(tmp_path):
    def rate(a, t):                                     # ETH's funding collapses in the second week
        return -9e-4 if (a == "ETH" and t >= M1 - 7 * DAY) else BASE_RATE[a]
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding(rate))
    for ts in (M0, M0 + STEP, M0 + 2 * DAY, M1 - STEP, M1, M1 + STEP):
        at(tr, rp, ts)
    w = _week(tmp_path, M1)
    assert w["pair"] == ["ETH", "BNB"] and w["kept"] == ["BNB"] and w["sold"] == ["SOL"] and w["candidates"] == ["ETH"]
    pos = _pos(tr)
    assert set(pos) == {"BNB", "ETH"} and pos["BNB"][0] == M0 + STEP and pos["ETH"][0] == M1 + STEP
    sold = [t for t in tr.book.sim.trades if t["asset"] == "SOL"]
    assert len(sold) == 1 and sold[0]["exit_reason"] == "RULE" and sold[0]["exit_ts"] == M1 + STEP
    assert not [t for t in tr.book.sim.trades if t["asset"] == "BNB"]          # kept, never sold and rebought


def test_late_decision_uses_funding_as_of_monday_and_fills_at_the_next_open(tmp_path):
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding())
    at(tr, rp, M0 - DAY)                                # book running since Sunday
    at(tr, rp, M0 + 3 * 3600_000)                       # offline until 03:00 Monday
    w = _week(tmp_path, M0)
    assert w["late"] is True and w["decided_bar_ts"] == M0 + 3 * 3600_000 and w["pair"] == ["BNB", "SOL"]
    assert max(t for t, _ in w["prints"]["BTC"]) < M0
    at(tr, rp, M0 + 3 * 3600_000 + STEP)
    assert {e for e, _ in _pos(tr).values()} == {M0 + 3 * 3600_000 + STEP}


def test_no_decision_within_24_hours_is_missed_and_holdings_are_kept(tmp_path):
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding())
    at(tr, rp, M0 - DAY)
    at(tr, rp, M0 + DAY + 3600_000)                     # first tick after the 24-hour window
    w = _week(tmp_path, M0)
    assert w["status"] == "MISSED" and tr.book.sim.positions == {}
    at(tr, rp, M1)
    assert _week(tmp_path, M1)["status"] == "DECIDED"


def test_failed_download_is_retried_at_the_next_fresh_bar(tmp_path):
    rp, fund = _replay(), FakeFunding(fail=1)
    tr = _trader(tmp_path, rp, fund)
    at(tr, rp, M0)
    led = _ledger(tmp_path)
    assert led["weeks"] == [] and led["errors"] == 1 and "simulated outage" in led["last_error"]
    at(tr, rp, M0 + STEP)
    w = _week(tmp_path, M0)
    assert w["status"] == "DECIDED" and w["late"] is True and w["pair"] == ["BNB", "SOL"]


def test_causality_future_funding_and_prices_do_not_change_the_pick(tmp_path):
    def wild(a, t):                                     # prints at or after Monday would reverse the ranking
        return (-BASE_RATE[a] * 100) if t >= M0 else BASE_RATE[a]
    recs = []
    for i, (fund, rp) in enumerate([(FakeFunding(), _replay()), (FakeFunding(wild, ignore_end=True),
                                                                  _replay(scale_after=M0))]):
        d = tmp_path / str(i)
        tr = _trader(d, rp, fund)
        at(tr, rp, M0)
        w = _week(d, M0)
        recs.append((w["pair"], w["f7"], w["prints"]))
    assert recs[0] == recs[1]


# ---------------------------------------------------------------- GUARDIAN, restarts, shakedown, isolation
def test_entries_go_through_guardian(tmp_path):
    rp = _replay()
    (tmp_path / "risk_overrides.json").write_text(json.dumps({"emergency_stop": True}))
    tr = _trader(tmp_path, rp, FakeFunding())
    at(tr, rp, M0)
    at(tr, rp, M0 + STEP)
    w = _week(tmp_path, M0)
    assert [g["status"] for g in w["guardian"]] == ["REJECTED", "REJECTED"]
    assert all("emergency_stop" in g["reasons"] for g in w["guardian"]) and tr.book.sim.positions == {}
    assert all(d["source"] == "GUARDIAN" for d in _ledger(tmp_path)["decisions"])


def test_position_older_than_the_candle_window_survives_a_restart(tmp_path):
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding())
    for ts in (M0, M0 + STEP, M0 + 4 * DAY, M1, M1 + STEP, M1 + 4 * DAY):
        at(tr, rp, ts)
    snap = _pos(tr)
    assert set(snap) == {"BNB", "SOL"} and all(e == M0 + STEP for e, _ in snap.values())
    led = _ledger(tmp_path)
    panel = tr.panel
    assert panel.ts[0] > M0 + STEP                      # the entry bar has left the 10-day window
    with pytest.raises(KeyError):
        PortfolioSim(tr.book.cfg, len(ASSETS), ASSETS).load_state(led["sim"], panel)
    tr2 = _trader(tmp_path, rp, FakeFunding())
    assert tr2.restore()
    at(tr2, rp, M1 + 4 * DAY + STEP)
    assert _pos(tr2) == snap
    assert tr2.book.sim.cash == pytest.approx(tr.book.sim.cash)


def test_shakedown_is_archived_and_evaluation_restarts_with_fresh_capital(tmp_path):
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding())
    for ts in (M0, M0 + STEP, M1, M1 + STEP, M1 + 3 * DAY, M2 - STEP):
        at(tr, rp, ts)
    assert tr.book.phase == "SHAKEDOWN" and tr.book.sim.positions
    at(tr, rp, M2)
    led = _ledger(tmp_path)
    assert led["phase"] == "EVALUATION" and [w["phase"] for w in led["weeks"]] == ["EVALUATION"]
    assert len(led["archived"]) == 1
    arch = json.loads((tmp_path / "paper" / "funding_pair" / led["archived"][0]).read_text())
    assert [w["monday_ms"] for w in arch["weeks"]] == [M0, M1] and arch["open_positions"]
    assert tr.book.sim.trades == [] and tr.book.sim.cash == pytest.approx(10_000.0)
    at(tr, rp, M2 + STEP)
    assert {e for e, _ in _pos(tr).values()} == {M2 + STEP}


def test_a_book_error_never_stops_the_main_tick(tmp_path, monkeypatch):
    rp = _replay()
    tr = _trader(tmp_path, rp, FakeFunding())
    monkeypatch.setattr(fp.FundingPairBook, "tick", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    st = at(tr, rp, M0)
    assert st["state"] == "running" and st["funding_pair"]["state"] == "error" and "boom" in st["funding_pair"]["error"]
    assert (tmp_path / "paper" / "ledger.json").exists()
    assert tr.book_errors == 1
    st = at(tr, rp, M0 + STEP)
    assert st["state"] == "running" and tr.book_errors == 2


# ---------------------------------------------------------------- the look runner
def _forward(effect: float, constant_funding=False, seed=1, weeks=26):
    """Synthetic forward panel from 2026-12-28 and funding from 2026-12-01: each Monday the 2 lowest-F7 coins
    get `effect` extra weekly log return (realised at the first bar after the fill)."""
    rng = np.random.default_rng(seed)
    first = s16.FIRST_MS
    start = first - 7 * DAY
    T = (weeks + 1) * s15.WEEK + 7 * 288 + 400
    ts = start + STEP * np.arange(T)
    mondays = first + s15.WEEK_MS * np.arange(weeks)
    f7w = rng.normal(0, 1e-4, (weeks, len(ASSETS))) if not constant_funding else \
        np.tile([4e-4, 3e-4, 2e-4, 1e-4], (weeks, 1))
    times = np.arange(first - 40 * DAY, first + weeks * 7 * DAY, H8)
    funding = {}
    for j, a in enumerate(ASSETS):
        w_of = (times + 7 * DAY - first) // s15.WEEK_MS          # prints in [m - 7 d, m) feed week m
        r = np.where((w_of >= 0) & (w_of < weeks), f7w[np.clip(w_of, 0, weeks - 1), j] / 21, 1e-5)
        funding[a] = (times.astype("int64"), r)
    logp = np.zeros((T, len(ASSETS)))
    for w, m in enumerate(mondays):
        f7 = s15.f7_at(funding, ASSETS, np.array([m]))[0]
        pair = s15.pick(f7, 2, lowest=True)
        jump = rng.normal(0, 0.03, len(ASSETS))
        jump[pair] += effect
        i = int((m - start) // STEP) + 2
        logp[i:] += jump
    px = 100 * np.exp(logp)
    panel = make_panel({a: np.column_stack([px[:, j]] * 4) for j, a in enumerate(ASSETS)}, start=int(start))
    return panel, funding


def test_runner_finds_a_planted_edge_and_retires_a_planted_loss():
    panel, funding = _forward(+0.04)
    r = s16.evaluate(panel, funding, 1, n_random=50)["summary"]["primary"]
    assert r["verdict"] == "CONTINUE" and r["label"] == "on track" and r["m"] > 0.01 and r["evaluable_weeks"] == 26
    panel, funding = _forward(-0.04)
    r = s16.evaluate(panel, funding, 1, n_random=50)["summary"]["primary"]
    assert r["verdict"] == "RETIRE" and r["z"] < -1.645


def test_look2_retires_when_the_mean_is_not_positive_even_if_z_is_not_significant():
    panel, funding = _forward(0.0, seed=3, weeks=52)
    r = s16.evaluate(panel, funding, 2, n_random=20)["summary"]["primary"]
    assert r["retire_rule_m_le_0"] is True
    assert r["verdict"] == ("RETIRE" if (r["m"] <= 0 or r["z"] < -1.645) else "NOT_REJECTED")


def test_a_pair_that_never_changes_is_degenerate():
    panel, funding = _forward(0.04, constant_funding=True)
    r = s16.evaluate(panel, funding, 1, n_random=20)["summary"]["primary"]
    assert r["pair_change_share"] == 0 and r["degenerate"] and r["verdict"] == "DEGENERATE"


def test_primary_measure_is_study015s_unit_strategy():
    panel, funding = _forward(0.02)
    out = s16.evaluate(panel, funding, 1, n_random=20)
    wk = out["weekly"]
    dec, _ = s16.decision_bars(panel.ts, s16.FIRST_MS, 26)
    Y = s15.weekly_outcomes(panel, dec)
    F7 = s15.f7_at(funding, ASSETS, s16.FIRST_MS + s15.WEEK_MS * np.arange(26))
    Wt = s15.weights_pairs([s15.pick(F7[w], 2, True) for w in range(26)], len(ASSETS))
    ref = s15.simulate(Wt, Y, 13e-4)["r_net"]
    np.testing.assert_allclose(wk["r_net"].to_numpy(), ref)
    d = np.log1p(ref) - np.log1p(s15.basket_returns(Y))
    assert out["summary"]["primary"]["m"] == pytest.approx(d.mean())


def _paper_ledger(panel, funding, flip=0):
    assets = ASSETS
    weeks = []
    for w in range(26):
        m = int(s16.FIRST_MS + w * s15.WEEK_MS)
        f7 = s15.f7_at(funding, assets, np.array([m]))[0]
        pair = [assets[a] for a in s15.pick(f7, 2, True)]
        if w < flip:
            pair = [a for a in assets if a not in pair][:2]
        prints = {a: [[int(t), float(r)] for t, r in zip(*funding[a]) if m - 8 * DAY <= t < m] for a in assets}
        weeks.append({"monday_ms": m, "status": "DECIDED", "phase": "EVALUATION", "late": False, "pair": pair,
                      "prints": prints, "equity_at_decision": 10_000 + w})
    return {"weeks": weeks, "decisions": [], "trades": [], "archived": []}


def test_tracking_passes_when_the_book_matches_and_fails_above_ten_percent():
    panel, funding = _forward(0.02)
    ok = s16.evaluate(panel, funding, 1, n_random=20, ledger=_paper_ledger(panel, funding))["summary"]["tracking"]
    assert ok["state"] == "PASS" and ok["pair_mismatch_share"] == 0 and ok["max_abs_f7_difference_live_vs_dataset"] < 1e-15
    bad = s16.evaluate(panel, funding, 1, n_random=20, ledger=_paper_ledger(panel, funding, flip=3))["summary"]["tracking"]
    assert bad["state"] == "TRACKING_FAIL" and bad["pair_mismatch_share"] == pytest.approx(3 / 26)


def test_run_is_date_gated_once_only_and_look2_needs_a_surviving_look1(tmp_path):
    panel, funding = _forward(-0.04)
    kw = dict(out=tmp_path / "out", book_ledger=tmp_path / "none.json", main_ledger=tmp_path / "none2.json",
              panel=panel, funding=funding, n_random=20)
    with pytest.raises(SystemExit):
        s16.run(1, now_ms=s16.LOOKS[1]["not_before_ms"] - 1, **kw)
    with pytest.raises(SystemExit):
        s16.run(2, now_ms=s16.LOOKS[2]["not_before_ms"], **kw)                # look 1 not run yet
    s = s16.run(1, now_ms=s16.LOOKS[1]["not_before_ms"], **kw)
    assert s["primary"]["verdict"] == "RETIRE" and (tmp_path / "out" / "look1" / "weekly.csv").exists()
    with pytest.raises(SystemExit):
        s16.run(1, now_ms=s16.LOOKS[1]["not_before_ms"], **kw)                # once only
    with pytest.raises(SystemExit):
        s16.run(2, now_ms=s16.LOOKS[2]["not_before_ms"], **kw)                # look 1 retired H1


def test_status_without_a_ledger(tmp_path):
    assert s16.status(tmp_path / "missing.json")["state"] == "no ledger yet"
