#!/usr/bin/env python3
"""Re-extract the 14 sealed local DTS cases and prepare an explicit cache handoff."""

import argparse
import sqlite3
import subprocess
import sys
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task1001_pipeline as pipeline  # noqa: E402
import run_f01_task10022 as diagnosis  # noqa: E402
from f01_readiness_inventory import read_database  # noqa: E402
from f01_task96_process import closure_for  # noqa: E402
from run_f01_task982 import offline_guard  # noqa: E402

task9, recovery = diagnosis.task9, diagnosis.recovery
require, digest, fingerprint = pipeline.require, pipeline.digest, pipeline.fingerprint
CONTRACT = "F01_TASK10023_LOCAL_DTS_RECOVERY_V1"
# The existing publisher and Arelle subprocess use nested staging paths on Windows.
OUTPUT = pipeline.ARTIFACTS.parent / "f01-dts23"
BATCH = "5a2a98e7acd853edabe8493a7c073a3875f9b6cfeddcb963633e2bd8550202e0"
PILOTS = ("0000001750/0001104659-10-049632", "0000003570/0000003570-23-000042")
GAPS = "COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS"
COMPLETE = "COMPLETE_LOCAL_DTS_RECOVERY"
XBRLDI = "http://www.xbrl.org/2006/xbrldi-2006.xsd"
XBRLDI_SHA = "03bbb0a8df76c9b6c309991c7a898ff67ae5356d12c74ca824f5c2ddc93f1045"
XBRLDI_NAMESPACE = "http://xbrl.org/2006/xbrldi"


def sealed_manifest(path, sha):
    doc = diagnosis.pinned(path, sha)
    for member, expected in doc["files"].items():
        require(Path(member).name == member, "TASK10023_UNSAFE_MANIFEST_MEMBER")
        task9.bulk.plain(path.with_name(member))
        require(
            digest(path.with_name(member)) == expected,
            f"TASK10023_MANIFEST_MEMBER_CHANGED: {member}",
        )
    return doc


def local_cases(cases):
    classes = {
        "XBRL_US_2009": (13, diagnosis.LOCAL),
        "FASB_2022Q3": (1, diagnosis.LOCAL),
        "IFRS_ACCOUNTING_TAXONOMY": (9, diagnosis.EXTERNAL),
        "NO_XBRL_ENTRYPOINT_IN_BOUND_ORIGINALS": (33, diagnosis.NO_ENTRY),
    }
    known = {case["filing"]: case for case in cases}
    require(len(known) == len(cases) == 56, "TASK10023_DIAGNOSED_SCOPE_CHANGED")
    local = {}
    for cause, (count, readiness) in classes.items():
        group = [r for r in cases if r["cause"] == cause]
        require(
            len(group) == count and all(r["readiness"] == readiness for r in group),
            "TASK10023_DIAGNOSED_GROUP_CHANGED",
        )
        if readiness == diagnosis.LOCAL:
            local.update((r["filing"], r) for r in group)
    require(
        [local[ident]["cause"] for ident in PILOTS] == ["XBRL_US_2009", "FASB_2022Q3"],
        "TASK10023_PILOT_SCOPE_CHANGED",
    )
    return local


def load_inputs(path, sha):
    doc = sealed_manifest(path, sha)
    require(
        doc["contract"] == diagnosis.CONTRACT and all(doc[k] is False for k in diagnosis.GATES),
        "TASK10023_DIAGNOSIS_CONTRACT",
    )
    binding = doc["binding"]
    acq = binding["acquisition"]
    require(acq["plan_sha256"] == BATCH, "TASK10023_WRONG_BATCH")
    incoming = binding["ingestion"]
    blocks, rows, receipts, matched = diagnosis.inputs(
        Path(incoming["path"]), incoming["sha256"], 56
    )
    require(
        all(binding[name] == matched[name] for name in matched), "TASK10023_SOURCE_BINDING_CHANGED"
    )
    previous = binding["recovery"]
    path971 = Path(previous["path"])
    release = sealed_manifest(path971, previous["sha256"])
    require(
        release["binding"]["contract"] == diagnosis.RECOVERY_CONTRACT
        and release["status"] == "COMPLETE_WITH_ACCEPTED_GAPS"
        and all(
            release[key] is False
            for key in ("canonical_import_authorized", "pit_trading_authorized")
        )
        and Path(release["directory"]) == path971.parent
        and release["files"]["taxonomy_recovery_summary.json"]
        == previous["taxonomy_summary_sha256"],
        "TASK10023_RELEASE_BINDING_CHANGED",
    )
    cases = local_cases(
        diagnosis.pinned(
            path.with_name("filing_diagnosis.json"), doc["files"]["filing_diagnosis.json"]
        )
    )
    plan = diagnosis.pinned(
        path.with_name("taxonomy_recovery_plan.json"), doc["files"]["taxonomy_recovery_plan.json"]
    )
    checkpoints = {row["filing"]: row for row in blocks}
    ingested = diagnosis.pinned(Path(incoming["path"]), incoming["sha256"])
    return cases, plan, rows, receipts, checkpoints, path971.parent, ingested["counts"]["policy"]


@contextmanager
def idle_worker(acquisition_root, processing_root):
    """Use the production lock order and open only the existing lock files."""
    with ExitStack() as stack:
        for path in (acquisition_root / ".ingestion.lock", processing_root / ".processing.lock"):
            task9.bulk.plain(path)
            # Refuse a concurrently removed lock instead of creating a replacement.
            stream = stack.enter_context(path.open("r+b"))
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError(
                    f"TASK10023_ACTIVE_PROCESS_OR_LOCK_UNAVAILABLE: {path.name}"
                ) from exc
        yield


def prepare_lineage(root, sealed_root, plan):
    """Publish only exact historically verified release members to the isolated cache."""
    releases = plan["local_releases"]
    require(set(releases) == set(recovery.RELEASES), "TASK10023_RELEASE_SCOPE_CHANGED")
    records = {}
    for url, expected in sorted(releases.items()):
        folder = sealed_root / "responses" / fingerprint(url)[:24]
        receipt_path = folder / "receipt.json"
        receipt = diagnosis.pinned(receipt_path, expected["receipt_sha256"])
        require(
            expected["status"] == "VERIFIED_ARCHIVED_OFFICIAL_RELEASE"
            and Path(expected["receipt"]) == receipt_path
            and receipt["url"] == url
            and receipt["sha256"] == expected["archive_sha256"] == recovery.RELEASES[url],
            "TASK10023_RELEASE_RECEIPT_CHANGED",
        )
        raw = recovery.tax.check_bytes(folder / "content", receipt["sha256"], receipt["bytes"])
        members = recovery.release_entries(url, raw, expected["uris"])
        require(
            {uri: info for uri, (_, info) in members.items()} == expected["members"],
            "TASK10023_RELEASE_MEMBER_CHANGED",
        )
        proof = {"receipt": str(receipt_path), "sha256": expected["receipt_sha256"]}
        bound = recovery.tax.store(root, raw, url, members, proof)
        records[url] = {
            "archive_sha256": receipt["sha256"],
            "binding_sha256": fingerprint(bound),
            "receipt": proof,
            "members": bound["uris"],
        }
    return records


def graph(closure):
    require(
        closure and all(item["status"] == "BOUND" for item in closure.values()),
        "TASK10023_DTS_NOT_TRANSITIVELY_BOUND",
    )
    return {
        uri: (item["source"]["sha256"], item["source"].get("namespace"), item["dependencies"])
        for uri, item in closure.items()
    }


class VerifiedResolver:
    """Use the existing resolver, with closure fixed to one reviewed filing graph."""

    def __init__(self, resolver, expected):
        self.resolver, self.expected = resolver, expected
        self.arelle = resolver.arelle

    def closure(self, seeds, originals):
        actual = self.resolver.closure(seeds, originals)
        self.verify(actual)
        return actual

    def verify(self, closure):
        actual = graph(closure)
        if actual == self.expected:
            return actual
        # Arelle discovers this exact schema in some historical dimensional filings.
        require(
            actual.keys() - self.expected.keys() == {XBRLDI}
            and all(actual.get(uri) == proof for uri, proof in self.expected.items()),
            "TASK10023_SCOPED_DTS_GRAPH_CHANGED",
        )
        contents, proof = self.resolver.read(XBRLDI)
        wheel = "arelle/resources/cache/http/www.xbrl.org/2006/xbrldi-2006.xsd"
        require(
            closure[XBRLDI]["source"] == proof
            and proof.get("wheel_record") == wheel
            and proof.get("arelle_release") == "2.47.5"
            and proof["sha256"] == task9.sha(contents) == XBRLDI_SHA
            and recovery.tax.document_namespace(contents, XBRLDI) == XBRLDI_NAMESPACE
            and not actual[XBRLDI][2],
            "TASK10023_ARELLE_DIMENSION_SCHEMA_BINDING_CHANGED",
        )
        return actual

    def materialize(self, folder, closure):
        self.verify(closure)
        self.resolver.materialize(folder, closure)


def quality(extractor, result, job, scoped, root):
    path, dts = Path(result["path"]), Path(result["dts_path"])
    require(
        path.is_relative_to(root) and dts.is_relative_to(root), "TASK10023_SHARD_OUTSIDE_LINEAGE"
    )
    shard = extractor.load(result, job)
    closure = diagnosis.pinned(dts, result["dts_sha256"])
    actual = scoped.verify(closure)
    dependencies = task9.actual_dependencies(shard["documents"])
    if XBRLDI in actual and XBRLDI not in scoped.expected:
        require(
            any(dep["uri"] == XBRLDI and dep["sha256"] == XBRLDI_SHA for dep in dependencies),
            "TASK10023_ARELLE_DIMENSION_SCHEMA_USAGE_NOT_PROVED",
        )
    require(
        shard["binding_sha256"]
        == task9.sha(
            task9.d6.json_bytes(
                {"source": job.binding["receipt"], "taxonomy": closure, "code": extractor.code}
            )
        )
        and shard["runtime"]["version"] == "2.47.5"
        and sum(bool(doc["selected"]) for doc in shard["documents"]) == 1
        and shard["observations"],
        "TASK10023_INCOMPLETE_OR_UNBOUND_SHARD",
    )
    return {
        "observations": len(shard["observations"]),
        "issues": shard["issues"],
        "selected_documents": [
            d["source"]["filename"] for d in shard["documents"] if d["selected"]
        ],
        "actual_dts_dependencies": len(dependencies),
        "runtime_added_dependencies": sorted(actual.keys() - scoped.expected.keys()),
        "dts_graph_sha256": fingerprint(actual),
    }


def recover_filing(db, ident, case, block, row, record, extractor, sealed, overlay, work):
    identity = None
    try:
        receipt, *_ = diagnosis.original_inventory(row, record)
        old_folder, _, path = diagnosis.bound_closure(work, block, receipt)
        require(
            case["closure_path"] == path
            and case["checkpoint"] == block["checkpoint"]
            and case["original_receipt_sha256"] == fingerprint(receipt),
            "TASK10023_CASE_SOURCE_CHANGED",
        )
        verified = closure_for(old_folder, row, receipt, sealed)
        require(
            fingerprint(verified) == case["proposed_closure_sha256"],
            "TASK10023_DIAGNOSED_CLOSURE_CHANGED",
        )
        expected = graph(verified)
        extractor.resolver = VerifiedResolver(overlay, expected)
        job = pipeline.Job(
            {"filing": ident},
            {"original_sha256": fingerprint(receipt), "receipt": receipt},
            original=row,
        )
        identity = fingerprint([ident, job.binding["original_sha256"], extractor.code])
        result = extractor.extract(db, job)
        if not result.get("sha256"):
            return {
                "filing": ident,
                "status": "BLOCKED",
                "extraction": result,
                "quarantine": quarantine(extractor.root / identity),
            }
        checks = quality(extractor, result, job, extractor.resolver, extractor.root)
        return {
            "filing": ident,
            "status": "EXTRACTION_COMPLETE",
            "extraction": result,
            "quality": checks,
            "prior_checkpoint": block["checkpoint"],
            "original_sha256": job.binding["original_sha256"],
            "dts_graph_sha256": checks["dts_graph_sha256"],
        }
    except (
        OSError,
        KeyError,
        TypeError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
    ) as exc:
        return {
            "filing": ident,
            "status": "BLOCKED",
            "reason": str(exc),
            "quarantine": quarantine(extractor.root / identity) if identity else [],
        }


def quarantine(folder):
    results = []
    for path in sorted(folder.glob("dts-*/*-quarantine-*.json")):
        raw, value = task9.checked(path, limit=task9.filing.SHARD_LIMIT)
        results.append(
            {
                "path": str(path),
                "sha256": task9.sha(raw),
                "issues": value["issues"],
                "documents": value["documents"],
            }
        )
    return results


def extract_scope(cases, execute, *, pilots=PILOTS):
    results = [execute(ident) for ident in pilots]
    if all(result["status"] == "EXTRACTION_COMPLETE" for result in results):
        results.extend(execute(ident) for ident in sorted(set(cases) - set(pilots)))
    return results


def impact(db, previous, cases):
    code = pipeline.fingerprints()
    current = fingerprint(code)
    counts = dict(
        db.execute(
            "SELECT outcome,count(*) FROM filing WHERE policy=? AND outcome IN "
            "('RESEARCH_QUALIFIED','RESEARCH_COMPLETE_WITH_GAPS') GROUP BY outcome",
            (previous,),
        )
    )
    return {
        "before": previous,
        "after": current,
        "unchanged": previous == current,
        "policy_code": code,
        "completed_by_outcome_under_before": counts,
        "invalidated_completed_checkpoints": 0 if previous == current else sum(counts.values()),
        "global_reprocessing": False,
        "local_requalification_candidates": sorted(cases),
        "policy_scope": "Existing extraction keys and accounting policy remain unchanged",
    }


def publish_report(root, binding, payloads, result):
    with TemporaryDirectory(prefix=".task10023-", dir=root) as temp:
        stage = Path(temp) / "publication"
        stage.mkdir()
        for name, value in payloads.items():
            task9.publish(stage / name, value)
        (stage / "final_report.md").write_text(
            f"# Historische DTS-Recovery\n\nStatus `{result['status']}`. "
            f"Technisch verifiziert {result['restored']} von 14 Filings.\n\n"
            + "\n".join(
                f"- {r['filing']} · {r['status']}" for r in payloads["extraction_results.json"]
            )
            + "\n\nAusführung im isolierten Research-Bestand. Die neun IFRS- und "
            "33 HTML-Fälle bleiben außerhalb der Recovery.\n",
            encoding="utf-8",
        )
        files = {path.name: digest(path) for path in sorted(stage.iterdir())}
        target = root / fingerprint([binding, files])[:24]
        manifest = result | {"binding": binding, "files": files, **diagnosis.GATES}
        if target.exists():
            require(
                sealed_manifest(target / "manifest.json", digest(target / "manifest.json"))
                == manifest,
                "TASK10023_EXISTING_REPORT_CHANGED",
            )
            return target, True
        task9.publish(stage / "manifest.json", manifest)
        stage.rename(target)
        return target, False


def run(
    path,
    sha,
    *,
    output=OUTPUT,
    work=pipeline.OUTPUT,
    acquisition=pipeline.acquisition.OUTPUT,
    resume=None,
):
    cases, plan, rows, receipts, blocks, sealed_root, previous = load_inputs(path, sha)
    require(
        output.absolute() == output.resolve()
        and all(not output.is_relative_to(p) for p in (work, acquisition, pipeline.RECOVERY)),
        "TASK10023_PROTECTED_OUTPUT",
    )
    with idle_worker(acquisition, work):
        with read_database(work / "work.sqlite3", {}) as reader:
            policy = impact(reader, previous, cases)
        require(policy["unchanged"], "TASK10023_ACCOUNTING_POLICY_DRIFT")
        task9.filing.safe_directory(output)
        runner_sha = digest(Path(__file__))
        if resume:
            prior = sealed_manifest(*resume)
            lineage = Path(prior["binding"]["lineage"])
            require(
                prior["contract"] == CONTRACT
                and prior["batch"] == BATCH
                and prior["binding"]["diagnosis_sha256"] == sha
                and prior["binding"]["policy"] == policy["after"]
                and not prior["activation_performed"]
                and lineage.parent == output
                and lineage != resume[0].parent,
                "TASK10023_RESUME_LINEAGE_CHANGED",
            )
            task9.bulk.directory(lineage)
        else:
            lineage = task9.filing.safe_directory(output / fingerprint((sha, runner_sha))[:24])
        taxonomy = recovery.tax.safe_root(lineage / "taxonomy")
        packages = prepare_lineage(taxonomy, sealed_root, plan)
        overlay = recovery.Resolver(taxonomy)
        sealed = recovery.Resolver(sealed_root / "taxonomy")
        extractor = pipeline.LocalExtraction(lineage / "shards")
        if resume:
            require(prior["binding"]["worker"] == extractor.code, "TASK10023_RESUME_WORKER_CHANGED")
        extractor.taxonomy_key = fingerprint(packages)
        state = lineage / "work.sqlite3"
        if state.exists():
            task9.bulk.plain(state)
        with closing(pipeline.open_work(state)) as db:

            def execute(ident):
                pair = tuple(ident.split("/"))
                return recover_filing(
                    db,
                    ident,
                    cases[ident],
                    blocks[ident],
                    rows[pair],
                    receipts[pair],
                    extractor,
                    sealed,
                    overlay,
                    work,
                )

            results = extract_scope(cases, execute)
        restored = sum(r["status"] == "EXTRACTION_COMPLETE" for r in results)
        result = {
            "contract": CONTRACT,
            "batch": BATCH,
            "status": COMPLETE if restored == len(cases) else GAPS,
            "restored": restored,
            "attempted": len(results),
            "untouched_scope": {"IFRS": 9, "HTML": 33},
            "activation_performed": False,
            "network_requests": 0,
        }
        binding = {
            "diagnosis": str(path),
            "diagnosis_sha256": sha,
            "worker": extractor.code,
            "policy": policy["after"],
            "lineage": str(lineage),
            "runner_sha256": runner_sha,
        }
        target, reused = publish_report(
            output,
            binding,
            {
                "extraction_results.json": results,
                "taxonomy_lineage.json": packages,
                "policy_impact.json": policy,
            },
            result,
        )
    return result | {"directory": str(target), "reused": reused}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnosis-manifest", type=Path, required=True)
    parser.add_argument("--diagnosis-sha256", required=True)
    parser.add_argument("--resume-manifest", type=Path)
    parser.add_argument("--resume-sha256")
    args = parser.parse_args(argv)
    if bool(args.resume_manifest) != bool(args.resume_sha256):
        parser.error("--resume-manifest and --resume-sha256 are required together")
    sys.addaudithook(offline_guard)
    try:
        resume = (
            (args.resume_manifest.absolute(), args.resume_sha256) if args.resume_manifest else None
        )
        result = run(args.diagnosis_manifest.absolute(), args.diagnosis_sha256, resume=resume)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "PARTIAL_BLOCKED", "reason": str(exc)}
    print(pipeline.json_text(result))
    return 3 if result["status"] != COMPLETE else 0


if __name__ == "__main__":
    raise SystemExit(main())
