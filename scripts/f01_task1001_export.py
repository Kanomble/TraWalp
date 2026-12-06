"""Publish version-qualified observations and consume them in the existing SEC preflight."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path

import f01_task100_sources as sec
import f01_task1001_pipeline as pipeline
import f01_task1001_rules as rules
from f01_readiness_inventory import read_database
from f01_task98_quality import ORIGINAL_FORMS, publication
from run_f01_task982 import pinned_json

from trading_system.models.fundamentals import FundamentalFact
from trading_system.research.sec_champion_inputs import (
    EXISTING,
    EXPANDED,
    NY,
    RESEARCH,
    STRICT,
    SecObservation,
    Selection,
)

EXPORT_SCHEMA = """
DROP TABLE IF EXISTS visibility;
CREATE TABLE visibility (
    filing TEXT NOT NULL, id TEXT NOT NULL, start TEXT, stop TEXT, status TEXT NOT NULL,
    PRIMARY KEY (filing,id)
) WITHOUT ROWID;
CREATE VIEW IF NOT EXISTS existing_accounting AS
SELECT observation.*, visibility.start, visibility.stop FROM observation JOIN visibility
USING(filing,id) WHERE observation.status='EXISTING_ACCOUNTING_QUALIFIED'
  AND visibility.status='FIRST_ORIGINAL';
CREATE VIEW IF NOT EXISTS verified_research AS
SELECT observation.*, visibility.start, visibility.stop FROM observation JOIN visibility
USING(filing,id) WHERE observation.status='RESEARCH_VERIFIED'
  AND visibility.status='FIRST_ORIGINAL';
CREATE VIEW IF NOT EXISTS review_observations AS
SELECT observation.*, visibility.status AS version_status FROM observation
LEFT JOIN visibility USING(filing,id)
WHERE visibility.status IS NULL OR visibility.status!='FIRST_ORIGINAL';
"""


def version_bounds(row, filing, relatives, revisions):
    eligible = [
        other
        for other in relatives
        if other["form"] in ORIGINAL_FORMS
        and other["reporting_period_end"] == filing["reporting_period_end"]
    ]
    ordered = sorted((publication(other) or "", other["filing"]) for other in eligible)
    if not ordered or ordered[0] != (row["accepted"], filing["filing"]):
        return None, None, "ORIGINAL_ORDER_UNRESOLVED"
    if len(ordered) > 1 and ordered[1][0] <= row["accepted"]:
        return None, None, "ORIGINAL_ORDER_UNRESOLVED"
    bounds = []
    for other in relatives:
        if other["filing"] == filing["filing"]:
            continue
        if not other["reporting_period_end"] and other["filed"] < filing["filed"]:
            continue
        stamp = publication(other)
        if stamp is None:
            if other["filed"] > filing["filed"]:
                # The earlier original remains usable only before the uncertain filing day.
                stamp = local_day_start(other["filed"])
            else:
                return None, None, "RELATED_VERSION_TIME_UNRESOLVED"
        if stamp <= row["accepted"]:
            return None, None, "RELATED_VERSION_ORDER_UNRESOLVED"
        bounds.append(stamp)
    for other in revisions:
        stamp = other["accepted"] or local_day_start(other["filed"])
        if not stamp or stamp <= row["accepted"]:
            if other["filed"] >= filing["filed"]:
                return None, None, "COMPARATIVE_VERSION_ORDER_UNRESOLVED"
            continue
        bounds.append(stamp)
    return row["accepted"], min(bounds, default=None), "FIRST_ORIGINAL"


def local_day_start(day):
    return (
        (
            datetime.combine(date.fromisoformat(day), time.min, NY)
            .astimezone(UTC)
            .isoformat(timespec="microseconds")
        )
        if day
        else None
    )


def snapshot(work, path, *, cohorts=None):
    with closing(sqlite3.connect(path)) as target, target:
        work.backup(target)
        target.row_factory = sqlite3.Row
        if cohorts is not None:
            marks = ",".join("?" for _ in cohorts)
            target.execute(f"DELETE FROM filing WHERE cohort NOT IN ({marks})", cohorts)
            target.execute(f"DELETE FROM cohort WHERE id NOT IN ({marks})", cohorts)
            for (table,) in target.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND "
                "name IN ('observation','inventory','ingestion_dts_review')"
            ).fetchall():
                target.execute(f"DELETE FROM {table} WHERE filing NOT IN (SELECT id FROM filing)")
        target.executescript(EXPORT_SCHEMA)
        filings = {
            row["id"]: json.loads(row["metadata"])
            for row in target.execute("SELECT id,metadata FROM filing")
        }
        groups = {}
        uncertain = {}
        for r in target.execute("SELECT id,cik,version_group FROM filing ORDER BY id"):
            groups.setdefault((r["cik"], r["version_group"]), []).append(filings[r["id"]])
            if not filings[r["id"]]["reporting_period_end"]:
                key = r["cik"], filings[r["id"]]["form"].removesuffix("/A")
                uncertain.setdefault(key, []).append(filings[r["id"]])
        found = target.execute(
            "SELECT o.*, f.cik, f.version_group FROM observation o JOIN filing f ON f.id=o.filing "
            "WHERE o.status IN (?,?) ORDER BY o.filing,o.id",
            (rules.STRICT, rules.RESEARCH),
        )
        for row in found:
            revisions = [
                {"accepted": changed["accepted"], "filed": filings[changed["filing"]]["filed"]}
                for changed in target.execute(
                    "SELECT filing,accepted FROM observation WHERE aspect=? AND revision_witness=1 "
                    "AND filing<>? AND value_key<>?",
                    (row["aspect"], row["filing"], row["value_key"]),
                )
            ]
            filing = filings[row["filing"]]
            unresolved = uncertain.get((row["cik"], filing["form"]), [])
            interval = version_bounds(
                row, filing, groups[row["cik"], row["version_group"]] + unresolved, revisions
            )
            target.execute(
                "INSERT INTO visibility VALUES (?,?,?,?,?)", (row["filing"], row["id"], *interval)
            )
        target.execute("DROP TABLE extraction")


def observations(db):
    rows = []
    diagnostics = Counter()
    for row in db.execute(
        "SELECT o.*, v.start, v.stop, v.status AS version, f.metadata, f.binding "
        "FROM observation o JOIN visibility v USING(filing,id) JOIN filing f ON f.id=o.filing "
        "ORDER BY o.filing,o.id"
    ):
        diagnostics[row["metric"], row["version"]] += 1
        if row["version"] != "FIRST_ORIGINAL":
            continue
        raw = json.loads(row["evidence"])
        meta = json.loads(row["metadata"])
        binding = json.loads(row["binding"])
        cik, accession = row["filing"].split("/")
        start, accepted = sec.stamp(row["start"]), sec.stamp(raw["accepted"])
        stop = sec.stamp(row["stop"]) if row["stop"] else None
        sec.require(
            cik == meta["cik"]
            and sec.ACCESSION.fullmatch(accession)
            and raw["source"]["cik"] == cik
            and raw["source"]["accession"] == accession
            and sec.HEX.fullmatch(raw["source"]["sha256"])
            and sec.HEX.fullmatch(binding["sha256"])
            and raw["accepted"] == publication(meta, raw["source"])
            and raw["definition"]
            and raw["dimensionless"]
            and raw["proof"]
            and start >= accepted
            and (stop is None or stop > start)
            and raw["unit"] == rules.expected_unit(row["metric"]),
            "TASK1001_EXPORTED_OBSERVATION_BINDING_INVALID",
        )
        fact = FundamentalFact(
            cik=cik,
            symbol=meta["issuer"],
            metric=row["metric"],
            taxonomy=raw["taxonomy"],
            tag=raw["tag"],
            unit=raw["unit"],
            value=Decimal(raw["value"]),
            period_start=raw["period_start"],
            period_end=raw["period_end"],
            filed=meta["filed"],
            accession_number=accession,
            form=meta["form"],
            fiscal_period=raw["fiscal_period"] or None,
        )
        rows.append(
            SecObservation(
                fact,
                EXISTING if row["status"] == rules.STRICT else RESEARCH,
                rules.series_definition(raw),
                accepted,
                start,
                stop,
                pipeline.json_text(
                    {
                        "observation_id": row["id"],
                        "filing": row["filing"],
                        "source": raw["source"],
                        "shard_sha256": binding["sha256"],
                        "proof": raw["proof"],
                        "rule": rules.POLICY,
                        "reason": raw["reason"],
                        "concept": raw["concept"],
                    }
                ),
            )
        )
    return rows, {
        "version_by_metric": {f"{m}:{code}": n for (m, code), n in diagnostics.items()},
        "input_by_metric": dict(Counter(r.fact.metric for r in rows)),
    }


class PairedBook:
    """Prevent component sums when the legacy interface selects incompatible witnesses."""

    def __init__(self, rows, mode):
        self.base = sec.book(rows, mode)
        self.quality = self.base.quality
        self.by_cik = self.base.by_cik

    def select(self, cik, session):
        selected = self.base.select(cik, session)
        paired = {}
        for row in selected.rows:
            if row.fact.metric in rules.COMPONENTS:
                proof = json.loads(row.reference)["proof"]
                key = row.fact.accession_number, tuple(proof["members"]), proof["role"]
                paired.setdefault(key, []).append(row)
        rejected = {
            row.reference
            for members in paired.values()
            if len(members) != 2
            or {row.fact.metric for row in members}
            not in ({"debt_current", "debt_noncurrent"}, {"depreciation", "amortization"})
            for row in members
        }
        if not rejected:
            return selected
        return Selection(
            tuple(row for row in selected.rows if row.reference not in rejected),
            selected.excluded | {"UNPAIRED_COMPONENT": len(rejected)},
        )


class Published(sec.Published):
    """Explicit, independent Task 10.0 source. No read of its default fundamental exports."""

    def __init__(self, artifacts, manifest_path):
        path = manifest_path.absolute()
        sec.file_state(path)
        sha, manifest = pinned_json(path)
        sec.require(
            manifest["contract"] == pipeline.CONTRACT
            and manifest["adapter_eligible"] is True
            and not manifest["audit_only"]
            and manifest["purpose"] == "RESEARCH_ONLY"
            and all(manifest[g] is False for g in sec.GATES)
            and path.parent.name == manifest["publication_id"]
            and manifest["publication_id"] == pipeline.fingerprint(manifest["binding"])[:24],
            "TASK1001_COMPLETED_RESEARCH_MANIFEST_REQUIRED",
        )
        self.binding = {"task1001": {"manifest": str(path), "sha256": sha}}
        self.manifests, self.roots = {"task1001": manifest}, {"task1001": path.parent}
        self.end = date.fromisoformat(manifest["binding"]["end"])
        self.bind_database("task1001", pipeline.DATABASE)
        for name, relative, expected in (
            ("task95", sec.READINESS, sec.READINESS_SHA),
            ("task983", sec.PIT, sec.PIT_SHA),
        ):
            required = artifacts / relative / "manifest.json"
            actual, bound = pinned_json(required, expected)
            self.manifests[name], self.roots[name] = bound, required.parent
            self.binding[name] = {"manifest": str(required), "sha256": actual}

    def facts(self, qualities):
        binding = self.binding["task1001"]
        with read_database(Path(binding["database"]), {}, binding["db_sha256"]) as database:
            database.row_factory = sqlite3.Row
            rows, counts = observations(database)
            counts["filing_acceptance"] = dict(
                database.execute(
                    "SELECT CASE WHEN json_extract(metadata,'$.acceptance_utc')='' "
                    "THEN 'ACCEPTANCE_UNVERIFIED' ELSE 'ACCEPTANCE_RECORDED' END,count(*) "
                    "FROM filing GROUP BY 1"
                )
            )
            issuers = dict(database.execute("SELECT cik,min(issuer) FROM filing GROUP BY cik"))
        return (
            {quality: PairedBook(rows, quality) for quality in qualities},
            {"task1001": counts},
            issuers,
        )


MODES = STRICT, EXPANDED
