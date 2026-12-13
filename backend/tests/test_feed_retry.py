"""Feed retry with backoff: transient faults are retried a fixed number of times, others never."""
import pytest
import requests

from cit.live import feeds

URL = "https://api.binance.com/api/v3/klines"


class Resp:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self._body, self.headers, self.text = code, body, headers or {}, "x"

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


@pytest.fixture
def setup(monkeypatch):
    sleeps = []
    monkeypatch.setattr(feeds, "_sleep", sleeps.append)

    def install(outcomes):
        s = FakeSession(outcomes)
        monkeypatch.setattr(feeds, "_sess", lambda: s)
        return s
    return install, sleeps


def test_connection_drop_is_retried_with_backoff(setup):
    install, sleeps = setup
    s = install([requests.ConnectionError("aborted"), requests.ConnectionError("aborted"), Resp(200, [1])])
    assert feeds.public_get(URL, {"symbol": "BTCUSDT"}) == [1]
    assert s.calls == 3 and sleeps == list(feeds.RETRY_DELAYS_S)


def test_gives_up_after_the_retries_as_a_feed_error(setup):
    install, sleeps = setup
    s = install([requests.ConnectionError("aborted")] * 3)
    with pytest.raises(feeds.FeedError, match="after 3 attempts"):
        feeds.public_get(URL)
    assert s.calls == 3


def test_server_errors_and_short_429_are_retried(setup):
    install, sleeps = setup
    s = install([Resp(503), Resp(429, headers={"Retry-After": "3"}), Resp(200, {"ok": 1})])
    assert feeds.public_get(URL) == {"ok": 1}
    assert s.calls == 3 and sleeps == [feeds.RETRY_DELAYS_S[0], 3.0]


@pytest.mark.parametrize("outcome", [Resp(418), Resp(400), Resp(429, headers={"Retry-After": "60"}),
                                     requests.Timeout("slow")])
def test_bans_client_errors_long_waits_and_timeouts_are_not_retried(setup, outcome):
    install, sleeps = setup
    s = install([outcome, Resp(200, [1])])
    with pytest.raises(feeds.FeedError):
        feeds.public_get(URL)
    assert s.calls == 1 and sleeps == []


def test_allowlist_checked_before_any_request(setup):
    install, _ = setup
    s = install([Resp(200, [1])])
    with pytest.raises(feeds.FeedError, match="non-allowlisted"):
        feeds.public_get("https://api.binance.com/api/v3/order")
    assert s.calls == 0


def test_order_book_timestamp_is_from_the_successful_attempt(setup, monkeypatch):
    install, _ = setup
    book = {"bids": [["100", "5"], ["99", "5"]], "asks": [["101", "5"], ["102", "5"]]}
    install([requests.ConnectionError("aborted"), Resp(200, book)])
    clock = iter([1_000.0, 1_002.0])
    monkeypatch.setattr(feeds.time, "time", lambda: next(clock))
    assert feeds.order_book("BTCUSDT")["ts"] == 1_002_000
