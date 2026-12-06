"""Verify publisher ZIPs and recover pinned IFRS filings in an offline lineage."""

import argparse
import io
import os
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

import run_f01_task10023 as recovery
from f01_task1002_state import batch_state
from run_f01_task982 import offline_guard

pipeline = recovery.pipeline
diagnosis = recovery.diagnosis
tax = recovery.recovery.tax
RESEARCH = pipeline.ARTIFACTS.parent
SOURCES = pipeline.ARTIFACTS / "f01-dts27-ifrs-recovery-v1"
PACKAGES = SOURCES / "packages"
PLAN = (
    pipeline.ARTIFACTS / "f01-dts27-ifrs-acquisition-plan-v1/45161a6a0a658dff32e19aad/manifest.json"
)
PLAN_SHA = "45161a6a0a658dff32e19aadaed2cbff5c69d649104a92ec1a85d90315b1d5d2"
ENUMERATION_URI = "https://xbrl.org/2020/extensible-enumerations-2.0.xsd"
ENUMERATION_CANONICAL = "https://www.xbrl.org/2020/extensible-enumerations-2.0.xsd"
ENUMERATION_RECEIPT_SHA = "f3992adadcba36adbaf6d8a5053f84ebf45279dca9f8b2385d291b160e0c0c9c"
CATALOG_DECLARATION = (
    b'<!DOCTYPE catalog PUBLIC "-//OASIS//DTD Entity Resolution XML Catalog V1.0//EN" '
    b'"http://www.oasis-open.org/committees/entity/release/1.0/catalog.dtd">'
)
PUBLISHER_HOSTS = {"www.ifrs.org", "ifrs.org", "xbrl.ifrs.org"}
task9 = pipeline.task9
require = pipeline.require


def archive_evidence(year):
    folder = PACKAGES / year
    _, receipt = task9.checked(folder / "receipt.json")
    require(
        receipt["year"] == year
        and all(
            urlsplit(receipt[key]).scheme == "https"
            and urlsplit(receipt[key]).netloc in PUBLISHER_HOSTS
            for key in ("request_url", "final_url")
        ),
        "DTS27_INVALID_PUBLISHER_RECEIPT",
    )
    raw = tax.check_bytes(folder / "package.zip", receipt["sha256"], receipt["bytes"])
    return raw, receipt | {"receipt_sha256": pipeline.digest(folder / "receipt.json")}


class IFRSEdition:
    def parts(self, uri):
        if not uri.startswith(self.prefix):
            return None
        parsed = urlsplit(uri)
        parts = parsed.path.removeprefix("/").split("/")
        if (
            not parsed.query
            and not parsed.fragment
            and all(
                re.fullmatch(r"[A-Za-z0-9._-]+", name) and not name.startswith(".")
                for name in parts
            )
            and parts[-1].endswith((".xsd", ".xml"))
        ):
            return parsed.scheme, parsed.netloc, *parts
        return None


class IFRSPackage(IFRSEdition):
    def __init__(self, case, raw, receipt):
        self.archive = ZipFile(io.BytesIO(raw))
        self.members = tax.archive_members(self.archive)
        self.receipt = receipt
        self.prefix = case["missing_original_uri"].split("/full_ifrs/", 1)[0] + "/"
        manifests = [n for n in self.members if n.endswith("/META-INF/taxonomyPackage.xml")]
        require(len(manifests) == 1, "DTS27_AMBIGUOUS_PACKAGE_MANIFEST")
        manifest = manifests[0]
        self.root = manifest.removesuffix("META-INF/taxonomyPackage.xml")
        info = tax.read_member(self.archive, self.members, manifest, tax.MIB)
        tree = tax.xml(info)
        identifier = tree.findtext(tax.PACKAGE + "identifier")
        require(
            tree.tag == tax.PACKAGE + "taxonomyPackage" and identifier == self.prefix + "ifrs",
            "DTS27_PACKAGE_IDENTITY_MISMATCH",
        )
        name = self.root + "META-INF/catalog.xml"
        raw_catalog = tax.read_member(self.archive, self.members, name, tax.MIB)
        # Ignore only the exact published external declaration in memory. Never resolve a DTD.
        catalog = tax.xml(raw_catalog.replace(CATALOG_DECLARATION, b"", 1))
        require(
            catalog.tag == tax.CATALOG + "catalog"
            and not catalog.attrib
            and len(catalog) == 1
            and catalog[0].tag == tax.CATALOG + "rewriteURI"
            and catalog[0].attrib == {"uriStartString": self.prefix, "rewritePrefix": "../"},
            "DTS27_UNEXPECTED_PACKAGE_CATALOG",
        )
        self.identity = {
            "identifier": identifier,
            "version": tree.findtext(tax.PACKAGE + "version"),
            "package_manifest_sha256": sha256(info).hexdigest(),
            "catalog_sha256": sha256(raw_catalog).hexdigest(),
        }
        self.evidence = {
            "kind": "PUBLISHER_PACKAGE",
            "package": receipt,
            "package_identity": self.identity,
        }
        exact = self.read(case["missing_original_uri"])
        require(
            exact and exact[1]["namespace"] == case["required_target_namespace"],
            "DTS27_EXACT_SCHEMA_NAMESPACE_MISMATCH",
        )

    def read(self, uri):
        if not self.parts(uri):
            return None
        member = self.root + uri.removeprefix(self.prefix)
        if member not in self.members:
            return None
        raw = tax.read_member(self.archive, self.members, member)
        return tax.taxonomy_entry(
            raw,
            uri,
            {
                "source_url": self.receipt["final_url"],
                "archive_sha256": self.receipt["sha256"],
                "package_member": member,
                "package": self.identity,
            },
        )


class CanonicalSources(IFRSEdition):
    def __init__(self, case, folder):
        path = folder / "manifest.json"
        raw, manifest = task9.checked(path)
        seed = case["missing_original_uri"]
        self.prefix = seed.split("/full_ifrs/", 1)[0] + "/"
        require(
            manifest["contract"] == "TRAWALP_DTS27_IFRS_CANONICAL_SOURCES_V1"
            and manifest["publisher"] == "IFRS Foundation"
            and manifest["seed"] == seed
            and manifest["filing"] == case["filing"]
            and manifest["prefix"] == self.prefix,
            "DTS27_CANONICAL_SOURCE_SCOPE_CHANGED",
        )
        self.evidence = {
            "kind": "PUBLISHER_CANONICAL_FILES",
            "manifest": str(path),
            "manifest_sha256": task9.sha(raw),
            "file_count": len(manifest["files"]),
        }
        self.files = manifest["files"]
        self.folder = folder
        entry = self.read(seed)
        require(
            entry and entry[1]["namespace"] == case["required_target_namespace"],
            "DTS27_EXACT_SCHEMA_NAMESPACE_MISMATCH",
        )

    def read(self, uri):
        if not self.parts(uri) or uri not in self.files:
            return None
        identifier = sha256(uri.encode()).hexdigest()
        expected = self.files[uri]
        receipt_sha = expected["receipt_sha256"]
        raw, receipt = task9.checked(self.folder / f"{identifier}.json", receipt_sha)
        parsed = urlsplit(uri)
        require(
            (receipt | {"receipt_sha256": task9.sha(raw)}) == expected
            and receipt["publisher"] == "IFRS Foundation"
            and parsed.netloc == "xbrl.ifrs.org"
            and receipt["original_uri"] == uri
            and receipt["verified_https_url"] == parsed._replace(scheme="https").geturl()
            and receipt["original_http_bytes_compared"] == (parsed.scheme == "http"),
            "DTS27_CANONICAL_RETRIEVAL_BINDING_CHANGED",
        )
        data = tax.check_bytes(
            self.folder / f"{identifier}.xml", receipt["sha256"], receipt["bytes"]
        )
        result = tax.taxonomy_entry(
            data,
            uri,
            {
                "source_url": receipt["verified_https_url"],
                "receipt_sha256": receipt_sha,
            },
        )
        require(result[1]["namespace"] == receipt["namespace"], "DTS27_CANONICAL_NAMESPACE_CHANGED")
        return result


class IFRSResolver(tax.Resolver):
    def __init__(self, package):
        super().__init__(pipeline.RECOVERY / "taxonomy")
        self.package = package

    def _read(self, uri):
        if self.package.parts(uri):
            return self.package.read(uri)
        if uri == ENUMERATION_URI and self.package.prefix.endswith("/2024-03-27/"):
            path = SOURCES / "enumerations-uri-comparison.json"
            _, evidence = task9.checked(path, ENUMERATION_RECEIPT_SHA)
            raw, bundled = super()._read(ENUMERATION_CANONICAL)
            require(
                evidence["requested_uri"] == uri
                and evidence["canonical_uri"] == ENUMERATION_CANONICAL
                and evidence["both_final_urls_exact"] is True
                and evidence["both_http_status"] == 200
                and bundled["arelle_release"] == "2.47.5"
                and bundled["sha256"] == evidence["both_sha256"]
                and len(raw) == evidence["bytes"],
                "DTS27_ENUMERATION_URI_BINDING_CHANGED",
            )
            return tax.taxonomy_entry(
                raw,
                uri,
                {
                    "source_url": ENUMERATION_CANONICAL,
                    "receipt_sha256": ENUMERATION_RECEIPT_SHA,
                    "wheel_record": bundled["wheel_record"],
                    "arelle_release": bundled["arelle_release"],
                },
            )
        return super()._read(uri)


def checkpoint(plan):
    path = pipeline.OUTPUT / "work.sqlite3"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        result = batch_state(db, f"TASK99:{plan['batch']}", plan["policy"])
    require(result["checkpoint_sha256"] == plan["processing_checkpoint"], "DTS27_BATCH_CHANGED")
    return {row["filing"]: row for row in result["filings"]}


def run_case(root, case, block, job, horizon):
    year = case["historical_release_date"][:4]
    canonical = SOURCES / "canonical" / year
    if (PACKAGES / year / "receipt.json").is_file():
        raw, receipt = archive_evidence(year)
        package = IFRSPackage(case, raw, receipt)
    elif (canonical / "manifest.json").is_file():
        package = CanonicalSources(case, canonical)
    else:
        return {"status": "PUBLISHER_PACKAGE_UNAVAILABLE"}
    native_parts = tax.TAX.parts
    tax.TAX.parts = lambda uri: package.parts(uri) or native_parts(uri)
    try:
        resolver = IFRSResolver(package)
        old_folder, old_closure, path = diagnosis.bound_closure(
            pipeline.OUTPUT, block, job.binding["receipt"]
        )
        require(path == case["closure_path"], "DTS27_CLOSURE_PATH_CHANGED")
        closure = diagnosis.closure_for(old_folder, job.original, job.binding["receipt"], resolver)
        # Preserve every existing successful URI and content hash in the old closure.
        require(
            all(
                closure.get(uri, {}).get("source", {}).get("sha256") == item["source"]["sha256"]
                for uri, item in old_closure.items()
                if item["status"] == "BOUND"
            ),
            "DTS27_PREVIOUSLY_BOUND_DEPENDENCY_CHANGED",
        )
        gaps = {uri: item for uri, item in closure.items() if item["status"] != "BOUND"}
        bound = {
            "source_evidence": package.evidence,
            "closure_sha256": pipeline.fingerprint(closure),
            "closure_size": len(closure),
        }
        if gaps:
            return bound | {"status": "DTS_CLOSURE_INCOMPLETE", "gaps": gaps}
        extractor = pipeline.LocalExtraction(root)
        extractor.resolver = recovery.VerifiedResolver(resolver, recovery.graph(closure))
        with closing(sqlite3.connect(":memory:")) as db:
            db.row_factory = sqlite3.Row
            db.executescript(pipeline.SCHEMA)
            result = extractor.extract(db, job)
        if not result.get("sha256"):
            return bound | {
                "status": "EXTRACTION_BLOCKED",
                "extraction": result,
                "quarantine": recovery.quarantine(root / result["identity"]),
            }
        quality = recovery.quality(extractor, result, job, extractor.resolver, root)
        shard = extractor.load(result, job)
        rows, _, _ = pipeline.rules.classify(
            job.filing | {"shard_sha256": result["sha256"]},
            shard,
            job.receipt or {},
            {},
            {},
            horizon,
        )
        return bound | {
            "status": "EXTRACTION_COMPLETE",
            "extraction": result,
            "quality": quality,
            "isolated_accounting_counts": dict(Counter(item["status"] for item in rows)),
        }
    finally:
        tax.TAX.parts = native_parts
        if isinstance(package, IFRSPackage):
            package.archive.close()


def run(root, selected=()):
    runner_sha = pipeline.digest(Path(__file__))
    plan = diagnosis.pinned(PLAN, PLAN_SHA)
    require(pipeline.fingerprint(pipeline.fingerprints()) == plan["policy"], "DTS27_POLICY_CHANGED")
    rows = checkpoint(plan)
    source, jobs = pipeline.batch_jobs(pipeline.acquisition.OUTPUT, plan["batch"])
    require(source["manifest_sha256"] == plan["acquisition"]["sha256"], "DTS27_ACQUISITION_CHANGED")
    by_id = {job.filing["filing"]: job for job in jobs}
    horizon = max(job.filing["filed"] for job in jobs)
    scope = {case["filing"] for case in plan["filings"]}
    require(set(selected) <= scope, "DTS27_FILING_OUTSIDE_PLAN")
    results = {}
    for case in plan["filings"]:
        ident = case["filing"]
        if selected and ident not in selected:
            continue
        block, job = rows[ident], by_id[ident]
        require(
            block["checkpoint"] == case["checkpoint"]
            and block["processing"] == "DTS_BLOCKED"
            and block["dts_sha256"] == case["closure_sha256"]
            and job.binding["original_sha256"] == case["original_receipt_sha256"],
            "DTS27_FILING_BINDING_CHANGED",
        )
        try:
            result = run_case(root, case, block, job, horizon)
        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            RuntimeError,
            BadZipFile,
            ET.ParseError,
        ) as error:
            result = {"status": "RECOVERY_BLOCKED", "reason": str(error)}
        results[ident] = {"release": case["historical_release_date"], **result}
        print(ident, result["status"], result.get("reason", ""), flush=True)
    require(checkpoint(plan) == rows, "DTS27_ACTIVE_CHECKPOINT_CHANGED_DURING_RUN")
    complete = sum(item["status"] == "EXTRACTION_COMPLETE" for item in results.values())
    manifest = {
        "contract": "TRAWALP_DTS27_IFRS_OFFLINE_RECOVERY_V1",
        "status": "COMPLETE" if complete == len(results) else "PARTIAL_BLOCKED",
        "plan_sha256": PLAN_SHA,
        "runner_sha256": runner_sha,
        "checked": len(results),
        "complete": complete,
        "active_checkpoint": plan["processing_checkpoint"],
        "activation_performed": False,
        "results": results,
    }
    payload = task9.bulk.json_bytes(manifest)
    path = root / f"manifest-{task9.sha(payload)[:24]}.json"
    if not path.exists():
        task9.bulk.write_new(path, payload)
    require(path.read_bytes() == payload, "DTS27_MANIFEST_CHANGED")
    print(path, task9.sha(payload), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--filing", action="append", default=[])
    args = parser.parse_args()
    root = args.output.absolute()
    require(
        root.parent == RESEARCH and root.name.startswith("d27-"), "DTS27_OUTPUT_OUTSIDE_LINEAGE"
    )
    bulk = task9.bulk
    strict_directory = bulk.directory

    def local_directory(path):
        try:
            return strict_directory(path)
        except PermissionError as error:
            if error.winerror != 5 or not path.is_relative_to(RESEARCH) or ".." in path.parts:
                raise
            for part in reversed((path, *path.parents)):
                bulk.plain(part, directory=True)
            return path

    def writes_only_to_lineage(event, arguments):
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
        if (event == "open" and arguments[2] & write_flags) or event in {
            "os.mkdir",
            "os.remove",
            "os.rmdir",
            "os.chmod",
            "os.utime",
        }:
            paths = arguments[:1]
        elif event == "os.rename":
            paths = arguments[:2]
        else:
            return
        for value in paths:
            if isinstance(value, str):
                path = Path(value).absolute()
                if path.is_relative_to(RESEARCH) and not path.is_relative_to(root):
                    raise PermissionError(f"DTS27_PROTECTED_RESEARCH_WRITE: {path}")

    sys.addaudithook(offline_guard)
    sys.addaudithook(writes_only_to_lineage)
    bulk.directory = local_directory
    pipeline.task9.filing.safe_directory(root)
    run(root, args.filing)


if __name__ == "__main__":
    main()
