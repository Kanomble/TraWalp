#!/usr/bin/env python3
"""Plan or ingest the next TraWalp historical SEC cohort."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import ExitStack, closing
from pathlib import Path
from zipfile import BadZipFile

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task99_plan as planning  # noqa: E402
import run_f01_historical_50_manual as task9  # noqa: E402
from f01_task96_contract import ARTIFACTS, JOBS  # noqa: E402
from f01_task96_evidence import checked_original  # noqa: E402
from f01_task96_network import download_sec_filing, verify_sec_listing  # noqa: E402

from trading_system.config import load_settings  # noqa: E402
from trading_system.data.sec_sync_persistence import stage_lock  # noqa: E402

OUTPUT = ARTIFACTS / "f01-task99-sec-expansion-v1"
REGISTRY = "company_registry.sqlite3"
OLD_CACHES = (
    ARTIFACTS / "f01-task97-historical-sec-backfill-v1",
    ARTIFACTS / "f01-task971-recovery-v1",
)
GATES = dict.fromkeys(
    ("canonical_import_authorized", "trading_universe_qualified", "pit_trading_authorized"), False
)
SCHEMA = """
CREATE TABLE registry_binding (contract TEXT NOT NULL, baseline_sha256 TEXT NOT NULL);
CREATE TABLE batch (
    id TEXT NOT NULL UNIQUE, ordinal INTEGER PRIMARY KEY, plan TEXT NOT NULL,
    status TEXT NOT NULL, pause_reason TEXT
);
CREATE TABLE issuer (
    cik TEXT PRIMARY KEY, label TEXT NOT NULL, name TEXT,
    batch TEXT REFERENCES batch(id), scope TEXT NOT NULL, metadata_review INTEGER
) WITHOUT ROWID;
CREATE TABLE filing (
    cik TEXT NOT NULL REFERENCES issuer, accession TEXT NOT NULL, batch TEXT NOT NULL
        REFERENCES batch(id), status TEXT NOT NULL, evidence TEXT,
    PRIMARY KEY (cik, accession)
) WITHOUT ROWID;
CREATE INDEX filing_queue ON filing(batch,status,cik,accession);
CREATE VIEW company_registry AS
SELECT i.cik,i.label,i.name,i.batch,i.scope,i.metadata_review,
       count(f.accession) AS planned_filings,
       sum(CASE WHEN f.status IN ('ORIGINAL_VERIFIED','REUSED_LOCAL_SOURCE_RECEIPTS')
                THEN 1 ELSE 0 END) AS verified_filings,
       sum(CASE WHEN f.status GLOB 'DEFERRED_*' THEN 1 ELSE 0 END) AS deferred_filings,
       CASE
           WHEN i.scope='BASELINE' THEN 'BASELINE_REGISTERED'
           WHEN sum(CASE WHEN f.status='PENDING' THEN 1 ELSE 0 END)>0 THEN b.status
           WHEN i.metadata_review>0 OR max(f.status GLOB 'DEFERRED_*') THEN 'COMPLETE_WITH_GAPS'
           ELSE 'COMPLETE'
       END AS status
FROM issuer i LEFT JOIN filing f USING(cik) LEFT JOIN batch b ON b.id=i.batch
GROUP BY i.cik;
"""
DONE = {"COMPLETE", "COMPLETE_WITH_GAPS"}
MISSING = {
    "SEC_HTTP_404",
    "SEC_HTTP_410",
    "SEC_HTTP_500",
    "SEC_HTTP_502",
    "SEC_HTTP_503",
    "SEC_HTTP_504",
}
PAUSE = (
    "SEC_HTTP_401",
    "SEC_HTTP_403",
    "SEC_HTTP_429",
    "SEC_RATE_LIMIT",
    "SEC_RETRY_AFTER",
    "SEC_LIMITER",
    "SEC_TRANSPORT_FAILED",
    "SEC_USER_AGENT",
    "SEC user agent",
    "FILING_CACHE_SPACE_REQUIRED",
)


def plan_bytes(value):
    return task9.d6.json_bytes(value)


def registry(path, excluded, baseline_sha, *, write=False):
    existing = task9.bulk.exists(path)
    if existing:
        task9.bulk.plain(path)
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = path.with_name(path.name + suffix)
        if task9.bulk.exists(sidecar):
            task9.bulk.plain(sidecar)
    db = sqlite3.connect(path if write else path.as_uri() + "?mode=ro", uri=not write)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if write and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
            with db:
                # Initialize schema and baseline in one durable transaction.
                db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
                db.execute(
                    "INSERT INTO registry_binding VALUES (?,?)", (planning.CONTRACT, baseline_sha)
                )
                db.executemany(
                    "INSERT INTO issuer VALUES (?,?,NULL,NULL,'BASELINE',NULL)",
                    sorted(excluded.items()),
                )
        binding = db.execute("SELECT * FROM registry_binding").fetchall()
        task9.require(
            [tuple(row) for row in binding] == [(planning.CONTRACT, baseline_sha)],
            "TASK99_REGISTRY_BINDING_MISMATCH",
        )
        return db
    except BaseException:
        db.close()
        raise


def latest(db, *, next_batch):
    record = db.execute("SELECT * FROM batch ORDER BY ordinal DESC LIMIT 1").fetchone()
    if record is None or next_batch and record["status"] in DONE:
        return None
    plan = json.loads(record["plan"])
    task9.require(
        task9.sha(plan_bytes(plan)) == record["id"] and plan["contract"] == planning.CONTRACT,
        "TASK99_STORED_PLAN_HASH_MISMATCH",
    )
    return record, plan


def insert_plan(db, plan):
    raw = plan_bytes(plan)
    batch_id = task9.sha(raw)
    with db:
        db.execute(
            "INSERT INTO batch(id,plan,status) VALUES (?,?,'IN_PROGRESS')",
            (batch_id, raw.decode("utf-8")),
        )
        for issuer in plan["issuers"]:
            cik = issuer["cik"]
            db.execute(
                "INSERT INTO issuer VALUES (?,?,?,?,'RESEARCH_ACQUISITION',?)",
                (
                    cik,
                    issuer["label"],
                    issuer["name"],
                    batch_id,
                    len(issuer["metadata_review"]) + issuer["malformed_records"],
                ),
            )
            db.executemany(
                "INSERT INTO filing VALUES (?,?,?,'PENDING',NULL)",
                ((cik, row["accession"], batch_id) for row in issuer["filings"]),
            )
    return batch_id


def docket(plan):
    return {(r["cik"], r["accession"]): r for i in plan["issuers"] for r in i["filings"]}


def summary(plan, status, *, counts=None):
    sizes = Counter(row["form"] for row in docket(plan).values())
    return {
        "contract": planning.CONTRACT,
        "status": status,
        "plan_sha256": task9.sha(plan_bytes(plan)),
        **GATES,
        "source": plan["source"],
        "period_start": plan["period_start"],
        "selection_policy": plan["selection_policy"],
        "requested_issuers": plan["requested"],
        "selected_issuers": len(plan["issuers"]),
        "original_filing_targets": sum(sizes.values()),
        "targets_by_form": dict(sorted(sizes.items())),
        "metadata_review_cases": sum(len(issuer["metadata_review"]) for issuer in plan["issuers"]),
        "issuers": [
            {
                "cik": i["cik"],
                "label": i["label"],
                "name": i["name"],
                "filings": len(i["filings"]),
                "metadata_review": len(i["metadata_review"]),
            }
            for i in plan["issuers"]
        ],
        "diagnostics": plan["diagnostics"],
        "filing_checkpoint_counts": counts or {},
    }


def dry_run(root, manifest, excluded, baseline_sha, *, next_batch=False):
    path = root / REGISTRY
    registered, stored = set(excluded), None
    counts = None
    if task9.bulk.exists(path):
        task9.bulk.directory(path.parent)
        with closing(registry(path, excluded, baseline_sha)) as db:
            stored = latest(db, next_batch=next_batch)
            registered = {row["cik"] for row in db.execute("SELECT cik FROM issuer")}
            if stored is not None:
                counts = checkpoint_counts(db, stored[0]["id"])
    plan = (
        stored[1] if stored is not None else planning.build_plan(manifest, registered, baseline_sha)
    )
    return summary(plan, "DRY_RUN", counts=counts) | {
        "network_requests": 0,
        "registry_written": False,
        "action": "REUSE_CHECKPOINT" if stored is not None else "PLAN_NEW_COHORT",
        "checkpoint_status": stored[0]["status"] if stored is not None else None,
    }


def checkpoint_counts(db, batch_id):
    return dict(
        db.execute(
            "SELECT status,count(*) FROM filing WHERE batch=? GROUP BY status", (batch_id,)
        ).fetchall()
    )


def live_sec():
    return task9.network(load_settings().require_sec_user_agent())


class LazySec:
    """Keep local reuse and completed resumes entirely off the SEC transport."""

    def __init__(self, stack, factory):
        self.stack, self.factory, self.client = stack, factory, None

    def open_url(self, url, method, **headers):
        if self.client is None:
            self.client = self.stack.enter_context(self.factory())
        return self.client.open_url(url, method, **headers)


def existing_roots():
    return tuple(
        dict.fromkeys(
            (
                task9.filing.ROOT,
                *sorted(JOBS.glob("*/originals")),
                *sorted(task9.ARTIFACTS.glob("f01-task9-*/originals")),
                *(
                    path
                    for root in OLD_CACHES
                    for path in (root / "originals", *root.glob("*/originals"))
                ),
            )
        )
    )


def reuse_local(row, candidates):
    valid, problems = [], []
    for issuer_dir in candidates:
        folder = issuer_dir / row["accession"]
        if not task9.bulk.exists(folder):
            continue
        try:
            task9.bulk.directory(folder)
            raw, _ = task9.filing.cache_read(folder / "index.json", row, "index.json")
            listing = json.loads(raw)
            verify_sec_listing(listing, row)
            names = [
                "index.json",
                *dict.fromkeys(
                    task9.filing.documents(row, listing) + task9.filing.taxonomy_files(listing)
                ),
            ]
            task9.require(len(names) <= task9.DOCUMENTS_PER_FILING, "SEC_DOCUMENT_COUNT_LIMIT")
            metadata = [task9.checked(folder / name / "source.json")[1] for name in names]
            valid.append(checked_original(folder, row, metadata))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            problems.append({"directory": str(folder), "reason": str(exc)})
    if valid:
        signatures = {
            tuple(sorted((d["filename"], d["sha256"]) for d in result["documents"]))
            for result in valid
        }
        if len(signatures) == 1:
            return "REUSED_LOCAL_SOURCE_RECEIPTS", valid[0]
        problems.append({"reason": "CONFLICTING_LOCAL_ORIGINAL_SETS"})
    if problems:
        return "DEFERRED_LOCAL_REVIEW", {"issues": problems}
    return None


def acquire(row, client, originals, candidates):
    reused = reuse_local(row, candidates)
    if reused is not None:
        return reused
    try:
        evidence = download_sec_filing(client, originals, row)
    except (ValueError, KeyError, TypeError) as exc:
        msg = str(exc)
        if any(s in msg for s in PAUSE):
            raise
        code = msg.partition(":")[0]
        return (
            "DEFERRED_SOURCE_UNAVAILABLE" if code in MISSING else "DEFERRED_LOCAL_REVIEW",
            {"reason": msg},
        )
    return "ORIGINAL_VERIFIED", evidence


def run_queue(db, batch_id, plan, originals, *, factory, cache_roots):
    scope = docket(plan)
    queue = db.execute(
        "SELECT cik,accession,status FROM filing WHERE batch=? ORDER BY cik,accession",
        (batch_id,),
    ).fetchall()
    task9.require({(r[0], r[1]) for r in queue} == scope.keys(), "TASK99_CHECKPOINT_SCOPE_CHANGED")
    pending = [(r[0], r[1]) for r in queue if r[2] == "PENDING"]
    roots_by_cik = {
        cik: [root / cik for root in cache_roots if task9.bulk.exists(root / cik)]
        for cik in {p[0] for p in pending}
    }
    with ExitStack() as stack:
        client = LazySec(stack, factory)
        recent_server_failures = 0
        for processed, pair in enumerate(pending, 1):
            try:
                state, evidence = acquire(scope[pair], client, originals, roots_by_cik[pair[0]])
            except (OSError, ValueError, RuntimeError) as exc:
                return "PARTIAL_BLOCKED", str(exc)
            with db:
                db.execute(
                    "UPDATE filing SET status=?,evidence=? WHERE cik=? AND accession=?",
                    (state, plan_bytes(evidence).decode("utf-8"), *pair),
                )
            reason = evidence.get("reason", "")
            if state == "DEFERRED_SOURCE_UNAVAILABLE" and reason.startswith("SEC_HTTP_5"):
                recent_server_failures += 1
                if recent_server_failures == 3 and processed < len(pending):
                    return "PARTIAL_BLOCKED", "THREE_CONSECUTIVE_SEC_SERVER_FAILURES"
            else:
                recent_server_failures = 0
    statuses = checkpoint_counts(db, batch_id)
    gaps = any(s.startswith("DEFERRED") for s in statuses)
    gaps |= any(i["metadata_review"] or i["malformed_records"] for i in plan["issuers"])
    return ("COMPLETE_WITH_GAPS" if gaps else "COMPLETE"), None


def report(db, batch_dir, batch_id, plan, status):
    manifest_path = batch_dir / "manifest.json"
    if task9.bulk.exists(manifest_path):
        result = task9.checked(manifest_path)[1]
        task9.require(
            result["plan_sha256"] == batch_id
            and result["status"] == status
            and all(result[name] is False for name in GATES),
            "TASK99_REPORT_BINDING_CHANGED",
        )
        for name in ("plan.json", "filing_results.json", "filing_document_roles.json"):
            if name == "filing_document_roles.json" and name not in result["files"]:
                continue  # Earlier publications did not contain a role report.
            task9.checked(batch_dir / name, result["files"][name])
        return result
    rows = db.execute(
        "SELECT cik,accession,status,evidence FROM filing WHERE batch=? ORDER BY cik,accession",
        (batch_id,),
    )
    filings = [
        {"cik": cik, "accession": accession, "status": state, "evidence": json.loads(proof)}
        for cik, accession, state, proof in rows
    ]
    rows_by_accession = docket(plan)
    document_roles = {
        f"{item['cik']}/{item['accession']}": [
            {
                "filename": document["filename"],
                "sha256": document["sha256"],
                "role": task9.filing.document_role(
                    rows_by_accession[(item["cik"], item["accession"])].get("primary"),
                    document["filename"],
                ),
            }
            for document in item["evidence"]["documents"]
        ]
        for item in filings
        if item["status"] in {"ORIGINAL_VERIFIED", "REUSED_LOCAL_SOURCE_RECEIPTS"}
    }
    result = summary(plan, status, counts=checkpoint_counts(db, batch_id)) | {
        "files": {
            "plan.json": batch_id,
            "filing_results.json": task9.publish(batch_dir / "filing_results.json", filings),
            "filing_document_roles.json": task9.publish(
                batch_dir / "filing_document_roles.json", document_roles
            ),
        },
        "directory": str(batch_dir),
        "company_registry": [
            dict(row)
            for row in db.execute(
                "SELECT * FROM company_registry WHERE batch=? ORDER BY cik", (batch_id,)
            )
        ],
    }
    task9.publish(manifest_path, result)
    return result


def execute(
    root, manifest, excluded, baseline_sha, *, next_batch=False, factory=live_sec, cache_roots=None
):
    task9.filing.safe_directory(root)
    lock = root / ".acquisition.lock"
    if task9.bulk.exists(lock):
        task9.bulk.plain(lock)
    with (
        stage_lock(lock),
        closing(registry(root / REGISTRY, excluded, baseline_sha, write=True)) as db,
    ):
        stored = latest(db, next_batch=next_batch)
        if stored is None:
            registered = {r[0] for r in db.execute("SELECT cik FROM issuer")}
            plan = planning.build_plan(manifest, registered, baseline_sha)
            if not plan["issuers"]:
                return summary(plan, "NO_ELIGIBLE_ISSUERS")
            batch_id = insert_plan(db, plan)
            status = "IN_PROGRESS"
        else:
            record, plan = stored
            batch_id, status = record["id"], record["status"]
        batches = task9.filing.safe_directory(root / "batches")
        batch_dir = task9.filing.safe_directory(batches / batch_id[:16])
        task9.require(
            task9.publish(batch_dir / "plan.json", plan) == batch_id,
            "TASK99_PLAN_PUBLICATION_MISMATCH",
        )
        if status in DONE:
            return report(db, batch_dir, batch_id, plan, status) | {"resumed_completed": True}
        originals = task9.filing.safe_directory(root / "originals")
        status, pause_reason = run_queue(
            db,
            batch_id,
            plan,
            originals,
            factory=factory,
            cache_roots=existing_roots() if cache_roots is None else cache_roots,
        )
        with db:
            db.execute(
                "UPDATE batch SET status=?,pause_reason=? WHERE id=?",
                (status, pause_reason, batch_id),
            )
        if status not in DONE:
            return summary(plan, status, counts=checkpoint_counts(db, batch_id)) | {
                "pause_reason": pause_reason,
                "directory": str(batch_dir),
            }
        return report(db, batch_dir, batch_id, plan, status)


def offline(event, args):
    if event.startswith("socket.") or event in ("urllib.Request", "subprocess.Popen"):
        raise RuntimeError(f"TASK99_DRY_RUN_OFFLINE: {event}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run", action="store_true", help="offline plan without writes (default)"
    )
    mode.add_argument("--execute", action="store_true", help="manually authorize SEC originals")
    mode.add_argument(
        "--recover-transient",
        metavar="BATCH",
        help="authorize bounded SEC 500/502/503/504 recovery on an existing unpublished batch",
    )
    mode.add_argument(
        "--diagnose-404",
        metavar="BATCH",
        help="read-only 404 diagnosis for an existing batch",
    )
    parser.add_argument(
        "--next-batch",
        action="store_true",
        help="advance after the preceding cohort has reached a terminal status",
    )
    parser.add_argument(
        "--source-manifest",
        type=Path,
        default=planning.SOURCE,
        help="published local SEC Bulk manifest for new batches",
    )
    from f01_task1001_pipeline import OUTPUT as research_output
    from f01_task1002_ingestion import dry_run as draft_ingestion
    from f01_task1002_ingestion import execute as ingest
    from run_f01_task1001 import bounded_int

    parser.add_argument("--processing-max-filings", type=bounded_int, default=25)
    parser.add_argument("--processing-max-runtime-minutes", type=bounded_int, default=120)
    parser.add_argument("--review-dts", action="append", default=[], metavar="CIK/ACCESSION")
    parser.add_argument("--review-reason", help="evidence for the explicitly deferred DTS filings")
    args = parser.parse_args(argv)
    if args.next_batch and (args.recover_transient or args.diagnose_404):
        parser.error(
            "Recovery and 404 diagnosis require an existing batch and exclude --next-batch"
        )
    if bool(args.review_dts) != bool((args.review_reason or "").strip()):
        parser.error("--review-dts and a non-empty --review-reason are required together")
    if args.review_dts and not (args.execute and args.next_batch):
        parser.error("--review-dts requires --execute --next-batch")
    if not (args.execute or args.recover_transient):
        sys.addaudithook(offline)
    try:
        inputs = planning.baseline()
        manifest = args.source_manifest.absolute()
        if args.recover_transient or args.diagnose_404:
            from f01_task10021_recovery import diagnosis, recover

            operation = recover if args.recover_transient else diagnosis
            result = operation(OUTPUT, *inputs, args.recover_transient or args.diagnose_404)
        elif args.next_batch:
            if args.execute:
                result = ingest(
                    OUTPUT,
                    research_output,
                    manifest,
                    *inputs,
                    max_filings=args.processing_max_filings,
                    minutes=args.processing_max_runtime_minutes,
                    review_dts=args.review_dts,
                    review_reason=args.review_reason,
                )
            else:
                result = draft_ingestion(OUTPUT, research_output, manifest, *inputs)
        else:
            operation = execute if args.execute else dry_run
            result = operation(OUTPUT, manifest, *inputs)
    except KeyboardInterrupt:
        result = {"status": "PARTIAL_BLOCKED", "reason": "INTERRUPTED", **GATES}
    except (
        OSError,
        sqlite3.Error,
        BadZipFile,
        ValueError,
        KeyError,
        TypeError,
        RuntimeError,
    ) as exc:
        result = {"status": "BLOCKED", "reason": str(exc), **GATES}
    print(json.dumps(result, indent=2, ensure_ascii=True, sort_keys=True))
    return 3 if result["status"] in {"BLOCKED", "PARTIAL_BLOCKED", "PARTIAL_RESUMABLE"} else 0


if __name__ == "__main__":
    raise SystemExit(main())
