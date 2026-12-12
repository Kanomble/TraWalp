import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from f01_oversized_extraction_repair import repair_cache


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture(tmp_path):
    research = tmp_path / "research"
    identity = "a" * 64
    folder = research / "local-extractions" / identity / "dts-1234"
    folder.mkdir(parents=True)
    original = folder / "0000065984-21-000096-extraction.json"
    shard = {"contract": "F01_TASK9_ARELLE_FILING_V1", "status": "EXTRACTION_COMPLETE",
             "filing": "0000007323/0000065984-21-000096", "observations": ["X" * 300]}
    raw = json.dumps(shard, indent=2).encode()
    original.write_bytes(raw)
    dts = folder / "dts.json"
    dts.write_bytes(b"{}")
    result = {"path": str(original), "sha256": sha(raw),
              "dts_path": str(dts), "dts_sha256": sha(b"{}")}
    db = sqlite3.connect(research / "work.sqlite3")
    db.execute("CREATE TABLE extraction (id TEXT PRIMARY KEY, cache_key TEXT, result TEXT)")
    db.execute("INSERT INTO extraction VALUES (?,?,?)", (identity, "key", json.dumps(result)))
    db.commit()
    db.close()
    return research, original, raw, shard


def test_lossless_repair_and_idempotency(tmp_path):
    research, original, raw, shard = fixture(tmp_path)
    limit = len(raw) - 1
    assert len(json.dumps(shard, sort_keys=True, separators=(",", ":")).encode()) < limit
    preview = repair_cache(research, limit=limit)
    assert len(preview) == 1
    assert not (original.parent / (original.stem + "-compact-" + sha(raw)[:12] + ".json")).exists()
    applied = repair_cache(research, limit=limit, apply=True)
    assert applied == preview
    assert original.read_bytes() == raw
    with sqlite3.connect(research / "work.sqlite3") as db:
        result = json.loads(db.execute("SELECT result FROM extraction").fetchone()[0])
    assert json.loads((original.parent / result["path"]).read_bytes()) == shard
    assert result["sha256"] == applied[0]["compact_sha256"]
    assert repair_cache(research, limit=limit, apply=True) == []


def test_bad_original_hash_refuses_mutation(tmp_path):
    research, original, raw, _ = fixture(tmp_path)
    original.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="ORIGINAL_HASH_CHANGED"):
        repair_cache(research, limit=len(raw) - 1, apply=True)
    with sqlite3.connect(research / "work.sqlite3") as db:
        assert json.loads(db.execute("SELECT result FROM extraction").fetchone()[0])["sha256"] == sha(raw)


def test_scope_and_noncompactable_shard(tmp_path):
    research, original, raw, _ = fixture(tmp_path)
    assert repair_cache(research, limit=100, apply=True, only_accessions={"other"}) == []
    with pytest.raises(ValueError, match="COMPACT_STILL_OVERSIZED"):
        repair_cache(research, limit=100, apply=True)
    assert original.read_bytes() == raw
    assert list(original.parent.glob("*-compact-*.json")) == []
