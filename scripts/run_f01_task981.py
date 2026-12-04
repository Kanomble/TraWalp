#!/usr/bin/env python3
"""Publish a conservative offline Accounting overlay on the Task-9.8 snapshot."""

import argparse
import csv
import inspect
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import run_f01_task98 as base

# The Task-9.8 runner initializes script imports.
# isort: split
import f01_task981_reports as reports
import f01_task981_rules as rules
from f01_readiness_inventory import digest, read_database
from f01_task96_contract import ARTIFACTS, publish, require, task9

from trading_system.data.canonical_facts import fingerprint

CONTRACT = "F01_HISTORICAL_ACCOUNTING_QUALIFICATION_V1"
OUTPUT = ARTIFACTS / "f01-task981-accounting-qualification-v1"
DATABASE = "qualification.sqlite3"
DECISIONS = """
CREATE TABLE research_decision (
 filing TEXT NOT NULL, observation_id TEXT NOT NULL, metric TEXT NOT NULL,
 rule_id TEXT, rule_version INTEGER, quality_status TEXT NOT NULL, causes TEXT NOT NULL,
 base_causes TEXT NOT NULL, proof TEXT, classification_sha256 TEXT NOT NULL,
 PRIMARY KEY(filing,observation_id)
) WITHOUT ROWID;
CREATE INDEX research_decision_metric ON research_decision(metric,quality_status);
"""
VIEWS = """
CREATE VIEW existing_accounting_qualifications AS
SELECT *, 'EXISTING_ACCOUNTING_QUALIFIED' AS quality_status FROM accounting_qualified;
CREATE VIEW research_verified AS
SELECT o.*, d.rule_id,d.rule_version,d.quality_status,d.proof,
       d.classification_sha256,f.cik,f.issuer,f.form,f.filed,f.acceptance,f.report_end,
       f.fiscal_year,f.fiscal_period,f.shard_path,f.shard_sha256,f.receipt,
       'CONSOLIDATED_STATEMENT' AS reporting_scope,
       CASE WHEN o.definition='PARENT_NET_INCOME' THEN 'PARENT_ATTRIBUTABLE'
            ELSE 'CONSOLIDATED_TOTAL_OR_REPORTED_PURPOSE' END AS economic_scope,
       CASE WHEN v.version_number=1 THEN 'FIRST_ORIGINAL_VERSION'
            ELSE 'VERSION_UNRESOLVED' END AS original_version_status
FROM research_decision d JOIN observation o USING(filing,observation_id,metric)
JOIN filing f USING(filing)
LEFT JOIN filing_versions v USING(filing)
WHERE d.quality_status='RESEARCH_RULE_VERIFIED';
CREATE VIEW research_diagnostics AS
SELECT f.cik,f.issuer,f.form,f.acceptance,f.shard_sha256,f.receipt,o.*,
       d.rule_id,d.rule_version,d.quality_status,d.causes,d.base_causes,d.proof
FROM research_decision d JOIN observation o USING(filing,observation_id,metric)
JOIN filing f USING(filing)
WHERE d.quality_status<>'RESEARCH_RULE_VERIFIED';
CREATE VIEW research_version_intervals AS
SELECT r.*, v.visible_until AS version_until,
       (SELECT min(revision.visible_from) FROM observation revision
        WHERE revision.comparison_aspect=r.comparison_aspect
          AND revision.visible_from>r.visible_from AND revision.filing<>r.filing
          AND revision.value_key<>r.value_key AND revision.technical='TECHNICALLY_VERIFIED'
       ) AS revision_until
FROM research_verified r JOIN filing_versions v USING(filing)
WHERE r.pit='PIT_EVIDENCE_VERIFIED' AND r.current_period=1 AND v.version_number=1
AND r.visible_from IS NOT NULL AND r.form IN ('10-Q','10-K')
AND (v.visible_until IS NULL OR v.visible_until > r.visible_from);
CREATE VIEW research_pit_as_filed AS
SELECT *, 'STRICT_ORIGINAL_VERSION' AS strict_version_status,
 CASE WHEN version_until IS NULL THEN revision_until
      WHEN revision_until IS NULL THEN version_until
      ELSE min(version_until,revision_until) END AS visible_until
FROM research_version_intervals;
"""


class Baseline:
    def __init__(self, root=base.OUTPUT):
        complete = []
        for path in sorted(root.glob("*/manifest.json")):
            raw, manifest = task9.checked(path)
            if manifest.get("binding", {}).get("contract") == base.CONTRACT and manifest.get(
                "status"
            ) in {"COMPLETE", "COMPLETE_WITH_QUALITY_GAPS"}:
                complete.append((path, task9.sha(raw), manifest))
        require(len(complete) == 1, "TASK981_REQUIRES_UNAMBIGUOUS_TASK98_SNAPSHOT")
        path, self.sha, self.manifest = complete[0]
        self.root = path.parent
        require(
            self.root.name == fingerprint(self.manifest["binding"])[:16]
            and Path(self.manifest["directory"]) == self.root
            and all(self.manifest[gate] is False for gate in base.GATES),
            "TASK981_BASELINE_SCOPE_CHANGED",
        )
        self.database = self.root / base.DATABASE
        self.database_sha = self.manifest["files"][base.DATABASE]
        self.coverage = self.csv("coverage_by_metric.csv")
        self.slots = self.csv("missingness_matrix.csv")
        self.benchmark = self.csv("pit_issuer_availability.csv")
        self.inventory = self.record("source_inventory.json")
        self.readiness = self.record("research_readiness.json")
        require(
            self.inventory["start"] == "2010-01-01"
            and re.fullmatch(r"20\d\d-\d\d-\d\d", self.inventory["end"])
            and self.manifest["counts"]["issuers"] == 50,
            "TASK981_BASELINE_HORIZON_CHANGED",
        )

    def record(self, name):
        return task9.checked(self.root / name, self.manifest["files"][name])[1]

    def csv(self, name):
        path = self.root / name
        require(digest(path) == self.manifest["files"][name], f"TASK981_BASELINE_HASH: {name}")
        with path.open(encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file))

    def open(self):
        return read_database(self.database, {}, self.database_sha)


def rule_tokens():
    shared = {
        function.__name__: inspect.getsource(function)
        for function in (
            rules.eligibility,
            rules.evaluate,
            rules.statement_proof,
            rules.read_proofs,
            rules.interval,
            rules.economic_scope,
            rules.occurrence_key,
            rules.observation_id,
        )
    }
    return {
        metric: fingerprint(
            {
                "code": shared,
                "rules": rules.catalog(metric) if metric in rules.RULES else rules.DEFERRED[metric],
                "exclusions": sorted(rules.NON_EQUIVALENT),
            }
        )
        for metric in base.quality.METRICS
    }


def load_rows(db, filing):
    rows = db.execute(
        """SELECT observation_id,metric,concept,taxonomy_namespace,definition,value,value_key,
                  unit_class,period_start,period_end,period_type,context,context_id,dimensions,
                  technical,accounting,document,document_sha256,source_line,document_ordinal,
                  conflict
           FROM observation WHERE filing=? AND in_range=1 AND current_period=1
           ORDER BY observation_id""",
        (filing["filing"],),
    )
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["metric"]].append(dict(row))
    return grouped


def assess(filing, grouped, selected):
    wanted = [
        row
        for metric in selected
        for row in grouped[metric]
        if row["accounting"] != "ACCOUNTING_QUALIFIED" and not rules.eligibility(row, filing)
    ]
    proofs = rules.read_proofs(filing, wanted) if wanted else {}
    output = {}
    for metric in selected:
        before = {
            row["observation_id"]: rules.eligibility(row, filing)
            for row in grouped[metric]
            if row["accounting"] != "ACCOUNTING_QUALIFIED"
        }
        decisions = rules.evaluate(filing, grouped[metric], metric, proofs)
        output[metric] = [
            row | {"base_causes": before[row["observation_id"]] or ["RULE_NOT_COVERED"]}
            for row in decisions
        ]
    return output


def fill(db, work, source, tokens):
    work.execute(
        """CREATE TABLE IF NOT EXISTS checkpoint(
        filing TEXT, metric TEXT, token TEXT NOT NULL, decisions TEXT NOT NULL,
        PRIMARY KEY(filing,metric)) WITHOUT ROWID"""
    )
    prior = dict(
        ((filing, metric), token)
        for filing, metric, token in work.execute("SELECT filing,metric,token FROM checkpoint")
    )
    for index, result in enumerate(db.execute("SELECT * FROM filing ORDER BY filing"), 1):
        filing = dict(result)
        ident = filing["filing"]
        binding = {
            metric: fingerprint([source.database_sha, ident, filing["token"], token])
            for metric, token in tokens.items()
        }
        pending = [m for m, token in binding.items() if prior.get((ident, m)) != token]
        if pending:
            grouped = load_rows(db, filing)
            outcome = assess(filing, grouped, pending)
            with work:
                work.executemany(
                    "INSERT OR REPLACE INTO checkpoint VALUES (?,?,?,?)",
                    [
                        (ident, m, binding[m], json.dumps(outcome[m], sort_keys=True))
                        for m in pending
                    ],
                )
        if index % 100 == 0:
            print(f"Task 9.8.1 | {index} | {filing['issuer']}", flush=True)


def snapshot(db, work, stage, source, binding, tokens):
    with closing(sqlite3.connect(stage / DATABASE)) as out:
        db.backup(out)
        out.row_factory = sqlite3.Row
        out.executescript(DECISIONS + VIEWS)
        with out:
            for metric, body in work.execute("SELECT metric,decisions FROM checkpoint"):
                base.insert_many(
                    out,
                    "research_decision",
                    [
                        decision
                        | {
                            "causes": json.dumps(decision["causes"]),
                            "base_causes": json.dumps(decision["base_causes"]),
                            "proof": json.dumps(decision["proof"]) if decision["proof"] else None,
                            "classification_sha256": tokens[metric],
                        }
                        for decision in json.loads(body)
                    ],
                )
            out.executemany(
                "INSERT INTO dataset_metadata VALUES (?,?)",
                [
                    ("task981_binding", json.dumps(binding)),
                    ("task981_gates", json.dumps(base.GATES)),
                ],
            )
        require(out.execute("PRAGMA quick_check").fetchone()[0] == "ok", "TASK981_EXPORT_INTEGRITY")
        require(
            out.execute("SELECT count(*) FROM accounting_qualified").fetchone()[0]
            == db.execute("SELECT count(*) FROM accounting_qualified").fetchone()[0],
            "TASK981_EXISTING_SCOPE_CHANGED",
        )
        result = reports.write(out, stage, source, binding, tokens)
    result["files"][DATABASE] = digest(stage / DATABASE)
    return result


def run(output=OUTPUT, *, source=None):
    source = source if source is not None else Baseline()
    tokens = rule_tokens()
    binding = {
        "contract": CONTRACT,
        "source_manifest_sha256": source.sha,
        "source_database_sha256": source.database_sha,
        "policy": rules.POLICY,
        "metric_rules_sha256": tokens,
        "code": fingerprint(
            [digest(Path(module.__file__)) for module in (rules, reports)]
            + [digest(Path(__file__))]
        ),
    }
    root = task9.filing.safe_directory(output)
    target = root / fingerprint(binding)[:16]
    with task9.stage_lock(root / ".run.lock"):
        if target.exists():
            _, result = task9.checked(target / "manifest.json")
            require(
                result["binding"] == binding
                and all(digest(target / name) == sha for name, sha in result["files"].items()),
                "TASK981_PUBLISHED_ARTIFACT_CHANGED",
            )
            return result
        base.storage(root)
        checkpoint = root / f"work-{source.database_sha[:16]}.sqlite3"
        if checkpoint.exists():
            task9.bulk.plain(checkpoint)
        with source.open() as db, closing(sqlite3.connect(checkpoint)) as work:
            db.row_factory = sqlite3.Row
            fill(db, work, source, tokens)
            with TemporaryDirectory(prefix=".publish-", dir=root) as temporary:
                stage = Path(temporary) / "snapshot"
                stage.mkdir()
                result = snapshot(db, work, stage, source, binding, tokens)
                result.update(directory=str(target), binding=binding, **base.GATES)
                publish(stage / "manifest.json", result)
                stage.rename(target)
    return result


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        result = run()
    except KeyboardInterrupt:
        result = {"status": "PARTIAL_BLOCKED", "reason": "INTERRUPTED"}
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        reason = str(exc)
        status = "PARTIAL_BLOCKED" if "RESERVE_REQUIRED" in reason else "FAILED"
        result = {"status": status, "reason": reason}
    print(task9.d6.json_bytes(result).decode("utf-8"), end="")
    return {"COMPLETE": 0, "COMPLETE_WITH_ACCOUNTING_GAPS": 0, "PARTIAL_BLOCKED": 2, "FAILED": 3}[
        result["status"]
    ]


if __name__ == "__main__":
    raise SystemExit(main())
