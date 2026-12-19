"""Archive downloader for study 019 (cit/archive.py, feeds.public_get_file): allowlist, checksums, file format, fetch-once
and resume. Synthetic files only; no test may reach the network."""
import hashlib
import io
import json
import threading
import zipfile

import numpy as np
import pandas as pd
import pytest
import requests

from cit import archive as ar
from cit.config import ROOT
from cit.live import feeds

PAIRS = ROOT / "reports" / "study_019_pairs.csv"
HOST = "https://data.binance.vision"
GOOD = HOST + "/data/spot/monthly/klines/ABCUSDT/1d/ABCUSDT-1d-2024-01.zip"
DAY = ar.DAY_MS


class Resp:
    def __init__(self, code, content=b"", headers=None):
        self.status_code, self.content, self.headers, self.text = code, content, headers or {}, "x"


class FakeSession:
    def __init__(self, outcomes=()):
        self.outcomes, self.calls = list(outcomes), []

    def get(self, url, params=None, timeout=None, allow_redirects=True):
        self.calls.append((url, params, allow_redirects))
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return o


@pytest.fixture(autouse=True)
def session(monkeypatch):
    """Every test: no real session and no real waiting."""
    s = FakeSession()
    monkeypatch.setattr(feeds, "_sess", lambda: s)
    monkeypatch.setattr(feeds, "_sleep", lambda t: None)
    return s


def ms(iso):
    return int(pd.Timestamp(iso, tz="UTC").value // 1_000_000)


def row(day_ms, price=10.0, qv=5000.0, unit=1):
    return [day_ms * unit, price, price * 1.1, price * 0.9, price * 1.05, 500, (day_ms + DAY) * unit - 1, qv, 42, 250,
            2500, 0]


def month_rows(month, skip=(), **kw):
    """One row a day; microseconds from 2025-01, as in the real archive."""
    lo, hi = ar._month_ms(month)
    unit = 1000 if month >= "2025-01" else 1
    return [row(d, price=10.0 + i, unit=unit, **kw) for i, d in enumerate(range(lo, hi, DAY)) if i + 1 not in skip]


def make_zip(sym, month, rows, header=False, members=None, text=None):
    if text is None:
        head = "open_time,open,high,low,close,volume,close_time,quote_volume,count,tb,tq,ignore\n" if header else ""
        text = head + "".join(",".join(map(str, r)) + "\n" for r in rows)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for m in members or [f"{sym}-1d-{month}.csv"]:
            z.writestr(m, text)
    return buf.getvalue()


def checksum(sym, month, data):
    return f"{hashlib.sha256(data).hexdigest()}  {sym}-1d-{month}.zip\n"


def parse(month="2024-01", rows=None, sym="ABCUSDT", **kw):
    data = make_zip(sym, month, month_rows(month) if rows is None else rows, **kw)
    return ar.parse_month(sym, month, data, checksum(sym, month, data))


# ---------------------------------------------------------------- allowlist and transport
def test_allowlist_accepts_the_files_of_the_study(session):
    for sym, months in ar.read_pairs(PAIRS).items():
        for m in months:
            url = ar.URL.format(sym=sym, month=m)
            feeds._check_file(url)
            feeds._check_file(url + ".CHECKSUM")
    assert session.calls == []


@pytest.mark.parametrize("url", [
    GOOD.replace("/1d/", "/1h/").replace("-1d-", "-1h-"),                       # another interval
    GOOD.replace("-1d-", "-1h-"),
    GOOD.replace("monthly", "daily"),
    GOOD.replace("2024-01", "2024-01-05"),
    GOOD.replace("monthly/klines", "monthly/trades"),
    GOOD.replace("/spot/", "/futures/um/"),
    GOOD.replace("/ABCUSDT/", "/ABDUSDT/"),                                      # folder and file disagree
    GOOD.replace("ABCUSDT-", "XABCUSDT-"),
    GOOD.replace("ABCUSDT", "ABCBTC"),
    GOOD.replace("ABCUSDT", "abcusdt"),
    GOOD.replace("ABCUSDT", "USDT"),
    GOOD.replace("ABCUSDT", "AB%43USDT"),
    GOOD.replace("ABCUSDT", "ÄBCUSDT"),
    GOOD.replace("/data/spot", "/data/../data/spot"),
    GOOD.replace("/1d/", "/1d/../1d/"),
    GOOD.replace("/1d/", "//1d/"),
    GOOD.replace("2024-01", "2024-13"), GOOD.replace("2024-01", "2024-00"), GOOD.replace("2024-01", "1999-01"),
    GOOD.replace(".zip", ".csv"), GOOD + ".exe", GOOD + ".checksum", GOOD + ".CHECKSUM.CHECKSUM", GOOD + "/",
    GOOD.replace("https", "http"), GOOD.replace("https", "ftp"), GOOD.replace("https:", ""),
    GOOD.replace("vision", "vision.evil.com"), GOOD.replace("data.binance", "data-binance"),
    GOOD.replace("data.binance", "xdata.binance"), GOOD.replace("data.binance.vision", "binance.vision"),
    GOOD.replace("data.binance.vision", "api.binance.com"), GOOD.replace("vision", "vision."),
    GOOD.replace("data.binance.vision", "evil.com/data.binance.vision"),
    GOOD.replace("data.binance", "user:pw@data.binance"), GOOD.replace("data.binance", "@data.binance"),
    GOOD.replace("vision", "vision@evil.com"), GOOD.replace("vision", "vision:443"), GOOD.replace("vision", "vision:"),
    GOOD + "?x=1", GOOD + "?", GOOD + "#a", GOOD + "#", GOOD + ";a=1", GOOD + ";",
    GOOD + "\n", " " + GOOD, GOOD.replace("/1d/", "/1d\n/"), GOOD.replace("/1d/", "\\1d\\"),
    "https://api.binance.com/api/v3/klines", "https://wikimedia.org/", HOST, HOST + "/", "",
])
def test_everything_else_is_refused_before_any_request(session, url):
    session.outcomes = [Resp(200, b"x")]
    with pytest.raises(feeds.FeedError, match="refusing non-allowlisted endpoint"):
        feeds.public_get_file(url)
    assert session.calls == []


def test_the_json_reader_still_refuses_the_archive(session):
    session.outcomes = [Resp(200, b"x")]
    for url in (GOOD, GOOD + ".CHECKSUM"):
        with pytest.raises(feeds.FeedError, match="refusing non-allowlisted endpoint"):
            feeds.public_get(url)
    assert session.calls == []
    assert "data.binance.vision" not in {*feeds.ALLOWED, *feeds.ALLOWED_PATTERNS}
    assert list(feeds.FILE_PATTERNS) == ["data.binance.vision"]


def test_file_is_returned_as_bytes_without_parameters_or_redirects(session):
    session.outcomes = [Resp(200, b"PK\x00raw")]
    assert feeds.public_get_file(GOOD) == b"PK\x00raw"
    assert session.calls == [(GOOD, None, False)]


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_redirects_are_refused(session, code):
    session.outcomes = [Resp(code, headers={"Location": "https://evil.com/x.zip"}), Resp(200, b"x")]
    with pytest.raises(feeds.FeedError, match=f"HTTP {code}"):
        feeds.public_get_file(GOOD)
    assert len(session.calls) == 1


def test_oversized_file_is_refused(session):
    session.outcomes = [Resp(200, bytes(feeds.MAX_FILE_BYTES)), Resp(200, bytes(feeds.MAX_FILE_BYTES + 1))]
    assert len(feeds.public_get_file(GOOD)) == feeds.MAX_FILE_BYTES == 2_000_000
    with pytest.raises(feeds.FeedError, match="above the limit"):
        feeds.public_get_file(GOOD)


def test_file_retries_follow_the_rules_of_public_get(session):
    session.outcomes = [requests.ConnectionError("aborted"), Resp(503), Resp(200, b"ok")]
    assert feeds.public_get_file(GOOD) == b"ok" and len(session.calls) == 3
    session.calls.clear()
    session.outcomes = [requests.ConnectionError("aborted")] * 3
    with pytest.raises(feeds.FeedError, match="after 3 attempts"):
        feeds.public_get_file(GOOD)
    for once in (Resp(404), Resp(418), requests.Timeout("slow")):
        session.calls.clear()
        session.outcomes = [once, Resp(200, b"ok")]
        with pytest.raises(feeds.FeedError):
            feeds.public_get_file(GOOD)
        assert len(session.calls) == 1


# ---------------------------------------------------------------- one file
def test_parse_by_hand():
    df = parse(rows=[[ms("2024-01-03"), "0.5", "0.75", "0.25", "0.6", "100", ms("2024-01-04") - 1, "55.5", 7, 1, 2, 0]])
    assert list(df.columns) == ["day", "open", "high", "low", "close", "qv"]
    assert df.iloc[0].tolist() == [ms("2024-01-03"), 0.5, 0.75, 0.25, 0.6, 55.5]
    assert df["day"].dtype == "int64" and set(df.dtypes.astype(str)[1:]) == {"float64"}


@pytest.mark.parametrize("month,first_time", [("2024-12", 1_733_011_200_000), ("2025-01", 1_735_689_600_000_000)])
def test_milliseconds_and_microseconds_give_the_same_days(month, first_time):
    rows = month_rows(month)
    assert rows[0][0] == first_time
    df = parse(month, rows)
    assert df["day"].tolist() == [ms(f"{month}-{d:02d}") for d in range(1, 32)]
    assert df["open"].tolist() == [10.0 + i for i in range(31)]


def test_a_header_line_is_tolerated_once():
    pd.testing.assert_frame_equal(parse(header=True), parse())
    line = ",".join(map(str, row(ms("2024-01-01"))))
    with pytest.raises(ValueError, match="not 12 numbers"):
        parse(text="open_time,open\nopen_time,open\n" + line + "\n")
    with pytest.raises(ValueError, match="not 12 numbers"):                      # a damaged first row is not a header
        parse(text="x" + line + "\n" + line + "\n")


def test_windows_line_ends_and_no_final_line_end():
    lines = [",".join(map(str, r)) for r in month_rows("2024-01")]
    pd.testing.assert_frame_equal(parse(text="\r\n".join(lines)), parse())


def test_odd_prices_and_zero_volume_are_kept():
    rows = month_rows("2024-01")
    rows[3][7] = 0
    rows[4][1:5] = [0, 0, 0, 0]
    rows[5][2], rows[5][3] = 1, 99                                                # high below low
    rows[6][1] = -4
    rows[7][1] = "1e-05"
    df = parse(rows=rows)
    assert len(df) == 31 and df["qv"][3] == 0 and df.loc[4, ["open", "high", "low", "close"]].eq(0).all()
    assert (df["high"][5], df["low"][5], df["open"][6], df["open"][7]) == (1, 99, -4, 1e-05)


def test_missing_days_stay_missing():
    df = parse(rows=month_rows("2024-01", skip=(1, 15, 31)))
    assert len(df) == 28 and ms("2024-01-15") not in set(df["day"])


def test_checksum_problems_are_refused():
    data = make_zip("ABCUSDT", "2024-01", month_rows("2024-01"))
    good = checksum("ABCUSDT", "2024-01", data)
    assert len(ar.parse_month("ABCUSDT", "2024-01", data, good)) == 31
    for text in (good.replace("ABC", "ABD"), good.replace("2024-01", "2024-02"), good[1:], good + good, "",
                 "<html>not found</html>"):
        with pytest.raises(ValueError, match="unexpected checksum"):
            ar.parse_month("ABCUSDT", "2024-01", data, text)
    for content, text in ((data, "0" * 64 + good[64:]), (data[:-1], good)):
        with pytest.raises(ValueError, match="does not match its checksum"):
            ar.parse_month("ABCUSDT", "2024-01", content, text)


@pytest.mark.parametrize("members", [["ABCUSDT-1d-2024-02.csv"], ["ABDUSDT-1d-2024-01.csv"],
                                     ["../ABCUSDT-1d-2024-01.csv"], ["ABCUSDT-1d-2024-01.csv", "extra.csv"]])
def test_unexpected_zip_members_are_refused(members):
    with pytest.raises(ValueError, match="unexpected members"):
        parse(members=members)


def test_unreadable_or_huge_zips_are_refused():
    for data in (b"", b"not a zip", make_zip("ABCUSDT", "2024-01", month_rows("2024-01"))[:200]):
        with pytest.raises(ValueError, match="not a readable zip"):
            ar.parse_month("ABCUSDT", "2024-01", data, checksum("ABCUSDT", "2024-01", data))
    with pytest.raises(ValueError, match="above the limit"):
        parse(text="0" * (ar.MAX_CSV_BYTES + 1))
    with pytest.raises(ValueError):
        parse(text="1,2,µ\n")


def test_rows_with_wrong_times_are_refused():
    day = ms("2024-01-10")
    for bad in (ms("2023-12-31"), ms("2024-02-01"), day + 1, day + 3_600_000, day * 1000 + 1, day * 1000 + 1000,
                day * 10**6, day // 1000, -day, 0):
        with pytest.raises(ValueError, match="not a UTC midnight of 2024-01"):
            parse(rows=[row(ms("2024-01-01")), [bad, *row(day)[1:]]])
    for days in (("2024-01-02", "2024-01-02"), ("2024-01-03", "2024-01-02")):
        with pytest.raises(ValueError, match="repeated or out of order"):
            parse(rows=[row(ms(d), price=10.0 + i) for i, d in enumerate(days)])
    with pytest.raises(ValueError, match="repeated"):                             # the same day in both units
        parse(rows=[row(day), row(day, unit=1000)])


def test_an_exact_repeat_of_the_row_before_counts_once():
    """Amendment 2 of study 019: AXSUSDT 2026-02 and UMAUSDT 2026-07 hold one row twice."""
    rows = month_rows("2026-02")
    pd.testing.assert_frame_equal(parse("2026-02", rows[:10] + rows[9:]), parse("2026-02", rows))
    for c in range(1, 12):                                                         # any other value: refused
        other = list(rows[9])
        other[c] = 12345
        with pytest.raises(ValueError, match="repeated"):
            parse("2026-02", rows[:10] + [other] + rows[10:])
    with pytest.raises(ValueError, match="repeated"):                              # a repeat further down: refused
        parse("2026-02", rows[:10] + [rows[8]] + rows[10:])


@pytest.mark.parametrize("col", range(12))
def test_cells_that_are_not_numbers_are_refused(col):
    for bad in ("", "nan", "inf", "abc", "1_0", " 1", "0x1", '"1"'):
        rows = month_rows("2024-01")
        rows[2][col] = bad
        with pytest.raises(ValueError, match="not 12 numbers"):
            parse(rows=rows)


def test_wrong_number_of_columns_and_empty_files_are_refused():
    for rows in ([row(ms("2024-01-01"))[:11]], [row(ms("2024-01-01")) + [0]]):
        with pytest.raises(ValueError, match="not 12 numbers"):
            parse(rows=rows)
    for header in (False, True):
        with pytest.raises(ValueError, match="no rows"):
            parse(rows=[], header=header)
    with pytest.raises(ValueError):                                              # a fractional open time
        parse(rows=[[f"{ms('2024-01-01')}.0", *row(ms("2024-01-01"))[1:]]])


# ---------------------------------------------------------------- list of pairs
HEAD = "symbol,use,first_month,last_month,files,missing_months,reason\n"


def test_the_real_list_gives_the_protocol_counts():
    pairs = ar.read_pairs(PAIRS, "2020-01", "2026-11")
    assert len(pairs) == 569 and sum(map(len, pairs.values())) == 25_392
    assert pairs == ar.read_pairs(PAIRS)
    assert min(m[0] for m in pairs.values()) == "2020-01" and max(m[-1] for m in pairs.values()) == "2026-11"
    assert not {"BTCUSDT", "USDCUSDT", "BTCUPUSDT", "PAXGUSDT"} & set(pairs) and {"JUPUSDT", "LUNAUSDT"} <= set(pairs)
    assert pairs["CVCUSDT"][:2] == ["2020-01", "2020-02"] and "2023-02" not in pairs["CVCUSDT"]


def test_read_pairs_by_hand(tmp_path):
    p = tmp_path / "pairs.csv"
    p.write_text(HEAD + "AUSDT,yes,2019-10,2020-04,6,2020-02 2020-03,\nBUSDT,no,2020-01,2020-04,4,,leveraged token\n"
                 "CUSDT,yes,2020-03,2021-12,22,,\n")
    assert ar.read_pairs(p, "2020-01", "2020-05") == {"AUSDT": ["2020-01", "2020-04"],
                                                      "CUSDT": ["2020-03", "2020-04", "2020-05"]}
    with pytest.raises(ValueError, match="no file between"):
        ar.read_pairs(p, "2020-05", "2020-06")
    a = "AUSDT,yes,2020-01,2020-04,4,,"
    for line in (a.replace("AUSDT", "A/../B"), a.replace("A", "a"), a.replace("2020-01", "2020-1"),
                 a[:-1] + "2020-2,", a + "\n" + a, a.replace("yes", "no")):
        p.write_text(HEAD + line + "\n")
        with pytest.raises(ValueError):
            ar.read_pairs(p, "2020-01", "2020-05")


# ---------------------------------------------------------------- dataset
class Archive:
    """A fake archive of three pairs. `faults`: url ending -> list of answers (bytes or an exception) given first."""
    def __init__(self, tmp_path):
        self.pairs = tmp_path / "pairs.csv"
        self.pairs.write_bytes((HEAD + "BBBUSDT,yes,2024-11,2025-02,3,2025-01,\nAAAUSDT,yes,2024-12,2025-02,3,,\n"
                                "XXXUSDT,no,2024-11,2025-02,4,,leveraged token\n"
                                "CCCUSDT,yes,2019-01,2024-12,72,,\n").encode())
        self.base, self.logs, self.calls, self.waits, self.faults = tmp_path / "base", [], [], [], {}
        self.lock, self.files = threading.Lock(), {}
        for sym, months in ar.read_pairs(self.pairs, "2024-11", "2025-02").items():
            for m in months:
                data = make_zip(sym, m, month_rows(m, skip=(5,) if sym == "AAAUSDT" else ()))
                url = ar.URL.format(sym=sym, month=m)
                self.files[url], self.files[url + ".CHECKSUM"] = data, checksum(sym, m, data).encode()

    def get(self, url):
        with self.lock:
            self.calls.append(url)
            for end, answers in self.faults.items():
                if url.endswith(end) and answers:
                    a = answers.pop(0)
                    if isinstance(a, BaseException):
                        raise a
                    return a
        return self.files[url]

    def fetch(self, **kw):
        kw = {"get": self.get, "workers": 3, "log": self.logs.append, "sleep": self.waits.append, **kw}
        return ar.fetch_dataset("x", self.pairs, "2024-11", "2025-02", base=self.base, **kw)

    def asked(self, sym):
        return [u for u in self.calls if f"/{sym}/" in u]

    @property
    def manifest(self):
        return self.base / "x" / "manifest.json"


@pytest.fixture
def arch(tmp_path):
    return Archive(tmp_path)


def test_fetch_writes_the_files_and_a_manifest(arch):
    man = arch.fetch()
    assert sorted(arch.calls) == sorted(arch.files) and len(arch.calls) == 16 and arch.waits == []
    assert man == json.loads(arch.manifest.read_text())
    assert (man["kind"], man["dataset"], man["start"], man["end"]) == ("HISTORICAL", "x", "2024-11", "2025-02")
    assert "data.binance.vision" in man["endpoint"] and man["source"] and man["fetched_at_utc"].endswith("Z")
    assert man["pairs_sha256_16"] == hashlib.sha256(arch.pairs.read_bytes()).hexdigest()[:16]
    assert list(man["symbols"]) == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]
    assert man["totals"] == {"symbols": 3, "files": 8, "rows": 31 + 31 + 28 - 3 + 30 + 31 + 28 + 30 + 31}
    a = man["symbols"]["AAAUSDT"]
    assert (a["rows"], a["files"], a["first_day"], a["last_day"]) == (87, 3, ms("2024-12-01"), ms("2025-02-28"))
    rec = json.loads((arch.base / "x" / "BBBUSDT.json").read_text())
    assert rec["months"] == ["2024-11", "2024-12", "2025-02"]
    assert rec["sha256_16"] == man["symbols"]["BBBUSDT"]["sha256_16"]
    assert rec["zip_sha256"]["2025-02"] == hashlib.sha256(
        arch.files[ar.URL.format(sym="BBBUSDT", month="2025-02")]).hexdigest()
    assert {p.name for p in (arch.base / "x").iterdir()} == {"manifest.json"} | {
        f"{s}.{e}" for s in man["symbols"] for e in ("json", "parquet")}


def test_loaded_days_are_complete_and_gaps_are_nan(arch):
    arch.fetch()
    d = ar.load_daily("x", arch.pairs, base=arch.base)
    assert d.symbols == ["AAAUSDT", "BBBUSDT", "CCCUSDT"] and d.day.dtype == np.int64
    assert d.day.tolist() == list(range(ms("2024-11-01"), ms("2025-03-01"), DAY)) and len(d.day) == 120
    for f in ("open", "high", "low", "close", "qv"):
        m = getattr(d, f)
        assert m.shape == (120, 3) and m.dtype == np.float64
        np.testing.assert_array_equal(np.isnan(m), np.isnan(d.open))
    at = {day: i for i, day in enumerate(d.day.tolist())}
    held = ~np.isnan(d.open)
    assert held.sum(axis=0).tolist() == [87, 89, 61]
    assert not held[: at[ms("2024-12-01")], 0].any()                              # AAA: not listed yet; no 5th
    assert not held[[at[ms(x)] for x in ("2024-12-05", "2025-01-05", "2025-02-05")], 0].any()
    assert not held[at[ms("2025-01-01")]: at[ms("2025-02-01")], 1].any()          # BBB: no January file
    assert not held[at[ms("2025-01-01")]:, 2].any()                               # CCC: ended in December
    i = at[ms("2025-02-10")]
    assert [getattr(d, f)[i, 0] for f in ("open", "high", "low", "close")] == [19.0, 19 * 1.1, 19 * 0.9, 19 * 1.05]
    assert d.qv[i, 0] == 5000.0


def test_a_dataset_is_fetched_once(arch):
    arch.fetch()
    before = arch.manifest.read_bytes()
    with pytest.raises(SystemExit, match="fetched once"):
        arch.fetch(get=lambda url: pytest.fail("asked again"))
    assert arch.manifest.read_bytes() == before


def test_a_failed_file_is_downloaded_again_with_its_checksum(arch):
    arch.faults = {"AAAUSDT-1d-2025-01.zip": [b"damaged", feeds.FeedError("HTTP 404")],
                   "BBBUSDT-1d-2024-12.zip.CHECKSUM": [b"\xff\xfe"]}
    arch.fetch()
    count = {k: sum(u.endswith(k) for u in arch.calls) for k in
             ("AAAUSDT-1d-2025-01.zip", "AAAUSDT-1d-2025-01.zip.CHECKSUM", "BBBUSDT-1d-2024-12.zip")}
    assert list(count.values()) == [3, 2, 2] and arch.waits == [ar.PAUSE_S] * 3
    repaired = ar.fingerprint("x", arch.base)
    arch.base = arch.base.parent / "clean"
    arch.fetch()
    assert ar.fingerprint("x", arch.base) == repaired                             # the same data as without any fault


def test_a_file_that_keeps_failing_stops_the_dataset_and_a_restart_resumes(arch):
    bad = "BBBUSDT-1d-2024-12.zip"
    arch.faults = {bad: [b"damaged"] * 3, "CCCUSDT-1d-2024-11.zip": [feeds.FeedError("HTTP 404")] * 3}
    with pytest.raises(SystemExit, match="2 files failed 3 times; no manifest"):
        arch.fetch()
    assert sum(u.endswith(bad) for u in arch.calls) == 3
    assert [x.split(":")[0].split()[1:] for x in arch.logs if "FAILED" in x] == [["BBBUSDT", "2024-12"],
                                                                                ["CCCUSDT", "2024-11"]]
    assert not arch.manifest.exists() and not (arch.base / "x" / "BBBUSDT.parquet").exists()
    with pytest.raises(FileNotFoundError):
        ar.load_daily("x", base=arch.base)
    arch.calls.clear()
    arch.fetch()
    assert arch.asked("AAAUSDT") == [] and len(arch.asked("BBBUSDT")) == 6 and arch.manifest.exists()
    assert ar.load_daily("x", arch.pairs, base=arch.base).symbols == ["AAAUSDT", "BBBUSDT", "CCCUSDT"]


def test_an_interrupted_download_resumes(arch):
    arch.faults = {"AAAUSDT-1d-2025-01.zip": [KeyboardInterrupt()]}
    with pytest.raises(KeyboardInterrupt):
        arch.fetch(workers=1)                                                     # BBB first, as in the list, then AAA
    assert not arch.manifest.exists() and (arch.base / "x" / "BBBUSDT.json").exists()
    arch.calls.clear()
    arch.fetch()
    assert arch.asked("BBBUSDT") == [] and len(arch.asked("AAAUSDT")) == 6
    assert any("1 pairs already on disk" in x or "2 pairs already on disk" in x for x in arch.logs)
    assert len(ar.load_daily("x", base=arch.base).symbols) == 3


@pytest.mark.parametrize("damage", ["parquet", "parquet gone", "record", "record gone", "other months"])
def test_a_damaged_finished_pair_is_downloaded_again(arch, damage):
    want = arch.fetch()["symbols"]
    arch.manifest.unlink()
    pq, rec = arch.base / "x" / "AAAUSDT.parquet", arch.base / "x" / "AAAUSDT.json"
    if damage == "parquet":
        pq.write_bytes(pq.read_bytes()[:-1])
    elif damage == "record":
        rec.write_text(rec.read_text()[:40])
    elif damage == "other months":
        rec.write_text(rec.read_text().replace("2024-12", "2024-10"))
    else:
        (pq if "parquet" in damage else rec).unlink()
    arch.calls.clear()
    assert arch.fetch()["symbols"] == want
    assert len(arch.calls) == len(arch.asked("AAAUSDT")) == 6


def test_a_dead_archive_is_not_asked_for_every_file(arch, monkeypatch):
    monkeypatch.setattr(ar, "MAX_FAILURES", 2)

    def dead(url):
        arch.calls.append(url)
        raise feeds.FeedError("down")
    with pytest.raises(SystemExit, match="2 files failed 3 times .stopped early."):
        arch.fetch(get=dead, workers=1)
    assert len(arch.calls) == 6 and not arch.manifest.exists()


def test_other_errors_are_not_swallowed(arch):
    arch.faults = {"AAAUSDT-1d-2024-12.zip": [OSError("disk full")]}
    with pytest.raises(OSError, match="disk full"):
        arch.fetch()
    assert not arch.manifest.exists()


def test_progress_is_logged(arch, monkeypatch):
    monkeypatch.setattr(ar, "LOG_EVERY", 2)
    arch.fetch(workers=1)
    assert [x.split(",")[0].strip() for x in arch.logs] == ["3 pairs", "2/3 pairs", "3/3 pairs", "x: {'symbols': 3"]


def test_tampered_or_missing_files_are_refused(arch):
    arch.fetch()
    path = arch.base / "x" / "CCCUSDT.parquet"
    good = path.read_bytes()
    df = pd.read_parquet(path)
    df.loc[3, "close"] *= 2
    df.to_parquet(path, index=False)
    with pytest.raises(ValueError, match="does not match its manifest"):
        ar.load_daily("x", base=arch.base)
    path.unlink()
    with pytest.raises(ValueError, match="missing"):
        ar.load_daily("x", base=arch.base)
    path.write_bytes(good)
    assert len(ar.load_daily("x", base=arch.base).symbols) == 3


def test_the_list_of_pairs_must_be_the_one_used(arch):
    arch.fetch()
    text = arch.pairs.read_bytes()
    arch.pairs.write_bytes(text.replace(b"\n", b"\r\n"))                          # git may change the line ends
    assert len(ar.load_daily("x", arch.pairs, base=arch.base).symbols) == 3
    arch.pairs.write_bytes(text.replace(b"XXXUSDT,no", b"XXXUSDT,yes"))
    with pytest.raises(ValueError, match="was not fetched with"):
        ar.load_daily("x", arch.pairs, base=arch.base)
    arch.pairs.write_bytes(text)                                                  # same list, a pair gone from the manifest
    man = json.loads(arch.manifest.read_text())
    del man["symbols"]["CCCUSDT"]
    arch.manifest.write_text(json.dumps(man))
    with pytest.raises(ValueError, match="was not fetched with"):
        ar.load_daily("x", arch.pairs, base=arch.base)


def test_fingerprint_changes_with_the_data(arch, tmp_path):
    arch.fetch()
    fp = ar.fingerprint("x", arch.base)
    assert len(fp) == 16 and int(fp, 16) >= 0 and fp == ar.fingerprint("x", arch.base)
    (tmp_path / "b").mkdir()
    other = Archive(tmp_path / "b")
    url = ar.URL.format(sym="AAAUSDT", month="2025-02")
    rows = month_rows("2025-02")
    rows[0][4] = 11.0
    other.files[url] = make_zip("AAAUSDT", "2025-02", rows)
    other.files[url + ".CHECKSUM"] = checksum("AAAUSDT", "2025-02", other.files[url]).encode()
    other.fetch()
    assert ar.fingerprint("x", other.base) != fp


def test_default_reader_and_command_line(arch, monkeypatch, session):
    """The default `get` is the allowlisted file reader; the command line passes its arguments on."""
    def answer(url, params=None, timeout=None, allow_redirects=True):
        assert params is None and allow_redirects is False
        return Resp(200, arch.files[url])
    monkeypatch.setattr(session, "get", answer)
    ar.fetch_dataset("x", arch.pairs, "2024-11", "2025-02", base=arch.base, workers=2, log=arch.logs.append)
    assert len(ar.load_daily("x", arch.pairs, base=arch.base).symbols) == 3
    seen = []
    monkeypatch.setattr(ar, "fetch_dataset", lambda *a, **k: seen.append((a, k)))
    ar.main(["fetch", "--dataset", "d", "--pairs", "p.csv", "--start", "2020-01", "--end", "2026-11", "--workers", "5"])
    assert seen == [(("d", ar.Path("p.csv"), "2020-01", "2026-11"), {"workers": 5})]
