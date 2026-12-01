#!/usr/bin/env python3
"""Recover the bound Task-9.7 historical SEC gaps and publish an offline coverage audit."""

import argparse
import csv
import io
import re
import subprocess
import xml.etree.ElementTree as ET
from collections import defaultdict
from contextlib import ExitStack
from functools import partial
from pathlib import Path
from zipfile import BadZipFile

import run_f01_task97 as parent_task

# The historical acquisition entry point initializes source and script imports.
# isort: split
import f01_task971_coverage as coverage
import f01_task971_sources as sources
from f01_readiness_inventory import STAGE_DATABASE, digest, read_database
from f01_task96_contract import ARTIFACTS, STAGING, current_code, key, publish, require, task9
from f01_task96_process import extract

from trading_system.config import load_settings
from trading_system.data.canonical_facts import fingerprint

OUTPUT = ARTIFACTS / "f01-task971-recovery-v1"
CONTRACT = "F01_TASK971_HISTORICAL_SEC_RECOVERY_V1"
POLICY = {
    "tier_1": ["XBRL_US_2009", "FASB_2022Q3", "SEC_TRANSIENT"],
    "tier_2": ["OTHER_EXTRACTION"],
    "tier_3": ["METADATA_REVIEW"],
    "publication_routes": sources.FAMILIES,
    "max_additional_sec_requests_per_resource": sources.SEC_ATTEMPTS,
    "max_taxonomy_attempts_per_publication_url": sources.TAXONOMY_ATTEMPTS,
    "max_retry_wait_seconds": 60,
    "storage_reserve_bytes": sources.RESERVE,
}
GATES = {"canonical_import_authorized": False, "pit_trading_authorized": False}
VALID_EXTRACTIONS = {"EXTRACTION_COMPLETE", "EXTRACTION_REUSED_ARCHIVED"}


def filing_id(row):
    cik, accession = key(row)
    require(
        re.fullmatch(r"[0-9]{10}", cik) and re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession),
        "RECOVERY_INVALID_FILING_ID",
    )
    return f"{cik}/{accession}"


class Baseline:
    def __init__(self, parent):
        self.parent = parent
        _, latest = task9.checked(parent / "manifest.json")
        sha = latest["manifest_sha256"]
        require(re.fullmatch(r"[a-f0-9]{64}", sha), "INVALID_TASK97_MANIFEST_HASH")
        self.snapshot = parent / "reports" / sha[:24]
        _, self.manifest = task9.checked(self.snapshot / "manifest.json", sha)
        require(
            latest == self.manifest | {"directory": str(self.snapshot), "manifest_sha256": sha}
            and self.manifest["contract"] == parent_task.CONTRACT
            and self.manifest["status"]
            in {"COMPLETE", "ACQUISITION_COMPLETE_PROCESSING_PARTIAL", "PARTIAL_BLOCKED"}
            and self.manifest["canonical_import"] is False
            and self.manifest["pit_trading"] is False,
            "INVALID_TASK97_BASELINE",
        )
        self.sha = sha

    def inputs(self):
        _, scope = task9.checked(self.parent / "scope.json", self.manifest["scope_fingerprint"])
        plan = parent_task.workflow.Plan()
        require(
            scope["contract"] == parent_task.CONTRACT
            and scope["plan"] == self.manifest["plan"] == plan.binding(),
            "RECOVERY_PARENT_PLAN_CHANGED",
        )
        scope_rows = {filing_id(row): row for row in scope["filings"]}
        require(
            len(scope_rows) == len(scope["filings"])
            and {key(row) for row in scope_rows.values()} == plan.filings.keys()
            and len({row["cik"] for row in scope_rows.values()}) == 50,
            "RECOVERY_COHORT_CHANGED",
        )
        _, filings = self.report("filing_coverage.csv", decode=False)
        rows = {
            filing_id(row): row
            for row in csv.DictReader(io.StringIO(filings.decode("utf-8"), newline=""))
        }
        _, gaps = self.report("blocked_filings.json")
        _, evidence = self.report("arelle_extraction_summary.json")
        _, receipts = self.report("download_receipts.json")
        require(rows.keys() == scope_rows.keys(), "RECOVERY_FILING_COVERAGE_SCOPE_CHANGED")
        require(
            all(
                rows[ident]["extraction_status"] == item["extraction_status"]
                and rows[ident]["original_status"] == item["original_status"]
                for ident, item in evidence.items()
            )
            and set(receipts)
            == {
                ident
                for ident, row in rows.items()
                if row["original_status"] == "ORIGINAL_VERIFIED"
            },
            "RECOVERY_BASELINE_EVIDENCE_CHANGED",
        )
        return plan, scope_rows, rows, gaps, evidence, receipts

    def report(self, name, *, decode=True):
        path = self.snapshot / name
        sha = self.manifest["files"][name]
        if decode:
            return task9.checked(path, sha)
        task9.bulk.plain(path)
        raw = path.read_bytes()
        require(task9.sha(raw) == sha, f"RECOVERY_REPORT_HASH_MISMATCH: {name}")
        return sha, raw


def recovery_cases(rows, gaps):
    cases = {}
    for gap in gaps:
        ident = gap["filing"]
        row = rows[ident]
        if row["extraction_status"] in VALID_EXTRACTIONS:
            continue
        uris = gap["uris"]
        families = {sources.family(uri) for uri in uris}
        if row["scope"] == "SEPARATE_REVIEW":
            group = "METADATA_REVIEW"
        elif row["original_status"] == "ORIGINAL_VERIFIED":
            group = (
                next(iter(families))
                if len(families) == 1 and None not in families
                else "OTHER_EXTRACTION"
            )
        elif re.match(r"SEC_HTTP_50[24]: ", gap["reason"]):
            group = "SEC_TRANSIENT"
        else:
            group = "UNRECOGNIZED"
        require(ident not in cases, "DUPLICATE_RECOVERY_FILING")
        cases[ident] = gap | {"group": group}
    require(
        cases.keys()
        == {
            ident
            for ident, row in rows.items()
            if row["extraction_status"] not in VALID_EXTRACTIONS
        },
        "RECOVERY_GAP_CENSUS_CHANGED",
    )
    return cases


def unresolved_dependencies(cases, evidence, group):
    wanted = defaultdict(set)
    for ident, case in cases.items():
        if case["group"] != group:
            continue
        item = evidence[ident]
        _, closure = task9.checked(Path(item["closure_path"]), item["closure_sha256"])
        require(
            closure["source_sha256"] == item["source_sha256"]
            and closure["arelle_version"] == task9.filing.ARELLE_VERSION,
            "RECOVERY_PARENT_CLOSURE_BINDING_CHANGED",
        )
        for uri in case["uris"]:
            entry = closure["filings"][ident][uri]
            require(entry["status"] != "BOUND", "RECOVERY_URI_ALREADY_BOUND_IN_CLOSURE")
            wanted[uri].update(entry.get("import_namespaces", ()))
    return {uri: sorted(namespaces) for uri, namespaces in sorted(wanted.items())}


def offline_diagnosis(ident, case, item):
    if not item or not item.get("closure_path"):
        return {"category": "UNDETERMINED", "reason": case["reason"]}
    _, closure = task9.checked(Path(item["closure_path"]), item["closure_sha256"])
    entries = closure["filings"][ident]
    missing = [uri for uri, state in entries.items() if state["status"] == "MISSING_EVIDENCE"]
    if closure["status"] != "TAXONOMY_CLOSURE_READY":
        return {
            "category": "MISSING_LOCAL_RESOURCE" if missing else "INVALID_DTS_CLOSURE",
            "reason": case["reason"],
            "missing_uris": sorted(missing),
        }
    job = Path(item["offline_evidence_path"])
    for path in sorted(job.glob(f"{ident.split('/')[1]}-quarantine-*.json")):
        raw, details = task9.checked(path, limit=task9.filing.SHARD_LIMIT)
        require(
            path.stem.endswith(task9.sha(raw)[:12]) and details["filing"] == ident,
            "RECOVERY_QUARANTINE_HASH_MISMATCH",
        )
        codes = sorted({issue["code"] for issue in details["issues"]})
        if codes:
            is_inline = any(code.startswith("ix11.") for code in codes)
            return {
                "category": "INCONSISTENT_INLINE_EVIDENCE" if is_inline else "ARELLE_PARSING",
                "reason": "Existing worker rejected the filing; no proven safe correction.",
                "issue_codes": codes,
                "evidence_path": str(path),
                "evidence_sha256": task9.sha(raw),
            }
    return {"category": "UNDETERMINED", "reason": case["reason"]}


def read_or_create(path, create):
    if path.exists():
        return task9.checked(path)[1]
    result = create()
    publish(path, result)
    return result


class Recovery:
    def __init__(self, baseline, root, binding):
        self.baseline, self.root, self.binding = baseline, root, binding
        self.dirs = {
            name: task9.filing.safe_directory(root / name)
            for name in (
                "families",
                "filings",
                "taxonomy",
                "responses",
                "originals",
                "dts",
                "audit",
            )
        }
        self.agent = None

    def client(self, *, sec):
        if self.agent is None:
            try:
                self.agent = load_settings().require_sec_user_agent()
            except (ValueError, RuntimeError) as exc:
                raise sources.RecoveryBlocked("SEC_USER_AGENT_CONFIGURATION_REQUIRED") from exc
        return sources.client_for(self.root, self.agent, sec=sec)

    def recover_family(self, wanted, group):
        events = []
        for url in sources.FAMILIES[group]:
            resolver = sources.Resolver(self.dirs["taxonomy"])
            missing = {
                uri: expected
                for uri, expected in wanted.items()
                if (
                    group == "XBRL_US_2009"
                    or uri == (sources.GAAP_SUPPLEMENT if url == sources.ARCHIVE_2022Q3 else url)
                )
                and not resolver.read(uri)
            }
            if not missing:
                continue

            def attempt(url=url, missing=missing, resolver=resolver):
                try:
                    raw, receipt = sources.release_bytes(
                        url,
                        self.baseline.parent,
                        self.dirs["responses"],
                        lambda: self.client(sec=False),
                    )
                except sources.SourceUnavailable as exc:
                    return {"url": url, "status": "UNAVAILABLE", "reason": str(exc)}
                try:
                    entries = sources.release_entries(url, raw, missing)
                except (ValueError, ET.ParseError, BadZipFile) as exc:
                    return {
                        "url": url,
                        "status": "RELEASE_REJECTED",
                        "reason": str(exc),
                        "receipt": receipt,
                    }
                for uri, (_, entry) in entries.items():
                    existing = resolver.read(uri)
                    require(
                        not existing or existing[1]["sha256"] == entry["sha256"],
                        f"RECOVERY_CACHE_CONFLICT: {uri}",
                    )
                bound = sources.tax.store(self.dirs["taxonomy"], raw, url, entries, receipt)
                return {"url": url, "status": "BOUND", "binding": bound}

            path = self.dirs["families"] / f"source-{fingerprint(url)}.json"
            events.append(read_or_create(path, attempt))
        resolver = sources.Resolver(self.dirs["taxonomy"])
        resolved = resolver.closure(wanted)
        return {
            "requested_uris": wanted,
            "sources": events,
            "closure": resolved,
            "direct_uris_bound": sorted(
                uri for uri in wanted if resolved[uri]["status"] == "BOUND"
            ),
        }

    def run(self):
        plan, scope, rows, gaps, evidence, receipts = self.baseline.inputs()
        cases = recovery_cases(rows, gaps)

        def metadata():
            resolved, blocked = plan.metadata(list(scope.values()))
            return {
                "rows": {filing_id(row): row for row in resolved.values()},
                "blocked": {"/".join(pair): reason for pair, reason in blocked.items()},
            }

        metadata = read_or_create(self.root / "metadata.json", metadata)
        meta = metadata["rows"]
        workplan = read_or_create(
            self.root / "recovery_plan.json",
            lambda: {
                "binding": self.binding,
                "policy": POLICY,
                "filings": cases,
                "metadata_sha256": digest(self.root / "metadata.json"),
                "families": {
                    group: unresolved_dependencies(cases, evidence, group)
                    for group in sources.FAMILIES
                },
                **GATES,
            },
        )
        require(
            workplan["binding"] == self.binding
            and workplan["filings"] == cases
            and digest(self.root / "metadata.json") == workplan["metadata_sha256"],
            "RECOVERY_PLAN_CHANGED",
        )
        families = {}
        for group, wanted in workplan["families"].items():
            families[group] = read_or_create(
                self.dirs["families"] / f"{group}.json",
                partial(self.recover_family, wanted, group),
            )
        resolver = sources.Resolver(self.dirs["taxonomy"])
        results = {}
        priorities = {
            group: index
            for index, group in enumerate(POLICY["tier_1"] + POLICY["tier_2"] + POLICY["tier_3"])
        }
        ordered = sorted(
            cases, key=lambda ident: (priorities.get(cases[ident]["group"], 99), ident)
        )
        with ExitStack() as stack:
            db = None
            for index, ident in enumerate(ordered, 1):
                path = self.dirs["filings"] / (ident.replace("/", "-") + ".json")
                if path.exists():
                    result = task9.checked(path)[1]
                    require(result["filing"] == ident, "RECOVERY_CHECKPOINT_CHANGED")
                else:
                    if index == 1 or index % 20 == 0:
                        print(f"Task 9.7.1 | {index}/{len(ordered)} | {ident}", flush=True)

                    def process(row, original):
                        nonlocal db
                        if db is None:
                            db = stack.enter_context(
                                read_database(
                                    STAGING / "companyfacts-staging.sqlite3", {}, STAGE_DATABASE
                                )
                            )
                        return extract(
                            row,
                            original,
                            self.baseline.sha,
                            self.binding["code"],
                            resolver,
                            db,
                            shard_root=self.dirs["dts"],
                        )

                    result = self.recover_filing(
                        ident,
                        cases[ident],
                        meta.get(ident),
                        families,
                        evidence.get(ident),
                        receipts.get(ident),
                        process,
                    )
                    publish(path, result)
                results[ident] = result
        return coverage.report(
            self, rows, meta, scope, results, evidence, receipts, families, GATES
        )

    def recover_filing(self, ident, case, row, families, evidence, receipt, process):
        group = case["group"]
        base = {"filing": ident, "group": group, "baseline_reason": case["reason"]}
        if group == "METADATA_REVIEW":
            return base | {
                "status": "DEFERRED_MANUAL_REVIEW",
                "reason": (
                    "Bound filing metadata available; original/amendment precedence and visibility "
                    "require separate evidence."
                    if row
                    else "Filing metadata remain ambiguous."
                ),
            }
        if not row or group == "UNRECOGNIZED":
            return base | {
                "status": "UNRESOLVED_MATERIAL_GAP",
                "reason": "No uniquely bound filing metadata or applicable recovery policy.",
            }
        if group == "OTHER_EXTRACTION":
            return base | {
                "status": "DEFERRED_COMPLEX_REPAIR",
                "diagnosis": offline_diagnosis(ident, case, evidence),
            }
        if group in families:
            missing = sorted(set(case["uris"]) - set(families[group]["direct_uris_bound"]))
            if missing:
                unavailable = any(x["status"] == "UNAVAILABLE" for x in families[group]["sources"])
                return base | {
                    "status": (
                        "DEFERRED_SOURCE_UNAVAILABLE" if unavailable else "UNRESOLVED_MATERIAL_GAP"
                    ),
                    "reason": "Exact release members or import bindings remain unavailable.",
                    "missing_uris": missing,
                }
        try:
            scope_sha = self.baseline.manifest["scope_fingerprint"]
            if group in families:
                original = sources.original_from_receipt(
                    self.baseline.parent, row, receipt, scope_sha
                )
                require(
                    fingerprint(original) == evidence["source_sha256"], "RECOVERY_ORIGINAL_CHANGED"
                )
            else:
                previous = self.baseline.parent / "receipts" / (ident.replace("/", "-") + ".json")
                if previous.exists():
                    original = sources.original_from_receipt(
                        self.baseline.parent,
                        row,
                        {"path": str(previous), "sha256": digest(previous)},
                        scope_sha,
                    )
                else:
                    original = sources.recover_original(
                        self.baseline.parent,
                        self.dirs["originals"],
                        row,
                        lambda: self.client(sec=True),
                    )
        except sources.SourceUnavailable as exc:
            return base | {"status": "DEFERRED_SOURCE_UNAVAILABLE", "reason": str(exc)}
        except sources.RecoveryBlocked:
            raise
        except (ValueError, FileNotFoundError) as exc:
            return base | {
                "status": "UNRESOLVED_MATERIAL_GAP",
                "reason": str(exc),
                "original_status": "ORIGINAL_REVERIFICATION_FAILED",
            }
        if group == "SEC_TRANSIENT":
            folder = task9.filing.safe_directory(self.dirs["originals"] / row["cik"])
            folder = task9.filing.safe_directory(folder / row["accession"])
            receipt_path = folder / "filing-receipt.json"
            sha = publish(
                receipt_path,
                {
                    "filing": ident,
                    "original": original,
                    "binding": self.binding,
                },
            )
            base["original_receipt"] = {"path": str(receipt_path), "sha256": sha}
        sources.space(self.root)
        try:
            item = process(row, original)
        except (ET.ParseError, subprocess.TimeoutExpired) as exc:
            return base | {
                "status": "UNRESOLVED_MATERIAL_GAP",
                "original_verified": True,
                "reason": f"{type(exc).__name__}: {exc}",
            }
        status = (
            "RECOVERED"
            if item.get("extraction_status") == "EXTRACTION_COMPLETE"
            else "UNRESOLVED_MATERIAL_GAP"
        )
        _, closure = task9.checked(Path(item["closure_path"]), item["closure_sha256"])
        return base | {
            "status": status,
            "reason": item.get("reason", item["status"]),
            "original_verified": True,
            "dts_complete": closure["status"] == "TAXONOMY_CLOSURE_READY",
            "processing": item,
        }


def run(parent=parent_task.OUTPUT, output=OUTPUT):
    baseline = Baseline(parent)
    code = fingerprint(
        {
            path.name: digest(path)
            for path in (
                Path(__file__),
                Path(sources.__file__),
                Path(coverage.__file__),
                Path(parent_task.reporting.__file__),
                Path(sources.tax.__file__),
            )
        }
        | {"task96": current_code()}
    )
    binding = {"contract": CONTRACT, "parent_manifest_sha256": baseline.sha, "code": code}
    root = task9.filing.safe_directory(output)
    job = task9.filing.safe_directory(root / fingerprint(binding)[:16])
    with task9.stage_lock(job / ".run.lock"):
        final = job / "manifest.json"
        if final.exists():
            _, report = task9.checked(final)
            require(report["binding"] == binding, "RECOVERY_RESULT_BINDING_CHANGED")
            require(
                all(digest(job / file) == sha for file, sha in report["files"].items()),
                "RECOVERY_REPORT_CHANGED",
            )
            return report
        return Recovery(baseline, job, binding).run()


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        result = run()
    except (KeyboardInterrupt, sources.RecoveryBlocked) as exc:
        result = {"status": "PARTIAL_BLOCKED", "reason": str(exc) or "INTERRUPTED"}
    except parent_task.ERRORS as exc:
        result = {"status": "FAILED", "reason": str(exc)}
    print(task9.d6.json_bytes(result).decode("utf-8"), end="")
    return {"COMPLETE": 0, "COMPLETE_WITH_ACCEPTED_GAPS": 0, "PARTIAL_BLOCKED": 2, "FAILED": 3}[
        result["status"]
    ]


if __name__ == "__main__":
    raise SystemExit(main())
