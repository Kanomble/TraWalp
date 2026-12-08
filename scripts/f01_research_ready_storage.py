"""Read-only, resumable directory census and conservative cleanup review."""

import hashlib
import json
import os
import shutil
import sqlite3
import stat
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docs/tools"))

from f01_storage_census import windows_allocation  # noqa: E402

RESEARCH = Path("G:/TraWalpResearch")
SCRATCH = ("t3c2ec", "te354d")
PROTECTED = (
    "research-databases",
    "sec-originals",
    "sec-backups",
    "backup-validation",
    "sec-staging",
    "arelle",
    "arelle-evidence",
    "taxonomy-cache",
)


def save(path, value):
    part = path.with_suffix(".tmp")
    part.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    part.replace(path)


def safe_stat(item):
    info = item.stat(follow_symlinks=False)
    if stat.S_ISLNK(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return None
    return info


def scan_directory(path, exclude):
    children, skipped = [], []
    byte_count = count = 0
    try:
        if safe_stat(path) is None:
            return [], [{"path": str(path), "reason": "REPARSE_NOT_TRAVERSED"}], 0, 0
        with os.scandir(path) as items:
            for entry in items:
                try:
                    info = safe_stat(entry)
                    if info is None or Path(entry.path) == exclude:
                        skipped.append({"path": entry.path, "reason": "REPARSE_OR_OUTPUT"})
                    elif stat.S_ISDIR(info.st_mode):
                        children.append(Path(entry.path))
                    elif stat.S_ISREG(info.st_mode):
                        byte_count += info.st_size
                        count += 1
                except OSError as exc:
                    skipped.append({"path": entry.path, "reason": str(exc)})
    except OSError as exc:
        skipped.append({"path": str(path), "reason": str(exc)})
    return children, skipped, byte_count, count


def measure_scratch(root):
    allocate = windows_allocation()
    files, skipped = [], []
    pending = [root / name for name in SCRATCH if (root / name).is_dir()]
    while pending:
        folder = pending.pop()
        try:
            if safe_stat(folder) is None:
                skipped.append(str(folder))
                continue
            with os.scandir(folder) as entries:
                for entry in entries:
                    path = Path(entry.path)
                    info = safe_stat(entry)
                    if info is None:
                        skipped.append(str(path))
                    elif stat.S_ISDIR(info.st_mode):
                        pending.append(path)
                    elif stat.S_ISREG(info.st_mode):
                        before = path.stat()
                        with path.open("rb") as stream:
                            sha = hashlib.file_digest(stream, "sha256").hexdigest()
                        after = path.stat()
                        if (
                            before.st_size != after.st_size
                            or before.st_mtime_ns != after.st_mtime_ns
                            or not os.path.samestat(before, after)
                        ):
                            skipped.append(str(path))
                            continue
                        allocated = allocate(path, after.st_size)
                        files.append(
                            {
                                "path": str(path.absolute()),
                                "file_type": "REGULAR_FILE",
                                "file_id": after.st_ino,
                                "volume_id": after.st_dev,
                                "links": after.st_nlink,
                                "logical_bytes": after.st_size,
                                "allocated_bytes": allocated,
                                "modified_utc": datetime.fromtimestamp(
                                    after.st_mtime, UTC
                                ).isoformat(),
                                "sha256": sha,
                                "expected_reclaimable_bytes": None,
                                "reason": "TEST_FIXTURES_VISIBLE_BUT_DEPENDENCY_CLOSURE_UNVERIFIED",
                            }
                        )
        except OSError as exc:
            skipped.append(f"{folder}: {exc}")
    return sorted(files, key=lambda row: row["path"].casefold()), skipped


def run(output, seconds, *, root=RESEARCH, stop=None):
    output.mkdir(parents=True, exist_ok=True)
    checkpoint = output / "storage.sqlite3"
    limit = time.monotonic() + seconds if seconds else None
    with closing(sqlite3.connect(checkpoint)) as db:
        with db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS directories ("
                "path TEXT NOT NULL UNIQUE, top TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, "
                "logical_bytes INTEGER, files INTEGER, skipped TEXT)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS storage_pending ON directories(done)")
            db.execute("INSERT OR IGNORE INTO directories(path,top) VALUES (?,?)", (str(root), "."))
        before = db.execute("SELECT COUNT(*) FROM directories WHERE done=1").fetchone()[0]
        with ThreadPoolExecutor(max_workers=8) as pool:
            while (stop is None or not stop.is_set()) and (
                limit is None or time.monotonic() < limit
            ):
                pending = db.execute(
                    "SELECT path,top FROM directories WHERE done=0 ORDER BY rowid LIMIT 48"
                ).fetchall()
                if not pending:
                    break
                scans = pool.map(
                    scan_directory,
                    (Path(path) for path, _ in pending),
                    [output.parent] * len(pending),
                )
                with db:
                    for (path, top), (children, errors, byte_count, count) in zip(
                        pending, scans, strict=True
                    ):
                        db.executemany(
                            "INSERT OR IGNORE INTO directories(path,top) VALUES (?,?)",
                            [(str(c), c.name if top == "." else top) for c in children],
                        )
                        db.execute(
                            "UPDATE directories SET done=1,logical_bytes=?,files=?,skipped=? "
                            "WHERE path=?",
                            (byte_count, count, json.dumps(errors), path),
                        )
        totals = [
            {"root": top, "logical_bytes": size or 0, "files": files or 0, "pending_dirs": pending}
            for top, size, files, pending in db.execute(
                "SELECT top,SUM(logical_bytes),SUM(files),SUM(1-done) "
                "FROM directories GROUP BY top ORDER BY SUM(logical_bytes) DESC"
            )
        ]
        skipped = [
            item
            for (record,) in db.execute("SELECT skipped FROM directories WHERE skipped <> '[]'")
            for item in json.loads(record)
        ]
        after = db.execute("SELECT COUNT(*) FROM directories WHERE done=1").fetchone()[0]
        subtrees = Counter()
        for folder, size in db.execute("SELECT path,logical_bytes FROM directories WHERE done=1"):
            relative = Path(folder).relative_to(root).parts
            if relative:
                depth = 3 if relative[0] == "import-artifacts" else 2
                subtrees["/".join(relative[:depth])] += size
    candidates, scratch_skipped = measure_scratch(root)
    result = {
        "status": "STORAGE_RESUMABLE"
        if any(r["pending_dirs"] for r in totals)
        else "STORAGE_SCANNED",
        "measured_utc": datetime.now(UTC).isoformat(),
        "volume_free_bytes": shutil.disk_usage(root).free,
        "reused_directories": before,
        "new_directories": after - before,
        "totals": totals,
        "largest_measured_subtrees": [
            {"relative": name, "logical_bytes": size} for name, size in subtrees.most_common(24)
        ],
        "skipped": skipped,
        "protected_roots": [str(root / name) for name in PROTECTED],
        "approval_ready": [],
        "approval_ready_bytes": 0,
        "archive_eligible_bytes": None,
        "archive_blocker": "TARGET_VOLUME_AND_RESTORE_NOT_VERIFIED",
        "review_only": candidates,
        "review_errors": scratch_skipped,
    }
    save(output / "cleanup_review.json", result)
    return result
