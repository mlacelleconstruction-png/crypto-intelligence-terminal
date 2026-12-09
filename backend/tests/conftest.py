import numpy as np
import pandas as pd
import pytest

from cit.config import load_config
from cit.data.store import KIND_SYNTHETIC, build_panel


@pytest.fixture(autouse=True)
def isolated_event_log(tmp_path, monkeypatch):
    """Tests must not write into the real dashboard event log."""
    from cit import events
    monkeypatch.setattr(events, "STATE_DIR", tmp_path / "state")


@pytest.fixture
def cfg():
    return load_config()


def make_panel(ohlc: dict[str, np.ndarray], step=300_000, start=1_700_000_100_000 // 300_000 * 300_000,
               quote_volume=1e9):
    """ohlc: asset -> array (T, 4) of open, high, low, close."""
    frames = {}
    for a, arr in ohlc.items():
        arr = np.asarray(arr, float)
        T = len(arr)
        frames[a] = pd.DataFrame({"ts": start + step * np.arange(T, dtype="int64"), "open": arr[:, 0],
                                  "high": arr[:, 1], "low": arr[:, 2], "close": arr[:, 3],
                                  "volume": np.full(T, 1000.0), "quote_volume": np.full(T, quote_volume),
                                  "trades": np.nan, "taker_buy_base": np.nan, "taker_buy_quote": np.nan})
    last = start + step * len(next(iter(ohlc.values())))
    return build_panel(frames, step, KIND_SYNTHETIC, "test", now_ms=last)


def flat_ohlc(T, price=100.0):
    return np.tile([price, price, price, price], (T, 1))
