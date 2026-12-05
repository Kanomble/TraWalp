"""Focused original-receipt, class, PIT and market-cap audit fixtures."""

import json
import subprocess
import sys
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / directory) for directory in ("scripts", "reports")]

import run_f01_task1004 as audit  # noqa: E402
from test_f01_task98 import GAAP, filing  # noqa: E402
from test_f01_task1001 import DOCUMENT, SHARES, cover, raw  # noqa: E402

from trading_system.data.security_identity import (  # noqa: E402
    LIFECYCLE_EVIDENCE,
    SymbolIdentityEpoch,
)
from trading_system.models.fundamentals import CompanyIdentity  # noqa: E402
from trading_system.research.sec_champion_inputs import Security  # noqa: E402

shares, source = audit.shares, audit.inputs
rules = shares.rules
END = date(2021, 3, 10)
SYMBOL_ID = "FIGI:FIXTURE_COMMON"


def original_rows(meta):
    units = {"numerator": [SHARES], "denominator": []}
    gaap = raw(meta, "CommonStockSharesOutstanding", units=units)
    dei = cover(meta, "EntityCommonStockSharesOutstanding", "10")
    title = cover(meta, "Security12bTitle", "Common Stock")
    facts = [gaap, dei, title]
    return facts, {(d["url"], d["sha256"]): d for d in [DOCUMENT, gaap["source"]]}


def read_facts(meta, facts, docs):
    return [
        shares.from_shard(meta, fact, docs, {}) for fact in facts if shares.kind(fact["concept"])
    ]


def witness(meta, row):
    return {
        "cik": meta["cik"],
        "economic_common_class_count": 1,
        "listed_and_unlisted_classes_reviewed": True,
        "security_id": SYMBOL_ID,
        "valid_from": "2020-01-01",
        "valid_through": "2021-12-31",
        "publicly_available_at": meta["acceptance_utc"],
        "capital_structure_sha256": "a" * 64,
        "observation_ids": [row["id"]],
        "price_basis_sha256": "b" * 64,
        "market_audit_sha256": "c" * 64,
        "shares_basis_date": "2021-02-02",
    }


def test_sole_registered_title_does_not_prove_all_economic_shares():
    meta = filing()
    facts, docs = original_rows(meta)
    rows = read_facts(meta, facts, docs)
    grade = shares.class_report(meta, rows, facts, docs)
    assert grade["status"] == "ONE_REGISTERED_COMMON_TITLE_ONLY"
    assert grade["frozen_cover_gate"]
    proof = witness(meta, rows[0])
    grade = shares.class_report(meta, rows, facts, docs, proof)
    assert shares.certified_class(meta, rows[0], grade, proof, date(2021, 2, 2))
    assert not shares.certified_class(meta, rows[1], grade, proof, date(2021, 2, 2))
    late = proof | {"publicly_available_at": "2021-02-02T22:00:00+00:00"}
    assert not shares.certified_class(meta, rows[0], grade, late, date(2021, 2, 2))


def test_distinct_classes_are_never_combined():
    meta = filing()
    facts, docs = original_rows(meta)
    axis = "{http://fasb.org/us-gaap/2020}StatementClassOfStockAxis"
    for row, klass in zip(facts[:2], ("A", "B"), strict=True):
        row["context"]["dimensions"] = [{"axis": axis, "member": f"{{urn:issuer}}Class{klass}"}]
    rows = read_facts(meta, facts, docs)
    grade = shares.class_report(meta, rows, facts, docs, witness(meta, rows[0]))
    assert grade["status"] == "MULTIPLE_COMMON_CLASSES_EVIDENCED"
    assert not grade["frozen_cover_gate"]
    assert not shares.certified_class(
        meta, rows[0], grade, witness(meta, rows[0]), date(2021, 2, 2)
    )


def test_date_difference_and_numeric_conflict_are_separate():
    meta = filing()
    facts, docs = original_rows(meta)
    facts[1]["value"] = "15"
    facts[1]["context"]["instant"] = "2021-01-20"
    rows = read_facts(meta, facts, docs)
    assert shares.comparison(rows)["status"] == "DIFFERENT_MEASUREMENT_DATES"
    facts[1]["context"]["instant"] = facts[0]["context"]["instant"]
    assert shares.comparison(read_facts(meta, facts, docs))["status"] == "SAME_DATE_VALUE_CONFLICT"
    facts[1]["value"] = "10.000"
    assert (
        shares.comparison(read_facts(meta, facts, docs))["status"] == "SAME_DATE_VALUES_CORROBORATE"
    )


@pytest.mark.parametrize(
    ("concept", "category"),
    [
        ("WeightedAverageNumberOfDilutedSharesOutstanding", "WEIGHTED_AVERAGE_DILUTED"),
        ("WeightedAverageNumberOfSharesOutstandingBasic", "WEIGHTED_AVERAGE_BASIC"),
        ("CommonStockSharesAuthorized", "AUTHORIZED"),
        ("CommonStockSharesIssued", "ISSUED"),
        ("TreasuryStockShares", "TREASURY"),
        ("PreferredStockSharesOutstanding", "PREFERRED"),
    ],
)
def test_economically_different_concepts_are_not_instant_common_shares(concept, category):
    assert shares.kind(f"{{{GAAP}}}{concept}") == category
    assert category not in shares.INSTANT_CONCEPTS.values()
    assert shares.kind("{urn:issuer}ClassACommonSharesOutstanding") == (
        "UNMAPPED_EXTENSION_REQUIRES_DEFINITION"
    )


def test_exact_original_hash_conflicts_block_acceptance_and_pit():
    meta = filing()
    facts, docs = original_rows(meta)
    row = facts[0]
    assert shares.source_evidence(meta, row, docs) == "BOUND"
    row["source"] = row["source"] | {"sha256": "2" * 64}
    conflict = shares.from_shard(meta, row, docs, {})
    assert conflict["source_status"] == "CONFLICTING_ORIGINAL_HASH"
    assert shares.pit_evidence(None, meta, conflict, "fixture", END)[2] == (
        "ORIGINAL_SOURCE_EVIDENCE_BLOCKED"
    )
    row["source"] = {}
    assert shares.source_evidence(meta, row, docs) == "ORIGINAL_SOURCE_UNBOUND"


def test_after_close_acceptance_and_amendment_interval():
    meta = filing()
    stamp = shares.export.publication(meta)
    assert shares.first_cutoff(meta, stamp, END) == date(2021, 2, 2)
    amended = filing(2, filed="2021-02-16", form="10-K/A", acceptance_utc="2021-02-16T22:15:00Z")
    start, stop, status = shares.export.version_bounds(
        {"accepted": stamp}, meta, [meta, amended], []
    )
    assert start == stamp and stop == shares.export.publication(amended)
    assert status == "FIRST_ORIGINAL"
    restatement = {"accepted": "2021-02-12T15:00:00.000000+00:00", "filed": "2021-02-12"}
    amended_stop = shares.export.version_bounds(
        {"accepted": stamp}, meta, [meta, amended], [restatement]
    )
    assert amended_stop[1] == restatement["accepted"]
    assert shares.pit_evidence(None, amended, {}, "", END)[2] == "AMENDMENT_OR_UNSUPPORTED_FORM"
    facts, docs = original_rows(meta)
    missing = shares.from_shard(meta | {"acceptance_utc": ""}, facts[0], docs, {})
    assert shares.pit_evidence(None, meta, missing, "", END)[2] == "SEC_ACCEPTANCE_UNVERIFIED"


def test_splits_before_valuation_and_future_adjustment_are_distinct():
    actions = [
        {"type": "SPLIT", "effective_date": day, "ratio": "2"}
        for day in ("2020-05-01", "2020-08-31", "2020-09-10", "2020-10-10")
    ]
    rows = shares.action_dependencies(
        actions, date(2020, 6, 30), date(2020, 9, 1), date(2020, 9, 30)
    )
    assert [r["dependency_status"] for r in rows] == [
        "OUTSIDE_SELECTED_MEASUREMENT_AND_PRICE_BASIS",
        "CAPITAL_EVENT_BETWEEN_SHARE_MEASUREMENT_AND_VALUATION",
        "FUTURE_CAPITAL_EVENT_IN_PRICE_ADJUSTMENT_BASIS",
        "OUTSIDE_SELECTED_MEASUREMENT_AND_PRICE_BASIS",
    ]


def test_existing_admission_and_exact_market_basis_are_both_required():
    meta = filing()
    facts, docs = original_rows(meta)
    item = read_facts(meta, facts, docs)[0]
    item["prior_observation"] = {"status": rules.RESEARCH}
    proof = witness(meta, item)
    grade = shares.class_report(meta, [item], facts, docs, proof)
    day = date(2021, 2, 2)
    pit = item["accepted"], None, "FIRST_ORIGINAL", day
    market = SimpleNamespace(securities={}, proof={}, status="MARKET_SECURITY_EVIDENCE_INCOMPLETE")
    result, _ = shares.evaluate_market(meta, item, pit, grade, proof, market)
    assert "HISTORICAL_SECURITY_OR_VALUATION_SESSION_UNBOUND" in result["blockers"]
    market.securities[meta["cik"]] = Security(
        CompanyIdentity(cik=meta["cik"], symbol=meta["issuer"], name="Fixture"),
        SymbolIdentityEpoch(
            meta["issuer"],
            date(2020, 1, 1),
            None,
            "fixture",
            LIFECYCLE_EVIDENCE,
            True,
            "2021-03-01T22:00:00Z",
            "fixture",
            meta["cik"],
            SYMBOL_ID,
        ),
        "fixture-actions",
    )
    market.proof[meta["cik"]] = {
        "events": [],
        "basis": {"price_basis": "2021-02-02", "shares_basis": "2021-02-02"},
    }
    market.start = market.end = day
    market.sha = "c" * 64
    market.status = "MARKET_SECURITY_READY"
    market.bars = {meta["issuer"]: {day: SimpleNamespace(close=Decimal("3.55"))}}
    result, _ = shares.evaluate_market(meta, item, pit, grade, proof, market)
    assert result["market_status"] == "RESEARCH_ONLY_INPUT_READY"
    assert result["market_cap"] == Decimal("35.50")
    missing, _ = shares.evaluate_market(
        meta, item, pit, grade, proof | {"price_basis_sha256": None}, market
    )
    assert missing["market_cap"] is None
    assert "HISTORICAL_PRICE_AND_SHARES_BASIS_UNVERIFIED" in missing["blockers"]
    inactive, _ = shares.evaluate_market(
        meta,
        item,
        (item["accepted"], None, "DIAGNOSTIC_FIRST_ORIGINAL_ONLY", day),
        grade,
        proof,
        market,
    )
    assert inactive["market_cap"] is None


def sealed_fixture(tmp_path, *, audit_only=False, pending=0):
    meta = filing()
    facts, docs = original_rows(meta)
    cik, accession = meta["filing"].split("/")
    path = tmp_path / f"{accession}-extraction.json"
    audit.write_json(
        path,
        {
            "filing": meta["filing"],
            "status": "EXTRACTION_COMPLETE",
            "observations": facts,
            "source_documents": list(docs.values()),
        },
    )
    proof = {"path": str(path), "sha256": audit.sec.sha(path)}
    token = "b" * 64
    binding = {
        "start": "2010-01-01",
        "end": END.isoformat(),
        "policy": "fixture",
        "audit_only": audit_only,
        "legacy_fundamental_fallback": False,
        "checkpoint_sha256": source.expansion.fingerprint([(meta["filing"], token)]),
        "sources": {"FIXTURE": {}},
    }
    identity = source.expansion.fingerprint(binding)[:24]
    root = tmp_path / identity
    root.mkdir()
    work = tmp_path / "work.sqlite3"
    with closing(source.expansion.open_work(work)) as db, db:
        db.execute("INSERT INTO cohort VALUES ('FIXTURE','{}')")
        db.execute(
            "INSERT INTO filing VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                meta["filing"],
                cik,
                meta["issuer"],
                "FIXTURE",
                json.dumps(meta),
                "{}",
                f"10-K\x1f{meta['reporting_period_end']}",
                "fixture",
                "RESEARCH_COMPLETE_WITH_GAPS",
                token,
                json.dumps(proof),
            ),
        )
    with closing(source.expansion.open_work(work)) as db:
        shares.export.snapshot(db, root / source.expansion.DATABASE)
    audit.write_json(
        root / "processing_checkpoint_summary.json",
        {
            "pending": pending,
            "policy": "fixture",
        },
    )
    audit.csv_rows(
        root / "raw_vs_qualified_coverage.csv",
        [
            {
                "metric": shares.METRIC,
                "raw": 0,
                "numeric": 0,
                "strict_original": 0,
            }
        ],
    )
    manifest = root / "manifest.json"
    audit.write_json(
        manifest,
        {
            "contract": source.expansion.CONTRACT,
            "status": "COMPLETE_WITH_ACCOUNTING_GAPS",
            "binding": binding,
            "publication_id": identity,
            "purpose": "RESEARCH_ONLY",
            "audit_only": audit_only,
            "adapter_eligible": not audit_only,
            **audit.sec.GATES,
            "files": {p.name: audit.sec.sha(p) for p in root.iterdir()},
        },
    )
    return manifest, path


def test_hash_bound_snapshot_publication_and_read_only_guards(tmp_path):
    manifest, shard = sealed_fixture(tmp_path)
    root = tmp_path / "audit"
    args = SimpleNamespace(
        manifest=manifest,
        sha256=audit.sec.sha(manifest),
        class_evidence=None,
        class_sha256=None,
        market_audit=None,
        market_sha256=None,
        filing=[],
        snapshot_only=False,
    )
    protected = [
        manifest,
        shard,
        manifest.with_name(source.expansion.DATABASE),
        tmp_path / "work.sqlite3",
    ]
    before = {p: p.read_bytes() for p in protected}
    result = audit.run(args, root=root)
    assert audit.run(args, root=root) == result | {"reused": True}
    output = Path(result["directory"])
    report = json.loads((output / "manifest.json").read_bytes())
    assert all(report[g] is False for g in audit.sec.GATES)
    details = json.loads((output / "coverage_improvement_scenarios.json").read_bytes())
    assert details["measured_audit"]["archived_observations"] == {
        "DEI_ENTITY_OUTSTANDING": 1,
        "GAAP_COMMON_OUTSTANDING": 1,
    }
    assert details["newly_admitted_shares"] == 0
    assert details["measured_audit"]["market_cap_ready_occurrences"] == 0
    assert {p: p.read_bytes() for p in protected} == before
    (output / "final_report.md").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="PUBLISHED_REPORT_HASH_CHANGED"):
        audit.run(args, root=root)


@pytest.mark.parametrize("audit_only,pending", [(True, 0), (False, 1)])
def test_incomplete_or_audit_only_snapshots_are_withheld(tmp_path, audit_only, pending):
    manifest, _ = sealed_fixture(tmp_path, audit_only=audit_only, pending=pending)
    with pytest.raises(source.AwaitingSnapshot):
        source.Snapshot(manifest, audit.sec.sha(manifest))
    work = tmp_path / source.EXPANSION_ROOT / "work.sqlite3"
    with pytest.raises(source.AwaitingSnapshot):
        source.Snapshot(work, "e" * 64)


def test_snapshot_sha_and_no_provider_network_guard(tmp_path):
    manifest, _ = sealed_fixture(tmp_path)
    with pytest.raises(ValueError, match="HASH"):
        source.Snapshot(manifest, "0" * 64)
    script = """
import socket
import sys
sys.path.insert(0, 'scripts')
import run_f01_task1004 as cli
cli.run = lambda args: socket.socket()
sys.exit(cli.main([]))
"""
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script], cwd=REPO, capture_output=True, text=True, timeout=30
    )
    assert proc.returncode == 3
    assert "OFFLINE" in json.loads(proc.stdout)["reason"]


def test_archived_hash_failure_is_reported_without_reusing_old_publication(tmp_path):
    manifest, shard = sealed_fixture(tmp_path)
    root = tmp_path / "audit"
    args = SimpleNamespace(
        manifest=manifest,
        sha256=audit.sec.sha(manifest),
        class_evidence=None,
        class_sha256=None,
        market_audit=None,
        market_sha256=None,
        filing=[],
        snapshot_only=False,
    )
    first = audit.run(args, root=root)
    shard.write_text("{}", encoding="utf-8")
    second = audit.run(args, root=root)
    assert second["directory"] != first["directory"]
    path = Path(second["directory"]) / "issuer_share_class_matrix.csv"
    assert "HASH" in path.read_text(encoding="utf-8")
