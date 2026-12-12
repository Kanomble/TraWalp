"""Lossless, cache-only repair for Task 10.0.1 extraction JSON over 256 MiB."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

LIMIT = 256 * 1024**2
HEX64 = re.compile(r"[0-9a-f]{64}\Z")


def sha(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def repair_cache(research, *, limit=LIMIT, apply=False, only_accessions=None):
    """Inspect cached shards; replace only verified, losslessly compactable oversize entries.

    Caller must hold the Task 10.0.1 processing lock when apply=True.
    """
    research = Path(research)
    cache = research / "local-extractions"
    db_path = research / "work.sqlite3"
    if not db_path.is_file() or not cache.is_dir():
        raise ValueError("OVERSIZED_REPAIR_CACHE_UNAVAILABLE")
    db = sqlite3.connect(db_path)
    changes = []
    try:
        rows = db.execute("SELECT id,result FROM extraction ORDER BY id").fetchall()
        for identity, raw_result in rows:
            result = json.loads(raw_result)
            if not result.get("path"):
                continue
            original = Path(result["path"])
            if only_accessions is not None and original.name[:20] not in only_accessions:
                continue
            if not original.is_file() or original.stat().st_size <= limit:
                continue
            if not HEX64.fullmatch(identity) or not HEX64.fullmatch(result.get("sha256", "")):
                raise ValueError("OVERSIZED_REPAIR_INVALID_BINDING")
            if original.resolve().parent.parent != (cache / identity).resolve():
                raise ValueError("OVERSIZED_REPAIR_OUTSIDE_CACHE")
            if not re.fullmatch(r"\d{10}-\d{2}-\d{6}-extraction\.json", original.name):
                raise ValueError("OVERSIZED_REPAIR_INVALID_NAME")
            old_sha = sha(original)
            if old_sha != result["sha256"]:
                raise ValueError("OVERSIZED_REPAIR_ORIGINAL_HASH_CHANGED")
            dts = Path(result.get("dts_path", ""))
            if not dts.is_file() or sha(dts) != result.get("dts_sha256"):
                raise ValueError("OVERSIZED_REPAIR_DTS_HASH_CHANGED")
            shard = json.loads(original.read_bytes())
            if (shard.get("status") != "EXTRACTION_COMPLETE"
                or shard.get("contract") != "F01_TASK9_ARELLE_FILING_V1"
                or shard.get("filing", "").split("/")[-1] != original.name[:20]):
                raise ValueError("OVERSIZED_REPAIR_SHARD_BINDING_CHANGED")
            packed = json.dumps(shard, ensure_ascii=False, sort_keys=True,
                                separators=(",", ":")).encode("utf-8")
            if len(packed) > limit:
                raise ValueError("OVERSIZED_REPAIR_COMPACT_STILL_OVERSIZED")
            new_sha = hashlib.sha256(packed).hexdigest()
            target = original.with_name(original.stem + "-compact-" + old_sha[:12] + ".json")
            record = {"identity": identity, "original": str(original),
                      "original_sha256": old_sha, "original_bytes": original.stat().st_size,
                      "compact": str(target), "compact_sha256": new_sha,
                      "compact_bytes": len(packed)}
            if apply:
                if target.exists():
                    if sha(target) != new_sha:
                        raise ValueError("OVERSIZED_REPAIR_COMPACT_CONFLICT")
                else:
                    fd, temporary = tempfile.mkstemp(prefix=".compact-", dir=target.parent)
                    try:
                        with os.fdopen(fd, "wb") as stream:
                            stream.write(packed)
                            stream.flush()
                            os.fsync(stream.fileno())
                        os.replace(temporary, target)
                    finally:
                        if os.path.exists(temporary):
                            os.unlink(temporary)
                if json.loads(target.read_bytes()) != shard:
                    raise ValueError("OVERSIZED_REPAIR_CONTENT_CHANGED")
                updated = result | {"path": str(target), "sha256": new_sha,
                                    "oversized_repair": record}
                with db:
                    cursor = db.execute(
                        "UPDATE extraction SET result=? WHERE id=? AND result=?",
                        (json.dumps(updated, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")), identity, raw_result),
                    )
                    if cursor.rowcount != 1:
                        raise ValueError("OVERSIZED_REPAIR_CACHE_CHANGED")
            changes.append(record)
        return changes
    finally:
        db.close()


if __name__ == "__main__":
    import argparse
    from trading_system.data.sec_sync_persistence import stage_lock

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research", type=Path, default=Path(
        "G:/TraWalpResearch/import-artifacts/f01-task1001-fundamental-expansion-v1"))
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.apply:
        with stage_lock(args.research / ".processing.lock"):
            records = repair_cache(args.research, apply=True)
    else:
        records = repair_cache(args.research)
    print(json.dumps({"status": "APPLIED" if args.apply else "CHECKED",
                      "count": len(records), "repairs": records}, ensure_ascii=False))
