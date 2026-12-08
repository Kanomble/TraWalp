"""Verify the frozen calendar, evidence gates and resumable holdout outcome."""

import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_advanced_holdout as holdout  # noqa: E402


def test_calendar_is_prospective_and_future_folds_stay_open():
    now = datetime(2026, 12, 7, 18, tzinfo=UTC)
    planned = holdout.schedule(now)
    assert len(planned) == 12
    assert planned[0]["anchor"] == "2026-12-31"
    assert planned[0]["entry"] == "2027-01-04"
    assert planned[-1]["exit"] == "2027-12-30"
    same_day_after_close = datetime(2026, 12, 31, 22, tzinfo=UTC)
    assert holdout.schedule(same_day_after_close)[0]["anchor"] == "2027-01-29"
    report = holdout.summary(planned, [], now)
    assert report["status"] == "HOLDOUT_ACCUMULATING"
    assert report["open_folds"] == 12 and report["paired_folds"] == 0


def test_proof_and_cash_stock_exit(tmp_path):
    evidence = tmp_path / "source.txt"
    evidence.write_bytes(b"synthetic authority witness")
    sources = [
        {
            "path": str(evidence),
            "sha256": holdout.labels.sha(evidence.read_bytes()),
            "reference": "https://example.invalid/fixture",
        }
    ]
    subject = {
        "cusip": "123456789",
        "symbol": "OLD",
        "sources": sources,
        "evidence_type": holdout.market.LIFECYCLE,
        "public_since": "2027-01-01",
        "effective_start": "2027-01-02",
        "effective_end": "2027-01-14",
    }
    assert holdout.market.identity(subject, "2027-01-08") == "ELIGIBLE"
    assert holdout.market.identity(subject, "2027-01-14") == "OUTSIDE_VERIFIED_LISTING"
    entry, exit_ = date(2027, 1, 8), date(2027, 1, 29)
    outcome = {
        "cusip": subject["cusip"],
        "symbol": "OLD",
        "sources": sources,
        "start": entry.isoformat(),
        "end": exit_.isoformat(),
        "type": "MERGER_CONSIDERATION",
        "effective_date": "2027-01-14",
        "cash_usd": "8",
        "successor_ratio": "0.5",
        "no_other_entitlements": True,
    }
    raw = {entry: {"o": Decimal(10)}}
    successor = {exit_: {"c": Decimal(6)}}
    assert holdout.market.security_outcome(outcome, subject, entry, exit_, raw, {}, successor) == (
        0.1,
        "CASH_AND_SUCCESSOR_CLOSE_PROXY",
    )
    assert holdout.market.security_outcome(outcome, subject, entry, exit_, raw, {}, {})[0] is None
    evidence.write_bytes(b"changed")
    with pytest.raises(ValueError, match="REVIEW_SOURCE_HASH"):
        holdout.market.identity(subject, "2027-01-08")


def test_frozen_checkpoint_and_costs_do_not_replace_missing_positions(tmp_path):
    fold = tmp_path / "fold.json"
    value = {"anchor": "2026-12-31", "test": [1, 2]}
    holdout.publish(fold, "sealed", value)
    assert holdout.checkpoint(fold, "sealed") == value
    with pytest.raises(ValueError, match="BINDING_MISMATCH"):
        holdout.checkpoint(fold, "other")
    with pytest.raises(ValueError, match="ALREADY_EXISTS"):
        holdout.publish(fold, "sealed", {"test": 0})
    rows = {"AAA": {"gross": 0.1}, "BBB": {"gross": None}}
    assert holdout.net_return(["AAA", "BBB"], rows, 5) is None
    assert holdout.net_return(["AAA"], rows, 15) < holdout.net_return(["AAA"], rows, 5)


def test_quote_reader_uses_raw_dollar_volume(monkeypatch, tmp_path):
    def pages(*_args, **_kwargs):
        return [
            {
                "bars": {
                    "ABC": [
                        {
                            "t": "2027-01-08T05:00:00Z",
                            "o": 10,
                            "h": 12,
                            "l": 8,
                            "c": 11,
                            "v": 20_000,
                        }
                    ]
                }
            }
        ], [{"sha256": "fixture"}]

    monkeypatch.setattr(holdout.labels, "pages", pages)
    day = date(2027, 1, 8)
    result, _ = holdout.market.get_bars(tmp_path, ["ABC"], day, day, "raw", None)
    assert holdout.market.liquidity(result["ABC"], [day], 2000) == ("ELIGIBLE", Decimal(220_000))
    assert holdout.market.liquidity(result["ABC"], [day], 2500)[0] == "LIQUIDITY_EXCLUDED"


def test_reviewed_split_reconciles_raw_and_adjusted_without_artificial_return():
    first, second = date(2027, 1, 7), date(2027, 1, 8)
    subject = {"symbol": "ABC", "cusip": "123456789"}
    row = {
        "corporate_actions": {
            "corporate_actions": {
                "forward_splits": [
                    {
                        "id": "test-split",
                        "symbol": "ABC",
                        "cusip": subject["cusip"],
                        "effective_date": second.isoformat(),
                        "old_rate": 1,
                        "new_rate": 2,
                    }
                ]
            }
        },
        "splits": {
            "test-split": {
                "effective_date": second.isoformat(),
                "raw_price_factor": "0.5",
                "provider_fields": {"old_rate": 1, "new_rate": 2},
            }
        },
    }
    raw = {
        first: {"o": Decimal(100), "c": Decimal(100)},
        second: {"o": Decimal(50), "c": Decimal(50)},
    }
    adjusted = {day: {"o": Decimal(50), "c": Decimal(50)} for day in raw}
    assert holdout.market.reconcile_continuous(row, subject, first, second, raw, adjusted)
    assert not holdout.market.reconcile_continuous(
        row | {"splits": {}}, subject, first, second, raw, adjusted
    )


def test_runner_waits_for_maturity_then_reuses_decision_and_fold(monkeypatch, tmp_path):
    root = tmp_path / "holdout"
    root.mkdir()
    before = datetime(2026, 12, 7, 18, tzinfo=UTC)
    signal = datetime(2027, 1, 4, 17, tzinfo=UTC)
    mature = datetime(2027, 2, 3, 15, tzinfo=UTC)
    calls = []

    def fake_decision(*args):
        calls.append("decision")
        return {"anchor": args[1]["anchor"], "picks": {"model": ["ABC"], "baseline": ["ABC"]}}, {}

    def fake_settle(_root, point, decision, *_args):
        calls.append("settle")
        return {
            "anchor": point["anchor"],
            "decision_sha256": holdout.development.stable_hash(decision),
            "rows": {"ABC": {"gross": 0.1}},
            "portfolios": {kind: {"net": 0.09, "stress_net": 0.07} for kind in decision["picks"]},
        }

    monkeypatch.setattr(holdout, "plan_decision", fake_decision)
    monkeypatch.setattr(holdout, "settle", fake_settle)
    monkeypatch.setattr(holdout.market, "packet", lambda *_args: ({"securities": {}}, "evidence"))
    holdout.run(root, before, False)
    initial, _ = holdout.labels.member(root / "holdout_seal.json")
    assert calls == []
    holdout.run(root, signal, False)
    assert calls == ["decision"]
    holdout.run(root, mature, False)
    holdout.run(root, mature, False)
    report, _ = holdout.labels.member(root / "preflight.json")
    after, _ = holdout.labels.member(root / "holdout_seal.json")
    assert calls == ["decision", "settle", "decision"]
    assert initial == after
    assert report["paired_folds"] == 1 and report["open_folds"] == 11
    assert report["mean_paired_net"] == {"baseline": 0.09, "model": 0.09}
