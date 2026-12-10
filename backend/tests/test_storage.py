"""Embedded storage: cross-process event log, JSONL mirror identical to its source, candle store."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cit import db, events
from cit.config import load_config
from test_live import STEP, _cfg as live_cfg, replay  # noqa: F401  (replay is a fixture)

BACKEND = Path(__file__).resolve().parents[1]


def test_events_from_another_process_are_visible():
    events.emit("RADAR", "here", "from this process")
    code = ("import sys; from pathlib import Path; from cit import events; events.STATE_DIR = Path(sys.argv[1]); "
            "events.emit('STRATEGY_LAB', 'there', 'from the paper loop process', n=7)")
    subprocess.run([sys.executable, "-c", code, str(events.STATE_DIR)], cwd=BACKEND, check=True,
                   env={**os.environ, "PYTHONPATH": str(BACKEND)})
    evs = events.recent(0, 10)
    assert [e["kind"] for e in evs] == ["here", "there"] and evs[1]["data"] == {"n": 7}
    assert evs[1]["seq"] > evs[0]["seq"] and events.recent(evs[0]["seq"]) == evs[1:]


def test_legacy_jsonl_log_is_imported_once_in_order(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "STATE_DIR", tmp_path / "legacy")
    (tmp_path / "legacy").mkdir()
    old = [{"seq": 5, "ts": 1.0 + i, "engine": "RADAR", "kind": f"k{i}", "message": f"m{i}", "data": {"i": i}}
           for i in range(3)]
    (tmp_path / "legacy" / "events.jsonl").write_text("\n".join(json.dumps(e) for e in old) + "\nnot json\n")
    got = events.recent(0, 10)
    assert [e["kind"] for e in got] == ["k0", "k1", "k2"] and [e["seq"] for e in got] == [1, 2, 3]
    events.emit("RADAR", "new", "after import")
    events._CON.clear()                                    # a fresh process must not import again
    assert [e["kind"] for e in events.recent(0, 10)] == ["k0", "k1", "k2", "new"]
    assert len(events.recent(0, 2)) == 2 and events.recent(0, 2)[-1]["kind"] == "new"


def _cfg(tmp_path):
    return load_config(overrides={"data": {"data_dir": str(tmp_path / "data")}})


def test_snapshot_mirror_equals_the_jsonl_source(tmp_path):
    from cit.live import recorder
    cfg = _cfg(tmp_path)
    day1, day2 = 1_796_874_000_000, 1_796_874_000_000 + 86_400_000
    rows1 = [{"asset": a, "ts": day1 + i * 60_000, "bid": 1.0 + i, "spread_bps": 0.5, "collector": 2}
             for i in range(5) for a in ("BTC", "ETH")]
    rows2 = [{"asset": "BTC", "ts": day2 + i, "bid": 9.0, "spread_bps": None, "extra_field": i} for i in range(3)]
    recorder.append(cfg, "orderbook", rows1)
    recorder.append(cfg, "orderbook", rows2)
    pd.testing.assert_frame_equal(recorder.load_indexed(cfg, "orderbook"), recorder.load(cfg, "orderbook"),
                                  check_dtype=False)
    pd.testing.assert_frame_equal(recorder.load_indexed(cfg, "orderbook", day1 + 120_000).reset_index(drop=True),
                                  recorder.load(cfg, "orderbook", day1 + 120_000).reset_index(drop=True),
                                  check_dtype=False)
    # a line being written (no newline yet) is not imported until it is complete
    f = recorder.live_dir(cfg, "orderbook") / "2026-12-11.jsonl"
    with open(f, "a") as fh:
        fh.write('{"asset": "SOL", "ts": %d, "bid"' % (day2 + 99))
    assert recorder.sync(cfg, "orderbook") == 0
    with open(f, "a") as fh:
        fh.write(': 3.0}\n')
    assert recorder.sync(cfg, "orderbook") == 1 and recorder.sync(cfg, "orderbook") == 0
    pd.testing.assert_frame_equal(recorder.load_indexed(cfg, "orderbook"), recorder.load(cfg, "orderbook"),
                                  check_dtype=False)
    # the mirror is rebuildable from the source
    recorder.market_db(cfg).unlink()
    for p in recorder.market_db(cfg).parent.glob("market.db-*"):
        p.unlink()
    pd.testing.assert_frame_equal(recorder.load_indexed(cfg, "orderbook"), recorder.load(cfg, "orderbook"),
                                  check_dtype=False)


def test_candles_round_trip_and_upserts_are_idempotent(tmp_path):
    path = tmp_path / "m.db"
    ts = 1_796_874_000_000 + 300_000 * np.arange(10)
    df = pd.DataFrame({"ts": ts, "open": np.arange(10.0), "high": 2.0, "low": 0.5, "close": 1.5, "volume": 3.0,
                       "quote_volume": 4.0, "trades": np.nan, "taker_buy_base": 1.0, "taker_buy_quote": 2.0})
    assert db.upsert_candles(path, "binance_spot_live", "5m", "BTC", df) == 10
    db.upsert_candles(path, "binance_spot_live", "5m", "BTC", df.iloc[5:])
    got = db.load_candles(path, "binance_spot_live", "5m", "BTC")
    pd.testing.assert_frame_equal(got, df, check_dtype=False)
    assert len(db.load_candles(path, "binance_spot_live", "5m", "BTC", int(ts[3]), int(ts[7]))) == 4
    st = db.store_status(path)
    assert st["candles"][0]["rows"] == 10 and st["candles"][0]["asset"] == "BTC"


def test_paper_trader_persists_candles_only_when_asked(tmp_path, replay):
    from cit.live.paper import PaperTrader
    cfg, ov = live_cfg()
    first = replay.frames["BTCUSDT"]["ts"].iloc[0]
    replay.now = int(first + 801 * STEP + 5_000)
    store = tmp_path / "market.db"
    tr = PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path, base_overrides=ov,
                     candle_store=store)
    tr.tick()
    got = db.load_candles(store, "binance_spot_live", cfg.data.interval, "BTC")
    pd.testing.assert_frame_equal(got.reset_index(drop=True),
                                  tr.frames["BTC"][got.columns].reset_index(drop=True), check_dtype=False)
    PaperTrader(cfg, replay.fetch, now_ms=lambda: replay.now, state_dir=tmp_path / "b", base_overrides=ov).tick()
    assert not (tmp_path / "b" / "market.db").exists()
