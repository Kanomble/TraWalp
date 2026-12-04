#!/usr/bin/env python3
"""Audit archived Arelle observations or publish the offline SEC research expansion."""

import argparse
import sqlite3
import sys
from contextlib import closing

import f01_task1001_pipeline as pipeline
import f01_task1001_reports as reports
from run_f01_task982 import offline_guard


def bounded_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least one")
    return number


def work_limits(parser):
    parser.add_argument("--max-filings", type=bounded_int)
    parser.add_argument("--max-runtime-minutes", type=bounded_int)


def run_jobs(args, source, jobs, *, root, name, audit=False, batch=False):
    pipeline.require(jobs, "TASK1001_NO_BOUND_FILINGS")
    root = pipeline.task9.filing.safe_directory(root)
    code = pipeline.fingerprints()
    policy = pipeline.fingerprint(code)
    work_path = root / "work.sqlite3"
    if work_path.exists():
        pipeline.task9.bulk.plain(work_path)
    with (
        pipeline.task9.stage_lock(root / ".processing.lock"),
        closing(pipeline.open_work(work_path)) as db,
    ):
        cohorts = None
        if batch and getattr(args, "review_dts", None):
            from f01_task1002_state import record_review

            record_review(db, name, policy, args.review_dts, args.review_reason)
        updated, reused = pipeline.process(
            db,
            root,
            name,
            source,
            jobs,
            policy,
            max_filings=args.max_filings,
            max_minutes=args.max_runtime_minutes,
        )
        if batch:
            from f01_task1002_state import batch_state, publication_scope

            state = batch_state(db, name, policy, jobs)
            if state["pending"] or state["blocked_extractions"]:
                return {
                    "status": "PARTIAL_BLOCKED",
                    "reason": "RESUME_PENDING_FILING_CHECKPOINTS"
                    if state["pending"]
                    else "BATCH_EXTRACTIONS_BLOCKED",
                    "updated": updated,
                    "reused": reused,
                    "scope": name,
                    "checkpoint_sha256": state["checkpoint_sha256"],
                }
            cohorts = publication_scope(db, name, policy)
        result = reports.publish(root, db, policy, code, audit=audit, cohorts=cohorts)
    return result | {"updated": updated, "reused": reused, "scope": name}


def run(args, *, root=pipeline.OUTPUT):
    source, jobs = pipeline.historical(args.filing)
    audit = not args.build
    if audit:
        root = pipeline.task9.filing.safe_directory(root)
        audits = pipeline.task9.filing.safe_directory(root / "audits")
        identifier = pipeline.fingerprint([job.filing["filing"] for job in jobs])[:16]
        root = audits / identifier
    return run_jobs(args, source, jobs, root=root, name="HISTORICAL_TASK971", audit=audit)


def entry(run_operation, args):
    sys.addaudithook(offline_guard)
    try:
        result = run_operation(args)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "PARTIAL_BLOCKED", "reason": str(exc)}
    print(pipeline.json_text(result))
    return 3 if result["status"] == "PARTIAL_BLOCKED" else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--audit", action="store_true", help="separate archived-shard audit")
    operation.add_argument("--build", action="store_true", help="publish the historical expansion")
    parser.add_argument(
        "--filing",
        action="append",
        default=[],
        metavar="CIK/ACCESSION",
        help="restrict a read-only source audit to these filing identities",
    )
    work_limits(parser)
    args = parser.parse_args(argv)
    if args.filing and not args.audit:
        parser.error("--filing requires --audit")
    return entry(run, args)


if __name__ == "__main__":
    raise SystemExit(main())
