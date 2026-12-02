#!/usr/bin/env python3
"""Publish the offline F01 historical fundamental quality research dataset."""

import argparse
import inspect
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, time
from pathlib import Path
from tempfile import TemporaryDirectory

import f01_task98_evidence as evidence
import f01_task98_quality as quality
import f01_task98_reports as reporting
from f01_readiness_inventory import digest
from f01_task96_contract import ARTIFACTS, REPO, publish, require, task9
from f01_task98_evidence import START

from trading_system.data.canonical_facts import fingerprint

OUTPUT = ARTIFACTS / "f01-task98-fundamental-quality-v1"
CONTRACT = "F01_HISTORICAL_FUNDAMENTAL_QUALITY_V1"
DATABASE = "fundamental_quality.sqlite3"
GATES = {
    "canonical_import_authorized": False,
    "pit_trading_authorized": False,
    "strategy_or_trading_authorized": False,
    "historical_universe_survivorship_verified": False,
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS filing (
    filing TEXT PRIMARY KEY, token TEXT NOT NULL, cik TEXT NOT NULL, issuer TEXT NOT NULL,
    original_registrant TEXT,
    form TEXT NOT NULL, base_form TEXT NOT NULL, filed TEXT NOT NULL, acceptance TEXT,
    event_at TEXT NOT NULL, report_end TEXT, fiscal_year TEXT, fiscal_period TEXT,
    current_scope INTEGER NOT NULL, original_status TEXT NOT NULL, extraction TEXT NOT NULL,
    evidence_status TEXT NOT NULL, gap TEXT, material_gap INTEGER NOT NULL,
    shard_path TEXT, shard_sha256 TEXT, receipt TEXT, decisions TEXT NOT NULL, code TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS observation (
    filing TEXT NOT NULL REFERENCES filing(filing) ON DELETE CASCADE,
    observation_id TEXT NOT NULL, metric TEXT NOT NULL, concept TEXT NOT NULL,
    taxonomy_namespace TEXT NOT NULL, taxonomy_edition TEXT NOT NULL,
    definition TEXT NOT NULL, value TEXT, value_key TEXT, raw_text TEXT,
    numeric_status TEXT NOT NULL, unit TEXT NOT NULL, unit_class TEXT NOT NULL,
    period_start TEXT, period_end TEXT, period_type TEXT NOT NULL, current_period INTEGER NOT NULL,
    in_range INTEGER NOT NULL, context TEXT NOT NULL, context_id TEXT, dimensions TEXT NOT NULL,
    scope TEXT NOT NULL, technical TEXT NOT NULL, accounting TEXT NOT NULL, reason TEXT NOT NULL,
    pit TEXT NOT NULL, pit_reason TEXT NOT NULL, visible_from TEXT,
    document TEXT, document_sha256 TEXT, source_line INTEGER,
    document_ordinal INTEGER, source_fact_id TEXT, decimals TEXT, scale TEXT, sign TEXT,
    authority TEXT, aspect TEXT NOT NULL, comparison_aspect TEXT NOT NULL,
    conflict INTEGER NOT NULL, duplicate INTEGER NOT NULL,
    PRIMARY KEY (filing, observation_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS filing_period ON filing(cik, report_end, base_form, event_at);
CREATE INDEX IF NOT EXISTS observation_metric ON observation(metric, filing, current_period);
CREATE INDEX IF NOT EXISTS observation_version ON observation(comparison_aspect, visible_from);
CREATE TABLE IF NOT EXISTS dataset_metadata (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS e13_session_evidence (
    symbol TEXT NOT NULL, session TEXT NOT NULL, metric TEXT NOT NULL, value TEXT,
    period_end TEXT, status TEXT NOT NULL, reason TEXT, evidence_reference TEXT NOT NULL,
    fallback_evidence TEXT NOT NULL,
    PRIMARY KEY (symbol, session, metric)
) WITHOUT ROWID;
"""

VIEWS = """
CREATE VIEW filing_versions AS
SELECT f.*,
       ROW_NUMBER() OVER chain AS version_number,
       LEAD(event_at) OVER chain AS visible_until
FROM filing f
WHERE report_end IS NOT NULL AND report_end != ''
WINDOW chain AS (PARTITION BY cik, report_end, base_form ORDER BY event_at, filing);
CREATE VIEW accounting_qualified AS
SELECT o.*, f.cik, f.issuer, f.original_registrant, f.form, f.filed, f.acceptance, f.report_end,
       f.fiscal_year, f.fiscal_period, f.shard_path, f.shard_sha256, f.receipt, f.code
FROM observation o JOIN filing f USING(filing)
WHERE o.in_range=1 AND o.accounting='ACCOUNTING_QUALIFIED' AND o.conflict=0;
CREATE VIEW pit_version_intervals AS
SELECT q.*, v.visible_until AS version_until,
       (SELECT min(revision.visible_from) FROM observation revision
        WHERE revision.comparison_aspect=q.comparison_aspect
          AND revision.visible_from>q.visible_from
          AND revision.filing<>q.filing AND revision.value_key<>q.value_key
          AND revision.technical='TECHNICALLY_VERIFIED'
       ) AS revision_until
FROM accounting_qualified q JOIN filing_versions v USING(filing)
WHERE q.pit='PIT_EVIDENCE_VERIFIED' AND q.current_period=1 AND v.version_number=1
AND q.form IN ('10-K','10-Q','20-F','40-F')
AND (v.visible_until IS NULL OR v.visible_until > q.visible_from);
CREATE VIEW pit_as_filed AS
SELECT *,
       CASE WHEN version_until IS NULL THEN revision_until
            WHEN revision_until IS NULL THEN version_until
            ELSE min(version_until,revision_until) END AS visible_until
FROM pit_version_intervals;
"""


def insert_many(db, table, rows):
    if not rows:
        return
    columns = tuple(rows[0])
    db.executemany(
        f"INSERT INTO {table} ({','.join(columns)}) VALUES "
        f"({','.join(':' + column for column in columns)})",
        rows,
    )


def file_stamp(path):
    stat = task9.bulk.plain(path)
    return [stat.st_size, stat.st_mtime_ns, stat.st_ino]


def storage(root):
    require(shutil.disk_usage(root).free >= 4 * 1024**3, "TASK98_STORAGE_RESERVE_REQUIRED")


def unit(row, item, gap, rules, approvals, end):
    ident = row["filing"]
    report_end = row["reporting_period_end"]
    included = bool(report_end and START <= report_end <= end)
    event = quality.publication(row)
    if not event:
        event = datetime.combine(date.fromisoformat(row["filed"]), time.min, quality.NY)
        event = event.astimezone(UTC).isoformat(timespec="microseconds")
    record = {
        "filing": ident,
        "cik": row["cik"],
        "issuer": row["issuer"],
        "original_registrant": None,
        "form": row["form"],
        "base_form": row["form"].removesuffix("/A"),
        "filed": row["filed"],
        "acceptance": row["acceptance_utc"],
        "event_at": event,
        "report_end": report_end,
        "fiscal_year": row["fiscal_year"],
        "fiscal_period": row["fiscal_period"],
        "current_scope": int(included),
        "original_status": row["original_status"],
        "extraction": row["extraction_status"],
        "evidence_status": row["evidence_status"],
        "gap": quality.json_text(gap) if gap else None,
        "material_gap": int(bool(gap and gap["material_for_period_analysis"])),
        "shard_path": None,
        "shard_sha256": None,
        "receipt": None,
        "decisions": "{}",
        "code": rules,
    }
    refs = approvals.witnesses.get(ident, {})
    stat = {}
    if item:
        proc, receipt, _ = item
        path, sha = evidence.shard_ref(proc)
        record.update(shard_path=str(path), shard_sha256=sha, receipt=quality.json_text(receipt))
        if included or not report_end:
            stat["shard"] = file_stamp(path)
            for name, value in {
                "accounting": proc.get("accounting_path"),
                "receipt": receipt.get("path"),
            }.items():
                if value:
                    stat[name] = file_stamp(Path(value))
    token = fingerprint({"filing": record, "inputs": item, "state": stat, "e11": refs})
    return record | {"token": token}


def process_filing(db, row, record, item, approvals, end):
    ident = row["filing"]
    facts = []
    if item and (record["current_scope"] or not record["report_end"]):
        proc, receipt, _ = item
        path, sha, shard = evidence.filing_shard(ident, proc)
        decisions, reasons = evidence.accounting(ident, proc, path, sha, shard)
        facts = quality.observations(
            row | {"shard_sha256": sha},
            shard,
            receipt,
            decisions,
            approvals.witnesses.get(ident, {}),
            end,
        )
        matched = {fact["observation_id"] for fact in facts}
        require(decisions.keys() <= matched, f"TASK98_ACCOUNTING_OCCURRENCE_MISSING: {ident}")
        record["decisions"] = quality.json_text(reasons)
        record["original_registrant"] = quality.original_registrant(shard, row)
    with db:
        db.execute("DELETE FROM filing WHERE filing=?", (ident,))
        insert_many(db, "filing", [record])
        insert_many(db, "observation", facts)


def fill_work(db, root, source, approvals, rules):
    cached = dict(db.execute("SELECT filing,token FROM filing"))
    active = {row["filing"] for row in source.rows}
    for index, row in enumerate(sorted(source.rows, key=lambda row: row["filing"]), 1):
        ident = row["filing"]
        item = source.items.get(ident)
        record = unit(row, item, source.gaps.get(ident), rules, approvals, source.end)
        if cached.get(ident) != record["token"]:
            storage(root)
            process_filing(db, row, record, item, approvals, source.end)
        if index % 100 == 0:
            print(f"Task 9.8 | {index}/{len(active)} | {row['issuer']}", flush=True)
    with db:
        db.executemany("DELETE FROM filing WHERE filing=?", [(i,) for i in cached.keys() - active])


def publish_snapshot(db, path, source, approvals, binding):
    with closing(sqlite3.connect(path / DATABASE)) as out:
        db.backup(out)
        out.row_factory = sqlite3.Row
        out.executescript(VIEWS)
        with out:
            metadata = {
                "contract": CONTRACT,
                "binding": binding,
                "source": source.inventory,
                "historical_approvals": approvals.binding,
                **GATES,
            }
            out.executemany(
                "INSERT INTO dataset_metadata VALUES (?,?)",
                [(key, quality.json_text(value)) for key, value in metadata.items()],
            )
            sample = []
            for index, row in enumerate(approvals.e13_probes):
                if row["symbol"] not in source.labels.values():
                    continue
                for metric, item in row["status"].items():
                    name = "free_cash_flow" if metric == "fcf" else metric
                    if name not in quality.METRICS:
                        continue
                    value = row["values"][metric]
                    require(value is None or isinstance(value, str), "TASK98_E13_DECIMAL_EXPECTED")
                    sample.append(
                        (
                            row["symbol"],
                            row["session"],
                            name,
                            value,
                            item["period_end"],
                            item["status"],
                            item["reason"],
                            f"probes/{index}/{metric}",
                            quality.json_text(row.get("fallback") or {}),
                        )
                    )
            out.executemany("INSERT INTO e13_session_evidence VALUES (?,?,?,?,?,?,?,?,?)", sample)
        require(
            out.execute("PRAGMA quick_check").fetchone()[0] == "ok", "TASK98_EXPORT_CHECK_FAILED"
        )
        status, counts, files = reporting.report(out, path, source, approvals, GATES)
    files[DATABASE] = digest(path / DATABASE)
    return {"status": status, "counts": counts, "files": files, "binding": binding, **GATES}


def rules_digest():
    paths = (
        Path(quality.__file__),
        Path(evidence.__file__),
        REPO / "scripts/f01_task971_coverage.py",
        REPO / "scripts/f01_task9_admission.py",
        REPO / "scripts/f01_task9_auto_admission.py",
        REPO / "scripts/prepare_f01_filing_evidence.py",
        REPO / "scripts/download_f01_sec_bulk.py",
        REPO / "src/trading_system/data/xbrl_parser.py",
        REPO / "src/trading_system/fundamentals/semantic.py",
        REPO / "src/trading_system/fundamentals/canonical_research.py",
        REPO / "src/trading_system/fundamentals/accounting_fallback.py",
    )
    return fingerprint(
        {path.name: digest(path) for path in paths}
        | {"processing": [SCHEMA, inspect.getsource(unit), inspect.getsource(process_filing)]}
    )


def run(output=OUTPUT, *, source=None, approvals_factory=evidence.HistoricalApprovals):
    source = source if source is not None else evidence.Sources()
    rules = rules_digest()
    binding = {
        "contract": CONTRACT,
        "source_manifest_sha256": source.sha,
        "classification_code": rules,
        "publication_code": fingerprint([digest(Path(__file__)), digest(Path(reporting.__file__))]),
    }
    root = task9.filing.safe_directory(output)
    target = root / fingerprint(binding)[:16]
    with task9.stage_lock(root / ".run.lock"):
        if target.exists():
            _, manifest = task9.checked(target / "manifest.json")
            require(
                manifest["binding"] == binding
                and all(digest(target / name) == sha for name, sha in manifest["files"].items()),
                "TASK98_PUBLISHED_ARTIFACT_CHANGED",
            )
            return manifest
        storage(root)
        approvals = approvals_factory()
        work = root / f"work-{fingerprint(SCHEMA)[:12]}.sqlite3"
        if work.exists():
            task9.bulk.plain(work)
        with closing(sqlite3.connect(work)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(SCHEMA)
            fill_work(db, root, source, approvals, rules)
            with TemporaryDirectory(prefix=".publish-", dir=root) as temporary:
                stage = Path(temporary) / "snapshot"
                stage.mkdir()
                result = publish_snapshot(db, stage, source, approvals, binding)
                manifest = result | {"directory": str(target)}
                publish(stage / "manifest.json", manifest)
                stage.rename(target)
    return manifest


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        result = run()
    except KeyboardInterrupt:
        result = {"status": "PARTIAL_BLOCKED", "reason": "INTERRUPTED"}
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        status = "PARTIAL_BLOCKED" if "RESERVE_REQUIRED" in str(exc) else "FAILED"
        result = {"status": status, "reason": str(exc)}
    print(task9.d6.json_bytes(result).decode("utf-8"), end="")
    return {"COMPLETE": 0, "COMPLETE_WITH_QUALITY_GAPS": 0, "PARTIAL_BLOCKED": 2, "FAILED": 3}[
        result["status"]
    ]


if __name__ == "__main__":
    raise SystemExit(main())
