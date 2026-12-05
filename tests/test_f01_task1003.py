"""Focused market/security fixtures. No provider or running data stores are involved."""

import json
import subprocess
import sys
from datetime import date, datetime, time
from itertools import product
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / d) for d in ("scripts", "reports")]

import run_f01_task1003 as runner  # noqa: E402

from trading_system.data.market_sessions import (  # noqa: E402
    daily_warmup_start,
    trading_sessions_between,
)
from trading_system.data.security_identity import LIFECYCLE_EVIDENCE  # noqa: E402

market, sources, sec = runner.market, runner.sources, runner.sec
START = date(2024, 1, 8)
END = date(2024, 1, 26)
ROSTER = {"TEST": "0000000001", "SPY": "0000884394"}


@pytest.fixture
def req():
    return {
        "bundle_prior_sessions": 2,
        "decision_bars_including_current": 2,
        "post_signal_execution_sessions": 3,
    }


def build_pack(tmp_path, req, change=None, *, reviewed=True):
    root = tmp_path / "input"
    root.mkdir()
    begin = daily_warmup_start(START, req["bundle_prior_sessions"])
    days = trading_sessions_between(begin, END)
    identities, events = [], {}
    refs = {
        key: {"file": f"{key}.json", "kind": kind, "published_at": "2023-12-01T22:00:00Z"}
        for key, kind in (
            ("identity", "IDENTITY"),
            ("listing", "LISTING"),
            ("coverage", "ACTIONS_COVERAGE"),
            ("split", "CORPORATE_ACTION"),
            ("basis", "PRICE_EPS_SHARES_BASIS"),
            ("exit", "EXIT"),
        )
    }
    refs["alpaca"] = {"file": "page.json", "receipt": "receipt.json", "kind": "BAR_PAGE"}
    for symbol, cik in ROSTER.items():
        security = f"FIGI:{symbol}0123"
        identities.append(
            {
                "company": {"name": symbol, "symbol": symbol, "cik": cik},
                "epoch": {
                    "symbol": symbol,
                    "cik": cik,
                    "stable_security_identity": security,
                    "effective_start": begin.isoformat(),
                    "effective_end": None,
                    "source": "fixture",
                    "evidence_type": LIFECYCLE_EVIDENCE,
                    "verified": True,
                    "observed_at": "2024-02-06T22:00:00Z",
                    "evidence_reference": "identity",
                },
                "share_class": "Common" if symbol != "SPY" else "ETF units",
                "exchange": "XNYS",
                "security_type": "ETF_BENCHMARK" if symbol == "SPY" else "COMMON_STOCK",
                "identity_references": ["identity"],
                "listing_references": ["listing"],
                "continuity_references": ["listing"],
                "verified_through": END.isoformat(),
            }
        )
        events[security] = {
            "covered_from": begin.isoformat(),
            "covered_through": "2024-02-01",
            "categories_reviewed": sorted(market.ACTIONS),
            "coverage_references": ["coverage"],
            "events": [],
            "basis": {
                "contract": "COMPATIBLE_WITH_EXISTING_SEC_INPUTS_WITHOUT_TRANSFORM",
                "price_basis": "2024-02-01",
                "eps_basis": "2024-02-01",
                "shares_basis": "2024-02-01",
                "references": ["basis"],
                "split_events_reconciled": [],
            },
        }
    split = {
        "id": "test-split",
        "type": "SPLIT",
        "ratio": "2",
        "effective_date": "2024-01-11",
        "ex_date": "2024-01-11",
        "process_date": "2024-01-11",
        "announced_at": "2024-01-08T22:00:00Z",
        "available_at": "2024-01-09T15:00:00Z",
        "references": ["split"],
    }
    events["FIGI:TEST0123"]["events"].append(split)
    events["FIGI:TEST0123"]["basis"]["split_events_reconciled"].append(split["id"])
    raw, rows = {key: [] for key in ROSTER}, []
    for symbol, day in product(ROSTER, days):
        stamp = datetime.combine(day, time.min, market.NY).isoformat()
        obs = {"t": stamp, "o": 10, "h": 12, "l": 9, "c": 11, "v": 20}
        raw[symbol].append(obs)
        rows.append(
            dict(
                zip(
                    market.BAR_COLUMNS,
                    (symbol, day, f"FIGI:{symbol}0123", "alpaca", stamp, 10, 12, 9, 11, 20),
                    strict=True,
                )
            )
        )
    doc = {
        "contract": sources.PACK,
        "prepared_by": "Acquisition operator",
        "requested_start": START,
        "requested_end": END,
        "symbols": list(ROSTER),
        "provider": "alpaca",
        "feed": "sip",
        "adjustment": "all",
        "timeframe": "1d",
        "references": refs,
    }
    if change:
        change(identities, events, rows, doc)
    runner.write_json(root / "security.json", identities)
    runner.write_json(root / "corporate_actions.json", events)
    runner.write_json(root / "page.json", {"bars": raw, "next_page_token": None})
    runner.write_json(
        root / "receipt.json",
        {
            "endpoint": "https://data.alpaca.markets/v2/stocks/bars",
            "sha256": sec.sha(root / "page.json"),
            "retrieved_utc": "2024-02-06T22:00:00Z",
            "query": {
                "feed": "sip",
                "adjustment": "all",
                "timeframe": "1Day",
                "symbols": "SPY,TEST",
                "start": f"{begin}T00:00:00-05:00",
                "end": f"{END}T23:59:59-05:00",
                "asof": START.isoformat(),
            },
            "security_ids": {s: f"FIGI:{s}0123" for s in ROSTER},
            "adjustment_basis_date": "2024-02-01",
        },
    )
    for ref, item in refs.items():
        if ref != "alpaca":
            runner.write_json(root / item["file"], {"fixture_evidence": ref})
    runner.csv_rows(root / "daily_bars.csv", rows)
    filename = root / "evidence.json"
    runner.write_json(filename, doc | {"files": {p.name: sec.sha(p) for p in root.iterdir()}})
    review = root / "review.json"
    runner.write_json(
        review,
        {
            "contract": sources.REVIEW,
            "decision": "APPROVED_RESEARCH_ONLY",
            "reviewer": "Independent fixture reviewer",
            "reviewed_at": "2024-03-01T00:00:00Z",
            "evidence_sha256": sec.sha(filename),
            "independent_review_reference": "fixture-review-1",
        },
    )
    return sources.Pack(
        sources.Evidence(),
        filename,
        sec.sha(filename),
        review if reviewed else None,
        sec.sha(review) if reviewed else None,
    )


def test_reviewed_split_bundle_uses_existing_task100_validator_and_hashes(tmp_path, req):
    pack = build_pack(tmp_path, req)
    proof = market.pilot(pack, ROSTER, req)
    assert proof["blockers"] == []
    assert len(proof["contract"][0]) == 2
    assert all(row["status"] == "VERIFIED_COMMON_BASIS" for row in proof["basis"])
    assert proof["candidate_windows"][0]["classification"] == "QUALIFIED_MARKET_SECURITY"
    assert proof["candidate_windows"][0]["execution_end"] == END
    stage = tmp_path / "stage"
    stage.mkdir()
    runner.write_bundle(stage, pack, proof, ROSTER, req)
    path = stage / "market-bundle" / "manifest.json"
    manifest = json.loads(path.read_bytes())
    assert all(manifest[g] is False for g in sec.GATES)
    assert manifest["purpose"] == "RESEARCH_ONLY"
    assert "fixture-review-1" in manifest["independent_review_reference"]
    assert sec.market_binding(path)
    raw = path.with_name("daily_bars.csv")
    with raw.open("ab") as stream:
        stream.write(b"altered")
    with pytest.raises(ValueError, match="MARKET_HASH_MISMATCH"):
        sec.market_inputs(sec.market_binding(path), ROSTER.values(), END, warmup=2)


@pytest.mark.parametrize(
    ("change", "code", "detail"),
    [
        (
            lambda i, e, r, m: i[0]["epoch"].update(stable_security_identity=None),
            "HISTORICAL_SECURITY_INTERVAL_MISSING",
            None,
        ),
        (
            lambda i, e, r, m: i[0]["epoch"].update(cik="0000000002"),
            "HISTORICAL_SECURITY_INTERVAL_MISSING",
            None,
        ),
        (
            lambda i, e, r, m: i[0]["epoch"].update(effective_end="2024-02-01"),
            "HISTORICAL_SECURITY_INTERVAL_MISSING",
            "LAST_TRADE_OR_EXIT_UNVERIFIED",
        ),
        (
            lambda i, e, r, m: e["FIGI:TEST0123"]["basis"].update(shares_basis="2023-11-01"),
            "CORPORATE_ACTION_OR_BASIS_EVIDENCE_INCOMPLETE",
            "PRICE_EPS_SHARES_BASIS_UNVERIFIED",
        ),
        (
            lambda i, e, r, m: e["FIGI:TEST0123"]["categories_reviewed"].remove("DIVIDEND"),
            "CORPORATE_ACTION_OR_BASIS_EVIDENCE_INCOMPLETE",
            "CORPORATE_ACTION_COVERAGE_UNVERIFIED",
        ),
        (lambda i, e, r, m: r.pop(0), "MISSING_VERIFIED_DAILY_OR_WARMUP_SESSIONS", None),
        (lambda i, e, r, m: r.pop(-1), "SPY_SESSION_OR_WARMUP_GAP", None),
        (lambda i, e, r, m: r[0].update(high=1), "BAR_INVENTORY_CONFLICTS", None),
        (lambda i, e, r, m: r.append(r[0].copy()), "BAR_INVENTORY_CONFLICTS", None),
        (
            lambda i, e, r, m: m.update(feed="unknown"),
            "REQUIRED_ALPACA_SIP_ALL_DAILY_CONTRACT_MISSING",
            None,
        ),
        (
            lambda i, e, r, m: r[0].update(source_reference="unbound"),
            "MISSING_VERIFIED_DAILY_OR_WARMUP_SESSIONS",
            None,
        ),
    ],
)
def test_evidence_gaps_prevent_publication(tmp_path, req, change, code, detail):
    proof = market.pilot(build_pack(tmp_path, req, change), ROSTER, req)
    assert proof["contract"] is None
    assert code in proof["blockers"]
    if detail:
        assert any(detail in row["reasons"] for row in proof["epochs"] + proof["basis"])


def test_ticker_reuse_symbol_changes_and_overlapping_epochs(tmp_path, req):
    pack = build_pack(tmp_path, req)
    original = pack.json("security.json")[0]["epoch"]
    old = original | {"effective_start": "2020-01-02", "effective_end": original["effective_start"]}

    def conflict(second):
        return market.conflicts(
            [
                (market.SymbolIdentityEpoch.from_record(original),),
                (market.SymbolIdentityEpoch.from_record(second),),
            ]
        )[0]["status"]

    assert conflict(old | {"symbol": "OLD"}) == "SYMBOL_CHANGE"
    assert conflict(old | {"stable_security_identity": "FIGI:OLD_ID"}) == "TICKER_REUSE"
    assert conflict(old | {"effective_end": None}) == "OVERLAPPING_SECURITY_EPOCHS"
    assert conflict(old | {"cik": "0000000009"}) == "SECURITY_CIK_CONFLICT"


def test_unreviewed_evidence_and_deterministic_audit_publication(tmp_path, req):
    pack = build_pack(tmp_path, req, reviewed=False)
    proof = market.pilot(pack, ROSTER, req)
    assert proof["blockers"] == ["INDEPENDENT_REVIEW_MISSING"]
    reports = {
        "champion_market_readiness.json": {
            "status": "MARKET_SECURITY_EVIDENCE_INCOMPLETE",
            "market_blockers": proof["blockers"],
            "pilot_symbols": proof["symbols"],
        },
        "fundamental_dependency_gaps.json": {
            "blockers": ["NO_APPROVED_ISSUER_SHARES_FOR_MARKET_CAP"]
        },
        "historical_security_epochs.csv": proof["epochs"],
        "candidate_windows.csv": proof["candidate_windows"],
    }
    root = tmp_path / "out"
    first = runner.publish(root, {"a": 1}, reports, pack, proof, ROSTER, req)
    again = runner.publish(root, {"a": 1}, reports, pack, proof, ROSTER, req)
    assert again == first | {"reused": True}
    path = Path(first["directory"])
    assert not (path / "market-bundle").exists()
    (path / "final_report.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="PUBLISHED_ARTIFACT_HASH_MISMATCH"):
        runner.publish(root, {"a": 1}, reports, pack, proof, ROSTER, req)


def test_fundamental_missing_shares_are_separate_from_a_qualified_market(tmp_path, req):
    preflight = tmp_path / "preflight"
    preflight.mkdir()
    runner.csv_rows(
        preflight / "fundamental_coverage.csv",
        [
            {
                "cik": ROSTER["TEST"],
                "label": "TEST",
                "quality": "strict",
                "metric": "shares_outstanding",
                "original_interval_observations": 0,
            }
        ],
    )
    runner.csv_rows(
        preflight / "feature_availability.csv",
        [
            {
                "cik": ROSTER["TEST"],
                "quality": "strict",
                "scope": "FIXED_YEAR_END_FUNDAMENTAL_ONLY",
                "issuer_shares": None,
                "ocf_ttm": "20",
            }
        ],
    )
    path = preflight / "baseline_manifest.json"
    runner.write_json(
        path,
        {
            "binding": {"phase": "PREFLIGHT", "contract": "F_CHAMPION_SEC_REBASELINE_V1"},
            "artifacts": {p.name: sec.sha(p) for p in preflight.iterdir()},
        },
    )
    fundamentals = sources.fundamental_summary(sources.Evidence(), tmp_path, path, sec.sha(path))
    assert "NO_APPROVED_ISSUER_SHARES_FOR_MARKET_CAP" in fundamentals["blockers"]
    assert fundamentals["modes"]["strict"]["ocf_ttm_available"] == 1
    pack = build_pack(tmp_path, req)
    assert market.pilot(pack, ROSTER, req)["contract"] is not None


def test_independent_review_cannot_be_substituted_by_same_preparer(tmp_path, req):
    pack = build_pack(tmp_path, req)
    review = pack.root / "review.json"
    content = json.loads(review.read_bytes())
    runner.write_json(review, content | {"reviewer": "ACQUISITION OPERATOR"})
    path = pack.root / "evidence.json"
    with pytest.raises(ValueError, match="TASK1003_INDEPENDENT_REVIEW_UNBOUND"):
        sources.Pack(sources.Evidence(), path, sec.sha(path), review, sec.sha(review))


def test_frozen_warmup_tail_and_development_cutoff():
    config = runner.load_strategy_config(runner.CONFIG)
    req = market.requirements(config)
    assert req["decision_bars_including_current"] == 320
    assert req["post_signal_execution_sessions"] == 11
    dates = trading_sessions_between(date(2024, 1, 3), date(2026, 9, 5))
    runs = market.windows(dates, {"TEST": set(dates)}, req)
    assert all(
        r["execution_end"] <= sec.DEVELOPMENT_CUTOFF for r in runs if r["period"] == "development"
    )
    assert any(
        r["period"] == "holdout" and r["first_signal"] > sec.DEVELOPMENT_CUTOFF for r in runs
    )


def test_finite_future_provider_plan_and_active_ingestion_paths(tmp_path):
    plan = runner.provider_plan(["SPY", "A", "B", "C", "D", "E"], START, END)
    assert plan["status"] == "PLAN_ONLY"
    assert max(map(len, plan["sections"])) == 5
    with pytest.raises(ValueError, match="MAX_TWELVE_MONTHS"):
        runner.provider_plan(["SPY", "A"], START, date(2025, 1, 8))
    for folder in sources.FORBIDDEN:
        path = tmp_path / folder / "work.sqlite3"
        path.parent.mkdir()
        path.write_bytes(b"fixture-active-data")
        with pytest.raises(ValueError, match="ACTIVE_INGESTION_PATH_EXCLUDED"):
            sources.safe_input(path)
        assert path.read_bytes() == b"fixture-active-data"


def test_cli_installs_network_guard_before_audit():
    python = sys.executable
    program = """
import sys
import socket
sys.path.insert(0, 'scripts')
import run_f01_task1003 as runner
runner.run = lambda args: socket.socket()
sys.exit(runner.main(['--audit']))
"""
    proc = subprocess.run(
        [python, "-B", "-c", program], cwd=ROOT, capture_output=True, text=True, timeout=30
    )
    assert proc.returncode == 3
    assert "OFFLINE" in json.loads(proc.stdout)["reason"]
