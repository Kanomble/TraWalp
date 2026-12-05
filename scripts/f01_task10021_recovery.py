"""Bounded recovery and read-only 404 diagnosis for an existing Task 9.9 batch."""

import json
import re
import time
from collections import Counter
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from urllib.error import HTTPError

import run_f01_task99 as acquisition

task9 = acquisition.task9
SERVER_ERRORS = {"SEC_HTTP_500", "SEC_HTTP_502", "SEC_HTTP_503", "SEC_HTTP_504"}
ACCESS_BLOCKERS = (
    "SEC_HTTP_401",
    "SEC_HTTP_403",
    "SEC_HTTP_429",
    "SEC_RATE_LIMIT",
    "SEC_RETRY_AFTER",
    "SEC_LIMITER",
)
MAX_ATTEMPTS = 2
BACKOFF_SECONDS = 60
DEFERRED = "DEFERRED_SOURCE_UNAVAILABLE"
HISTORY_SQL = """
CREATE TABLE IF NOT EXISTS transient_recovery_attempt (
    batch TEXT NOT NULL REFERENCES batch(id),
    cik TEXT NOT NULL,
    accession TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    started REAL NOT NULL,
    finished REAL,
    original_evidence TEXT NOT NULL,
    previous_evidence TEXT NOT NULL,
    prior_status TEXT NOT NULL,
    outcome TEXT NOT NULL,
    detail TEXT,
    http_events TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (batch,cik,accession,attempt),
    FOREIGN KEY (cik,accession) REFERENCES filing(cik,accession)
) WITHOUT ROWID
"""


def original_batch(db, root, selection):
    task9.require(
        selection == "latest" or re.fullmatch(r"[a-f0-9]{16}|[a-f0-9]{64}", selection),
        "TASK10021_INVALID_BATCH_ID",
    )
    if selection == "latest":
        matches = db.execute("SELECT * FROM batch ORDER BY ordinal DESC LIMIT 1").fetchall()
    else:
        matches = db.execute(
            "SELECT * FROM batch WHERE substr(id,1,?)=?", (len(selection), selection)
        ).fetchall()
    task9.require(len(matches) == 1, "TASK10021_EXISTING_BATCH_REQUIRED")
    record = matches[0]
    directory = root / "batches" / record["id"][:16]
    _, plan = task9.checked(directory / "plan.json", record["id"])
    task9.require(
        plan == json.loads(record["plan"]) and plan["contract"] == acquisition.planning.CONTRACT,
        "TASK10021_PLAN_BINDING_CHANGED",
    )
    scope = acquisition.docket(plan)
    rows = db.execute(
        "SELECT * FROM filing WHERE batch=? ORDER BY cik,accession", (record["id"],)
    ).fetchall()
    task9.require(
        {(r["cik"], r["accession"]) for r in rows} == scope.keys(),
        "TASK99_CHECKPOINT_SCOPE_CHANGED",
    )
    return record, directory, scope, rows


def code(evidence):
    return evidence.get("reason", "").partition(":")[0]


def resource(row, reason):
    label, separator, url = reason.partition(": ")
    if label != "SEC_HTTP_404" or not separator:
        return "UNKNOWN_RESOURCE", None
    prefix = f"{task9.filing.filing_base(row)}/"
    if not url.startswith(prefix):
        return "UNKNOWN_RESOURCE", None
    filename = url.removeprefix(prefix)
    if not task9.filing.NAME.fullmatch(filename) or ".." in filename:
        return "UNKNOWN_RESOURCE", None
    if filename == "index.json":
        return "INDEX_JSON", filename
    if filename.lower().endswith(".xsd"):
        return "XBRL_SCHEMA", filename
    if re.search(r"_(cal|pre|def|lab|ref)\.xml$", filename, re.IGNORECASE):
        return "TAXONOMY_LINKBASE", filename
    if filename.lower().endswith((".htm", ".html", ".xml")):
        return "FILING_DOCUMENT", filename
    return "UNKNOWN_RESOURCE", filename


@contextmanager
def locked_registry(root, excluded, baseline_sha, *, write):
    task9.bulk.directory(root)
    task9.bulk.plain(root / acquisition.REGISTRY)
    with ExitStack() as stack:
        for name in (".ingestion.lock", ".acquisition.lock"):
            lock = root / name
            exists = task9.bulk.exists(lock)
            if exists:
                task9.bulk.plain(lock)
            if exists or write:
                try:
                    stack.enter_context(acquisition.stage_lock(lock))
                except OSError as exc:
                    raise ValueError(
                        f"TASK10021_ACTIVE_PROCESS_OR_LOCK_UNAVAILABLE: {name}"
                    ) from exc
        db = stack.enter_context(
            closing(
                acquisition.registry(
                    root / acquisition.REGISTRY, excluded, baseline_sha, write=write
                )
            )
        )
        yield db


def diagnosis(root, excluded, baseline_sha, selection):
    with locked_registry(root, excluded, baseline_sha, write=False) as db:
        db.execute("BEGIN")
        record, _, scope, rows = original_batch(db, root, selection)
        findings = []
        for filing in rows:
            evidence = json.loads(filing["evidence"] or "{}")
            if filing["status"] != DEFERRED or code(evidence) != "SEC_HTTP_404":
                continue
            identity = filing["cik"], filing["accession"]
            category, filename = resource(scope[identity], evidence["reason"])
            findings.append(
                {
                    "cik": identity[0],
                    "accession": identity[1],
                    "resource": category,
                    "filename": filename,
                    "evidence": evidence,
                }
            )
        return {
            "status": "HTTP_404_DIAGNOSIS",
            "batch": record["id"],
            "network_requests": 0,
            "registry_written": False,
            "counts": dict(Counter(r["resource"] for r in findings)),
            "filings": findings,
            **acquisition.GATES,
        }


def check_partial_cache(originals, row):
    folder = originals / row["cik"] / row["accession"]
    if not task9.bulk.exists(folder):
        return
    task9.bulk.directory(folder)
    for path in sorted(folder.iterdir()):
        if path.name.startswith(".incomplete-"):
            continue
        _, receipt = task9.filing.cache_read(path, row, path.name)
        task9.require(
            receipt["filed"] == row["filed"]
            and task9.review.instant(receipt["acceptance"])
            == task9.review.instant(row["acceptance"]),
            f"ORIGINAL_PROVENANCE_MISMATCH: {path.name}",
        )


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, UTC).isoformat()


def history(db, batch):
    results = []
    for row in db.execute(
        "SELECT * FROM transient_recovery_attempt WHERE batch=? ORDER BY cik,accession,attempt",
        (batch,),
    ):
        entry = dict(row)
        for field in ("started", "finished"):
            if entry[field] is not None:
                entry[field] = timestamp(entry[field])
        for field in ("original_evidence", "previous_evidence", "http_events"):
            entry[field] = json.loads(entry[field])
        if entry["outcome"] not in {"BLOCKED", "INTERRUPTED"}:
            entry["detail"] = json.loads(entry["detail"])
        results.append(entry)
    return results


class HttpJournal:
    """Observe the existing paced opener, including its client's internal HTTP retries."""

    def __init__(self, db, clock):
        self.db, self.clock = db, clock
        self.key = None

    def event(self, record, *, replace=False):
        sql = (
            "UPDATE transient_recovery_attempt SET http_events=? "
            "WHERE (batch,cik,accession,attempt)=(?,?,?,?)"
        )
        with self.db:
            events = json.loads(
                self.db.execute(
                    "SELECT http_events FROM transient_recovery_attempt "
                    "WHERE (batch,cik,accession,attempt)=(?,?,?,?)",
                    self.key,
                ).fetchone()[0]
            )
            if replace:
                events[-1].update(record)
            else:
                events.append(record)
            self.db.execute(sql, (json.dumps(events), *self.key))

    @contextmanager
    def transport(self, factory):
        with factory() as client:
            opener = client.opener
            journal = self

            class ObservedOpener:
                def open(self, request, *, timeout):
                    url = request.full_url
                    journal.event(
                        {
                            "started_at": timestamp(journal.clock()),
                            "url": url,
                            "outcome": "STARTED",
                            "http_code": None,
                        }
                    )
                    try:
                        response = opener.open(request, timeout=timeout)
                    except (*task9.bulk.TRANSPORT_ERRORS, ValueError, RuntimeError) as exc:
                        http = exc if isinstance(exc, HTTPError) else exc.__context__
                        status = http.code if isinstance(http, HTTPError) else None
                        journal.event(
                            {
                                "finished_at": timestamp(journal.clock()),
                                "http_code": status,
                                "outcome": "HTTP_ERROR" if status else "TRANSPORT_OR_POLICY_ERROR",
                            },
                            replace=True,
                        )
                        if status == 429:
                            # The persisted limiter has already recorded Retry-After.
                            http.close()
                            raise ValueError(f"SEC_HTTP_429: {url}") from exc
                        raise
                    journal.event(
                        {
                            "finished_at": timestamp(journal.clock()),
                            "http_code": response.status,
                            "outcome": "HTTP_RESPONSE",
                        },
                        replace=True,
                    )
                    return response

            client.opener = ObservedOpener()
            try:
                yield client
            finally:
                client.opener = opener


def recover(
    root,
    excluded,
    baseline_sha,
    selection,
    *,
    factory=acquisition.live_sec,
    cache_roots=None,
    clock=time.time,
):
    with locked_registry(root, excluded, baseline_sha, write=True) as db:
        record, directory, scope, rows = original_batch(db, root, selection)
        batch = record["id"]
        task9.require(
            record["status"] not in acquisition.DONE
            and not task9.bulk.exists(directory / "manifest.json"),
            "TASK10021_PUBLISHED_OR_COMPLETED_BATCH_IMMUTABLE",
        )
        task9.require(
            not any(token in (record["pause_reason"] or "") for token in ACCESS_BLOCKERS),
            "TASK10021_EXISTING_SEC_ACCESS_OR_RATE_BLOCKER",
        )
        originals = root / "originals"
        with db:
            db.execute(HISTORY_SQL)
            db.execute(
                "UPDATE transient_recovery_attempt SET outcome='INTERRUPTED',finished=? "
                "WHERE batch=? AND outcome='STARTED'",
                (clock(), batch),
            )
        roots = acquisition.existing_roots() if cache_roots is None else cache_roots
        journal = HttpJournal(db, clock)
        results, blocked = Counter(), None
        recent_server_failures = 0
        with ExitStack() as stack:
            client = acquisition.LazySec(stack, lambda: journal.transport(factory))
            for filing in rows:
                evidence = json.loads(filing["evidence"] or "{}")
                if filing["status"] != DEFERRED or code(evidence) not in SERVER_ERRORS:
                    continue
                pair = filing["cik"], filing["accession"]
                prior = db.execute(
                    "SELECT * FROM transient_recovery_attempt WHERE (batch,cik,accession)=(?,?,?) "
                    "ORDER BY attempt DESC LIMIT 1",
                    (batch, *pair),
                ).fetchone()
                if prior and prior["attempt"] >= MAX_ATTEMPTS:
                    results["RETRY_BUDGET_EXHAUSTED"] += 1
                    continue
                if prior and clock() < prior["finished"] + BACKOFF_SECONDS:
                    results["RETRY_BACKOFF_PENDING"] += 1
                    continue
                journal.key = batch, *pair, 1 + (prior["attempt"] if prior else 0)
                with db:
                    db.execute(
                        "INSERT INTO transient_recovery_attempt "
                        "(batch,cik,accession,attempt,started,original_evidence,previous_evidence,"
                        "prior_status,outcome) VALUES (?,?,?,?,?,?,?,?,'STARTED')",
                        (
                            *journal.key,
                            clock(),
                            prior["original_evidence"] if prior else filing["evidence"],
                            filing["evidence"],
                            filing["status"],
                        ),
                    )
                state, proof, blocked = retry_filing(originals, scope[pair], client, roots)
                outcome = state or "BLOCKED"
                if state == DEFERRED and code(proof) in SERVER_ERRORS:
                    recent_server_failures += 1
                else:
                    recent_server_failures = 0
                pause = blocked or (
                    "THREE_CONSECUTIVE_SEC_SERVER_FAILURES" if recent_server_failures == 3 else None
                )
                with db:
                    db.execute(
                        "UPDATE transient_recovery_attempt SET outcome=?,detail=?,finished=? "
                        "WHERE (batch,cik,accession,attempt)=(?,?,?,?)",
                        (
                            outcome,
                            blocked if blocked else json.dumps(proof),
                            clock(),
                            *journal.key,
                        ),
                    )
                    if pause:
                        db.execute(
                            "UPDATE batch SET status='PARTIAL_BLOCKED',pause_reason=? WHERE id=?",
                            (pause, batch),
                        )
                    if state:
                        db.execute(
                            "UPDATE filing SET status=?,evidence=? "
                            "WHERE (batch,cik,accession)=(?,?,?)",
                            (state, acquisition.plan_bytes(proof).decode("utf-8"), batch, *pair),
                        )
                results[outcome] += 1
                if pause:
                    blocked = pause
                    break
        return {
            "status": "PARTIAL_BLOCKED" if blocked else "RECOVERY_PASS_COMPLETE",
            "batch": batch,
            "pause_reason": blocked,
            "recovery_results": dict(results),
            "filing_checkpoint_counts": acquisition.checkpoint_counts(db, batch),
            "max_recovery_attempts_per_filing": MAX_ATTEMPTS,
            "backoff_seconds": BACKOFF_SECONDS,
            "attempt_history": history(db, batch),
            **acquisition.GATES,
        }


def retry_filing(originals, row, client, roots):
    try:
        check_partial_cache(originals, row)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return "DEFERRED_LOCAL_REVIEW", {"reason": str(exc)}, None
    try:
        task9.filing.safe_directory(originals)
        candidates = [p / row["cik"] for p in roots if task9.bulk.exists(p / row["cik"])]
        state, proof = acquisition.acquire(row, client, originals, candidates)
        return state, proof, None
    except (OSError, ValueError, RuntimeError) as exc:
        return None, None, str(exc)
