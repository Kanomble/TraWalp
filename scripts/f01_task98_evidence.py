"""Published recovery inputs and exact historical Accounting witnesses."""

import csv
import re
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import run_f01_task971 as recovery

# The historical runner initializes project imports.
# isort: split
import f01_task9_auto_admission as auto
import prepare_f01_accounting_handoff as handoff
from f01_readiness_inventory import digest, read_database
from f01_task96_contract import ARTIFACTS, REPO, RESEARCH, require, task9
from f01_task96_evidence import LINEAGES, READER, READER_SHA

from trading_system.data.canonical_facts import fingerprint
from trading_system.fundamentals.canonical_research import RULES

START = "2010-01-01"


def bound_csv(path, expected):
    task9.bulk.plain(path)
    require(digest(path) == expected, f"TASK98_INPUT_HASH: {path.name}")
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


class Sources:
    def __init__(self, root=recovery.OUTPUT, parent=recovery.parent_task.OUTPUT):
        complete = []
        for path in sorted(root.glob("*/manifest.json")):
            raw, candidate = task9.checked(path)
            if candidate.get("binding", {}).get("contract") == recovery.CONTRACT and candidate.get(
                "status"
            ) in {"COMPLETE", "COMPLETE_WITH_ACCEPTED_GAPS"}:
                complete.append((path, task9.sha(raw), candidate))
        require(len(complete) == 1, "TASK98_REQUIRES_UNAMBIGUOUS_COMPLETED_RECOVERY_MANIFEST")
        path, self.sha, manifest = complete[0]
        self.root = path.parent
        parent_sha = manifest["binding"]["parent_manifest_sha256"]
        require(
            re.fullmatch(r"[a-f0-9]{64}", parent_sha)
            and Path(manifest["directory"]) == self.root
            and self.root.name == fingerprint(manifest["binding"])[:16]
            and manifest["canonical_import_authorized"] is False
            and manifest["pit_trading_authorized"] is False,
            "TASK98_RECOVERY_SCOPE_CHANGED",
        )
        self.snapshot = parent / "reports" / parent_sha[:24]
        _, baseline = task9.checked(self.snapshot / "manifest.json", parent_sha)
        require(
            baseline["contract"] == recovery.parent_task.CONTRACT
            and baseline["canonical_import"] is False
            and baseline["pit_trading"] is False,
            "TASK98_BASELINE_SCOPE_CHANGED",
        )
        _, scope = task9.checked(parent / "scope.json", baseline["scope_fingerprint"])
        scope_ids = {recovery.filing_id(row): row for row in scope["filings"]}
        require(
            scope["plan"] == baseline["plan"]
            and scope["contract"] == recovery.parent_task.CONTRACT,
            "TASK98_PARENT_PLAN_CHANGED",
        )
        _, plan = task9.checked(
            self.root / "recovery_plan.json", manifest["files"]["recovery_plan.json"]
        )
        _, meta = task9.checked(self.root / "metadata.json", plan["metadata_sha256"])
        _, results = task9.checked(
            self.root / "recovery_results.json", manifest["files"]["recovery_results.json"]
        )
        _, gaps = task9.checked(
            self.root / "remaining_gaps.json", manifest["files"]["remaining_gaps.json"]
        )
        _, extractions = task9.checked(
            self.snapshot / "arelle_extraction_summary.json",
            baseline["files"]["arelle_extraction_summary.json"],
        )
        _, receipts = task9.checked(
            self.snapshot / "download_receipts.json", baseline["files"]["download_receipts.json"]
        )
        self.gaps = {row["filing"]: row for row in gaps}
        self.rows = bound_csv(
            self.root / "coverage_by_filing.csv", manifest["files"]["coverage_by_filing.csv"]
        )
        totals = manifest["totals"]
        valid = recovery.VALID_EXTRACTIONS
        require(
            plan["binding"] == results["binding"] == manifest["binding"]
            and results["status"] == manifest["status"]
            and results["totals"] == totals
            and {row["filing"] for row in self.rows} == scope_ids.keys()
            and len(self.rows) == len(scope_ids)
            and len({row["cik"] for row in self.rows}) == 50
            and results["filings"].keys() == scope_ids.keys()
            and len(gaps) == len(self.gaps) == totals["remaining_gaps"]
            and sum(gap["accepted_for_coverage_audit"] for gap in gaps) == totals["accepted_gaps"]
            and sum(gap["material_for_period_analysis"] for gap in gaps)
            == totals["material_period_gaps"]
            and sum(row["extraction_status"] in valid for row in self.rows)
            == totals["technical_extractions_including_reuse"]
            and sum(row["original_status"] == "ORIGINAL_VERIFIED" for row in self.rows)
            == totals["original_sets_verified"],
            "TASK98_RECOVERY_CENSUS_CHANGED",
        )
        self.items = {}
        self.labels = {}
        for row in self.rows:
            ident = row["filing"]
            previous = scope_ids[ident]
            result = results["filings"][ident]
            metadata = meta["rows"].get(ident)
            require(
                recovery.filing_id(row | {"accession": ident.split("/")[1]}) == ident
                and all(
                    row[name] == (previous[name] or "")
                    for name in (
                        "filed",
                        "form",
                        "acceptance_utc",
                    )
                )
                and row["issuer"] == previous["symbol_label"]
                and (metadata is None or metadata["report_date"] == row["reporting_period_end"])
                and row["evidence_status"] == result["status"]
                and (ident in self.gaps) == (row["extraction_status"] not in valid),
                f"TASK98_FILING_SCOPE_CHANGED: {ident}",
            )
            self.labels[row["cik"]] = row["issuer"]
            if row["extraction_status"] in valid:
                item = result.get("processing") or extractions[ident]
                self.items[ident] = (
                    item,
                    result.get("original_receipt") or receipts[ident],
                    metadata,
                )
        self.end = max(row["filed"] for row in self.rows)
        self.inventory = {
            "manifest": str(path),
            "manifest_sha256": self.sha,
            "parent_manifest_sha256": parent_sha,
            "scope_sha256": baseline["scope_fingerprint"],
            "scope": manifest["binding"],
            "start": START,
            "end": self.end,
            "end_basis": "MAX_BOUND_SEC_FILING_DATE",
            "filings": len(self.rows),
            "issuers": self.labels,
            "technical_totals": totals,
        }


def decimal_key(value):
    """Canonical Decimal equality with no rounding by the ambient Decimal context."""
    number = Decimal(value)
    require(number.is_finite(), "TASK98_NONFINITE_DECIMAL")
    sign, digits, exponent = number.as_tuple()
    if not any(digits):
        return "0"
    end = len(digits)
    while digits[end - 1] == 0:
        end -= 1
    return f"{sign}:{''.join(map(str, digits[:end]))}:{exponent + len(digits) - end}"


def occurrence(item):
    source = item.get("source") or {}
    return fingerprint(
        [
            source.get("sha256"),
            item.get("concept"),
            item.get("document_ordinal"),
            item.get("source_line"),
            item.get("context_id"),
            item.get("context"),
            item.get("unit"),
            item.get("decimals"),
            decimal_key(item["value"]),
        ]
    )


def fact_key(fact):
    return (
        fact["cik"],
        fact["accession_number"],
        fact["metric"],
        fact["tag"],
        fact["unit"],
        fact["period_start"],
        fact["period_end"],
        fact["filed"],
        decimal_key(fact["value"]),
    )


class HistoricalApprovals:
    """Reuse E.11 exact database intersections and E.13's published session proofs."""

    def __init__(self):
        _, reader = task9.checked(READER, READER_SHA)
        binding = reader["bindings"]
        e11_path = ARTIFACTS / "f01-accounting-e11-reviewed-20261122-195121.json"
        e12_path = ARTIFACTS / "f01-e13-fallback-reviewed-20261122-211700.json"
        _, e11 = task9.checked(e11_path, binding["e11_review_sha256"])
        _, e12 = task9.checked(e12_path, reader["approval_sha256"])
        require(
            reader["status"] == "PARITY_VERIFIED"
            and not reader["findings"]
            and not reader["candidate_preview_only"]
            and e11["contract"] == handoff.CONTRACT
            and e11["binding"]["e10_replay_sha256"] == handoff.E10_SHA
            and e11["decisions"] == dict.fromkeys(e11["rule_definitions"], "APPROVE_RESEARCH")
            and e12["binding"] == binding
            and set(reader["approved_rules"]) == set(e12["rule_definitions"]) == RULES
            and e12["decisions"] == dict.fromkeys(RULES, "APPROVE_RESEARCH"),
            "TASK98_HISTORICAL_APPROVAL_SCOPE_CHANGED",
        )
        _, trace = task9.checked(
            REPO / "reports/f01_accounting_policy_consolidation.json", handoff.E10_SHA
        )
        db_path = RESEARCH / "research-databases" / LINEAGES[1] / "f01-sec-candidate.sqlite3"
        fields = "cik,accession_number,metric,tag,unit,period_start,period_end,filed,value"
        with read_database(db_path, {}, reader["database_sha256"]) as db:
            require(
                db.execute("SELECT MAX(version) FROM fact_dataset").fetchone()[0]
                == binding["dataset_version"],
                "TASK98_E11_DATASET_VERSION_CHANGED",
            )
            stored = {
                (*row[:-1], decimal_key(row[-1]))
                for row in db.execute(f"SELECT {fields} FROM canonical_fact")
            }
        self.witnesses = defaultdict(dict)
        for ref, row in trace["source_facts"].items():
            fact, original = row["fact"], row["original"]
            if not original["matches"] or fact_key(fact) not in stored:
                continue
            ident = f"{fact['cik']}/{fact['accession_number']}"
            for match in original["matches"]:
                self.witnesses[ident][occurrence(match)] = {
                    "metric": fact["metric"],
                    "reference": ref,
                    "authority": "E11_RESEARCH_ONLY",
                    "trace_sha256": handoff.E10_SHA,
                    "approval_sha256": binding["e11_review_sha256"],
                    "reader_sha256": READER_SHA,
                    "filing_shard_sha256": original["filing_shard"],
                }
        self.e13_probes = reader["probes"]
        self.binding = {
            "database_sha256": reader["database_sha256"],
            "reader_sha256": READER_SHA,
            "e11_review_sha256": binding["e11_review_sha256"],
            "e12_review_sha256": reader["approval_sha256"],
            "e13_rules": sorted(RULES),
            "e13_dataset_id": binding["dataset_id"],
            "e13_probes": reader["probe_count"],
        }


def shard_ref(item):
    if ref := item.get("reused_shard"):
        return Path(ref["path"]), ref["sha256"]
    return recovery.coverage.extraction_path(item), item["shard_sha256"]


def filing_shard(ident, item):
    path, sha = shard_ref(item)
    _, shard = task9.checked(path, sha, limit=task9.filing.SHARD_LIMIT)
    key = shard.get("filing") or f"{shard.get('cik')}/{shard.get('accession')}"
    require(key == ident, f"TASK98_SHARD_IDENTITY_CHANGED: {ident}")
    if item.get("reused_shard"):
        require(
            item.get("reused_dts", {}).get("status") == "LOCAL_BOUND_DEPENDENCIES_MATCH",
            f"TASK98_ARCHIVED_DTS_UNBOUND: {ident}",
        )
    else:
        require(shard["status"] == "EXTRACTION_COMPLETE", "TASK98_INCOMPLETE_SHARD")
    return path, sha, shard


def accounting(ident, item, path, sha, shard):
    """Index scoped decisions by exact observation identity."""
    admitted, reasons = {}, {}
    if expected := item.get("accounting_sha256"):
        _, policy = task9.checked(Path(item["accounting_path"]), expected, task9.filing.SHARD_LIMIT)
        require(
            policy["contract"] == auto.CONTRACT
            and policy["ruleset"]["id"] == auto.RULESET_ID
            and policy["ruleset"]["version"] == auto.RULESET_VERSION
            and policy["binding"]["shard_sha256"] == sha
            and policy["binding"]["closure_sha256"] == item["closure_sha256"],
            "TASK98_V1_ACCOUNTING_BINDING_CHANGED",
        )
        decision = policy["filings"][ident]
        reasons = {k: v["reason"] for k, v in decision["accounting"].items()}
        reasons["source"] = decision["source"]["failures"]
        for metric, row in decision["accounting"].items():
            if witness := row["admitted"]:
                admitted[witness["original"]["observation_sha256"]] = {
                    "metric": metric,
                    "authority": auto.RULESET_ID,
                    "approval_sha256": expected,
                }
    for witness in item.get("archived_accounting", []):
        binding = witness["binding"]
        _, extraction = task9.checked(
            path.parent / "extraction-manifest.json", binding["extraction_sha256"]
        )
        require(
            binding["filing"] == ident
            and extraction["filings"][ident] == sha
            and extraction["source_sha256"] == binding["source_sha256"],
            "TASK98_ARCHIVED_ADMISSION_BINDING_CHANGED",
        )
        metric = witness["metric"]
        if expected := binding.get("auto_admission_sha256"):
            _, policy = task9.checked(path.parent / f"auto-admission-{expected}.json", expected)
            require(
                policy["binding"]["extraction_sha256"] == binding["extraction_sha256"],
                "TASK98_ARCHIVED_POLICY_BINDING_CHANGED",
            )
            value = policy["filings"][ident]["accounting"][metric]["admitted"]
            require(
                decimal_key(value["fact"]["value"]) == decimal_key(witness["value"]),
                "TASK98_ARCHIVED_VALUE_MISMATCH",
            )
            keys = [value["original"]["observation_sha256"]]
        else:
            expected = binding["accounting_review_sha256"]
            name = "nke-01-accounting-approved-task91.json"
            candidates = (task9.ARTIFACTS / name, ARTIFACTS / name)
            manual = next((candidate for candidate in candidates if candidate.is_file()), None)
            if manual is None:
                reasons[metric] = "ARCHIVED_MANUAL_REVIEW_UNAVAILABLE"
                continue
            _, review = task9.checked(manual, expected)
            require(
                review["decision"] == "APPROVED"
                and review["binding"]["extraction_sha256"] == binding["extraction_sha256"],
                "TASK98_MANUAL_REVIEW_BINDING_CHANGED",
            )
            keys = [
                oid
                for oid, row in review["filings"][ident]["facts"].items()
                if row["decision"] == "APPROVED"
                and row["metric"] == metric
                and decimal_key(row["expected_value"]) == decimal_key(witness["value"])
            ]
        require(len(keys) == 1, "TASK98_AMBIGUOUS_ARCHIVED_ADMISSION")
        admitted[keys[0]] = {
            "metric": metric,
            "authority": witness["authority"],
            "approval_sha256": expected,
            "receipt_id": witness["receipt_id"],
        }
    return admitted, reasons
