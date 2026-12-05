#!/usr/bin/env python3
"""Audit one sealed Task 10.0.2 DTS blocker report, without opening a work database."""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urldefrag, urljoin
from zipfile import BadZipFile

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task971_sources as recovery  # noqa: E402
import f01_task1001_pipeline as pipeline  # noqa: E402
import run_f01_task99 as acquisition  # noqa: E402
from f01_task96_evidence import checked_original  # noqa: E402
from f01_task96_process import closure_for, original_references  # noqa: E402
from f01_task96_taxonomy import LINK, XLINK, xml  # noqa: E402
from f01_task1002_ingestion import CONTRACT as INGESTION_CONTRACT  # noqa: E402
from f01_task1002_ingestion import GATES  # noqa: E402
from run_f01_task100 import csv_rows  # noqa: E402
from run_f01_task982 import offline_guard  # noqa: E402

task9 = acquisition.task9
OUTPUT = pipeline.ARTIFACTS / "f01-task10022-dts-recovery-plan-v1"
CONTRACT = "F01_TASK10022_DTS_RECOVERY_READINESS_V1"
RECOVERY_CONTRACT = "F01_TASK971_HISTORICAL_SEC_RECOVERY_V1"
IFRS = re.compile(r"https?://xbrl\.ifrs\.org/taxonomy/(\d{4}-\d{2}-\d{2})/[\w./-]+")
XBRL = "{http://www.xbrl.org/2003/instance}xbrl"
INLINE = {"http://www.xbrl.org/2008/inlineXBRL", "http://www.xbrl.org/2013/inlineXBRL"}
LOCAL = "LOCAL_REPAIRABLE"
EXTERNAL = "EXTERNAL_ORIGINAL_SOURCE_REQUIRED"
UNKNOWN = "INSUFFICIENT_DIAGNOSIS"
NO_ENTRY = "NOT_EXTRACTABLE_FROM_BOUND_ORIGINALS"


def pinned(path, sha):
    task9.require(
        isinstance(sha, str) and re.fullmatch(r"[a-f0-9]{64}", sha),
        "TASK10022_EXACT_SHA256_REQUIRED",
    )
    return task9.checked(path, sha)[1]


def inputs(path, sha, expected):
    manifest = pinned(path, sha)
    task9.require(
        manifest["contract"] == INGESTION_CONTRACT and all(manifest[k] is False for k in GATES),
        "TASK10022_INGESTION_CONTRACT",
    )
    files = manifest["files"]
    report = pinned(path.with_name("remaining_blockers.json"), files["remaining_blockers.json"])
    blockers = [r for r in report["filings"] if r["processing"] == "DTS_BLOCKED"]
    batch = manifest["batch"]
    task9.require(
        re.fullmatch(r"[a-f0-9]{64}", batch)
        and len(blockers) == manifest["counts"]["blocked_extractions"] == expected
        and len({r["filing"] for r in blockers}) == expected
        and all(
            r["reason"] == "LOCAL_DTS_INCOMPLETE"
            and r["checkpoint"]
            and r["dts_sha256"]
            and not r["shard_sha256"]
            and not r["review"]
            for r in blockers
        ),
        "TASK10022_BLOCKED_COHORT_CHANGED",
    )
    acq_path = Path(manifest["acquisition_manifest"])
    acq_sha = manifest["acquisition_manifest_sha256"]
    acq = pinned(acq_path, acq_sha)
    task9.require(
        acq_sha == files["acquisition_status.json"]
        and acq["contract"] == acquisition.planning.CONTRACT
        and acq["status"] in acquisition.DONE
        and acq["plan_sha256"] == acq["files"]["plan.json"] == batch
        and acq_path.parent.name == batch[:16]
        and all(acq[k] is False for k in acquisition.GATES),
        "TASK10022_ACQUISITION_CONTRACT",
    )
    plan = pinned(acq_path.with_name("plan.json"), batch)
    rows = acquisition.docket(plan)
    result_sha = acq["files"]["filing_results.json"]
    results = pinned(acq_path.with_name("filing_results.json"), result_sha)
    receipts = {(r["cik"], r["accession"]): r for r in results}
    task9.require(
        len(receipts) == len(results) and receipts.keys() == rows.keys(),
        "TASK10022_ACQUISITION_SCOPE_CHANGED",
    )
    binding = {
        "ingestion": {
            "path": str(path),
            "sha256": sha,
            "blockers_sha256": files["remaining_blockers.json"],
        },
        "acquisition": {
            "path": str(acq_path),
            "sha256": acq_sha,
            "plan_sha256": batch,
            "results_sha256": result_sha,
        },
    }
    return sorted(blockers, key=lambda r: r["filing"]), rows, receipts, binding


class InlineInventory(HTMLParser):
    """Inspect actual markup. Text and HTML comments are excluded."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.prefixes = {"ix"}
        self.facts = set()
        self.refs = set()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        self.prefixes.update(
            name.partition(":")[2]
            for name, value in attrs
            if name.startswith("xmlns:") and value in INLINE
        )
        prefix, _, local = tag.partition(":")
        if prefix in self.prefixes and local in {"nonfraction", "nonnumeric", "fraction", "header"}:
            self.facts.add(tag)
        if tag.rsplit(":", 1)[-1] == "schemaref":
            href = fields.get("xlink:href") or fields.get("href")
            if href:
                self.refs.add(href)


def scan_document(raw, doc):
    name = doc["filename"].lower()
    observed = {
        "filename": doc["filename"],
        "sha256": doc["sha256"],
        "type": "OTHER",
        "schema_refs": [],
        "inline_markers": [],
    }
    if name.endswith((".htm", ".html")):
        task9.require(b"\x00" not in raw, "TASK10022_UNSUPPORTED_HTML_ENCODING")
        parser = InlineInventory()
        parser.feed(raw.decode("utf-8-sig", errors="replace"))
        parser.close()
        observed.update(
            type="INLINE_XBRL_MARKUP" if parser.facts else "HTML",
            inline_markers=sorted(parser.facts),
            schema_refs=sorted({urldefrag(urljoin(doc["url"], href))[0] for href in parser.refs}),
        )
    elif name.endswith((".xml", ".xsd", ".xbrl")):
        tree = xml(raw)
        observed.update(
            type="XBRL_INSTANCE" if tree.tag == XBRL else tree.tag,
            schema_refs=sorted(
                {
                    urldefrag(urljoin(doc["url"], n.get(XLINK + "href")))[0]
                    for n in tree.iter(LINK + "schemaRef")
                    if n.get(XLINK + "href")
                }
            ),
        )
    return observed


def original_inventory(row, record):
    task9.require(record["status"] in pipeline.ORIGINALS, "TASK10022_UNVERIFIED_ORIGINAL")
    bound = record["evidence"]
    path = Path(bound["directory"])
    source = checked_original(path, row, bound["documents"])
    task9.require(source == bound, "TASK10022_ORIGINAL_RECEIPT_CHANGED")
    raw, receipt = task9.filing.cache_read(path / "index.json", row, "index.json")
    listing = json.loads(raw)
    pipeline.acquisition.verify_sec_listing(listing, row)
    listed = task9.filing.listing_names(listing)
    documents = []
    for doc in source["documents"]:
        filename = doc["filename"]
        if filename == "index.json":
            continue
        raw, current = task9.filing.cache_read(path / filename, row, filename)
        task9.require(current == doc, "TASK10022_DOCUMENT_CHANGED")
        documents.append(scan_document(raw, doc))
    attachments = sorted(
        name for name in listed if name.lower().endswith((".xml", ".xsd", ".xbrl", ".zip"))
    )
    return source, documents, attachments, receipt["sha256"], sorted(listed - {"index.json"})


def bound_closure(root, blocked, source):
    identity = pipeline.fingerprint(
        [blocked["filing"], pipeline.fingerprint(source), blocked["extractor"]]
    )
    folder = root / "local-extractions" / identity
    expected = blocked["dts_sha256"]
    matches = [
        path for path in sorted(folder.glob("closure-*.json")) if pipeline.digest(path) == expected
    ]
    task9.require(len(matches) == 1, "TASK10022_BOUND_CLOSURE_NOT_FOUND_OR_AMBIGUOUS")
    closure = pinned(matches[0], expected)
    task9.require(
        matches[0].name == f"closure-{pipeline.fingerprint(closure)}.json"
        and sorted(uri for uri, info in closure.items() if info["status"] != "BOUND")
        == sorted(blocked["missing_uris"]),
        "TASK10022_DTS_CLOSURE_BINDING_CHANGED",
    )
    return folder, closure, str(matches[0])


def category(uri):
    return recovery.family(uri) or (
        "IFRS_ACCOUNTING_TAXONOMY" if IFRS.fullmatch(uri) else "UNKNOWN"
    )


def classify(case, production, recovered):
    if not case["original_missing_uris"]:
        if (
            not case["closure_size"]
            and not case["production_seeds"]
            and not case["listed_xbrl_attachments"]
            and case["documents"]
            and all(doc["type"] == "HTML" and not doc["schema_refs"] for doc in case["documents"])
        ):
            return "NO_XBRL_ENTRYPOINT_IN_BOUND_ORIGINALS", NO_ENTRY
        if recovered and all(item["status"] == "BOUND" for item in recovered.values()):
            return "EMPTY_CLOSURE_REQUIRES_SEED_REVIEW", LOCAL
        return "EMPTY_CLOSURE_REQUIRES_SEED_REVIEW", UNKNOWN
    families = {category(uri) for uri in case["original_missing_uris"]}
    cause = next(iter(families)) if len(families) == 1 else "MULTIPLE_OR_UNKNOWN_TAXONOMY_FAMILIES"
    if (
        recovered
        and all(item["status"] == "BOUND" for item in recovered.values())
        and (set(case["original_missing_uris"]) <= recovered.keys())
    ):
        return cause, LOCAL
    if cause == "IFRS_ACCOUNTING_TAXONOMY" and all(
        category(uri) == cause
        for uri, item in (recovered or production).items()
        if item["status"] != "BOUND"
    ):
        return cause, EXTERNAL
    return cause, UNKNOWN


def filing_audit(blocked, row, record, work, current, sealed):
    case = {key: blocked[key] for key in ("filing", "checkpoint", "dts_sha256")}
    case["original_missing_uris"] = sorted(blocked["missing_uris"])
    try:
        source, docs, attachments, index_sha, listed = original_inventory(row, record)
        folder, closure, closure_path = bound_closure(work, blocked, source)
        seeds = set(original_references(row, source))
        for prior in (folder, *sorted(folder.glob("dts-*"))):
            hints, actual = task9.taxonomy_seeds(prior, row, source)
            seeds.update(hints)
            seeds.update(actual)
        production = closure_for(folder, row, source, current)
        recovered = closure_for(folder, row, source, sealed)
        refs = {uri for doc in docs for uri in doc["schema_refs"]}
        case.update(
            cik=row["cik"],
            accession=row["accession"],
            form=row["form"],
            filed=row["filed"],
            original_receipt_sha256=pipeline.fingerprint(source),
            index_sha256=index_sha,
            closure_size=len(closure),
            closure_path=closure_path,
            documents=docs,
            listed_xbrl_attachments=attachments,
            listed_filenames=listed,
            schema_refs=sorted(refs),
            production_seeds=sorted(seeds),
            schema_refs_absent_from_seeds=sorted(refs - seeds),
            current_unresolved={u: e for u, e in production.items() if e["status"] != "BOUND"},
            proposed_unresolved={u: e for u, e in recovered.items() if e["status"] != "BOUND"},
            original_unresolved={u: e for u, e in closure.items() if e["status"] != "BOUND"},
            proposed_closure_sha256=pipeline.fingerprint(recovered),
            proposed_closure_size=len(recovered),
            verified_local_bindings={
                u: recovered[u]["source"]
                for u in case["original_missing_uris"]
                if recovered.get(u, {}).get("status") == "BOUND"
            },
        )
        cause, status = classify(case, production, recovered)
    except (OSError, KeyError, TypeError, ValueError, ET.ParseError, BadZipFile) as exc:
        cause, status = "EVIDENCE_RECHECK_FAILED", UNKNOWN
        case["diagnostic_error"] = str(exc)
    return case | {"cause": cause, "readiness": status}


def release_plan(uris, namespaces, sealed_root, resolver):
    actions = {}
    for family, releases in recovery.FAMILIES.items():
        wanted = sorted(uri for uri in uris if category(uri) == family)
        if not wanted:
            continue
        if family == "FASB_2022Q3" and recovery.SRT_SUPPLEMENT not in wanted:
            wanted.append(recovery.SRT_SUPPLEMENT)
        for url in releases:
            requested = {
                uri: sorted(namespaces.get(uri, ()))
                for uri in wanted
                if family == "XBRL_US_2009"
                or (uri == recovery.GAAP_SUPPLEMENT and url == recovery.ARCHIVE_2022Q3)
                or (uri == recovery.SRT_SUPPLEMENT and url == recovery.SRT_SUPPLEMENT)
            }
            if not requested:
                continue
            folder = sealed_root / "responses" / pipeline.fingerprint(url)[:24]
            receipt_path = folder / "receipt.json"
            proof = {"url": url, "archive_sha256": recovery.RELEASES[url], "uris": requested}
            try:
                raw, receipt = task9.checked(receipt_path)
                task9.require(
                    receipt["url"] == url and receipt["sha256"] == recovery.RELEASES[url],
                    "TASK10022_RELEASE_RECEIPT_CHANGED",
                )
                data = recovery.tax.check_bytes(
                    folder / "content", receipt["sha256"], receipt["bytes"]
                )
                entries = recovery.release_entries(url, data, requested)
                proof.update(
                    status="VERIFIED_ARCHIVED_OFFICIAL_RELEASE",
                    receipt=str(receipt_path),
                    receipt_sha256=task9.sha(raw),
                    members={uri: info for uri, (_, info) in entries.items()},
                )
            except (OSError, ValueError, KeyError, ET.ParseError, BadZipFile) as exc:
                proof.update(status="ARCHIVED_RELEASE_NOT_VERIFIED", error=str(exc))
            actions[url] = proof
    return {
        "local_releases": actions,
        "resume_plan": [
            "Leave the sealed acquisition, Task 9.7.1 publication and active work database intact.",
            "Stage exact archive/member bindings in a separate reviewed taxonomy overlay.",
            "Use the existing Task 9.7.1 cache publisher and Task 10.0.1 resolver and worker.",
            "Check one accession offline per locally closed family before batch resume.",
            "For IFRS, verify the original release and qualify the exact-host resolver extension.",
            "Attach reviewed DTS evidence to the exact blocked accession and prior checkpoint.",
            "Use existing processing locks and preserve verified shard and accounting policy keys.",
            "Keep cases without an entry point open until original structured evidence appears.",
        ],
        "ifrs_official_source_plan": [
            {
                "original_uri": uri,
                "release_date": IFRS.fullmatch(uri)[1],
                "publisher": "IFRS Foundation",
                "publisher_index": "https://www.ifrs.org/issued-standards/ifrs-taxonomy/",
                "official_source_to_verify": uri,
                "status": "UNFETCHED_APPROVAL_REQUIRED",
                "required_import_namespaces": sorted(namespaces.get(uri, ())),
                "cache_binding_records": [
                    {"path": str(entry[3]), "sha256": entry[4]}
                    for entry in resolver.bindings.get(uri, ())
                ],
                "accepted_by_current_resolver": bool(recovery.tax.TAX.parts(uri)),
                "requirements": [
                    "Official dated release and exact source URI or authoritative catalog mapping",
                    "Archive/member SHA-256, retrieval receipt and release version",
                    "Import namespace, exact catalog URI, member and transitive DTS closure",
                    "Scoped review of the resolver host allowlist for xbrl.ifrs.org",
                ],
            }
            for uri in sorted(uris)
            if IFRS.fullmatch(uri)
        ],
    }


def run(args, *, output=OUTPUT):
    blockers, rows, receipts, binding = inputs(
        args.ingestion_manifest, args.ingestion_sha256, args.expected_filings
    )
    saved = pinned(args.recovery_manifest, args.recovery_sha256)
    task9.require(
        saved["status"] == "COMPLETE_WITH_ACCEPTED_GAPS"
        and saved["binding"]["contract"] == RECOVERY_CONTRACT
        and all(
            saved[k] is False for k in ("canonical_import_authorized", "pit_trading_authorized")
        )
        and Path(saved["directory"]) == args.recovery_manifest.parent,
        "TASK10022_SEALED_RECOVERY_REQUIRED",
    )
    root = args.recovery_manifest.parent
    taxonomy_summary = saved["files"]["taxonomy_recovery_summary.json"]
    pinned(root / "taxonomy_recovery_summary.json", taxonomy_summary)
    current = recovery.Resolver(pipeline.RECOVERY / "taxonomy")
    sealed = recovery.Resolver(root / "taxonomy")
    for uri, entries in current.bindings.items():
        sealed.bindings[uri].extend(entry for entry in entries if entry not in sealed.bindings[uri])
    cases = []
    uri_index = defaultdict(list)
    namespaces = defaultdict(set)
    for blocked in blockers:
        pair = tuple(blocked["filing"].split("/"))
        case = filing_audit(
            blocked, rows[pair], receipts[pair], args.extraction_root, current, sealed
        )
        cases.append(case)
        for uri in case["original_missing_uris"]:
            uri_index[uri].append(case["filing"])
            namespaces[uri].update(
                case.get("original_unresolved", {}).get(uri, {}).get("import_namespaces", ())
            )
    sources = release_plan(uri_index, namespaces, root, sealed)
    counts = dict(Counter(case["cause"] for case in cases))
    readiness = dict(Counter(case["readiness"] for case in cases))
    report = {
        "contract": CONTRACT,
        "filings": len(cases),
        "cause_counts": counts,
        "readiness_counts": readiness,
        "unique_missing_uris": len(uri_index),
        "network_requests": 0,
        "processing_database_opened": False,
        **GATES,
    }
    binding.update(
        recovery={
            "path": str(args.recovery_manifest),
            "sha256": args.recovery_sha256,
            "taxonomy_summary_sha256": taxonomy_summary,
            "worker_taxonomy_root": str(pipeline.RECOVERY / "taxonomy"),
            "verified_alternative_root": str(root / "taxonomy"),
        },
        code={
            str(p.relative_to(REPO)): pipeline.digest(p)
            for p in (
                Path(__file__).resolve(),
                *(
                    REPO / "scripts" / name
                    for name in (
                        "f01_task96_process.py",
                        "f01_task96_taxonomy.py",
                        "f01_task971_sources.py",
                        "run_f01_historical_50_manual.py",
                        "prepare_f01_filing_evidence.py",
                        "prepare_f01_arelle_taxonomies.py",
                        "f01_task1001_pipeline.py",
                    )
                ),
            )
        },
    )
    matrix = [
        {
            "uri": uri,
            "family": category(uri),
            "filings": len(ids),
            "filing_ids": ids,
            "required_import_namespaces": sorted(namespaces[uri]),
            "verified_local": sum(uri in c.get("verified_local_bindings", {}) for c in cases),
        }
        for uri, ids in sorted(uri_index.items())
    ]
    task9.require(
        output.absolute() == output.resolve()
        and not {
            acquisition.OUTPUT.name,
            pipeline.OUTPUT.name,
            pipeline.RECOVERY.name,
        }.intersection(p.lower() for p in output.parts),
        "TASK10022_PROTECTED_OUTPUT",
    )
    task9.filing.safe_directory(output)
    with TemporaryDirectory(prefix=".task10022-", dir=output) as temp:
        stage = Path(temp) / "publication"
        stage.mkdir()
        task9.publish(stage / "filing_diagnosis.json", cases)
        task9.publish(stage / "taxonomy_recovery_plan.json", sources)
        csv_rows(stage / "missing_taxonomy_uris.csv", matrix, empty_columns=("uri", "family"))
        csv_rows(
            stage / "filing_readiness.csv",
            [
                {
                    k: c.get(k)
                    for k in (
                        "filing",
                        "cause",
                        "readiness",
                        "dts_sha256",
                        "closure_size",
                        "proposed_closure_size",
                        "diagnostic_error",
                    )
                }
                for c in cases
            ],
            empty_columns=("filing", "cause", "readiness"),
        )
        (stage / "final_report.md").write_text(
            f"# Historische DTS-Blocker\n\nGeprüfte Filings {len(cases)}. "
            f"Eindeutige fehlende Original-URIs {len(uri_index)}.\n\n"
            + "\n".join(f"- {key} · {value}" for key, value in sorted((counts | readiness).items()))
            + "\n\nDer Prüfstand umfasst gebundene Originale und DTS-Bindungen. "
            "Extraktion, Netzabruf und Review-Freigaben waren deaktiviert.\n",
            encoding="utf-8",
        )
        files = {path.name: pipeline.digest(path) for path in sorted(stage.iterdir())}
        identity = pipeline.fingerprint([binding, report, files])[:24]
        target = output / identity
        manifest = report | {"binding": binding, "files": files, "publication": identity}
        if target.exists():
            task9.require(
                task9.checked(target / "manifest.json")[1] == manifest
                and all(pipeline.digest(target / name) == sha for name, sha in files.items()),
                "TASK10022_PUBLICATION_HASH_CHANGED",
            )
            reused = True
        else:
            task9.publish(stage / "manifest.json", manifest)
            stage.rename(target)
            reused = False
    return report | {"status": "COMPLETE_DTS_DIAGNOSIS", "directory": str(target), "reused": reused}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("ingestion", "recovery"):
        parser.add_argument(f"--{option}-manifest", type=Path, required=True)
        parser.add_argument(f"--{option}-sha256", required=True)
    parser.add_argument("--expected-filings", type=int, default=56)
    parser.add_argument(
        "--extraction-root",
        type=Path,
        default=pipeline.OUTPUT,
        help="read-only parent of local-extractions",
    )
    args = parser.parse_args(argv)
    args.ingestion_manifest = args.ingestion_manifest.absolute()
    args.recovery_manifest = args.recovery_manifest.absolute()
    args.extraction_root = args.extraction_root.absolute()
    sys.addaudithook(offline_guard)
    try:
        result = run(args)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        result = {"status": "BLOCKED", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True))
    return 3 if result["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
