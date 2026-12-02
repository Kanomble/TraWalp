"""Focused offline checks for the historical quality research export."""

import csv
import json
import sqlite3
import sys
from contextlib import closing, nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task98 as runner  # noqa: E402

q = runner.quality
e = runner.evidence
CID = "0000000001"
GAAP = "http://fasb.org/us-gaap/2020"
END = "2020-12-31"


def filing(sequence=1, **changes):
    return {
        "filing": f"{CID}/{CID}-21-{sequence:06}",
        "cik": CID,
        "issuer": "TEST",
        "filed": "2021-02-01",
        "acceptance_utc": "2021-02-01T22:00:00+00:00",
        "reporting_period_end": END,
        "form": "10-K",
        "fiscal_year": "2020",
        "fiscal_period": "FY",
        "original_status": "ORIGINAL_VERIFIED",
        "extraction_status": "EXTRACTION_COMPLETE",
        "evidence_status": "ALREADY_VALID",
        **changes,
    }


def observation(row, tag="Assets", value="10", **overrides):
    accession = row["filing"].split("/")[1]
    source = {
        "url": f"https://www.sec.gov/Archives/{accession}/report.xml",
        "sha256": str(int(accession[-6:])) * 64,
        "accession": accession,
        "cik": row["cik"],
        "filed": row["filed"],
        "acceptance": row["acceptance_utc"],
    }
    return {
        "concept": f"{{{GAAP}}}{tag}",
        "value": value,
        "source": source,
        "source_document": source["url"],
        "source_line": 4,
        "document_ordinal": 1,
        "context_id": "CTX",
        "context": {
            "scheme": "http://www.sec.gov/CIK",
            "entity": row["cik"],
            "dimensions": [],
            "instant": row["reporting_period_end"],
            "startDate": None,
            "endDate": None,
            "opaque_context": False,
        },
        "unit": {"numerator": ["{http://www.xbrl.org/2003/iso4217}USD"], "denominator": []},
        "is_nil": False,
        "decimals": "INF",
        "scale": "0",
        "sign": "",
        **overrides,
    }


def classify(row, raw, admissions=None, history=None, end="2021-12-31"):
    source = raw["source"]
    documents = {(source["url"], source["sha256"]): source}
    return q.classify(row, raw, documents, admissions or {}, history or {}, end)


def test_aliases_are_candidates_and_scope_variants_are_separate():
    row = filing()
    parent = observation(row, "NetIncomeLoss")
    total = observation(row, "ProfitLoss")
    continuing = observation(row, "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations")
    restricted = observation(row, "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")
    ppe = observation(row, "PaymentsToAcquirePropertyPlantAndEquipment")
    debt = observation(row, "LongTermDebtCurrent")
    assert q.definition(parent["concept"]) == ("net_income", "PARENT_NET_INCOME")
    assert q.definition(total["concept"]) == ("net_income", "TOTAL_NET_INCOME")
    assert q.definition(continuing["concept"])[1] == "CONTINUING_OPERATIONS_OCF"
    assert q.definition(restricted["concept"])[1] == "RESTRICTED_CASH_INCLUSIVE"
    assert q.definition(ppe["concept"])[1] == "PPE_ONLY"
    assert q.definition(debt["concept"])[1] == "DEBT_COMPONENT"
    assert classify(row, observation(row))["accounting"] == "RESEARCH_CANDIDATE"
    assert classify(row, parent)["accounting"] == "REVIEW_REQUIRED"  # Instant is wrong for income.


def test_instant_annual_quarter_ytd_and_comparative_periods():
    row = filing()
    assert q.period_kind({"instant": END}, row)[-1] == "INSTANT"
    assert q.period_kind({"startDate": "2020-01-01", "endDate": END}, row)[-1] == "ANNUAL"
    assert q.period_kind({"startDate": "2020-10-01", "endDate": END}, row)[-1] == "QUARTER_LENGTH"
    quarter = row | {"reporting_period_end": "2020-06-30", "form": "10-Q", "fiscal_period": "Q2"}
    assert q.period_kind({"startDate": "2020-01-01", "endDate": "2020-06-30"}, quarter)[-1] == "YTD"
    assert (
        q.period_kind({"startDate": "2020-04-01", "endDate": "2020-06-30"}, quarter)[-1]
        == "QUARTER_LENGTH"
    )
    old = observation(row, context=observation(row)["context"] | {"instant": "2009-12-31"})
    assert classify(row, old)["in_range"] == 0


def test_exact_numbers_currency_dimensions_nil_and_acceptance_are_independent():
    distinctive = "123456789012345678901234567890123456789.10"
    assert e.decimal_key(distinctive) == e.decimal_key(distinctive + "00")
    assert e.decimal_key(distinctive) != e.decimal_key(distinctive[:-1] + "1")
    row = filing()
    raw = observation(row, value="0")
    proof = {
        runner.task9.review.observation_id(raw): {
            "metric": "total_assets",
            "authority": "MANUAL_ARCHIVED",
        }
    }
    assert classify(row, raw, proof)["value"] == "0"
    assert classify(row, raw, proof)["accounting"] == "ACCOUNTING_QUALIFIED"
    assert classify(row, raw | {"value": None})["value"] is None
    assert classify(row, raw | {"is_nil": True})["numeric_status"] == "NIL"
    unit = {"numerator": ["{http://www.xbrl.org/2003/iso4217}EUR"], "denominator": []}
    assert classify(row, raw | {"unit": unit})["accounting"] == "REVIEW_REQUIRED"
    restricted = raw | {"context": raw["context"] | {"dimensions": [{"member": "CLASS_A"}]}}
    assert classify(row, restricted)["scope"] == "DIMENSIONED"
    missing = filing(acceptance_utc="")
    assert classify(missing, observation(missing))["pit"] == "MISSING_EVIDENCE"
    assert classify(row, raw)["visible_from"] == "2021-02-01T22:00:00.000000+00:00"
    assert q.publication(row | {"acceptance_utc": "2021-02-01T01:00:00+00:00"}) == (
        "2021-02-01T05:00:00.000000+00:00"
    )


def test_exact_e11_match_and_filing_conflicts():
    row = filing(shard_sha256="actual")
    raw = observation(row)
    history = {
        e.occurrence(raw): {
            "metric": "total_assets",
            "authority": "E11_RESEARCH_ONLY",
            "filing_shard_sha256": "actual",
        }
    }
    assert classify(row, raw, history=history)["accounting"] == "ACCOUNTING_QUALIFIED"
    assert classify(row | {"shard_sha256": "drift"}, raw, history=history)["accounting"] == (
        "RESEARCH_CANDIDATE"
    )
    equal = raw | {"value": "10.000", "source_line": 5}
    different = raw | {"value": "11", "source_line": 6}
    shard = {"source_documents": [raw["source"]], "observations": [raw, equal, raw, different]}
    results = q.observations(row, shard, {}, {}, history, "2021-12-31")
    assert len(results) == 3
    assert all(r["conflict"] == 1 and r["accounting"] == "REVIEW_REQUIRED" for r in results)
    assert results[0]["duplicate"] == 2


def test_bound_receipt_and_source_hash(tmp_path):
    row = filing()
    raw = observation(row)
    path = tmp_path / "receipt.json"
    shard = {"source_documents": [raw["source"]]}
    sha = runner.publish(path, {"filing": row["filing"], "original": {"documents": []}})
    with pytest.raises(ValueError, match="RECEIPT_SHARD_BINDING_CHANGED"):
        q.bound_documents(row["filing"], {"path": str(path), "sha256": sha}, shard)
    path = tmp_path / "coverage.csv"
    path.write_text("a\n1\n", encoding="utf-8")
    sha = runner.digest(path)
    assert e.bound_csv(path, sha) == [{"a": "1"}]
    path.write_text("a\n2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="TASK98_INPUT_HASH"):
        e.bound_csv(path, sha)


def test_e12_review_must_bind_the_published_e13_lineage(monkeypatch):
    binding = {"e11_review_sha256": "e11", "dataset_version": 8}
    reader = {
        "bindings": binding,
        "approval_sha256": "e12",
        "status": "PARITY_VERIFIED",
        "findings": [],
        "candidate_preview_only": False,
        "approved_rules": sorted(e.RULES),
    }
    e11 = {
        "contract": e.handoff.CONTRACT,
        "binding": {"e10_replay_sha256": e.handoff.E10_SHA},
        "decisions": {"old": "APPROVE_RESEARCH"},
        "rule_definitions": {"old": {}},
    }
    e12 = {
        "binding": binding | {"dataset_version": 9},
        "rule_definitions": dict.fromkeys(e.RULES),
        "decisions": dict.fromkeys(e.RULES, "APPROVE_RESEARCH"),
    }
    files = {e.READER_SHA: reader, "e11": e11, "e12": e12}
    monkeypatch.setattr(e.task9, "checked", lambda _path, sha: (b"", files[sha]))
    with pytest.raises(ValueError, match="TASK98_HISTORICAL_APPROVAL_SCOPE_CHANGED"):
        e.HistoricalApprovals()


def fixture_source(tmp_path):
    original = filing()
    comparative = filing(
        2,
        filed="2021-05-01",
        acceptance_utc="2021-05-01T16:00:00+00:00",
        form="10-Q",
        reporting_period_end="2021-03-31",
        fiscal_period="Q1",
        fiscal_year="2021",
    )
    amendment = filing(
        3,
        filed="2021-06-01",
        acceptance_utc="2021-06-01T16:00:00+00:00",
        form="10-K/A",
        evidence_status="DEFERRED_MANUAL_REVIEW",
        extraction_status="NOT_COMPLETE",
        original_status="ORIGINAL_MISSING",
    )
    old, cash = (
        observation(original),
        observation(original, "CashAndCashEquivalentsAtCarryingValue"),
    )
    changed = observation(comparative, value="11")
    changed["context"]["instant"] = END
    changed["concept"] = changed["concept"].replace("/2020", "/2021")
    items, witnesses = {}, {}
    for row, observations in ((original, [old, cash]), (comparative, [changed])):
        folder = tmp_path / row["filing"].split("/")[1]
        folder.mkdir()
        path = folder / f"{folder.name}-extraction.json"
        sha = runner.publish(
            path,
            {
                "filing": row["filing"],
                "status": "EXTRACTION_COMPLETE",
                "source_documents": [observations[0]["source"]],
                "observations": observations,
            },
        )
        items[row["filing"]] = (
            {
                "accession": folder.name,
                "offline_evidence_path": str(folder),
                "shard_sha256": sha,
            },
            {"sha256": "bound", "origin": "FIXTURE"},
            {},
        )
        witnesses[row["filing"]] = {
            e.occurrence(raw): {
                "metric": q.definition(raw["concept"])[0],
                "authority": "E11_RESEARCH_ONLY",
                "filing_shard_sha256": sha,
                "reference": "fixture",
            }
            for raw in observations
        }
    gaps = {
        amendment["filing"]: {
            "filing": amendment["filing"],
            "cik": CID,
            "report_period": END,
            "material_for_period_analysis": True,
            "accepted_for_coverage_audit": True,
            "status": "DEFERRED_MANUAL_REVIEW",
        }
    }
    source = SimpleNamespace(
        sha="source",
        end="2021-06-01",
        labels={CID: "TEST"},
        inventory={"fixture": True},
        rows=[original, comparative, amendment],
        items=items,
        gaps=gaps,
    )
    approvals = SimpleNamespace(
        witnesses=witnesses,
        binding={"e12_review_sha256": "scope-bound-review"},
        e13_probes=[
            {
                "symbol": "TEST",
                "session": "2021-02-02",
                "values": {"fcf": "3.50"},
                "status": {"fcf": {"period_end": END, "status": "AVAILABLE", "reason": None}},
            }
        ],
    )
    return source, approvals


def test_end_to_end_version_cutoffs_reports_and_idempotence(tmp_path, monkeypatch):
    source, approvals = fixture_source(tmp_path)
    monkeypatch.setattr(runner, "storage", lambda _path: None)
    output = tmp_path / "out"
    manifest = runner.run(output, source=source, approvals_factory=lambda: approvals)
    assert manifest["status"] == "COMPLETE_WITH_QUALITY_GAPS"
    assert not any(manifest[name] for name in runner.GATES)
    assert manifest["counts"]["filings_with_qualified_as_filed_observations"] == 1
    assert manifest["counts"]["filings_with_qualified_observations_including_comparisons"] == 2
    report_path = Path(manifest["directory"])
    with closing(sqlite3.connect(report_path / runner.DATABASE)) as db:
        rows = list(
            db.execute(
                "SELECT metric,value,visible_from,visible_until FROM pit_as_filed ORDER BY metric"
            )
        )
        assert rows == [
            ("cash", "10", "2021-02-01T22:00:00.000000+00:00", "2021-06-01T16:00:00.000000+00:00"),
            (
                "total_assets",
                "10",
                "2021-02-01T22:00:00.000000+00:00",
                "2021-05-01T16:00:00.000000+00:00",
            ),
        ]
        assert db.execute("SELECT value FROM e13_session_evidence").fetchone()[0] == "3.50"
        assert (
            db.execute(
                """SELECT count(*) FROM pit_as_filed WHERE visible_from<=? AND
               (visible_until IS NULL OR ?<visible_until)""",
                ("2021-02-01T21:59:59+00:00",) * 2,
            ).fetchone()[0]
            == 0
        )
    with (report_path / "coverage_by_metric.csv").open(newline="", encoding="utf-8") as file:
        assets = next(row for row in csv.DictReader(file) if row["metric"] == "total_assets")
    assert assets["expected_periods"] == "2"  # The amendment shares the annual slot.
    assert assets["accepted_gap_periods"] == "1"
    conflicts = json.loads((report_path / "accounting_conflicts.json").read_bytes())
    assert conflicts["conflicts"][0]["kind"] == "CHANGED_REPUBLICATION_REVIEW"
    monkeypatch.setattr(
        e, "filing_shard", lambda *_args: pytest.fail("completed resume read shard")
    )
    assert runner.run(output, source=source, approvals_factory=lambda: approvals) == manifest


def test_interrupt_resume_and_source_change_recompute_only_dependent_unit(tmp_path, monkeypatch):
    source, approvals = fixture_source(tmp_path)
    monkeypatch.setattr(runner, "storage", lambda _path: None)
    monkeypatch.setattr(runner.task9, "stage_lock", lambda _path: nullcontext())
    output = tmp_path / "out"
    real = runner.process_filing
    calls = []

    def interrupted(db, row, *args):
        calls.append(row["filing"])
        if len(calls) == 2:
            raise KeyboardInterrupt
        real(db, row, *args)

    monkeypatch.setattr(runner, "process_filing", interrupted)
    with pytest.raises(KeyboardInterrupt):
        runner.run(output, source=source, approvals_factory=lambda: approvals)

    def recording(db, row, *args):
        calls.append(row["filing"])
        real(db, row, *args)

    monkeypatch.setattr(runner, "process_filing", recording)
    # Keep one policy fingerprint while replacing the probe wrapper.
    monkeypatch.setattr(runner, "rules_digest", lambda: policy)
    # Use the checkpoint's recorded rule identity from the interrupted run.
    with closing(sqlite3.connect(next(output.glob("work-*.sqlite3")))) as db:
        policy = db.execute("SELECT code FROM filing").fetchone()[0]
    calls.clear()
    runner.run(output, source=source, approvals_factory=lambda: approvals)
    assert calls == [row["filing"] for row in source.rows[1:]]
    calls.clear()
    source.sha = "new-source"
    source.rows[1]["fiscal_year"] = "2022"
    runner.run(output, source=source, approvals_factory=lambda: approvals)
    assert calls == [source.rows[1]["filing"]]
