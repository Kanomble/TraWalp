"""Incremental SEC classification from independently verified shards or local originals."""

import json
import re
import shutil
import sqlite3
from copy import copy
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import f01_task1001_rules as rules
import run_f01_task99 as acquisition
from f01_readiness_inventory import digest, read_database
from f01_task96_contract import ARTIFACTS, REPO, require, task9
from f01_task96_evidence import checked_original
from f01_task96_process import closure_for, verified_worker_output
from f01_task98_evidence import HistoricalApprovals, Sources, accounting, filing_shard, shard_ref
from f01_task971_sources import Resolver
from run_f01_task971 import OUTPUT as RECOVERY

from trading_system.data.canonical_facts import fingerprint

OUTPUT = ARTIFACTS / "f01-task1001-fundamental-expansion-v1"
CONTRACT = "F01_CHAMPION_SEC_FUNDAMENTAL_EXPANSION_V1"
DATABASE = "fundamental_expansion.sqlite3"
ORIGINALS = {"ORIGINAL_VERIFIED", "REUSED_LOCAL_SOURCE_RECEIPTS"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS cohort (id TEXT PRIMARY KEY, source TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS filing (
  id TEXT PRIMARY KEY, cik TEXT NOT NULL, issuer TEXT NOT NULL,
  cohort TEXT NOT NULL, metadata TEXT NOT NULL, source TEXT NOT NULL, version_group TEXT NOT NULL,
  policy TEXT, outcome TEXT, token TEXT, binding TEXT
);
CREATE INDEX IF NOT EXISTS filing_version ON filing(cik, version_group);
CREATE TABLE IF NOT EXISTS extraction (
  id TEXT PRIMARY KEY, cache_key TEXT NOT NULL, result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS observation (
  filing TEXT NOT NULL, id TEXT NOT NULL, metric TEXT NOT NULL, aspect TEXT NOT NULL,
  accepted TEXT, value_key TEXT, status TEXT NOT NULL, revision_witness INTEGER NOT NULL,
  evidence TEXT NOT NULL, PRIMARY KEY(filing,id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS observation_aspect ON observation(aspect,accepted);
CREATE INDEX IF NOT EXISTS observation_status ON observation(status,filing);
CREATE TABLE IF NOT EXISTS inventory (
  filing TEXT NOT NULL, metric TEXT NOT NULL, counts TEXT NOT NULL,
  PRIMARY KEY(filing,metric)
) WITHOUT ROWID;
"""


def json_text(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def fingerprints():
    paths = (
        "scripts/f01_task1001_rules.py",
        "scripts/f01_task1001_pipeline.py",
        "scripts/f01_task98_quality.py",
        "scripts/f01_task98_evidence.py",
        "scripts/f01_task981_rules.py",
        "src/trading_system/data/xbrl_parser.py",
        "src/trading_system/fundamentals/semantic.py",
    )
    return {path: digest(REPO / path) for path in paths}


@dataclass(frozen=True)
class Job:
    filing: dict
    binding: dict
    processing: dict | None = None
    receipt: dict | None = None
    original: dict | None = None


def historical(selected=()):
    sources = Sources()
    jobs = []
    for row in sources.rows:
        ident = row["filing"]
        if selected and ident not in selected:
            continue
        if ident in sources.items:
            proc, receipt, _ = sources.items[ident]
            path, sha = shard_ref(proc)
            jobs.append(
                Job(
                    row,
                    {
                        "path": str(path),
                        "sha256": sha,
                        "receipt": receipt,
                        "archived": bool(proc.get("reused_shard")),
                        "dts_sha256": proc.get("closure_sha256")
                        or fingerprint(proc.get("reused_dts")),
                    },
                    proc,
                    receipt,
                )
            )
        else:
            jobs.append(Job(row, {"gap": sources.gaps[ident]}))
    require(
        not selected or {j.filing["filing"] for j in jobs} == set(selected),
        "TASK1001_UNKNOWN_HISTORICAL_FILING",
    )
    return sources.inventory, jobs


def batch_jobs(root, selection):
    registry = root / acquisition.REGISTRY
    require(registry.is_file(), "TASK1001_NO_COMPLETED_TASK99_BATCH")
    require(
        selection == "latest" or re.fullmatch(r"[a-f0-9]{16}|[a-f0-9]{64}", selection),
        "TASK1001_INVALID_TASK99_BATCH_ID",
    )
    with read_database(registry, {}) as db:
        require(
            db.execute("SELECT contract FROM registry_binding").fetchall()
            == [(acquisition.planning.CONTRACT,)],
            "TASK1001_TASK99_REGISTRY_CONTRACT_CHANGED",
        )
        allowed = tuple(sorted(acquisition.DONE))
        if selection == "latest":
            matches = db.execute(
                "SELECT id,status FROM batch WHERE status IN (?,?) ORDER BY ordinal DESC LIMIT 1",
                allowed,
            ).fetchall()
        else:
            matches = db.execute(
                "SELECT id,status FROM batch WHERE status IN (?,?) AND substr(id,1,?)=?",
                (*allowed, len(selection), selection),
            ).fetchall()
    require(len(matches) == 1, "TASK1001_NO_UNAMBIGUOUS_COMPLETED_TASK99_BATCH")
    plan_sha, batch_status = matches[0]
    path = root / "batches" / plan_sha[:16] / "manifest.json"
    raw, manifest = task9.checked(path)
    sha = task9.sha(raw)
    require(
        manifest["contract"] == acquisition.planning.CONTRACT
        and manifest["status"] == batch_status
        and manifest["plan_sha256"] == plan_sha
        and all(manifest[g] is False for g in acquisition.GATES)
        and path.parent.name == plan_sha[:16]
        and Path(manifest["directory"]) == path.parent
        and manifest["files"]["plan.json"] == plan_sha,
        "TASK1001_TASK99_MANIFEST_BINDING_CHANGED",
    )
    _, plan = task9.checked(path.parent / "plan.json", plan_sha)
    require(
        plan["contract"] == acquisition.planning.CONTRACT and plan["source"] == manifest["source"],
        "TASK1001_TASK99_PLAN_SCOPE_CHANGED",
    )
    _, results = task9.checked(
        path.parent / "filing_results.json", manifest["files"]["filing_results.json"]
    )
    docket = acquisition.docket(plan)
    checked = {(row["cik"], row["accession"]): row for row in results}
    require(
        len(checked) == len(results) and checked.keys() == docket.keys(),
        "TASK1001_TASK99_RESULT_SCOPE_CHANGED",
    )
    labels = {row["cik"]: row["label"] for row in plan["issuers"]}
    jobs = []
    for key, row in sorted(docket.items()):
        record = checked[key]
        metadata = batch_metadata(row, labels[key[0]], f"{key[0]}/{key[1]}")
        source = record.get("evidence") or {}
        if record["status"] in ORIGINALS:
            require(
                bool(source.get("directory") and source.get("documents")),
                "TASK1001_TASK99_ORIGINAL_UNBOUND",
            )
            jobs.append(
                Job(
                    metadata,
                    {
                        "original_sha256": fingerprint(source),
                        "receipt": source,
                        "status": record["status"],
                    },
                    original=row,
                )
            )
        else:
            jobs.append(Job(metadata, {"gap": record}))
    for issuer in plan["issuers"]:
        for row in issuer["metadata_review"]:
            key = row.get("accession")
            if not isinstance(key, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", key):
                continue
            cik = issuer["cik"]
            meta = batch_metadata(row | {"cik": cik}, labels[cik], f"{cik}/{key}")
            jobs.append(Job(meta, {"gap": {"reason": "TASK99_METADATA_REVIEW", "evidence": row}}))
    return {
        "manifest": str(path),
        "manifest_sha256": sha,
        "plan_sha256": plan_sha,
        "issuers": labels,
    }, jobs


def batch_metadata(row, label, ident):
    return {
        "filing": ident,
        "cik": row["cik"],
        "issuer": label,
        "form": row.get("form") or "",
        "filed": row.get("filed") or "",
        "acceptance_utc": row.get("acceptance") or "",
        "reporting_period_end": row.get("report_date") or "",
        "fiscal_period": "",
        "fiscal_year": "",
    }


class LocalExtraction:
    """Use the existing DTS resolver and Arelle worker with a private offline cache."""

    def __init__(self, root):
        self.root = root
        self.resolver = Resolver(RECOVERY / "taxonomy")
        runtime = self.resolver.arelle
        self.code = {
            "version": task9.filing.ARELLE_VERSION,
            "runtime": {p.name: digest(p) for p in sorted(runtime.glob("*.json"))},
            "runtime_distribution": {
                p.parent.name: digest(p)
                for p in sorted(runtime.glob("site/arelle_release-*.dist-info/RECORD"))
            },
            "runtime_cache_installed": (runtime / "cache").is_dir(),
            "worker": {
                name: digest(REPO / "scripts" / name)
                for name in (
                    "f01_arelle_adapter.py",
                    "prepare_f01_filing_evidence.py",
                    "run_f01_historical_50_manual.py",
                    "f01_task96_process.py",
                    "f01_task971_sources.py",
                    "f01_task96_taxonomy.py",
                )
            },
            "schema": "F01_TASK9_ARELLE_FILING_V1",
        }
        self.taxonomy_key = fingerprint(
            sorted({entry[4] for records in self.resolver.bindings.values() for entry in records})
        )

    def extract(self, db, job):
        row = job.original
        receipt = job.binding["receipt"]
        identity = fingerprint([job.filing["filing"], job.binding["original_sha256"], self.code])
        prior = db.execute(
            "SELECT cache_key,result FROM extraction WHERE id=?", (identity,)
        ).fetchone()
        if prior and (result := json.loads(prior["result"])).get("sha256"):
            return result
        if prior and result.get("taxonomy_key") == self.taxonomy_key:
            return result
        require(
            shutil.disk_usage(self.root.parent).free
            >= (task9.filing.SHARD_LIMIT + task9.filing.RESERVE),
            "TASK1001_EXTRACTION_STORAGE_RESERVE_REQUIRED",
        )
        source = checked_original(Path(receipt["directory"]), row, receipt["documents"])
        task9.filing.safe_directory(self.root)
        folder = task9.filing.safe_directory(self.root / identity)
        for _ in range(2):
            closure = closure_for(folder, row, source, self.resolver)
            closure_sha = fingerprint(closure)
            cache_key = fingerprint([identity, closure_sha])
            closure_path = folder / f"closure-{closure_sha}.json"
            actual_sha = (
                task9.publish(closure_path, closure)
                if not closure_path.exists()
                else digest(closure_path)
            )
            result = {
                "dts_sha256": actual_sha,
                "dts_path": str(closure_path),
                "identity": identity,
                "extractor": self.code,
                "taxonomy_key": self.taxonomy_key,
            }
            missing = sorted(uri for uri, entry in closure.items() if entry["status"] != "BOUND")
            if missing or not closure:
                result.update(gaps=missing, reason="LOCAL_DTS_INCOMPLETE")
                break
            if not self.code["runtime_cache_installed"] or not task9.filing.verified_sec_plugin(
                self.resolver.arelle
            ):
                result.update(gaps=[], reason="LOCAL_ARELLE_RUNTIME_UNAVAILABLE")
                break
            worker = task9.filing.ArelleProcessor(self.resolver.arelle)
            require(
                worker.release["version"] == task9.filing.ARELLE_VERSION,
                "TASK1001_ARELLE_RUNTIME_CHANGED",
            )
            target = task9.filing.safe_directory(folder / f"dts-{closure_sha[:16]}")
            try:
                with TemporaryDirectory(prefix="offline-", dir=folder) as temp:
                    isolated = copy(worker)
                    isolated.directory = Path(temp)
                    isolated.cache = isolated.directory / "cache"
                    isolated.packages = []
                    isolated.run = partial(verified_worker_output, isolated.run)
                    self.resolver.materialize(isolated.directory, closure)
                    task9.extract_filing(target, row, source, closure, self.code, isolated)
            except task9.bulk.Blocked as exc:
                if not str(exc).startswith("EXTRACTION_OR_DTS_INCOMPLETE"):
                    raise
                result.update(gaps=[], reason=str(exc))
            else:
                path = target / f"{row['accession']}-extraction.json"
                result.update(path=str(path), sha256=digest(path))
                break
        with db:
            db.execute(
                "INSERT OR REPLACE INTO extraction VALUES (?,?,?)",
                (identity, cache_key, json_text(result)),
            )
        return result

    @staticmethod
    def load(extraction, job):
        _, shard = task9.checked(
            Path(extraction["path"]), extraction["sha256"], limit=task9.filing.SHARD_LIMIT
        )
        task9.checked(Path(extraction["dts_path"]), extraction["dts_sha256"])
        require(
            shard["filing"] == job.filing["filing"]
            and shard["status"] == "EXTRACTION_COMPLETE"
            and shard["source_documents"] == job.binding["receipt"]["documents"],
            "TASK1001_BATCH_SHARD_BINDING_CHANGED",
        )
        return shard


def register(db, cohort, source, jobs):
    with db:
        known = db.execute("SELECT source FROM cohort WHERE id=?", (cohort,)).fetchone()
        require(known is None or known["source"] == json_text(source), "TASK1001_COHORT_CHANGED")
        db.execute("INSERT OR IGNORE INTO cohort VALUES (?,?)", (cohort, json_text(source)))
        for job in jobs:
            meta = job.filing
            values = (
                meta["filing"],
                meta["cik"],
                meta["issuer"],
                cohort,
                json_text(meta),
                json_text(job.binding),
                "\x1f".join((meta["form"].removesuffix("/A"), meta["reporting_period_end"])),
            )
            previous = db.execute(
                "SELECT cohort,metadata,source FROM filing WHERE id=?", (meta["filing"],)
            ).fetchone()
            require(
                previous is None or tuple(previous) == values[3:6],
                f"TASK1001_DUPLICATE_OR_CHANGED_FILING: {meta['filing']}",
            )
            db.execute(
                "INSERT OR IGNORE INTO filing(id,cik,issuer,cohort,metadata,source,version_group) "
                "VALUES (?,?,?,?,?,?,?)",
                values,
            )


def prepare_job(db, root, job, extractor):
    if job.processing is not None:
        return job.binding, "EXTRACTION_COMPLETE", extractor
    if job.original is not None:
        extractor = extractor or LocalExtraction(root / "local-extractions")
        result = extractor.extract(db, job)
        return (
            job.binding | result,
            "EXTRACTION_COMPLETE" if result.get("sha256") else "DTS_BLOCKED",
            extractor,
        )
    return job.binding, "TECHNICAL_EVIDENCE_INCOMPLETE", extractor


def process(
    db,
    root,
    cohort,
    source,
    jobs,
    policy,
    *,
    max_filings=None,
    max_minutes=None,
    extractor=None,
    witnesses=None,
):
    register(db, cohort, source, jobs)
    updated = reused = 0
    deadline = monotonic() + 60 * max_minutes if max_minutes is not None else float("inf")
    horizon = max((j.filing["filed"] for j in jobs), default="")
    for job in jobs:
        meta = job.filing
        ident = meta["filing"]
        row = db.execute("SELECT policy,token,outcome FROM filing WHERE id=?", (ident,)).fetchone()
        if row["policy"] == policy and row["outcome"] != "DTS_BLOCKED":
            reused += 1
            continue
        if (max_filings is not None and updated >= max_filings) or monotonic() >= deadline:
            break
        binding, extraction, extractor = prepare_job(db, root, job, extractor)
        token = fingerprint([policy, meta, binding])
        if row["token"] == token:
            reused += 1
            continue
        items, inventory = [], {}
        if extraction == "EXTRACTION_COMPLETE":
            if job.processing is not None:
                path, sha, shard = filing_shard(ident, job.processing)
                approvals, _ = accounting(ident, job.processing, path, sha, shard)
                if witnesses is None:
                    witnesses = HistoricalApprovals().witnesses
            else:
                shard = extractor.load(binding, job)
                approvals = {}
            items, inventory, unmapped = rules.classify(
                meta | {"shard_sha256": binding["sha256"]},
                shard,
                job.receipt or {},
                approvals,
                witnesses or {},
                horizon,
            )
            binding = binding | {"unmapped_concepts": dict(unmapped)}
        outcome = (
            extraction
            if extraction != "EXTRACTION_COMPLETE"
            else (
                "RESEARCH_QUALIFIED"
                if any(r["status"] in {rules.STRICT, rules.RESEARCH} for r in items)
                else "RESEARCH_COMPLETE_WITH_GAPS"
            )
        )
        with db:
            db.execute("DELETE FROM observation WHERE filing=?", (ident,))
            db.execute("DELETE FROM inventory WHERE filing=?", (ident,))
            db.executemany(
                "INSERT INTO observation VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    (
                        ident,
                        item["id"],
                        item["metric"],
                        item["version_aspect"],
                        item["accepted"],
                        item["value_key"],
                        item["status"],
                        int(
                            bool(
                                item["original"]
                                and item["issuer"]
                                and item["numeric"]
                                and item["unit"]
                                and item["valid_period"]
                                and item["dimensionless"]
                            )
                        ),
                        json_text(item),
                    )
                    for item in items
                ),
            )
            db.executemany(
                "INSERT INTO inventory VALUES (?,?,?)",
                ((ident, metric, json_text(counts)) for metric, counts in inventory.items()),
            )
            db.execute(
                "UPDATE filing SET policy=?,outcome=?,token=?,binding=? WHERE id=?",
                (policy, outcome, token, json_text(binding), ident),
            )
        updated += 1
    return updated, reused


def open_work(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db
