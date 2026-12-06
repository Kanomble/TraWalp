#!/usr/bin/env python3
"""Check or record the absence of structured XBRL for selected SEC originals offline."""

import argparse
import json
import re
import sqlite3
from contextlib import closing

import f01_task1001_pipeline as pipeline
from f01_task1002_ingestion import bound_batch
from f01_task1002_no_xbrl import CONTRACT, STATUS, html_only, prior_binding, valid_binding
from f01_task1002_state import batch_state
from run_f01_task1001 import entry
from run_f01_task10022 import bound_closure, original_inventory
from run_f01_task10023 import idle_worker


def inspect_original(root, row, job):
    receipt, docs, _, index_sha, listed = original_inventory(
        job.original,
        {"status": job.binding["status"], "evidence": job.binding["receipt"]},
    )
    folder, closure, _ = bound_closure(root, row, receipt)
    seeds = set()
    for path in (folder, *sorted(folder.glob("dts-*"))):
        hints, actual = pipeline.task9.taxonomy_seeds(path, job.original, receipt)
        seeds.update(hints)
        seeds.update(actual)
    pipeline.require(not closure, "DTS26_EXPECTED_EMPTY_BOUND_CLOSURE")
    return {"documents": docs, "index_sha256": index_sha, "listed": listed}, seeds


def evaluate(db, root, source, jobs, args):
    """Evaluate one explicit selection inside the caller's SQLite transaction."""
    cohort = f"TASK99:{source['plan_sha256']}"
    policy = pipeline.fingerprint(pipeline.fingerprints())
    saved = db.execute("SELECT source FROM cohort WHERE id=?", (cohort,)).fetchone()
    pipeline.require(saved and json.loads(saved[0]) == source, "DTS26_BATCH_SOURCE_CHANGED")
    state = batch_state(db, cohort, policy, jobs)
    pipeline.require(
        state["checkpoint_sha256"] == args.expect_checkpoint, "DTS26_BATCH_CHECKPOINT_CHANGED"
    )
    rows = {row["filing"]: row for row in state["filings"]}
    by_id = {job.filing["filing"]: job for job in jobs}
    selection = sorted(set(args.filing))
    pipeline.require(selection and set(selection) <= rows.keys(), "DTS26_UNKNOWN_FILING")
    changes = {}
    stale_extractions = []
    results = {}
    for ident in selection:
        row, job = rows[ident], by_id[ident]
        terminal = row["processing"] == STATUS
        pipeline.require(
            job.original is not None
            and job.processing is None
            and not row["shard_sha256"]
            and not row["missing_uris"]
            and not row["review"]
            and (
                terminal
                or (row["processing"], row["reason"]) == ("DTS_BLOCKED", "LOCAL_DTS_INCOMPLETE")
            )
            and (terminal or not args.reopen),
            f"DTS26_NOT_AN_EMPTY_DTS_CHECKPOINT: {ident}",
        )
        metadata, saved_source, saved_binding = map(
            json.loads,
            db.execute(
                "SELECT metadata,source,binding FROM filing WHERE id=?", (ident,)
            ).fetchone(),
        )
        pipeline.require(
            metadata == job.filing
            and saved_source == job.binding
            and all(saved_binding.get(key) == value for key, value in job.binding.items())
            and row["checkpoint"] == pipeline.fingerprint([policy, metadata, saved_binding])
            and not db.execute(
                "SELECT 1 FROM observation WHERE filing=? UNION ALL "
                "SELECT 1 FROM inventory WHERE filing=? LIMIT 1",
                (ident, ident),
            ).fetchone(),
            f"DTS26_FILING_BINDING_CHANGED_OR_HAS_FACTS: {ident}",
        )
        evidence, seeds = inspect_original(root, row, job)
        if args.reopen:
            pipeline.require(
                seeds
                or any(
                    doc["type"] in {"INLINE_XBRL_MARKUP", "XBRL_INSTANCE"} or doc["schema_refs"]
                    for doc in evidence["documents"]
                ),
                f"DTS26_REOPEN_REQUIRES_STRUCTURED_EVIDENCE: {ident}",
            )
            outcome, binding = "DTS_BLOCKED", prior_binding(saved_binding)
            identity = pipeline.fingerprint(
                [ident, binding["original_sha256"], binding["extractor"]]
            )
            cached = db.execute("SELECT result FROM extraction WHERE id=?", (identity,)).fetchone()
            if cached and not (result := json.loads(cached[0])).get("sha256"):
                pipeline.require(
                    result["dts_sha256"] == binding["dts_sha256"]
                    and result["reason"] == "LOCAL_DTS_INCOMPLETE"
                    and result["gaps"] == [],
                    f"DTS26_EXTRACTION_CACHE_CHANGED: {ident}",
                )
                stale_extractions.append((identity,))
        else:
            pipeline.require(not seeds and html_only(evidence), f"DTS26_XBRL_NOT_EXCLUDED: {ident}")
            prior = prior_binding(saved_binding)
            outcome = STATUS
            binding = prior | {
                "reason": STATUS,
                "no_structured_xbrl": evidence
                | {
                    "contract": CONTRACT,
                    "prior_checkpoint": pipeline.fingerprint([policy, metadata, prior]),
                },
            }
        token = pipeline.fingerprint([policy, metadata, binding])
        if outcome == STATUS:
            pipeline.require(
                valid_binding(binding, policy, metadata, token), "DTS26_INVALID_EVIDENCE"
            )
        if token != row["checkpoint"]:
            changes[ident] = (outcome, token, pipeline.json_text(binding), ident)
        results[ident] = {"outcome": outcome, "checkpoint": token, "evidence": evidence}

    if args.apply:
        db.executemany("DELETE FROM extraction WHERE id=?", stale_extractions)
        db.executemany("UPDATE filing SET outcome=?,token=?,binding=? WHERE id=?", changes.values())
    return {
        "status": "DTS26_APPLIED" if args.apply else "DTS26_CHECK_PASSED",
        "batch": source["plan_sha256"],
        "acquisition_manifest_sha256": source["manifest_sha256"],
        "policy": policy,
        "before_checkpoint": state["checkpoint_sha256"],
        "projected_checkpoint": pipeline.fingerprint(
            [(ident, results.get(ident, row)["checkpoint"]) for ident, row in rows.items()]
        ),
        "checked": len(results),
        "changed" if args.apply else "would_change": len(changes),
        "filings": results,
    }


def run(args, *, root=pipeline.OUTPUT, acquisition_root=pipeline.acquisition.OUTPUT):
    path = root / "work.sqlite3"
    with idle_worker(acquisition_root, root):
        source, jobs, _ = bound_batch(acquisition_root, args.batch)
        pipeline.require(
            source["manifest_sha256"] == args.expect_acquisition_sha, "DTS26_ACQUISITION_CHANGED"
        )
        pipeline.task9.bulk.plain(path)
        pipeline.require(
            not any(
                path.with_name(path.name + suffix).exists()
                for suffix in ("-journal", "-wal", "-shm")
            ),
            "DTS26_UNCHECKPOINTED_DATABASE",
        )
        mode = "rw" if args.apply else "ro"
        with closing(sqlite3.connect(path.as_uri() + f"?mode={mode}", uri=True)) as db, db:
            if not args.apply:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if args.apply else "BEGIN")
            return evaluate(db, root, source, jobs, args)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--expect-acquisition-sha", required=True)
    parser.add_argument("--expect-checkpoint", required=True)
    parser.add_argument("--filing", action="append", required=True, metavar="CIK/ACCESSION")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--reopen", action="store_true", help="require positive structured evidence"
    )
    args = parser.parse_args(argv)
    if not all(
        re.fullmatch(r"[a-f0-9]{64}", value)
        for value in (args.batch, args.expect_acquisition_sha, args.expect_checkpoint)
    ):
        parser.error("--batch and both expected digests must be full lowercase SHA-256 values")
    return entry(run, args)


if __name__ == "__main__":
    raise SystemExit(main())
