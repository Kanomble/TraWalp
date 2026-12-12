"""Orchestrate the existing SEC acquisition and isolated offline processing runners."""

import json
import os
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import f01_task1001_pipeline as pipeline
from f01_oversized_extraction_repair import repair_cache
import run_f01_task99 as acquisition
from f01_readiness_inventory import digest, read_database
from f01_task1002_state import CHECKED, NO_XBRL, batch_state, summarize

CONTRACT = "F01_TASK1002_SEC_INGESTION_V1"
CHECKPOINT = "work.sqlite3"
FINAL = {"COMPLETE", "COMPLETE_WITH_REVIEW_GAPS"}
GATES = acquisition.GATES | {"strategy_or_trading_authorized": False}
ENVIRONMENT = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "SYSTEMDRIVE", "TEMP", "TMP", "TZ"}


def bound_batch(root, selection):
    source, jobs = pipeline.batch_jobs(root, selection)
    batch = source["plan_sha256"]
    path = Path(source["manifest"])
    _, manifest = acquisition.task9.checked(path, source["manifest_sha256"])
    _, results = acquisition.task9.checked(
        path.with_name("filing_results.json"), manifest["files"]["filing_results.json"]
    )
    with read_database(root / acquisition.REGISTRY, {}) as db:
        rows = db.execute(
            "SELECT cik,accession,status,evidence FROM filing WHERE batch=? ORDER BY cik,accession",
            (batch,),
        ).fetchall()
    exact = [
        {"cik": cik, "accession": accession, "status": status, "evidence": json.loads(evidence)}
        for cik, accession, status, evidence in rows
        if evidence
    ]
    pipeline.require(
        len(exact) == len(rows)
        and exact == results
        and all(
            r["status"] in pipeline.ORIGINALS or r["status"].startswith("DEFERRED_")
            for r in results
        ),
        "TASK1002_ACQUISITION_RECEIPTS_OR_CHECKPOINTS_UNBOUND",
    )
    for job in jobs:
        if job.original is None:
            continue
        docs = job.binding["receipt"]["documents"]
        row = job.original
        pipeline.require(
            len({doc["filename"] for doc in docs}) == len(docs)
            and {"index.json", row["primary"]} <= {doc["filename"] for doc in docs}
            and all(
                re.fullmatch(r"[a-f0-9]{64}", doc.get("sha256", ""))
                and doc["cik"] == row["cik"]
                and doc["accession"] == row["accession"]
                and doc["filed"] == row["filed"]
                and acquisition.task9.review.instant(doc["acceptance"])
                == acquisition.task9.review.instant(row["acceptance"])
                for doc in docs
            ),
            f"TASK1002_ORIGINAL_RECEIPT_UNBOUND: {job.filing['filing']}",
        )
    return source, jobs, manifest


class Publications:
    """Find a sealed Task 10.0.1 publication that proves a completed batch."""

    def __init__(self, root):
        self.root = root
        self.manifests = []
        self.checked = set()
        for path in sorted(root.glob("*/manifest.json")):
            if not re.fullmatch(r"[a-f0-9]{24}", path.parent.name):
                continue
            sha, doc = self.read(path)
            self.manifests.append((path, sha, doc))
        self.manifests.sort(
            key=lambda item: (-len(item[2]["binding"]["sources"]), item[0].parent.name)
        )

    def read(self, path):
        raw, doc = acquisition.task9.checked(path)
        pipeline.require(
            doc["contract"] == pipeline.CONTRACT
            and doc["purpose"] == "RESEARCH_ONLY"
            and doc["adapter_eligible"] is True
            and doc["audit_only"] is False
            and all(
                doc[gate] is False
                for gate in (
                    "canonical_import_authorized",
                    "pit_trading_authorized",
                    "strategy_or_trading_authorized",
                    "historical_universe_survivorship_verified",
                )
            )
            and path.parent.parent == self.root
            and path.parent.name
            == doc["publication_id"]
            == pipeline.fingerprint(doc["binding"])[:24],
            "TASK1002_INVALID_RESEARCH_PUBLICATION",
        )
        return acquisition.task9.sha(raw), doc

    def proof(self, source, jobs, *, directory=None):
        name = f"TASK99:{source['plan_sha256']}"
        candidates = self.manifests
        current = None
        if directory is not None:
            path = Path(directory) / "manifest.json"
            sha, doc = self.read(path)
            candidates = [(path, sha, doc)]
        for path, sha, doc in candidates:
            binding = doc["binding"]
            if name not in binding["sources"]:
                continue
            pipeline.require(
                binding["sources"][name] == source, "TASK1002_RESEARCH_ACQUISITION_BINDING_CHANGED"
            )
            database = path.with_name(pipeline.DATABASE)
            expected = doc["files"][pipeline.DATABASE]
            verified = path in self.checked
            if not verified:
                pipeline.require(
                    all(
                        Path(file).name == file and digest(path.with_name(file)) == hash_value
                        for file, hash_value in doc["files"].items()
                        if file != pipeline.DATABASE
                    ),
                    "TASK1002_RESEARCH_REPORT_HASH_CHANGED",
                )
            with read_database(database, {}, None if verified else expected) as db:
                if not verified:
                    pipeline.require(
                        dict(
                            (c, json.loads(s))
                            for c, s in db.execute("SELECT id,source FROM cohort")
                        )
                        == binding["sources"]
                        and pipeline.fingerprint(
                            db.execute("SELECT id,token FROM filing ORDER BY id").fetchall()
                        )
                        == binding["checkpoint_sha256"],
                        "TASK1002_RESEARCH_CHECKPOINT_BINDING_CHANGED",
                    )
                state = batch_state(db, name, binding["policy"], jobs, published=True)
                reviews = {tuple(row) for row in binding.get("reviewed_dts", ())}
                pipeline.require(
                    all(
                        (row["filing"], row["checkpoint"], row["review"]) in reviews
                        for row in state["filings"]
                        if row.get("review")
                    ),
                    "TASK1002_RESEARCH_DTS_REVIEW_UNBOUND",
                )
            self.checked.add(path)
            if state["no_structured_xbrl_filings"] and (self.root / CHECKPOINT).is_file():
                if current is None:
                    current = {
                        row["filing"]: (row["processing"], row["checkpoint"])
                        for row in work_state(self.root, source, jobs)["filings"]
                    }
                if any(
                    current.get(row["filing"]) != (NO_XBRL, row["checkpoint"])
                    for row in state["filings"]
                    if row["processing"] == NO_XBRL
                ):
                    continue
            if state["filings"] and not state["pending"] and not state["blocked_extractions"]:
                return state, {
                    "publication_id": doc["publication_id"],
                    "manifest": str(path),
                    "manifest_sha256": sha,
                    "database_sha256": expected,
                }
        return None


def work_state(research, source, jobs):
    path = research / CHECKPOINT
    policy = pipeline.fingerprint(pipeline.fingerprints())
    if path.is_file():
        try:
            with read_database(path, {}) as db:
                row = db.execute(
                    "SELECT source FROM cohort WHERE id=?", (f"TASK99:{source['plan_sha256']}",)
                ).fetchone()
                pipeline.require(
                    row is None or json.loads(row[0]) == source,
                    "TASK1002_WORK_ACQUISITION_BINDING_CHANGED",
                )
                return batch_state(db, f"TASK99:{source['plan_sha256']}", policy, jobs)
        except ValueError as exc:
            if not str(exc).startswith(("SQLITE_UNCHECKPOINTED", "SQLITE_CHANGED_")):
                raise
            # The next offline writer performs normal SQLite recovery under its processing lock.
    return summarize(
        [
            {"filing": job.filing["filing"], "processing": "PROCESSING_PENDING", "checkpoint": None}
            for job in jobs
        ],
        policy,
    )


def launch_worker(batch, sha, max_filings, minutes, review_dts, review_reason):
    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(pipeline.REPO / "scripts/run_f01_task99_process.py"),
        "--batch",
        batch,
        "--expect-acquisition-sha",
        sha,
        "--max-filings",
        str(max_filings),
        "--max-runtime-minutes",
        str(minutes),
    ]
    for filing in review_dts:
        command.extend(("--review-dts", filing))
    if review_reason:
        command.extend(("--review-reason", review_reason))
    try:
        child = subprocess.run(
            command,
            cwd=pipeline.REPO,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={key: value for key, value in os.environ.items() if key.upper() in ENVIRONMENT},
            timeout=60 * minutes,
        )
    except subprocess.TimeoutExpired:
        return None, {"status": "PARTIAL_BLOCKED", "reason": "PROCESSING_RUNTIME_LIMIT_REACHED"}
    except OSError as exc:
        return None, {"status": "PARTIAL_BLOCKED", "reason": f"WORKER_START_FAILED: {exc}"}
    try:
        result = json.loads(child.stdout)
    except (ValueError, TypeError):
        result = {}
    if not isinstance(result, dict):
        result = {}
    return child.returncode, result


def inspect(root, research, baseline_sha):
    registry = root / acquisition.REGISTRY
    if not registry.exists():
        return [], None, []
    with read_database(registry, {}) as db:
        pipeline.require(
            db.execute("SELECT contract,baseline_sha256 FROM registry_binding").fetchall()
            == [(acquisition.planning.CONTRACT, baseline_sha)],
            "TASK99_REGISTRY_BINDING_MISMATCH",
        )
        order = db.execute("SELECT id,status FROM batch ORDER BY ordinal").fetchall()
    publications = Publications(research)
    ready, open_processing = [], []
    download = None
    for batch, status in order:
        if status not in acquisition.DONE:
            download = {"batch": batch, "status": status}
            continue
        path = root / "batches" / batch[:16] / "manifest.json"
        if not path.exists():
            open_processing.append({"batch": batch, "pending": None, "manifest_pending": True})
            continue
        source, jobs, manifest = bound_batch(root, batch)
        proof = publications.proof(source, jobs)
        if proof:
            ready.append((batch, manifest, source, jobs, *proof))
        else:
            state = work_state(research, source, jobs)
            open_processing.append(
                {
                    "batch": batch,
                    "pending": state["pending"],
                    "blocked_extractions": state["blocked_extractions"],
                    "no_structured_xbrl_filings": state["no_structured_xbrl_filings"],
                }
            )
    return open_processing, download, ready


def dry_run(root, research, source, excluded, baseline_sha):
    queue, download, ready = inspect(root, research, baseline_sha)
    result = {
        "status": "DRY_RUN",
        "network_requests": 0,
        "registry_written": False,
        **GATES,
        "open_processing_batches": queue,
        "current_download_batch": download,
        "last_processed_batch": ready[-1][0] if ready else None,
        "new_download_allowed": not queue and download is None,
    }
    if queue:
        return result | {"action": "RESUME_PROCESSING", "resume_batch": queue[0]["batch"]}
    return acquisition.dry_run(root, source, excluded, baseline_sha, next_batch=True) | result


def publish_acquisition(root, batch, excluded, baseline_sha):
    """Close the existing acquisition-report crash boundary without downloading again."""
    with (
        acquisition.stage_lock(root / ".acquisition.lock"),
        closing(acquisition.registry(root / acquisition.REGISTRY, excluded, baseline_sha)) as db,
    ):
        record = db.execute("SELECT plan,status FROM batch WHERE id=?", (batch,)).fetchone()
        plan = json.loads(record["plan"])
        pipeline.require(
            record["status"] in acquisition.DONE
            and acquisition.task9.sha(acquisition.plan_bytes(plan)) == batch
            and plan["contract"] == acquisition.planning.CONTRACT,
            "TASK1002_COMPLETED_DOWNLOAD_REQUIRED",
        )
        folder = root / "batches" / batch[:16]
        acquisition.task9.checked(folder / "plan.json", batch)
        pipeline.require(
            not acquisition.checkpoint_counts(db, batch).get("PENDING"),
            "TASK1002_ACQUISITION_CHECKPOINTS_PENDING",
        )
        return acquisition.report(db, folder, batch, plan, record["status"])


def finalize(
    root, batch, manifest, source, jobs, state, publication, *, exitcode=None, reason=None
):
    acquisition_status = manifest["status"]
    downloaded = acquisition_status in acquisition.DONE
    if publication:
        accounting_gaps = state["accounting_review_filings"] or any(
            r["processing"] == "RESEARCH_COMPLETE_WITH_GAPS" for r in state["filings"]
        )
        review = (
            acquisition_status == "COMPLETE_WITH_GAPS"
            or state["reviewed_extraction_gaps"]
            or state["no_structured_xbrl_filings"]
        )
        status = "COMPLETE_WITH_REVIEW_GAPS" if review or accounting_gaps else "COMPLETE"
        processing = (
            "PROCESSING_COMPLETE_WITH_ACCOUNTING_GAPS"
            if accounting_gaps
            else "PROCESSING_COMPLETE_WITH_REVIEW_GAPS"
            if review
            else "PROCESSING_COMPLETE"
        )
    elif not downloaded:
        status, processing = "PARTIAL_RESUMABLE", "PROCESSING_PENDING"
    elif reason == "PROCESSING_RUNTIME_LIMIT_REACHED" or (
        reason == "RESUME_PENDING_FILING_CHECKPOINTS" and exitcode == 3
    ):
        status, processing = "PARTIAL_RESUMABLE", "PROCESSING_IN_PROGRESS"
    elif reason and "STORAGE_RESERVE_REQUIRED" in reason:
        status, processing = "BLOCKED", "PROCESSING_BLOCKED_RESOURCES"
    elif state["runtime_blocked"] or reason == "LOCAL_ARELLE_RUNTIME_UNAVAILABLE":
        status, processing = "BLOCKED", "PROCESSING_BLOCKED_RUNTIME"
    elif state["blocked_extractions"]:
        status, processing = "BLOCKED", "PROCESSING_BLOCKED_DTS"
    else:
        status, processing = "BLOCKED", "PROCESSING_BLOCKED_WORKER"
    acquire_state = {
        "COMPLETE": "ACQUISITION_COMPLETE",
        "COMPLETE_WITH_GAPS": "ACQUISITION_COMPLETE_WITH_GAPS",
        "IN_PROGRESS": "ACQUISITION_IN_PROGRESS",
    }.get(acquisition_status, "ACQUISITION_BLOCKED")
    acquisitions = {
        job.filing["filing"]: job.binding.get("status")
        or job.binding.get("gap", {}).get("status", "METADATA_REVIEW")
        for job in jobs
    }
    if not downloaded:
        with read_database(root / acquisition.REGISTRY, {}) as db:
            acquisitions = dict(
                db.execute(
                    "SELECT cik||'/'||accession,status FROM filing "
                    "WHERE batch=? ORDER BY cik,accession",
                    (batch,),
                )
            )
    counts = {key: value for key, value in state.items() if key != "filings"}
    counts["verified_originals"] = sum(s in pipeline.ORIGINALS for s in acquisitions.values())
    counts["acquisition_review_cases"] = manifest.get("metadata_review_cases", 0) + sum(
        s.startswith("DEFERRED_") for s in acquisitions.values()
    )
    by_filing = {row["filing"]: row for row in state["filings"]}
    rows = [
        {"filing": ident, "acquisition": acq}
        | by_filing.get(ident, {"processing": "PROCESSING_PENDING"})
        for ident, acq in sorted(acquisitions.items())
    ]
    report = {
        "contract": CONTRACT,
        "batch": batch,
        "status": status,
        **GATES,
        "acquisition_status": acquire_state,
        "processing_status": processing,
        "acquisition_manifest": source.get("manifest"),
        "acquisition_manifest_sha256": source.get("manifest_sha256"),
        "worker_exitcode": exitcode,
        "reason": reason,
        "counts": counts,
        "resume_batch": None if status in FINAL else batch,
        "research_publication": publication,
        "extraction_sha256": pipeline.fingerprint(
            [
                (r["filing"], r.get("shard_sha256"), r.get("dts_sha256"), r.get("extractor"))
                for r in rows
            ]
        ),
    }
    directory = publish_report(root, report, rows, manifest)
    return report | {"ingestion_manifest": str(directory / "ingestion_manifest.json")}


def publish_report(root, report, rows, acquisition_status):
    from run_f01_task100 import csv_rows

    identity = pipeline.fingerprint([report, rows, acquisition_status])[:24]
    directory = acquisition.task9.filing.safe_directory(root / "ingestion")
    batch = acquisition.task9.filing.safe_directory(directory / report["batch"][:16])
    target = batch / identity
    if target.exists():
        _, doc = acquisition.task9.checked(target / "ingestion_manifest.json")
        pipeline.require(
            all(doc[k] == v for k, v in report.items())
            and all(
                Path(name).name == name and digest(target / name) == sha
                for name, sha in doc["files"].items()
            ),
            "TASK1002_INGESTION_REPORT_HASH_CHANGED",
        )
        return target
    with TemporaryDirectory(prefix=".ingestion-", dir=batch) as temp:
        stage = Path(temp) / "report"
        stage.mkdir()
        csv_rows(stage / "filing_stage_coverage.csv", rows, empty_columns=("filing", "processing"))
        for name, value in {
            "acquisition_status.json": acquisition_status,
            "processing_status.json": {
                "status": report["processing_status"],
                "counts": report["counts"],
                "worker_exitcode": report["worker_exitcode"],
                "reason": report["reason"],
            },
            "research_publication_binding.json": report["research_publication"]
            or {"status": "NOT_PUBLISHED"},
            "remaining_blockers.json": {
                "reason": report["reason"],
                "filings": [
                    r
                    for r in rows
                    if r["processing"] not in CHECKED | {NO_XBRL} and not r.get("review")
                ],
                "reviewed_dts": [r for r in rows if r.get("review")],
                "no_structured_xbrl": [r for r in rows if r["processing"] == NO_XBRL],
            },
        }.items():
            acquisition.task9.publish(stage / name, value)
        (stage / "final_report.md").write_text(
            f"# SEC Research-Ingestion\n\nBatch `{report['batch']}`\n\n"
            f"- Gesamtstatus `{report['status']}`\n"
            f"- Beschaffung `{report['acquisition_status']}`\n"
            f"- Verarbeitung `{report['processing_status']}`\n"
            f"- Verifizierte Originale {report['counts']['verified_originals']}\n"
            f"- Technisch extrahierte Filings {report['counts']['extracted']}\n"
            f"- Fachlich geprüfte Filings {report['counts']['accounting_checked']}\n"
            f"- Blockierte Extraktionen {report['counts']['blocked_extractions']}\n"
            "- Originalsets ohne strukturiertes XBRL "
            f"{report['counts']['no_structured_xbrl_filings']}\n",
            encoding="utf-8",
        )
        acquisition.task9.publish(
            stage / "ingestion_manifest.json",
            report
            | {
                "files": {p.name: digest(p) for p in sorted(stage.iterdir())},
            },
        )
        stage.rename(target)
    return target


def execute(
    root,
    research,
    source_manifest,
    excluded,
    baseline_sha,
    *,
    max_filings=25,
    minutes=120,
    review_dts=(),
    review_reason=None,
    worker=launch_worker,
    acquire=None,
):
    acquire = acquire or acquisition.execute
    acquisition.task9.filing.safe_directory(root)
    lock = root / ".ingestion.lock"
    if lock.exists():
        acquisition.task9.bulk.plain(lock)
    with acquisition.stage_lock(lock):
        queue, _, completed = inspect(root, research, baseline_sha)
        for batch, manifest, source, jobs, state, proof in completed:
            # A cumulative snapshot can prove several batches. Keep each initial receipt.
            reports = (root / "ingestion" / batch[:16]).glob("*/ingestion_manifest.json")
            if not any(
                (record := acquisition.task9.checked(path)[1]).get("status") in FINAL
                and record.get("acquisition_manifest_sha256") == source["manifest_sha256"]
                for path in sorted(reports)
            ):
                finalize(root, batch, manifest, source, jobs, state, proof, exitcode=0)
        if queue:
            batch = queue[0]["batch"]
            if queue[0].get("manifest_pending"):
                publish_acquisition(root, batch, excluded, baseline_sha)
        else:
            pipeline.require(not review_dts, "TASK1002_NO_OPEN_BATCH_FOR_DTS_REVIEW")
            result = acquire(root, source_manifest, excluded, baseline_sha, next_batch=True)
            batch = result.get("plan_sha256")
            if result["status"] == "NO_ELIGIBLE_ISSUERS":
                return result | {
                    "acquisition_status": "ACQUISITION_PENDING",
                    "processing_status": "PROCESSING_PENDING",
                }
            if result["status"] not in acquisition.DONE:
                return finalize(
                    root,
                    batch,
                    result,
                    {},
                    (),
                    summarize([], None),
                    None,
                    reason=result.get("pause_reason"),
                )
        source, jobs, manifest = bound_batch(root, batch)
        if worker is launch_worker:
            processing_lock = research / ".processing.lock"
            try:
                with acquisition.stage_lock(processing_lock):
                    repair_cache(
                        research,
                        limit=acquisition.task9.filing.SHARD_LIMIT,
                        apply=True,
                        only_accessions={job.filing["filing"].split("/")[-1] for job in jobs},
                    )
            except ValueError as exc:
                return finalize(
                    root, batch, manifest, source, jobs,
                    work_state(research, source, jobs), None,
                    exitcode=3, reason=str(exc),
                )
        code, result = worker(
            batch, source["manifest_sha256"], max_filings, minutes, review_dts, review_reason
        )
        pipeline.require(
            bound_batch(root, batch)[0] == source, "TASK1002_ACQUISITION_MUTATED_DURING_PROCESSING"
        )
        proof = None
        if code == 0 and result.get("scope") == f"TASK99:{batch}" and result.get("directory"):
            proof = Publications(research).proof(source, jobs, directory=result["directory"])
        state, publication = proof if proof else (work_state(research, source, jobs), None)
        reason = None if proof else result.get("reason") or "TASK1002_UNVERIFIED_WORKER_RESULT"
        return finalize(
            root, batch, manifest, source, jobs, state, publication, exitcode=code, reason=reason
        )
