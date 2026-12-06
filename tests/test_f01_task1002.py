"""Offline end-to-end checks for acquisition, bounded processing and publication."""

import json
import subprocess
import sys
from contextlib import closing
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / directory) for directory in ("scripts", "reports")]

import f01_task1001_pipeline as pipeline  # noqa: E402
import f01_task1002_ingestion as ingestion  # noqa: E402
import run_f01_dts26 as dts26  # noqa: E402
import run_f01_task99 as acquisition  # noqa: E402
import run_f01_task99_process as processing  # noqa: E402
from test_f01_task99 import BASELINE, BASELINE_SHA, FixtureSec  # noqa: E402
from test_f01_task99 import local_source as zip_source  # noqa: E402, F401
from test_f01_task1001 import raw  # noqa: E402


@pytest.fixture
def workflow(tmp_path, zip_source, monkeypatch):  # noqa: F811
    root, research = tmp_path / "acquisition", tmp_path / "research"
    client = FixtureSec()
    acquire = partial(acquisition.execute, factory=client.transport, cache_roots=())
    arguments = root, research, zip_source, BASELINE, BASELINE_SHA
    blocked, extractions, calls = {}, set(), []

    class FixtureExtractor:
        def __init__(self, _):
            pass

        def extract(self, db, job):
            ident = job.filing["filing"]
            receipt = job.binding["receipt"]
            assert (
                pipeline.checked_original(
                    Path(receipt["directory"]), job.original, receipt["documents"]
                )
                == receipt
            )
            result = {
                "dts_sha256": "b" * 64,
                "extractor": {"version": "fixture"},
            }
            if ident in blocked:
                reason, uris = blocked[ident]
                return result | {"reason": reason, "gaps": uris}
            assert ident not in extractions
            extractions.add(ident)
            return result | {"sha256": "a" * 64}

        def load(self, binding, job):
            documents = job.binding["receipt"]["documents"]
            document = documents[-1]
            row = raw(job.filing, "AssetsCurrent")
            row.update(source=document, source_document=document["url"])
            row["relationships"][0].update(
                source_document=document["url"], source_sha256=document["sha256"]
            )
            return {"observations": [row], "source_documents": documents}

    def worker(batch, sha, max_filings, minutes, review_dts, review_reason):
        calls.append((batch, sha, max_filings, minutes))
        opts = SimpleNamespace(
            batch=batch,
            expect_acquisition_sha=sha,
            max_filings=max_filings,
            max_runtime_minutes=minutes,
            review_dts=review_dts,
            review_reason=review_reason,
        )
        result = processing.run(opts, root=research, acquisition_root=root)
        return (3 if result["status"] == "PARTIAL_BLOCKED" else 0), result

    monkeypatch.setattr(pipeline, "LocalExtraction", FixtureExtractor)
    return SimpleNamespace(
        root=root,
        research=research,
        client=client,
        acquire=acquire,
        arguments=arguments,
        worker=worker,
        calls=calls,
        blocked=blocked,
        extractions=extractions,
        run=partial(ingestion.execute, *arguments, worker=worker, acquire=acquire),
        dry=partial(ingestion.dry_run, *arguments),
    )


def no_activity(*_, **__):
    pytest.fail("unexpected worker, network or new acquisition")


def test_cli_routes_next_batch_and_validates_limits(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(acquisition.planning, "baseline", lambda: (BASELINE, BASELINE_SHA))

    def execute(*args, **kwargs):
        seen.append((args, kwargs))
        return {"status": "PARTIAL_RESUMABLE"}

    monkeypatch.setattr(ingestion, "execute", execute)
    assert acquisition.main(["--execute", "--next-batch"]) == 3
    assert seen[-1][1]["max_filings"] == 25
    assert seen[-1][1]["minutes"] == 120
    assert json.loads(capsys.readouterr().out)["status"] == "PARTIAL_RESUMABLE"
    with pytest.raises(SystemExit) as exc:
        acquisition.main(["--execute", "--next-batch", "--processing-max-filings", "0"])
    assert exc.value.code == 2


def test_automatic_processing_after_download_and_fast_resume(workflow):
    draft = workflow.dry()
    assert draft["new_download_allowed"] and draft["action"] == "PLAN_NEW_COHORT"
    assert not workflow.root.exists()
    assert not workflow.research.exists()
    first = workflow.run(max_filings=1)
    assert first["status"] == "PARTIAL_RESUMABLE"
    assert first["acquisition_status"] == "ACQUISITION_COMPLETE_WITH_GAPS"
    assert first["processing_status"] == "PROCESSING_IN_PROGRESS"
    assert first["counts"]["verified_originals"] == 3
    assert first["counts"]["extracted"] == 1
    assert first["research_publication"] is None
    batch = first["batch"]
    calls = len(workflow.client.calls)
    registry_bytes = (workflow.root / acquisition.REGISTRY).read_bytes()
    manifest = Path(first["ingestion_manifest"])
    bound, data = pipeline.task9.checked(manifest)
    assert data["worker_exitcode"] == 3
    assert pipeline.task9.checked(manifest.with_name("research_publication_binding.json"))[1] == {
        "status": "NOT_PUBLISHED"
    }
    assert workflow.dry()["resume_batch"] == batch
    assert workflow.dry()["open_processing_batches"][0]["pending"] > 0
    resumed = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert resumed["status"] == "COMPLETE_WITH_REVIEW_GAPS"
    assert resumed["batch"] == batch
    assert resumed["counts"]["extracted"] == 3
    assert resumed["counts"]["accounting_checked"] == 3
    # The two same-day filing versions lacking exact revision bindings remain excluded.
    assert resumed["counts"]["new_qualified_research_facts"] == 1
    assert manifest.read_bytes() == bound
    assert len(workflow.client.calls) == calls
    assert (workflow.root / acquisition.REGISTRY).read_bytes() == registry_bytes
    assert workflow.calls[0][:2] == workflow.calls[1][:2]
    publication = resumed["research_publication"]
    assert len(publication["publication_id"]) == 24
    assert pipeline.digest(Path(publication["manifest"])) == publication["manifest_sha256"]
    assert all(resumed[g] is False for g in ingestion.GATES)
    after = workflow.dry()
    assert after["last_processed_batch"] == batch and after["new_download_allowed"]
    manual = processing.run(
        SimpleNamespace(batch="latest", max_filings=1, max_runtime_minutes=1),
        root=workflow.research,
        acquisition_root=workflow.root,
    )
    assert manual["reused_publication"] and manual["updated"] == 0
    assert Path(manual["directory"]) / "manifest.json" == Path(publication["manifest"])
    final = ingestion.execute(*workflow.arguments, worker=no_activity, acquire=workflow.acquire)
    assert final["status"] == "NO_ELIGIBLE_ISSUERS"
    assert resumed["ingestion_manifest"] in {
        str(p) for p in (workflow.root / "ingestion").glob("*/*/ingestion_manifest.json")
    }
    assert len(workflow.extractions) == 3


def test_download_pause_never_starts_worker(workflow):
    workflow.client.fail_once = "report2.htm"
    stalled = ingestion.execute(*workflow.arguments, worker=no_activity, acquire=workflow.acquire)
    assert stalled["status"] == "PARTIAL_RESUMABLE"
    assert stalled["processing_status"] == "PROCESSING_PENDING"
    assert stalled["counts"]["verified_originals"] == 1
    assert workflow.dry()["current_download_batch"]["batch"] == stalled["batch"]
    assert not workflow.dry()["new_download_allowed"]
    result = workflow.run()
    assert result["batch"] == stalled["batch"]
    assert result["status"] == "COMPLETE_WITH_REVIEW_GAPS"


def test_oldest_first_with_newer_and_historical_checkpoints(workflow, monkeypatch):
    plan = acquisition.planning.build_plan
    monkeypatch.setattr(acquisition.planning, "build_plan", lambda *a: plan(*a, limit=1))
    first = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    second = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:], next_batch=True)
    queue = workflow.dry()["open_processing_batches"]
    assert [row["batch"] for row in queue] == [first["plan_sha256"], second["plan_sha256"]]
    workflow.research.mkdir()
    with closing(pipeline.open_work(workflow.research / ingestion.CHECKPOINT)) as db, db:
        db.execute("INSERT INTO cohort VALUES ('HISTORICAL_TASK971','{}')")
        db.execute(
            "INSERT INTO filing(id,cik,issuer,cohort,metadata,source,version_group) "
            "VALUES ('historical','0000000001','OLD','HISTORICAL_TASK971','{}','{}','historical')"
        )
    args = SimpleNamespace(batch=second["plan_sha256"], max_filings=1, max_runtime_minutes=1)
    workflow.blocked[
        next(iter(ingestion.bound_batch(workflow.root, args.batch)[1])).filing["filing"]
    ] = ("LOCAL_DTS_INCOMPLETE", ["https://example.test/taxonomy.xsd"])
    processing.run(args, root=workflow.research, acquisition_root=workflow.root)
    result = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert result["batch"] == first["plan_sha256"]
    _, pub = pipeline.task9.checked(Path(result["research_publication"]["manifest"]))
    assert set(pub["binding"]["sources"]) == {f"TASK99:{first['plan_sha256']}"}
    retry = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert retry["batch"] == second["plan_sha256"]
    assert retry["processing_status"] == "PROCESSING_BLOCKED_DTS"
    assert not workflow.dry()["new_download_allowed"]
    assert len(workflow.calls) == 2
    before = Path(result["research_publication"]["manifest"]).read_bytes()
    workflow.blocked.clear()
    resumed = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    _, pub = pipeline.task9.checked(Path(resumed["research_publication"]["manifest"]))
    assert set(pub["binding"]["sources"]) == {
        f"TASK99:{first['plan_sha256']}",
        f"TASK99:{second['plan_sha256']}",
    }
    assert Path(result["research_publication"]["manifest"]).read_bytes() == before


@pytest.mark.parametrize(
    ("reason", "uris", "expected"),
    [
        ("LOCAL_DTS_INCOMPLETE", ["https://example.test/schema.xsd"], "PROCESSING_BLOCKED_DTS"),
        ("LOCAL_ARELLE_RUNTIME_UNAVAILABLE", [], "PROCESSING_BLOCKED_RUNTIME"),
    ],
)
def test_blocked_original_and_explicit_review(workflow, reason, uris, expected):
    completed = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    source, jobs, _ = ingestion.bound_batch(workflow.root, completed["plan_sha256"])
    key = next(job.filing["filing"] for job in jobs if job.original)
    workflow.blocked[key] = reason, uris
    result = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert result["status"] == "BLOCKED"
    assert result["processing_status"] == expected
    assert result["counts"]["blocked_extractions"] == 1
    assert result["research_publication"] is None
    assert result["acquisition_manifest_sha256"] == source["manifest_sha256"]
    confirm = partial(
        ingestion.execute,
        *workflow.arguments,
        worker=workflow.worker,
        acquire=no_activity,
        review_dts=[key],
        review_reason="Matching local taxonomy publication unavailable",
    )
    if not uris:
        with pytest.raises(ValueError, match="REVIEW_REQUIRES_BOUND_DTS_GAP"):
            confirm()
        return
    reviewed = confirm()
    assert reviewed["status"] == "COMPLETE_WITH_REVIEW_GAPS"
    assert reviewed["counts"]["blocked_extractions"] == 0
    assert reviewed["counts"]["reviewed_extraction_gaps"] == 1
    assert reviewed["counts"]["extracted"] == 2
    assert reviewed["research_publication"]


@pytest.mark.parametrize("structured", [False, True])
def test_dts26_requires_html_evidence_and_resumes_with_reported_gap(
    workflow, monkeypatch, structured
):
    if structured:
        from test_f01_task99 import Response

        open_url = workflow.client.open_url

        def inline_document(url, method, **headers):
            if url.endswith("report2.htm"):
                return Response(
                    b'<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
                    b"<ix:nonFraction>1</ix:nonFraction></html>"
                )
            return open_url(url, method, **headers)

        monkeypatch.setattr(workflow.client, "open_url", inline_document)

    downloaded = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    batch = downloaded["plan_sha256"]
    source, jobs, _ = ingestion.bound_batch(workflow.root, batch)
    ident = next(
        job.filing["filing"]
        for job in jobs
        if job.original and job.original["primary"] == "report2.htm"
    )
    workflow.blocked[ident] = ("LOCAL_DTS_INCOMPLETE", [])
    extract = pipeline.LocalExtraction.extract

    def fixture_extract(self, db, job):
        result = extract(self, db, job)
        if job.filing["filing"] == ident:
            identity = pipeline.fingerprint(
                [ident, job.binding["original_sha256"], result["extractor"]]
            )
            folder = workflow.research / "local-extractions" / identity
            folder.mkdir(parents=True, exist_ok=True)
            closure = folder / f"closure-{pipeline.fingerprint({})}.json"
            if not closure.exists():
                pipeline.task9.publish(closure, {})
            result.update(dts_sha256=pipeline.digest(closure), dts_path=str(closure))
        return result

    monkeypatch.setattr(pipeline.LocalExtraction, "extract", fixture_extract)
    blocked = workflow.run()
    assert blocked["counts"]["blocked_extractions"] == 1
    assert blocked["counts"]["no_structured_xbrl_filings"] == 0
    args = SimpleNamespace(
        batch=batch,
        expect_acquisition_sha=source["manifest_sha256"],
        expect_checkpoint=blocked["counts"]["checkpoint_sha256"],
        filing=[ident],
        apply=False,
        reopen=False,
    )
    run = partial(dts26.run, args, root=workflow.research, acquisition_root=workflow.root)
    database = workflow.research / ingestion.CHECKPOINT
    before = database.read_bytes()
    if structured:
        args.apply = True
        with pytest.raises(ValueError, match="DTS26_XBRL_NOT_EXCLUDED"):
            run()
        assert database.read_bytes() == before
        return

    checked = run()
    assert checked["would_change"] == 1 and database.read_bytes() == before
    args.apply = True
    applied = run()
    assert applied["changed"] == 1
    assert applied["projected_checkpoint"] == checked["projected_checkpoint"]
    with pytest.raises(ValueError, match="DTS26_BATCH_CHECKPOINT_CHANGED"):
        run()
    args.expect_checkpoint = applied["projected_checkpoint"]
    assert run()["changed"] == 0
    args.reopen = True
    with pytest.raises(ValueError, match="DTS26_REOPEN_REQUIRES_STRUCTURED_EVIDENCE"):
        run()

    # A resumed worker must reuse the terminal row, never call the extractor for it.
    monkeypatch.setattr(pipeline.LocalExtraction, "extract", no_activity)
    result = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert result["status"] == "COMPLETE_WITH_REVIEW_GAPS"
    assert result["counts"]["no_structured_xbrl_filings"] == 1
    assert result["counts"]["accounting_checked"] == 2
    assert result["counts"]["blocked_extractions"] == 0
    manifest = Path(result["ingestion_manifest"])
    _, report = pipeline.task9.checked(manifest.with_name("remaining_blockers.json"))
    assert ident not in {row["filing"] for row in report["filings"]}
    assert [row["filing"] for row in report["no_structured_xbrl"]] == [ident]
    pub = Path(result["research_publication"]["manifest"])
    _, doc = pipeline.task9.checked(pub)
    assert doc["status"] == "COMPLETE_WITH_EXTRACTION_GAPS"
    assert all(result[gate] is False for gate in ingestion.GATES)
    assert workflow.dry()["last_processed_batch"] == batch
    published_bytes = pub.read_bytes()

    with closing(pipeline.open_work(database)) as db, db:
        binding = json.loads(
            db.execute("SELECT binding FROM filing WHERE id=?", (ident,)).fetchone()[0]
        )
        identity = pipeline.fingerprint([ident, binding["original_sha256"], binding["extractor"]])
        db.execute(
            "INSERT INTO extraction VALUES (?,?,?)",
            (identity, "fixture", pipeline.json_text(dts26.prior_binding(binding))),
        )

    # A subsequent evidence recheck may discover a seed for the same bound originals.
    inspect_original = dts26.inspect_original

    def newly_detected_seed(*args):
        evidence, _ = inspect_original(*args)
        return evidence, {"https://example.test/taxonomy.xsd"}

    monkeypatch.setattr(dts26, "inspect_original", newly_detected_seed)
    reopened = run()
    assert reopened["changed"] == 1
    assert reopened["projected_checkpoint"] == checked["before_checkpoint"]
    assert workflow.dry()["open_processing_batches"][0]["blocked_extractions"] == 1
    assert pub.read_bytes() == published_bytes
    with closing(pipeline.open_work(database)) as db:
        assert db.execute("SELECT id FROM extraction WHERE id=?", (identity,)).fetchone() is None


def test_invalid_acquisition_or_worker_sha_and_failed_worker_preserve_receipts(workflow):
    completed = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    batch = completed["plan_sha256"]
    path = Path(completed["directory"]) / "manifest.json"
    before = path.read_bytes()
    with pytest.raises(ValueError, match="ACQUISITION_MANIFEST_HASH_CHANGED"):
        processing.run(
            SimpleNamespace(batch=batch, expect_acquisition_sha="0" * 64),
            root=workflow.research,
            acquisition_root=workflow.root,
        )
    result = ingestion.execute(*workflow.arguments, worker=lambda *_: (7, {}), acquire=no_activity)
    assert result["status"] == "BLOCKED" and result["worker_exitcode"] == 7
    assert result["processing_status"] == "PROCESSING_BLOCKED_WORKER"
    assert path.read_bytes() == before
    path.with_name("filing_results.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="HASH"):
        ingestion.execute(*workflow.arguments, worker=no_activity, acquire=no_activity)


def test_start_worker_exact_batch_scrubs_secrets_and_enforces_deadline(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "fixture secret sec user agent")
    monkeypatch.setenv("ALPACA_API_SECRET_KEY", "fixture broker secret")

    def subprocess_run(command, **kwargs):
        assert command[command.index("--batch") + 1] == "f" * 64
        assert command[command.index("--expect-acquisition-sha") + 1] == "e" * 64
        assert command[command.index("--max-filings") + 1] == "25"
        assert "SEC_USER_AGENT" not in kwargs["env"]
        assert "ALPACA_API_SECRET_KEY" not in kwargs["env"]
        assert kwargs["timeout"] == 120 * 60
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", subprocess_run)
    code, report = ingestion.launch_worker("f" * 64, "e" * 64, 25, 120, (), None)
    assert code is None
    assert report["reason"] == "PROCESSING_RUNTIME_LIMIT_REACHED"


def test_repairs_acquisition_manifest_after_interruption_without_downloading(workflow):
    completed = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    path = Path(completed["directory"]) / "manifest.json"
    expected = pipeline.digest(path)
    path.unlink()
    draft = workflow.dry()
    assert draft["open_processing_batches"][0]["manifest_pending"]
    assert not path.exists()
    published = ingestion.execute(*workflow.arguments, worker=workflow.worker, acquire=no_activity)
    assert pipeline.digest(path) == expected
    assert published["acquisition_manifest_sha256"] == expected
    assert published["status"] == "COMPLETE_WITH_REVIEW_GAPS"


def test_tampered_research_database_blocks_next_acquisition(workflow):
    completed = workflow.run()
    published = Path(completed["research_publication"]["manifest"])
    with published.with_name(pipeline.DATABASE).open("ab") as file:
        file.write(b"altered")
    with pytest.raises(ValueError, match="DATABASE_HASH_MISMATCH"):
        ingestion.execute(*workflow.arguments, worker=no_activity, acquire=no_activity)


@pytest.mark.parametrize(
    ("exitcode", "reason", "status"),
    [
        (None, "PROCESSING_RUNTIME_LIMIT_REACHED", "PARTIAL_RESUMABLE"),
        (3, "TASK1001_EXTRACTION_STORAGE_RESERVE_REQUIRED", "BLOCKED"),
    ],
)
def test_resource_limits_leave_download_checkpoint_available(workflow, exitcode, reason, status):
    completed = workflow.acquire(*workflow.arguments[:1], *workflow.arguments[2:])
    result = ingestion.execute(
        *workflow.arguments, worker=lambda *_: (exitcode, {"reason": reason}), acquire=no_activity
    )
    assert result["status"] == status
    assert result["reason"] == reason
    assert result["resume_batch"] == completed["plan_sha256"]
    assert result["research_publication"] is None
