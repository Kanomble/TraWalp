#!/usr/bin/env python3
"""Explicitly hand off a sealed Task 10.0.2.3 result to the native extraction cache."""

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import run_f01_task10023 as run

pipeline = run.pipeline
task9, require, fingerprint = run.task9, run.require, run.fingerprint


def insert_handoff(db, jobs, results, policy, validate, *, check_only=False):
    """Keep the original filing/qualification checkpoint untouched until normal resume."""
    imported, reused = [], []
    with db:
        db.execute("BEGIN" if check_only else "BEGIN IMMEDIATE")
        for data in results:
            ident = data["filing"]
            original, receipt = jobs[ident]
            row = db.execute(
                "SELECT policy,outcome,token,binding FROM filing WHERE id=? AND cohort=?",
                (ident, f"TASK99:{run.BATCH}"),
            ).fetchone()
            require(row is not None and row["policy"] == policy, "TASK10023_ACTIVE_POLICY_CHANGED")
            binding = json.loads(row["binding"])
            result = data["extraction"]
            require(
                data["original_sha256"] == fingerprint(receipt) == binding["original_sha256"]
                and result["identity"]
                == fingerprint([ident, data["original_sha256"], result["extractor"]]),
                "TASK10023_ACTIVE_ORIGINAL_BINDING_CHANGED",
            )
            previous = db.execute(
                "SELECT result FROM extraction WHERE id=?", (result["identity"],)
            ).fetchone()
            if previous and (known := json.loads(previous[0])).get("sha256"):
                require(known == result, "TASK10023_EXISTING_SUCCESSFUL_SHARD_PRESERVED")
                validate(data, original, receipt)
                require(
                    row["outcome"] == "DTS_BLOCKED"
                    and row["token"] == data["prior_checkpoint"]
                    or row["outcome"] in {"RESEARCH_QUALIFIED", "RESEARCH_COMPLETE_WITH_GAPS"}
                    and binding.get("sha256") == known["sha256"],
                    "TASK10023_ACTIVE_CHECKPOINT_CHANGED",
                )
                reused.append(ident)
                continue
            require(
                row["outcome"] == "DTS_BLOCKED"
                and row["token"] == data["prior_checkpoint"]
                and previous
                and not binding.get("sha256")
                and known["reason"] == "LOCAL_DTS_INCOMPLETE"
                and known["dts_sha256"] == binding["dts_sha256"],
                "TASK10023_ACTIVE_CHECKPOINT_CHANGED",
            )
            validate(data, original, receipt)
            closure = run.diagnosis.pinned(Path(result["dts_path"]), result["dts_sha256"])
            if not check_only:
                db.execute(
                    "UPDATE extraction SET cache_key=?,result=? WHERE id=?",
                    (
                        fingerprint([result["identity"], fingerprint(closure)]),
                        pipeline.json_text(result),
                        result["identity"],
                    ),
                )
            imported.append(ident)
    action = "eligible_extraction_cache_ids" if check_only else "imported_extraction_cache_ids"
    return {action: imported, "reused_extraction_cache_ids": reused}


def activate(
    path, sha, *, work=pipeline.OUTPUT, acquisition=pipeline.acquisition.OUTPUT, check_only=False
):
    manifest = run.sealed_manifest(path, sha)
    require(
        manifest["contract"] == run.CONTRACT
        and manifest["batch"] == run.BATCH
        and manifest["status"] == run.COMPLETE
        and manifest["restored"] == 14
        and manifest["activation_performed"] is False
        and all(manifest[key] is False for key in run.diagnosis.GATES),
        "TASK10023_COMPLETE_RESEARCH_ONLY_RECOVERY_REQUIRED",
    )
    bound = manifest["binding"]
    cases, _, rows, receipts, blocks, sealed_root, previous = run.load_inputs(
        Path(bound["diagnosis"]), bound["diagnosis_sha256"]
    )
    results = run.diagnosis.pinned(
        path.with_name("extraction_results.json"), manifest["files"]["extraction_results.json"]
    )
    require(
        len(results) == 14
        and {item["filing"] for item in results} == cases.keys()
        and all(item["status"] == "EXTRACTION_COMPLETE" for item in results),
        "TASK10023_HANDOFF_SCOPE_CHANGED",
    )
    lineage = Path(bound["lineage"])
    require(lineage.parent == path.parent.parent, "TASK10023_HANDOFF_LINEAGE_OUTSIDE_PUBLICATION")
    work_path = work / "work.sqlite3"
    jobs = {
        ident: (rows[pair], receipts[pair]["evidence"])
        for ident in cases
        for pair in [tuple(ident.split("/"))]
    }
    with run.idle_worker(acquisition, work):
        require(
            previous == bound["policy"] == fingerprint(pipeline.fingerprints()),
            "TASK10023_ACCOUNTING_POLICY_DRIFT",
        )
        extractor = pipeline.LocalExtraction(lineage / "shards")
        require(extractor.code == bound["worker"], "TASK10023_WORKER_DRIFT")
        resolver = run.recovery.Resolver(lineage / "taxonomy")
        sealed = run.recovery.Resolver(sealed_root / "taxonomy")
        task9.bulk.plain(work_path)
        require(
            not any(
                work_path.with_name(work_path.name + suffix).exists()
                for suffix in ("-wal", "-journal", "-shm")
            ),
            "TASK10023_UNCHECKPOINTED_WORK_DATABASE",
        )

        def verify(data, row, receipt):
            ident = data["filing"]
            require(
                data["prior_checkpoint"] == blocks[ident]["checkpoint"]
                and data["extraction"]["extractor"] == extractor.code
                and run.diagnosis.original_inventory(row, receipts[tuple(ident.split("/"))])[0]
                == receipt,
                "TASK10023_HANDOFF_SOURCE_CHANGED",
            )
            closure_path, _, _ = run.diagnosis.bound_closure(work, blocks[ident], receipt)
            historical = run.closure_for(closure_path, row, receipt, sealed)
            require(
                fingerprint(historical) == cases[ident]["proposed_closure_sha256"],
                "TASK10023_DIAGNOSED_CLOSURE_CHANGED",
            )
            expected = run.graph(historical)
            actual = run.graph(run.closure_for(closure_path, row, receipt, resolver))
            require(actual == expected, "TASK10023_HANDOFF_GRAPH_CHANGED")
            scoped = run.VerifiedResolver(resolver, expected)
            checks = run.quality(
                extractor,
                data["extraction"],
                pipeline.Job({"filing": ident}, {"receipt": receipt}, original=row),
                scoped,
                extractor.root,
            )
            require(
                checks == data["quality"]
                and checks["dts_graph_sha256"] == data["dts_graph_sha256"],
                "TASK10023_RECORDED_QUALITY_CHANGED",
            )

        connection = (
            run.read_database(work_path, {})
            if check_only
            else closing(sqlite3.connect(work_path.as_uri() + "?mode=rw", uri=True))
        )
        with connection as db:
            db.row_factory = sqlite3.Row
            result = insert_handoff(db, jobs, results, previous, verify, check_only=check_only)
    return {
        "status": "EXTRACTION_CACHE_HANDOFF_READY" if check_only else "EXTRACTION_CACHE_ACTIVATED",
        "batch": run.BATCH,
        "review_required": True,
        "policy": previous,
        "recovery_manifest_sha256": sha,
        "activator_sha256": run.digest(Path(__file__)),
        **result,
        **run.diagnosis.GATES,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--activate-manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--check-only", action="store_true", help="verify the handoff read-only")
    args = parser.parse_args(argv)
    sys.addaudithook(run.offline_guard)
    try:
        result = activate(
            args.activate_manifest.absolute(), args.manifest_sha256, check_only=args.check_only
        )
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "PARTIAL_BLOCKED", "reason": str(exc)}
    print(pipeline.json_text(result))
    return 3 if result["status"] == "PARTIAL_BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
