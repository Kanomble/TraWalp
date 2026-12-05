"""Verify sealed Research inputs for the issuer-shares audit."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import f01_task100_sources as sec
import f01_task1001_pipeline as expansion
from f01_readiness_inventory import read_database
from f01_task98_quality import bound_documents

from trading_system.data.canonical_paths import pinned_files

TASK99_ROOT = "f01-task99-sec-expansion-v1"
EXPANSION_ROOT = expansion.OUTPUT.name
MARKET_CONTRACT = "F01_TASK1003_HISTORICAL_MARKET_SECURITY_V1"
CLASS_CONTRACT = "F01_TASK1004_CAPITAL_STRUCTURE_REVIEW_V1"
READY = {
    "COMPLETE_WITH_ACCOUNTING_GAPS",
    "COMPLETE_WITH_EXTRACTION_GAPS",
    "COMPLETE_WITH_EXPANDED_COVERAGE",
}
SHA = re.compile(r"[a-f0-9]{64}")
PUBLICATION = re.compile(r"[a-f0-9]{24}")


class AwaitingSnapshot(ValueError):
    """A completed, explicitly pinned expansion is required."""


def safe_path(path):
    path = path.absolute()
    sec.require(
        not path.anchor.startswith("\\\\")
        and TASK99_ROOT not in {part.lower() for part in path.parts},
        "TASK1004_ACTIVE_ACQUISITION_PATH_EXCLUDED",
    )
    sec.file_state(path)
    return path


def local_evidence(path):
    """Unrelated explicit inputs cannot enter either active ingestion tree."""
    sec.require(
        EXPANSION_ROOT not in {part.lower() for part in path.absolute().parts},
        "TASK1004_ONLY_SEALED_EXPANSION_INPUTS_ALLOWED",
    )
    return safe_path(path)


def json_bound(path, digest, *, expansion_member=False):
    sec.require(isinstance(digest, str) and SHA.fullmatch(digest), "TASK1004_SHA256_REQUIRED")
    path = safe_path(path) if expansion_member else local_evidence(path)
    return sec.pinned_json(path, digest)[1]


def csv_bound(path, digest, *, expansion_member=False):
    path = safe_path(path) if expansion_member else local_evidence(path)
    with pinned_files({"data": path}) as streams:
        stream = streams["data"]
        sec.require(
            hashlib.file_digest(stream, "sha256").hexdigest() == digest,
            f"TASK1004_SOURCE_HASH_MISMATCH: {path.name}",
        )
        stream.seek(0)
        handle = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
        try:
            yield from csv.DictReader(handle)
        finally:
            handle.detach()


class Snapshot:
    def __init__(self, path, sha):
        if not path:
            raise AwaitingSnapshot("EXPLICIT_COMPLETED_MANIFEST_AND_SHA256_REQUIRED")
        path = path.absolute()
        names = [name.lower() for name in path.parts]
        if (
            path.name != "manifest.json"
            or not PUBLICATION.fullmatch(path.parent.name)
            or "audits" in names
            or (EXPANSION_ROOT in names and path.parent.parent.name.lower() != EXPANSION_ROOT)
        ):
            raise AwaitingSnapshot("SEALED_FUNDAMENTAL_PUBLICATION_REQUIRED")
        self.path, self.sha = path, sha
        try:
            self.manifest = json_bound(path, sha, expansion_member=True)
        except FileNotFoundError as exc:
            raise AwaitingSnapshot("COMPLETED_FUNDAMENTAL_MANIFEST_NOT_FOUND") from exc
        doc = self.manifest
        if (
            doc.get("contract") != expansion.CONTRACT
            or doc.get("status") not in READY
            or doc.get("audit_only") is not False
            or doc.get("adapter_eligible") is not True
        ):
            raise AwaitingSnapshot("SEALED_FUNDAMENTAL_PUBLICATION_REQUIRED")
        binding = doc["binding"]
        sec.require(
            doc["purpose"] == "RESEARCH_ONLY"
            and all(doc[g] is False for g in sec.GATES)
            and binding["audit_only"] is False
            and binding["legacy_fundamental_fallback"] is False
            and path.parent.name == doc["publication_id"] == expansion.fingerprint(binding)[:24],
            "TASK1004_EXPANSION_MANIFEST_BINDING_INVALID",
        )
        self.files = doc["files"]
        name = "processing_checkpoint_summary.json"
        summary = json_bound(path.with_name(name), self.files[name], expansion_member=True)
        if summary["pending"] != 0:
            raise AwaitingSnapshot("FUNDAMENTAL_PUBLICATION_HAS_PENDING_CHECKPOINTS")
        sec.require(summary["policy"] == binding["policy"], "TASK1004_EXPANSION_POLICY_MISMATCH")
        self.totals = self.published_totals()

    def published_totals(self):
        name = "raw_vs_qualified_coverage.csv"
        rows = csv_bound(self.path.with_name(name), self.files[name], expansion_member=True)
        matches = [r for r in rows if r["metric"] == "shares_outstanding"]
        sec.require(len(matches) == 1, "TASK1004_PUBLISHED_SHARES_COVERAGE_MISSING")
        wanted = ("raw", "numeric", "strict_original", "review", "unmapped_candidate")
        return {key: int(matches[0].get(key) or 0) for key in wanted}

    @contextmanager
    def database(self):
        path = safe_path(self.path.with_name(expansion.DATABASE))
        with read_database(path, {}, self.files[expansion.DATABASE]) as db:
            db.row_factory = sqlite3.Row
            binding = self.manifest["binding"]
            tokens = [tuple(row) for row in db.execute("SELECT id,token FROM filing ORDER BY id")]
            sec.require(
                tokens
                and all(token and SHA.fullmatch(token) for _, token in tokens)
                and expansion.fingerprint(tokens) == binding["checkpoint_sha256"]
                and not db.execute(
                    "SELECT 1 FROM filing WHERE policy IS NULL OR policy != ? LIMIT 1",
                    (binding["policy"],),
                ).fetchone()
                and {c: json.loads(s) for c, s in db.execute("SELECT id,source FROM cohort")}
                == binding["sources"],
                "TASK1004_EXPANSION_CHECKPOINT_BINDING_INVALID",
            )
            tables = {
                name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            sec.require(
                "visibility" in tables and "extraction" not in tables,
                "TASK1004_WORKING_DATABASE_SCHEMA_REFUSED",
            )
            yield db


def archived_shard(filing, binding):
    """The snapshot pins the exact immutable shard. Working databases are never consulted."""
    if not binding.get("path") or not binding.get("sha256"):
        return None, None
    cik, accession = filing["filing"].split("/")
    path = Path(binding["path"])
    filenames = {f"{accession}-extraction.json"}
    if binding.get("archived"):
        filenames.add(f"{cik}-{accession}.json")
    sec.require(
        path.name in filenames and SHA.fullmatch(binding["sha256"]),
        "TASK1004_SHARD_FILE_IDENTITY_INVALID",
    )
    path = safe_path(path)
    receipt = binding.get("receipt") or {}
    if "path" in receipt:
        receipt_path = Path(receipt["path"])
        sec.require(
            receipt_path.suffix == ".json" and SHA.fullmatch(receipt["sha256"]),
            "TASK1004_ORIGINAL_RECEIPT_UNBOUND",
        )
        # A published original receipt may live in the archived acquisition tree.
        sec.require(
            not {EXPANSION_ROOT, TASK99_ROOT}.intersection(
                part.lower() for part in receipt_path.absolute().parts
            ),
            "TASK1004_ACTIVE_RECEIPT_PATH_EXCLUDED",
        )
        safe_path(receipt_path)
    _, shard = expansion.task9.checked(
        path, binding["sha256"], limit=expansion.task9.filing.SHARD_LIMIT
    )
    key = shard.get("filing") or f"{shard.get('cik')}/{shard.get('accession')}"
    sec.require(
        key == filing["filing"]
        and (binding.get("archived") or shard["status"] == "EXTRACTION_COMPLETE"),
        "TASK1004_SHARD_FILING_BINDING_CHANGED",
    )
    if binding.get("original_sha256"):
        sec.require(
            expansion.fingerprint(receipt) == binding["original_sha256"]
            and receipt["documents"] == shard["source_documents"],
            "TASK1004_ORIGINAL_RECEIPT_SHARD_MISMATCH",
        )
    docs = bound_documents(filing["filing"], receipt, shard)
    return shard["observations"], docs


def class_evidence(path, sha, snapshot_sha):
    if not path:
        return {}
    body = json_bound(path, sha)
    sec.require(
        body["contract"] == CLASS_CONTRACT
        and body["fundamental_manifest_sha256"] == snapshot_sha
        and body["decision"] == "REVIEWED_RESEARCH_EVIDENCE"
        and body["prepared_by"].strip()
        and body["reviewed_by"].strip()
        and body["prepared_by"].strip().casefold() != body["reviewed_by"].strip().casefold()
        and bool(sec.stamp(body["reviewed_at"])),
        "TASK1004_CAPITAL_STRUCTURE_REVIEW_UNBOUND",
    )
    expected = body["files"]
    for name, digest in expected.items():
        sec.require(
            Path(name).name == name and SHA.fullmatch(digest),
            "TASK1004_CAPITAL_STRUCTURE_FILE_UNSAFE",
        )
        member = local_evidence(path.parent / name)
        sec.require(sec.sha(member) == digest, "TASK1004_CAPITAL_STRUCTURE_HASH_CHANGED")
    result = {}
    for row in body["filings"]:
        filing = row["filing"]
        reference = row["capital_structure_source"]
        price = row.get("price_basis_source")
        sec.require(
            filing not in result
            and row["cik"] == filing.partition("/")[0]
            and reference in expected
            and (not price or price in expected)
            and sec.stamp(row["publicly_available_at"]) <= sec.stamp(body["reviewed_at"]),
            "TASK1004_CAPITAL_STRUCTURE_SCOPE_INVALID",
        )
        result[filing] = row | {
            "capital_structure_sha256": expected[reference],
            "price_basis_sha256": expected.get(price),
        }
    return result


class Market:
    """Consume only Task 10.0.3's sealed audit and its existing Task 10.0 bundle."""

    status = "MARKET_SECURITY_EVIDENCE_NOT_BOUND"

    def __init__(self, path, sha, issuers, horizon, warmup):
        self.sha, self.proof, self.securities, self.bars = sha, {}, {}, {}
        self.diagnostics = {}
        if not path:
            return
        doc = json_bound(path, sha)
        sec.require(
            path.name == "source_evidence_manifest.json"
            and doc["contract"] == MARKET_CONTRACT
            and all(doc[g] is False for g in sec.GATES),
            "TASK1004_MARKET_AUDIT_BINDING_INVALID",
        )
        self.status = doc["status"]
        report = "corporate_actions_review.csv"
        for row in csv_bound(path.with_name(report), doc["files"][report]):
            symbol = row.get("symbol")
            if symbol:
                self.diagnostics.setdefault(symbol, []).append(
                    {
                        "dependency_status": "ARCHIVED_MARKET_CASE_DIAGNOSTIC_ONLY",
                        "market_case_status": row.get("status"),
                        "case_blockers": row.get("blockers"),
                        "case_observation": row.get("observation"),
                    }
                )
        if self.status != "MARKET_SECURITY_READY":
            sec.require(not doc.get("market_manifest"), "TASK1004_PARTIAL_MARKET_BUNDLE_REFUSED")
            return
        name = "market-bundle/manifest.json"
        sec.require(doc["market_manifest"] == name, "TASK1004_MARKET_BUNDLE_SCOPE_INVALID")
        market_path = path.parent / name
        json_bound(market_path, doc["files"][name])
        bound = sec.market_binding(market_path)
        for member in ("daily_bars.csv", "universe.json"):
            sec.require(
                bound["files"][member]["sha256"] == doc["files"][f"market-bundle/{member}"],
                "TASK1004_MARKET_MEMBER_BINDING_INVALID",
            )
        self.start, self.end, equities, self.bars, invalid = sec.market_inputs(
            bound, issuers, horizon, warmup=warmup
        )
        sec.require(not invalid, "TASK1004_MARKET_BARS_INVALID")
        self.securities = {s.company.cik: s for s in equities.values() if s.company.symbol != "SPY"}
        for cik, item in self.securities.items():
            path_str, _, digest_id = item.corporate_action_reference.rpartition("#sha256=")
            digest, _, security_id = digest_id.partition(":")
            sec.require(
                security_id == item.epoch.stable_security_identity
                and doc["binding"]["inputs"].get(path_str) == digest,
                "TASK1004_ACTIONS_ORIGINAL_BINDING_MISSING",
            )
            self.proof[cik] = json_bound(Path(path_str), digest)[security_id]
