"""Batch-scoped evidence from the existing Task 10.0.1 checkpoints."""

import json

import f01_task1001_pipeline as pipeline
from f01_task1002_no_xbrl import STATUS as NO_XBRL
from f01_task1002_no_xbrl import valid_binding

CHECKED = {"RESEARCH_QUALIFIED", "RESEARCH_COMPLETE_WITH_GAPS"}
OUTCOMES = CHECKED | {"DTS_BLOCKED", "TECHNICAL_EVIDENCE_INCOMPLETE", NO_XBRL}
REVIEW_TABLE = "ingestion_dts_review"


def has_reviews(db):
    return (
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (REVIEW_TABLE,)
        ).fetchone()
        is not None
    )


def batch_state(db, name, policy, jobs=None, *, published=False):
    reviews = {}
    if has_reviews(db):
        reviews = {
            filing: (token, reason)
            for filing, token, reason in db.execute(
                f"SELECT r.filing,r.token,r.reason FROM {REVIEW_TABLE} r "
                "JOIN filing f ON f.id=r.filing WHERE f.cohort=?",
                (name,),
            )
        }
    rows = db.execute(
        "SELECT id,policy,token,outcome,binding,metadata FROM filing WHERE cohort=? ORDER BY id",
        (name,),
    ).fetchall()
    expected = None if jobs is None else {job.filing["filing"]: job for job in jobs}
    pipeline.require(
        expected is None or not rows or {row[0] for row in rows} == expected.keys(),
        "TASK1002_PROCESSING_CHECKPOINT_SCOPE_CHANGED",
    )
    filings = []
    for ident, version, token, outcome, payload, metadata in rows:
        binding = json.loads(payload) if payload else {}
        reason = binding.get("reason")
        status = "PROCESSING_PENDING" if version != policy else outcome
        pipeline.require(
            status == "PROCESSING_PENDING" or (status in OUTCOMES and bool(token)),
            "TASK1002_INVALID_FILING_CHECKPOINT",
        )
        if status == NO_XBRL:
            pipeline.require(
                (expected is None or expected[ident].original is not None)
                and valid_binding(binding, version, json.loads(metadata), token),
                "TASK1002_NO_XBRL_EVIDENCE_UNBOUND",
            )
        review = reviews.get(ident)
        accepted = (
            status == "DTS_BLOCKED"
            and reason == "LOCAL_DTS_INCOMPLETE"
            and bool(binding.get("gaps"))
            and review is not None
            and review[0] == token
        )
        if expected is not None and ident in expected and expected[ident].original:
            pipeline.require(
                not binding
                or binding.get("original_sha256") == expected[ident].binding["original_sha256"],
                "TASK1002_ORIGINAL_CHECKPOINT_BINDING_CHANGED",
            )
            pipeline.require(
                status not in CHECKED or all(binding.get(key) for key in ("sha256", "dts_sha256")),
                "TASK1002_EXTRACTION_CHECKPOINT_UNBOUND",
            )
            pipeline.require(
                status != "TECHNICAL_EVIDENCE_INCOMPLETE",
                "TASK1002_VERIFIED_ORIGINAL_MISSING_FROM_PROCESSING",
            )
        filings.append(
            {
                "filing": ident,
                "processing": status,
                "checkpoint": token,
                "shard_sha256": binding.get("sha256"),
                "dts_sha256": binding.get("dts_sha256"),
                "extractor": binding.get("extractor"),
                "reason": reason,
                "missing_uris": binding.get("gaps", []),
                "review": review[1] if accepted else None,
            }
        )
        if status == NO_XBRL:
            filings[-1]["no_structured_xbrl"] = binding["no_structured_xbrl"]
    if expected is not None and not rows:
        filings = [
            {"filing": ident, "processing": "PROCESSING_PENDING", "checkpoint": None}
            for ident in sorted(expected)
        ]
    facts = None
    unqualified = 0
    if rows:
        unqualified = db.execute(
            "SELECT count(DISTINCT o.filing) FROM observation o JOIN filing f ON f.id=o.filing "
            "WHERE f.cohort=? AND o.status NOT IN (?,?)",
            (name, pipeline.rules.STRICT, pipeline.rules.RESEARCH),
        ).fetchone()[0]
        if published:
            facts = db.execute(
                "SELECT count(*) FROM observation o JOIN filing f ON f.id=o.filing "
                "JOIN visibility v ON v.filing=o.filing AND v.id=o.id "
                "WHERE f.cohort=? AND o.status=? AND v.status='FIRST_ORIGINAL' "
                "AND json_extract(o.evidence,'$.prior') IS NULL",
                (name, pipeline.rules.RESEARCH),
            ).fetchone()[0]
    return summarize(filings, policy, facts, unqualified)


def summarize(filings, policy, facts=None, unqualified=0):
    blocked = [row for row in filings if row["processing"] == "DTS_BLOCKED"]
    extracted = sum(row["processing"] in CHECKED for row in filings)
    return {
        "policy": policy,
        "filings": filings,
        "pending": sum(row["processing"] == "PROCESSING_PENDING" for row in filings),
        "extracted": extracted,
        "accounting_checked": extracted,
        "accounting_review_filings": unqualified,
        "evidence_review_filings": sum(
            row["processing"] == "TECHNICAL_EVIDENCE_INCOMPLETE" for row in filings
        ),
        "blocked_extractions": sum(not row.get("review") for row in blocked),
        "reviewed_extraction_gaps": sum(bool(row.get("review")) for row in blocked),
        "no_structured_xbrl_filings": sum(row["processing"] == NO_XBRL for row in filings),
        "runtime_blocked": sum(
            row.get("reason") == "LOCAL_ARELLE_RUNTIME_UNAVAILABLE" for row in blocked
        ),
        "new_qualified_research_facts": facts,
        "checkpoint_sha256": pipeline.fingerprint(
            [(r["filing"], r["checkpoint"]) for r in filings]
        ),
    }


def record_review(db, name, policy, identities, reason):
    """Persist an operator decision for exactly the observed, still-blocked checkpoints."""
    data = batch_state(db, name, policy)
    eligible = {
        row["filing"]: row["checkpoint"]
        for row in data["filings"]
        if row["processing"] == "DTS_BLOCKED"
        and row["reason"] == "LOCAL_DTS_INCOMPLETE"
        and row["missing_uris"]
        and row["checkpoint"]
    }
    pipeline.require(set(identities) <= eligible.keys(), "TASK1002_REVIEW_REQUIRES_BOUND_DTS_GAP")
    with db:
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {REVIEW_TABLE} ("
            "filing TEXT PRIMARY KEY, token TEXT NOT NULL, reason TEXT NOT NULL)"
        )
        for ident in sorted(set(identities)):
            previous = db.execute(
                f"SELECT token,reason FROM {REVIEW_TABLE} WHERE filing=?", (ident,)
            ).fetchone()
            pipeline.require(
                not previous or previous[0] != eligible[ident] or previous[1] == reason,
                "TASK1002_EXISTING_REVIEW_DECISION_CHANGED",
            )
            db.execute(
                f"INSERT OR REPLACE INTO {REVIEW_TABLE} VALUES (?,?,?)",
                (ident, eligible[ident], reason),
            )


def publication_scope(db, name, policy):
    """Keep earlier complete cohorts and all version evidence for their issuers."""
    selected = []
    for (cohort,) in db.execute("SELECT id FROM cohort ORDER BY id"):
        state = batch_state(db, cohort, policy)
        if not state["pending"] and not state["blocked_extractions"] and state["filings"]:
            selected.append(cohort)
    pipeline.require(name in selected, "TASK1002_BATCH_NOT_READY_FOR_PUBLICATION")
    marks = ",".join("?" for _ in selected)
    overlap = db.execute(
        f"SELECT 1 FROM filing GROUP BY cik HAVING min(cohort IN ({marks})) "
        f"!= max(cohort IN ({marks})) LIMIT 1",
        (*selected, *selected),
    ).fetchone()
    pipeline.require(overlap is None, "TASK1002_OPEN_COHORT_SHARES_VERSION_SCOPE")
    return selected
