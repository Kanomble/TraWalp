"""Offline tests of the exact-release, selective recovery and reporting contracts."""

import csv
import io
import sys
import urllib.error
import zipfile
from contextlib import nullcontext
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task971 as runner  # noqa: E402

sources = runner.sources
coverage = runner.coverage
task9 = runner.task9
LEGACY_PREFIX = "http://taxonomies.xbrl.us/us-gaap/2009/"
DEI = LEGACY_PREFIX + "non-gaap/dei-2009-01-31.xsd"
GAAP = LEGACY_PREFIX + "elts/us-gaap-2009-01-31.xsd"
DEI_NS = "http://xbrl.us/dei/2009-01-31"
GAAP_NS = "http://xbrl.us/us-gaap/2009-01-31"


def schema(namespace, body=""):
    return (
        f'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="{namespace}">'
        f"{body}</xs:schema>"
    ).encode()


def zip_bytes(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def test_2009_exact_members_transitive_closure_and_cache_reuse(tmp_path, monkeypatch):
    import_dei = f'<xs:import namespace="{DEI_NS}" schemaLocation="../{DEI.split("/2009/")[1]}"/>'
    raw = zip_bytes(
        {
            GAAP.split("/2009/")[1]: schema(GAAP_NS, import_dei),
            DEI.split("/2009/")[1]: schema(DEI_NS),
        }
    )
    monkeypatch.setitem(sources.RELEASES, sources.ARCHIVE_2009, task9.sha(raw))
    entries = sources.release_entries(sources.ARCHIVE_2009, raw, {GAAP: [GAAP_NS]})
    assert set(entries) == {GAAP, DEI}
    cache = tmp_path / "cache"
    cache.mkdir()
    sources.tax.store(cache, raw, sources.ARCHIVE_2009, entries, {"sha256": task9.sha(raw)})
    resolver = sources.Resolver(tmp_path / "recovery", baseline_cache=cache)
    closure = resolver.closure({GAAP: [GAAP_NS]})
    assert closure[GAAP]["dependencies"] == [DEI]
    assert all(row["status"] == "BOUND" for row in closure.values())
    with pytest.raises(ValueError, match="IMPORT_NAMESPACE_MISMATCH"):
        sources.release_entries(sources.ARCHIVE_2009, raw, {GAAP: ["http://wrong/2010"]})
    assert not sources.family(GAAP.replace("/2009/", "/2010/"))
    assert not sources.family(GAAP + "?alternate=1")


def test_wrong_release_hash_unsafe_member_and_missing_member(monkeypatch):
    raw = zip_bytes({"../outside.xsd": schema(GAAP_NS)})
    with pytest.raises(ValueError, match="RELEASE_ARCHIVE_HASH_MISMATCH"):
        sources.release_entries(sources.ARCHIVE_2009, raw, {GAAP: {GAAP_NS}})
    monkeypatch.setitem(sources.RELEASES, sources.ARCHIVE_2009, task9.sha(raw))
    with pytest.raises(ValueError, match="UNSAFE_OR_DUPLICATE"):
        sources.release_entries(sources.ARCHIVE_2009, raw, {GAAP: {GAAP_NS}})
    raw = zip_bytes({"different/" + GAAP.rsplit("/", 1)[1]: schema(GAAP_NS)})
    monkeypatch.setitem(sources.RELEASES, sources.ARCHIVE_2009, task9.sha(raw))
    with pytest.raises(ValueError, match="REQUIRED_RELEASE_MEMBERS_MISSING"):
        sources.release_entries(sources.ARCHIVE_2009, raw, {GAAP: {GAAP_NS}})


def test_q3_native_catalog_and_separate_srt_schema(monkeypatch):
    gaap_ns, srt_ns = "http://fasb.org/us-gaap-sup/2022q3", "http://fasb.org/srt-sup/2022q3"
    catalog_ns = "urn:oasis:names:tc:entity:xmlns:xml:catalog"
    gaap = schema(
        gaap_ns, f'<xs:import namespace="{srt_ns}" schemaLocation="{sources.SRT_SUPPLEMENT}"/>'
    )
    raw = zip_bytes(
        {
            "root/META-INF/taxonomyPackage.xml": '<taxonomyPackage xmlns="http://xbrl.org/2016/taxonomy-package">'
            "<version>2022q3</version></taxonomyPackage>",
            "root/META-INF/catalog.xml": f'<catalog xmlns="{catalog_ns}">'
            f'<rewriteURI uriStartString="{sources.GAAP_2022Q3}" rewritePrefix="../"/></catalog>',
            "root/us-gaap-sup-2022q3.xsd": gaap,
        }
    )
    srt = schema(srt_ns)
    monkeypatch.setitem(sources.RELEASES, sources.ARCHIVE_2022Q3, task9.sha(raw))
    monkeypatch.setitem(sources.RELEASES, sources.SRT_SUPPLEMENT, task9.sha(srt))
    entries = sources.release_entries(
        sources.ARCHIVE_2022Q3, raw, {sources.GAAP_SUPPLEMENT: [gaap_ns]}
    )
    assert list(entries) == [sources.GAAP_SUPPLEMENT]
    assert entries[sources.GAAP_SUPPLEMENT][1]["package"]["version"] == "2022q3"
    assert (
        sources.release_entries(sources.SRT_SUPPLEMENT, srt, {sources.SRT_SUPPLEMENT: [srt_ns]})[
            sources.SRT_SUPPLEMENT
        ][1]["namespace"]
        == srt_ns
    )


def test_transient_retries_bounded_across_resume_and_retry_after(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, "space", lambda _path: None)
    clock = [0]
    waits, calls = [], []

    def sleep(delay):
        waits.append(delay)
        clock[0] += delay

    def error(request, *, timeout):
        calls.append((request.full_url, timeout))
        headers = Message()
        headers["Retry-After"] = "4"
        raise urllib.error.HTTPError(request.full_url, 504, "timeout", headers, None)

    endpoint = "https://www.sec.gov/Archives/test"
    for attempt in range(2):
        limiter = task9.PersistedSecOpener(
            tmp_path / "limit.json",
            SimpleNamespace(open=error),
            clock=lambda: clock[0],
            pause=sleep,
        )
        client = task9.bulk.SecHttp(
            "TraWalp Test test@example.com",
            opener=sources.RequestJournal(tmp_path, limiter, 1024, sources.SEC_ATTEMPTS),
            clock=lambda: clock[0],
            pause=sleep,
        )
        expected = "SEC_HTTP_504" if attempt == 0 else "RECOVERY_ATTEMPTS_EXHAUSTED"
        with pytest.raises(ValueError, match=expected):
            client.open_url(endpoint, "GET")
    assert calls == [(endpoint, 30)] * 2
    assert sum(waits) == 4
    _, journal = task9.checked(tmp_path / f"{runner.fingerprint(endpoint)}.json")
    assert [row["status"] for row in journal["attempts"]] == [504, 504]


def test_original_recovery_reuses_bound_listing_and_partial_documents(tmp_path, monkeypatch):
    parent, output = tmp_path / "parent", tmp_path / "output"
    row = {
        "cik": "0000000001",
        "accession": "0000000001-25-000001",
        "primary": "example.htm",
        "filed": "2025-03-01",
        "acceptance": "2025-03-01T10:00:00+00:00",
    }
    original = parent.joinpath("originals", *runner.key(row))
    original.mkdir(parents=True)
    output.mkdir()
    base = sources.SEC.filing_base(row)
    listing = {
        "directory": {
            "name": "/Archives/" + base.split("/Archives/")[1],
            "item": [{"name": "example.htm"}, {"name": "example.xsd"}],
        }
    }
    for name, raw in (("index.json", task9.d6.json_bytes(listing)), ("example.htm", b"<html/>")):
        folder = original / name
        folder.mkdir()
        task9.bulk.write_new(folder / "content", raw)
        runner.publish(
            folder / "source.json",
            {
                "cik": row["cik"],
                "accession": row["accession"],
                "filename": name,
                "bytes": len(raw),
                "sha256": task9.sha(raw),
                "url": f"{base}/{name}",
                "filed": row["filed"],
                "acceptance": row["acceptance"],
            },
        )
    calls = []

    def unavailable(_client, _root, _row, name):
        calls.append(name)
        raise ValueError(f"SEC_HTTP_502: {base}/{name}")

    monkeypatch.setattr(sources, "space", lambda _path: None)
    monkeypatch.setattr(sources.SEC, "get_document", unavailable)
    with pytest.raises(sources.SourceUnavailable, match="SEC_HTTP_502"):
        sources.recover_original(parent, output, row, nullcontext)
    assert calls == ["example.xsd"]
    assert not (original / "example.xsd").exists()


def test_raw_aliases_and_prior_period_facts_do_not_become_qualified():
    fact = {
        "concept": f"{{{GAAP_NS}}}SalesRevenueNet",
        "value": "42",
        "unit": {"iso": "USD"},
        "source": {"url": "bound"},
        "context": {"entity": "1", "startDate": "2010-01-01", "endDate": "2010-12-31"},
    }
    old_fact = fact | {"context": fact["context"] | {"endDate": "2009-12-31"}}
    summary = coverage.summarize(
        {"observations": [fact, old_fact]},
        {"cik": "0000000001", "report_period": "2010-12-31"},
        {"revenue": {"admitted": {"fact": {"period_end": "2009-12-31"}}}},
        [{"metric": "total_assets"}],
    )
    assert summary["metrics"]["revenue"]["raw_alias_observations_all_periods"] == 2
    assert summary["metrics"]["revenue"]["raw_alias_observations_reporting_period"] == 1
    assert summary["metrics"]["revenue"]["qualified_facts_reporting_period"] == 0
    assert summary["metrics"]["total_assets"]["archived_admissions_without_period_binding"] == 1


def test_selective_recovery_and_completed_resume(tmp_path, monkeypatch):
    baseline = SimpleNamespace(sha="source-sha")
    template = {
        "cik": "0000000001",
        "issuer": "TEST",
        "filed": "2011-02-01",
        "acceptance_utc": "2011-02-01T12:00:00+00:00",
        "report_period": "2010-12-31",
        "fiscal_year": "",
        "form": "10-K",
        "scope": "BACKFILL",
        "dts_status": "DTS_INCOMPLETE",
        "extraction_status": "NOT_COMPLETE",
        "original_status": "ORIGINAL_VERIFIED",
    }
    ids = [f"0000000001/0000000001-11-{n:06}" for n in range(1, 4)]
    rows = {
        ids[0]: template
        | {
            "extraction_status": "EXTRACTION_REUSED_ARCHIVED",
            "dts_status": "DTS_ARCHIVED_BOUND",
        },
        ids[1]: template,
        ids[2]: template
        | {
            "form": "10-K/A",
            "scope": "SEPARATE_REVIEW",
            "original_status": "ORIGINAL_MISSING",
        },
    }
    gaps = [
        {"filing": ids[0], "reason": "archive", "uris": []},
        {"filing": ids[1], "reason": "DTS", "uris": [GAAP]},
        {"filing": ids[2], "reason": "review", "uris": []},
    ]
    scope = {ident: row | {"accession": ident.split("/")[1]} for ident, row in rows.items()}
    plan = SimpleNamespace(
        metadata=lambda _rows: (
            {
                runner.key(row): row | {"report_date": row["report_period"]}
                for row in scope.values()
            },
            {},
        )
    )
    original = {"directory": "bound", "documents": []}
    baseline.parent = tmp_path / "parent"
    baseline.manifest = {"scope_fingerprint": "scope-sha"}
    evidence = {ids[0]: {}, ids[1]: {"source_sha256": runner.fingerprint(original)}}
    baseline.inputs = lambda: (plan, scope, rows, gaps, evidence, {ids[1]: {}})
    output = tmp_path / "output"
    monkeypatch.setattr(runner, "Baseline", lambda _parent: baseline)
    monkeypatch.setattr(runner, "unresolved_dependencies", lambda *_args: {})
    monkeypatch.setattr(
        runner.Recovery,
        "recover_family",
        lambda *_args: {
            "direct_uris_bound": [GAAP],
        },
    )
    monkeypatch.setattr(sources, "original_from_receipt", lambda *_args: original)
    monkeypatch.setattr(sources, "space", lambda _path: None)
    monkeypatch.setattr(sources, "Resolver", lambda _path: None)
    monkeypatch.setattr(coverage, "filing_metrics", lambda *_args: {"metrics": {}})
    monkeypatch.setattr(runner, "read_database", lambda *_args: nullcontext())
    calls = []

    def extract(row, _original, _scope, _code, _resolver, _db, *, shard_root):
        calls.append(runner.filing_id(row))
        path = shard_root / "closure.json"
        sha = runner.publish(path, {"status": "TAXONOMY_CLOSURE_READY"})
        return {
            "status": "ACCOUNTING_REVIEW_REQUIRED",
            "extraction_status": "EXTRACTION_COMPLETE",
            "closure_path": str(path),
            "closure_sha256": sha,
        }

    monkeypatch.setattr(runner, "extract", extract)
    original_report = coverage.report

    def interrupt_after_processing(*_args):
        raise KeyboardInterrupt

    monkeypatch.setattr(coverage, "report", interrupt_after_processing)
    with pytest.raises(KeyboardInterrupt):
        runner.run(baseline.parent, output)
    assert calls == [ids[1]]
    monkeypatch.setattr(coverage, "report", original_report)
    result = runner.run(baseline.parent, output)
    assert result["status"] == "COMPLETE_WITH_ACCEPTED_GAPS"
    assert result["totals"]["technical_recoveries"] == 1
    assert result["totals"]["archived_extractions_reused"] == 1
    assert result["totals"]["accepted_gaps"] == 1
    assert calls == [ids[1]]
    assert result["pit_trading_authorized"] is result["canonical_import_authorized"] is False
    root = Path(result["directory"])
    with (root / "coverage_by_company_year.csv").open(newline="", encoding="utf-8") as file:
        years = list(csv.DictReader(file))
    assert len(years) == 17
    assert years[0]["expected_by_report_period"] == "3"
    assert years[0]["expected_by_filing_year"] == "0"
    assert years[1]["expected_by_filing_year"] == "3"

    def unexpected():
        pytest.fail("A finalized run must not walk the baseline or process any filing again")

    baseline.inputs = unexpected
    assert runner.run(baseline.parent, output) == result


def test_coverage_supports_legacy_archived_shard_shape_and_fast_summary(tmp_path, monkeypatch):
    ident = "0000000001/0000000001-15-000001"
    evidence = tmp_path / "shard.json"
    sha = runner.publish(
        evidence,
        {
            "cik": ident.split("/")[0],
            "accession": ident.split("/")[1],
            "observations": [],
        },
    )
    monkeypatch.setattr(coverage, "space", lambda _path: None)
    item = {
        "extraction_status": "EXTRACTION_REUSED_ARCHIVED",
        "reused_shard": {"path": str(evidence), "sha256": sha},
    }
    row = {"cik": ident.split("/")[0], "report_period": "2014-12-31"}
    summary = coverage.filing_metrics(tmp_path, ident, row, item)
    original_checked = task9.checked

    def checked(path, *args, **kwargs):
        assert path != evidence
        return original_checked(path, *args, **kwargs)

    monkeypatch.setattr(task9, "checked", checked)
    assert coverage.filing_metrics(tmp_path, ident, row, item) == summary


def test_terminal_release_attempt_is_saved_for_resume(tmp_path, monkeypatch):
    baseline = SimpleNamespace(parent=tmp_path)
    recovery = runner.Recovery(baseline, tmp_path, {})
    calls = []

    def unavailable(url, *_args):
        calls.append(url)
        raise sources.SourceUnavailable("HTTP_404")

    monkeypatch.setattr(sources, "release_bytes", unavailable)
    resolver = SimpleNamespace(
        read=lambda _uri: None,
        closure=lambda _uris: {GAAP: {"status": "MISSING_EVIDENCE"}},
    )
    monkeypatch.setattr(sources, "Resolver", lambda _path: resolver)
    first = recovery.recover_family({GAAP: [GAAP_NS]}, "XBRL_US_2009")
    assert first["sources"][0]["status"] == "UNAVAILABLE"
    assert recovery.recover_family({GAAP: [GAAP_NS]}, "XBRL_US_2009") == first
    assert calls == [sources.ARCHIVE_2009]
