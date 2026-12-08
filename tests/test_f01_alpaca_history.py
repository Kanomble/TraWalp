"""Verify the download contract offline with controllable Alpaca pages."""

import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_alpaca_history as runner  # noqa: E402


def page(day, token=None):
    bar = {"t": f"{day}T05:00:00Z", "o": 10, "h": 12, "l": 9, "c": 11, "v": 100}
    return json.dumps({"bars": {"SPY": [bar]}, "next_page_token": token}).encode()


def test_new_plan_and_published_pilot(tmp_path):
    now = datetime(2026, 12, 7, tzinfo=UTC)
    _, windows = runner.load_plan(runner.BT01_PLAN, runner.BT01_SHA, now)
    assert [(query["symbols"], len(days)) for query, days in windows] == [
        ("SPY", 250),
        ("SPY", 81),
        ("MSFT", 250),
        ("MSFT", 81),
    ]
    path = tmp_path / "next_preflight.json"
    section = {
        "symbol": "AAPL",
        "start": "2023-01-17",
        "end": "2023-01-18",
        "asof": "2023-01-18",
        "sessions": 2,
        "request_variant": runner.VARIANT,
    }
    scope = {"contract": runner.PLAN, "sections": [section]}
    path.write_text(json.dumps(scope), encoding="utf-8")
    _, [(query, days)] = runner.load_plan(path, None, now)
    assert query["symbols"] == "AAPL" and len(days) == 2
    with pytest.raises(ValueError, match="SHA256_MISMATCH"):
        runner.load_plan(path, "1" * 64, now)
    scope["sections"].append(section)
    path.write_text(json.dumps(scope), encoding="utf-8")
    with pytest.raises(ValueError, match="OVERLAPPING_WINDOWS"):
        runner.load_plan(path, None, now)


@pytest.mark.skipif(sys.platform != "win32", reason="Existing archive transport uses Windows paths")
def test_interrupted_download_resume_and_hash_check():
    days = {date(2023, 1, 17), date(2023, 1, 18)}
    query = runner.transport.spy_query(["2023-01-17", "2023-01-18"], None)
    windows = [(query, days)]
    calls = []

    def fetch(request):
        calls.append(request)
        if "page_token" not in request:
            return page("2023-01-17", "p2")
        if len(calls) == 2:
            raise OSError("test interruption")
        return page("2023-01-18")

    def no_fetch(_request):
        pytest.fail("The verified archive must be reused")

    with TemporaryDirectory(prefix="al") as tmp:
        root = Path(tmp) / "r"
        with pytest.raises(OSError, match="test interruption"):
            runner.acquire(root, "1" * 64, windows, fetch=fetch)
        result = runner.acquire(root, "1" * 64, windows, fetch=fetch)
        assert result["status"] == "RAW_COMPLETE"
        assert len(calls) == 3 and calls[-1] == query | {"page_token": "p2"}
        assert runner.acquire(root, "1" * 64, windows, fetch=no_fetch) == result
        path = Path(result["manifest"])
        manifest = json.loads(path.read_bytes())
        assert manifest["sections"][0]["received_sessions"] == 2
        raw = path.parent / manifest["sections"][0]["pages"][0]["raw"]
        raw.write_bytes(raw.read_bytes().replace(b"100", b"101"))
        with pytest.raises(ValueError, match="ARCHIVE_SHA256_MISMATCH"):
            runner.acquire(root, "1" * 64, windows, fetch=no_fetch)
        gaps = runner.acquire(root, "2" * 64, windows, fetch=lambda _: page("2023-01-17"))
        assert gaps["status"] == "RAW_WITH_GAPS"
        missing = json.loads(Path(gaps["manifest"]).read_bytes())["sections"][0]["missing_sessions"]
        assert missing == ["2023-01-18"]


@pytest.mark.skipif(sys.platform != "win32", reason="Existing archive transport uses Windows paths")
def test_zero_trade_sessions_are_archived_as_gaps_and_pilot_stays_strict():
    first, second = date(2023, 1, 17), date(2023, 1, 18)
    days = {first, second}
    query = runner.transport.spy_query([first.isoformat(), second.isoformat()], None)
    zero = json.loads(page(first))["bars"]["SPY"][0]
    zero.update(o=10, h=10, l=10, c=10, v=0, n=0, vw=0)
    good = json.loads(page(second))["bars"]["SPY"][0]
    raw = json.dumps({"bars": {"SPY": [zero, good]}, "next_page_token": None}).encode()
    with pytest.raises(ValueError, match="INVALID_DUPLICATE_OR_OUT_OF_SCOPE"):
        runner.page_sessions(raw, "SPY", days, set())
    with TemporaryDirectory(prefix="al") as tmp:
        result = runner.acquire(Path(tmp) / "r", "3" * 64, [(query, days)], fetch=lambda _: raw)
        path = Path(result["manifest"])
        section = json.loads(path.read_bytes())["sections"][0]
        assert result["status"] == "RAW_WITH_GAPS"
        assert section["received_sessions"] == 1
        assert section["missing_sessions"] == section["zero_trade_sessions"] == [first.isoformat()]
        assert (path.parent / section["pages"][0]["raw"]).read_bytes() == raw
    with pytest.raises(ValueError, match="INVALID_DUPLICATE_OR_OUT_OF_SCOPE"):
        runner.page_sessions(raw, "SPY", days, set(), zero_trade_days={first})
    zero["n"] = 1
    invalid = json.dumps({"bars": {"SPY": [zero, good]}}).encode()
    with pytest.raises(ValueError, match="INVALID_DUPLICATE_OR_OUT_OF_SCOPE"):
        runner.page_sessions(invalid, "SPY", days, set(), zero_trade_days=set())
