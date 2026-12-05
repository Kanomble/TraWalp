"""Focused tests of scoped DTS recovery and deferred reintegration."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task10023 as recover  # noqa: E402
import run_f01_task10023_activate as handoff  # noqa: E402

pipeline = recover.pipeline
task9 = recover.task9


def diagnosed():
    cases = []
    for cause, status, size, prefix in [
        ("XBRL_US_2009", recover.diagnosis.LOCAL, 13, "GAAP"),
        ("FASB_2022Q3", recover.diagnosis.LOCAL, 1, "FASB"),
        ("IFRS_ACCOUNTING_TAXONOMY", recover.diagnosis.EXTERNAL, 9, "IFRS"),
        ("NO_XBRL_ENTRYPOINT_IN_BOUND_ORIGINALS", recover.diagnosis.NO_ENTRY, 33, "HTML"),
    ]:
        cases.extend(
            {"filing": f"{prefix}{i}", "cause": cause, "readiness": status} for i in range(size)
        )
    cases[0]["filing"], cases[13]["filing"] = recover.PILOTS
    return cases


def test_exact_scope_and_both_pilots_gate_the_remaining_twelve():
    cases = recover.local_cases(diagnosed())
    assert len(cases) == 14 and not any(k.startswith(("IFRS", "HTML")) for k in cases)

    def invoke(ident, fail=False):
        return {"filing": ident, "status": "BLOCKED" if fail else "EXTRACTION_COMPLETE"}

    failed = recover.extract_scope(cases, lambda ident: invoke(ident, ident == recover.PILOTS[0]))
    assert [r["filing"] for r in failed] == list(recover.PILOTS)
    repaired = recover.extract_scope(cases, invoke)
    assert {r["filing"] for r in repaired} == cases.keys()
    questionable = diagnosed()
    questionable[-1]["readiness"] = recover.diagnosis.LOCAL
    with pytest.raises(ValueError, match="GROUP_CHANGED"):
        recover.local_cases(questionable)


def test_manifest_verifies_all_members_and_rejects_mutation(tmp_path):
    p = tmp_path / "manifest.json"
    member = tmp_path / "member.json"
    digest = task9.publish(member, {"rule": "no substitutions"})
    seal = task9.publish(p, {"files": {member.name: digest}})
    assert recover.sealed_manifest(p, seal)["files"] == {member.name: digest}
    member.write_bytes(b"{}")
    with pytest.raises(ValueError, match="MANIFEST_MEMBER_CHANGED"):
        recover.sealed_manifest(p, seal)
    with pytest.raises(ValueError, match="HASH_MISMATCH"):
        recover.sealed_manifest(p, "b" * 64)


def test_missing_or_damaged_official_archive_never_reaches_publisher(tmp_path, monkeypatch):
    def forbid(*args, **kwargs):
        pytest.fail("Unverified bytes reached the cache publisher")

    monkeypatch.setattr(recover.recovery.tax, "store", forbid)
    releases = {}
    for url, sha in recover.recovery.RELEASES.items():
        folder = tmp_path / "responses" / recover.fingerprint(url)[:24]
        folder.mkdir(parents=True)
        p = folder / "receipt.json"
        receipt = task9.publish(p, {"url": url, "sha256": sha, "bytes": 2})
        releases[url] = {
            "receipt": str(p),
            "receipt_sha256": receipt,
            "archive_sha256": sha,
            "status": "VERIFIED_ARCHIVED_OFFICIAL_RELEASE",
        }
    with pytest.raises(FileNotFoundError):
        recover.prepare_lineage(tmp_path / "isolated", tmp_path, {"local_releases": releases})
    for url in releases:
        (tmp_path / "responses" / recover.fingerprint(url)[:24] / "content").write_bytes(b"XX")
    with pytest.raises(ValueError, match="CONTENT_HASH_MISMATCH"):
        recover.prepare_lineage(tmp_path / "isolated", tmp_path, {"local_releases": releases})


def entry(namespace, *, digest="a" * 64, dependencies=()):
    return {
        "status": "BOUND",
        "source": {"sha256": digest, "namespace": namespace},
        "dependencies": list(dependencies),
    }


def test_scoped_closure_checks_original_namespace_hash_and_transitive_graph():
    original = {"base.xsd": entry("urn:a", dependencies=["child.xsd"]), "child.xsd": entry("urn:b")}
    resolver = SimpleNamespace(arelle=None, closure=lambda *args: original)
    scoped = recover.VerifiedResolver(resolver, recover.graph(original))
    assert scoped.closure({}, {}) == original
    for replacement in [
        {"status": "MISSING_EVIDENCE"},
        entry("urn:else"),
        entry("urn:b", digest="b" * 64),
        entry("urn:b", dependencies=["unreviewed.xsd"]),
    ]:
        resolver.closure = lambda *args, replacement=replacement: (
            original | {"child.xsd": replacement}
        )
        with pytest.raises(ValueError, match="BOUND|GRAPH_CHANGED"):
            scoped.closure({}, {})


def test_extra_runtime_schema_requires_exact_record_and_namespace(monkeypatch):
    # Emulate already locally verified schema bytes without supplying any replacement taxonomy.
    raw = b"fixture receipt payload"
    sha = task9.sha(raw)
    proof = {
        "sha256": sha,
        "arelle_release": "2.47.5",
        "wheel_record": "arelle/resources/cache/http/www.xbrl.org/2006/xbrldi-2006.xsd",
    }
    monkeypatch.setattr(recover, "XBRLDI_SHA", sha)
    monkeypatch.setattr(
        recover.recovery.tax, "document_namespace", lambda data, uri: recover.XBRLDI_NAMESPACE
    )
    original = {"base.xsd": entry("urn:a")}
    expanded = original | {recover.XBRLDI: entry(None) | {"source": proof}}
    resolver = SimpleNamespace(arelle=None, read=lambda uri: (raw, proof))
    scoped = recover.VerifiedResolver(resolver, recover.graph(original))
    assert scoped.verify(expanded)[recover.XBRLDI][0] == sha
    with pytest.raises(ValueError, match="GRAPH_CHANGED"):
        scoped.verify(expanded | {"unexpected.xsd": entry("urn:b")})
    monkeypatch.setattr(recover.recovery.tax, "document_namespace", lambda data, uri: "urn:wrong")
    with pytest.raises(ValueError, match="DIMENSION_SCHEMA_BINDING_CHANGED"):
        scoped.verify(expanded)


@pytest.mark.parametrize("locked", [".processing.lock", ".ingestion.lock"])
def test_existing_lock_conflict_refuses_recovery(tmp_path, locked):
    acquisition, work = tmp_path / "acq", tmp_path / "work"
    for folder, name in [(acquisition, ".ingestion.lock"), (work, ".processing.lock")]:
        folder.mkdir()
        (folder / name).write_bytes(b"")
    location = (work if locked == ".processing.lock" else acquisition) / locked
    with (
        task9.stage_lock(location),
        pytest.raises(ValueError, match="ACTIVE_PROCESS"),
        recover.idle_worker(acquisition, work),
    ):
        pytest.fail("recovery while a worker is active")
    assert location.read_bytes() == b""


def populate(db, ident, result, receipt, policy, *, old_token="old", previous=None):
    with db:
        db.execute(
            "INSERT INTO filing VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                ident,
                "CIK",
                "SYM",
                f"TASK99:{recover.BATCH}",
                "{}",
                "{}",
                "version",
                policy,
                "DTS_BLOCKED",
                old_token,
                pipeline.json_text(
                    {"original_sha256": recover.fingerprint(receipt), "dts_sha256": "before"}
                ),
            ),
        )
        db.execute(
            "INSERT INTO extraction VALUES (?,?,?)",
            (
                result["identity"],
                "old",
                pipeline.json_text(
                    previous or {"reason": "LOCAL_DTS_INCOMPLETE", "dts_sha256": "before"}
                ),
            ),
        )


def handoff_case(tmp_path, ident, *, policy="unchanged"):
    receipt = {"directory": "sealed", "documents": []}
    dts = tmp_path / f"{ident}.json"
    sha = task9.publish(dts, {"isolated_closure": True})
    original = recover.fingerprint(receipt)
    extractor = {"worker": "froze"}
    result = {
        "sha256": "shard",
        "identity": recover.fingerprint([ident, original, extractor]),
        "extractor": extractor,
        "path": str(tmp_path / "shard.json"),
        "dts_path": str(dts),
        "dts_sha256": sha,
    }
    return (
        receipt,
        result,
        {
            "filing": ident,
            "extraction": result,
            "prior_checkpoint": "old",
            "original_sha256": original,
        },
        policy,
    )


def test_handoff_only_changes_extraction_cache_and_native_resume_reuses_it(tmp_path):
    receipt, result, row, policy = handoff_case(tmp_path, "allowed")
    with closing(pipeline.open_work(tmp_path / "work.db")) as db:
        populate(db, "allowed", result, receipt, policy)
        original = tuple(db.execute("SELECT * FROM filing").fetchone())
        jobs = {"allowed": ({}, receipt)}
        check = handoff.insert_handoff(db, jobs, [row], policy, lambda *args: None, check_only=True)
        assert check["eligible_extraction_cache_ids"] == ["allowed"]
        assert db.execute("SELECT cache_key FROM extraction").fetchone()[0] == "old"
        first = handoff.insert_handoff(db, jobs, [row], policy, lambda *args: None)
        second = handoff.insert_handoff(db, jobs, [row], policy, lambda *args: None)
        assert first["imported_extraction_cache_ids"] == second["reused_extraction_cache_ids"]
        assert original == tuple(db.execute("SELECT * FROM filing").fetchone())
        native = pipeline.LocalExtraction.__new__(pipeline.LocalExtraction)
        native.code = result["extractor"]
        job = pipeline.Job(
            {"filing": "allowed"},
            {"original_sha256": row["original_sha256"], "receipt": receipt},
            original={},
        )
        assert native.extract(db, job) == result


def test_handoff_rolls_back_if_it_would_overwrite_another_verified_shard(tmp_path):
    a, result_a, earlier, policy = handoff_case(tmp_path, "allowed")
    b, result_b, later, _ = handoff_case(tmp_path, "existing")
    with closing(pipeline.open_work(tmp_path / "work.db")) as db:
        populate(db, "allowed", result_a, a, policy)
        populate(
            db,
            "existing",
            result_b,
            b,
            policy,
            previous=result_b | {"sha256": "distinct successful shard"},
        )
        with pytest.raises(ValueError, match="SUCCESSFUL_SHARD_PRESERVED"):
            handoff.insert_handoff(
                db,
                {"allowed": ({}, a), "existing": ({}, b)},
                [earlier, later],
                policy,
                lambda *args: None,
            )
        assert [x[0] for x in db.execute("SELECT cache_key FROM extraction")] == ["old", "old"]


def test_policy_impact_reports_drift_without_reassigning_policy():
    actual = recover.fingerprint(pipeline.fingerprints())
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(pipeline.SCHEMA)
        db.execute(
            "INSERT INTO filing VALUES ('existing','1','SYM','cohort','{}','{}','0',"
            "?, 'RESEARCH_QUALIFIED','token','{}')",
            (actual,),
        )
        same = recover.impact(db, actual, {})
        assert same["unchanged"] and same["invalidated_completed_checkpoints"] == 0
        db.execute("UPDATE filing SET policy='old'")
        old = recover.impact(db, "old", {})
        assert not old["unchanged"] and old["invalidated_completed_checkpoints"] == 1
