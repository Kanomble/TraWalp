"""Offline evidence tests for the sealed DTS diagnosis."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task10022 as audit  # noqa: E402
from test_f01_task99 import (  # noqa: E402
    BASELINE,
    BASELINE_SHA,
    FixtureSec,
    company,
    filing,
    snapshot,
)

IFRS_URI = "http://xbrl.ifrs.org/taxonomy/2024-03-27/full_ifrs/full_ifrs-cor_2024-03-27.xsd"
GAAP_2009 = "http://taxonomies.xbrl.us/us-gaap/2009/elts/us-gaap-2009-01-31.xsd"


def markup(data):
    return audit.scan_document(
        data,
        {
            "filename": "realistic-history.htm",
            "sha256": "a" * 64,
            "url": "https://www.sec.gov/Archives/edgar/data/1/10001/realistic-history.htm",
        },
    )


def test_plain_html_ignores_escaped_text_comments_and_namespace_only():
    doc = markup(
        b'<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
        b"<!-- <ix:nonFraction>1</ix:nonFraction> --> &lt;link:schemaRef&gt;"
        b"<table><tr><td>Operating income</td></tr></table></html>"
    )
    assert doc["type"] == "HTML" and not doc["schema_refs"]
    case = {
        "original_missing_uris": [],
        "closure_size": 0,
        "production_seeds": [],
        "listed_xbrl_attachments": [],
        "documents": [doc],
    }
    assert audit.classify(case, {}, {}) == ("NO_XBRL_ENTRYPOINT_IN_BOUND_ORIGINALS", audit.NO_ENTRY)
    assert audit.classify(case | {"listed_xbrl_attachments": ["original.xbrl"]}, {}, {}) == (
        "EMPTY_CLOSURE_REQUIRES_SEED_REVIEW",
        audit.UNKNOWN,
    )


def test_inline_markup_and_exact_schema_ref_are_distinguished_from_plain_html():
    doc = markup(
        b'<html xmlns:a="http://www.xbrl.org/2013/inlineXBRL">'
        b'<a:header><link:schemaRef xlink:href="../ext.xsd#tag"/></a:header></html>'
    )
    assert doc["type"] == "INLINE_XBRL_MARKUP"
    assert doc["schema_refs"] == ["https://www.sec.gov/Archives/edgar/data/1/ext.xsd"]


@pytest.mark.parametrize(
    ("uri", "family", "initial"),
    [
        (IFRS_URI, "IFRS_ACCOUNTING_TAXONOMY", audit.EXTERNAL),
        (GAAP_2009, "XBRL_US_2009", audit.UNKNOWN),
        (audit.recovery.GAAP_SUPPLEMENT, "FASB_2022Q3", audit.UNKNOWN),
    ],
)
def test_qualified_local_readiness_requires_complete_exact_closure(uri, family, initial):
    record = {"original_missing_uris": [uri]}
    observed = {uri: {"status": "MISSING_EVIDENCE"}}
    assert audit.classify(record, observed, observed) == (family, initial)
    assert audit.classify(record, observed, {uri: {"status": "BOUND"}}) == (family, audit.LOCAL)
    assert audit.classify(
        record, observed, {uri: {"status": "BOUND"}, "https://other.invalid/a.xsd": observed[uri]}
    ) == (family, audit.UNKNOWN)


def test_ifrs_plan_has_exact_uri_version_namespace_and_current_allowlist(tmp_path):
    resolver = SimpleNamespace(bindings={})
    plan = audit.release_plan(
        [IFRS_URI, GAAP_2009], {IFRS_URI: {"urn:fixture"}}, tmp_path, resolver
    )
    (evidence,) = plan["ifrs_official_source_plan"]
    assert evidence["original_uri"] == IFRS_URI and evidence["release_date"] == "2024-03-27"
    assert not evidence["accepted_by_current_resolver"]
    assert evidence["required_import_namespaces"] == ["urn:fixture"]
    assert plan["local_releases"][audit.recovery.ARCHIVE_2009]["status"] == (
        "ARCHIVED_RELEASE_NOT_VERIFIED"
    )


def fake_published_batch(tmp_path):
    root = tmp_path / "acquisition"
    cik = "0000000002"
    source = snapshot(tmp_path, {cik: company(cik, "AAA", [filing(1)])})
    result = audit.acquisition.execute(
        root, source, BASELINE, BASELINE_SHA, factory=FixtureSec().transport, cache_roots=()
    )
    batch = result["plan_sha256"]
    pub = Path(result["directory"])
    acq_sha = audit.pipeline.digest(pub / "manifest.json")
    key = f"{cik}/{filing(1)['accessionNumber']}"
    intake = tmp_path / "ingestion"
    intake.mkdir()
    proofs = audit.task9.checked(pub / "filing_results.json")[1]
    original = proofs[0]["evidence"]
    code = {"version": "fixture"}
    identity = audit.pipeline.fingerprint([key, audit.pipeline.fingerprint(original), code])
    work = tmp_path / "work"
    extraction = work / "local-extractions" / identity
    extraction.mkdir(parents=True)
    closure_sha = audit.task9.publish(
        extraction / f"closure-{audit.pipeline.fingerprint({})}.json", {}
    )
    blockers_sha = audit.task9.publish(
        intake / "remaining_blockers.json",
        {
            "filings": [
                {
                    "filing": key,
                    "processing": "DTS_BLOCKED",
                    "reason": "LOCAL_DTS_INCOMPLETE",
                    "checkpoint": "b" * 64,
                    "dts_sha256": closure_sha,
                    "shard_sha256": None,
                    "review": None,
                    "missing_uris": [],
                    "extractor": code,
                }
            ]
        },
    )
    intake_path = intake / "ingestion_manifest.json"
    intake_sha = audit.task9.publish(
        intake_path,
        {
            "contract": audit.INGESTION_CONTRACT,
            "batch": batch,
            "acquisition_manifest": str(pub / "manifest.json"),
            "acquisition_manifest_sha256": acq_sha,
            "counts": {"blocked_extractions": 1},
            "files": {"remaining_blockers.json": blockers_sha, "acquisition_status.json": acq_sha},
            **audit.GATES,
        },
    )
    recovery = tmp_path / "recovery"
    recovery.mkdir()
    tax_sha = audit.task9.publish(recovery / "taxonomy_recovery_summary.json", {})
    manifest_path = recovery / "manifest.json"
    manifest_sha = audit.task9.publish(
        manifest_path,
        {
            "binding": {"contract": audit.RECOVERY_CONTRACT},
            "directory": str(recovery),
            "status": "COMPLETE_WITH_ACCEPTED_GAPS",
            "files": {"taxonomy_recovery_summary.json": tax_sha},
            **audit.GATES,
        },
    )
    return SimpleNamespace(
        ingestion_manifest=intake_path,
        ingestion_sha256=intake_sha,
        expected_filings=1,
        recovery_manifest=manifest_path,
        recovery_sha256=manifest_sha,
        extraction_root=work,
    ), original


def test_sealed_report_determinism_and_no_database_access(tmp_path, monkeypatch):
    args, original = fake_published_batch(tmp_path)
    mark = args.ingestion_manifest.read_bytes()

    def forbid(*args, **kwargs):
        pytest.fail("The diagnostic must not open the checkpoint or acquisition registry")

    monkeypatch.setattr(audit.pipeline, "open_work", forbid)
    monkeypatch.setattr(audit.pipeline, "read_database", forbid)
    monkeypatch.setattr(audit.acquisition, "registry", forbid)
    monkeypatch.setattr(audit.pipeline, "RECOVERY", tmp_path / "missing-worker-cache")
    resolver_type = audit.recovery.Resolver
    monkeypatch.setattr(
        audit.recovery,
        "Resolver",
        lambda root: resolver_type(root, baseline_cache=tmp_path / "fixture-baseline-cache"),
    )
    output = tmp_path / "out"
    first = audit.run(args, output=output)
    assert first["readiness_counts"] == {audit.NO_ENTRY: 1}
    assert audit.run(args, output=output)["reused"]
    assert args.ingestion_manifest.read_bytes() == mark
    assert not (args.extraction_root / "work.sqlite3").exists()
    (evidence,) = json.loads((Path(first["directory"]) / "filing_diagnosis.json").read_text())
    assert evidence["original_receipt_sha256"] == audit.pipeline.fingerprint(original)
    member = args.ingestion_manifest.with_name("remaining_blockers.json")
    member.write_text("{}")
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        audit.run(args, output=output)
