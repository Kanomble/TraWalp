#!/usr/bin/env python3
"""Run the resumable RESEARCH-READY storage and SEC preflights locally."""

import argparse
import hashlib
import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from threading import Event
from zoneinfo import ZoneInfo

import f01_research_ready_features as features
import f01_research_ready_storage as storage

from trading_system.data.sec_sync_persistence import stage_lock

ROOT = features.runner.ARTIFACTS / "f01-research-ready-v1"
NY = ZoneInfo("America/New_York")


def existing_alpaca():
    root = features.runner.ARTIFACTS / "f01-alpaca-history-raw-v1"
    archives = []
    for path in sorted(root.glob("*/result.json")):
        raw = path.read_bytes()
        result = json.loads(raw)
        if result.get("contract") != "F01_ALPACA_HISTORY_RESULT_V1":
            continue
        sections = []
        for section in result["sections"]:
            for entry in section["pages"]:
                for name in ("raw", "receipt"):
                    member = (path.parent / entry[name]).resolve()
                    if (
                        not member.is_relative_to(path.parent.resolve())
                        or hashlib.sha256(member.read_bytes()).hexdigest()
                        != entry[f"{name}_sha256"]
                    ):
                        raise ValueError(f"ALPACA_REUSE_EVIDENCE_CHANGED: {member}")
            sections.append(
                {
                    "query": section["query"],
                    "received_sessions": section["received_sessions"],
                    "missing_sessions": section["missing_sessions"],
                }
            )
        archives.append(
            {
                "manifest": str(path),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "status": result["status"],
                "sections": sections,
            }
        )
    return archives


def market_gaps(research, archives):
    candidate = research.get("advanced_candidate")
    if not candidate:
        return None
    start, last = map(date.fromisoformat, (candidate["anchors"][0], candidate["anchors"][-1]))
    label_sessions = features.trading_sessions_between(
        last + timedelta(days=1), last + timedelta(days=60)
    )[:21]
    sessions = features.trading_sessions_between(start, label_sessions[-1])
    reuse = set()
    for archive in archives:
        for section in archive["sections"]:
            query = section["query"]
            if (query["feed"], query["adjustment"], query["timeframe"]) != ("sip", "all", "1Day"):
                continue
            begin = datetime.fromisoformat(query["start"]).astimezone(NY).date()
            end = datetime.fromisoformat(query["end"]).astimezone(NY).date()
            missing = set(section["missing_sessions"])
            reuse.update(
                (query["symbols"], day)
                for day in sessions
                if begin <= day <= end and day.isoformat() not in missing
            )
    rows = []
    for cik in candidate["ciks"]:
        symbol = research["issuer_catalog"][cik]
        rows.append(
            {
                "cik": cik,
                "symbol_hint": symbol,
                "security_epoch": "UNBOUND",
                "raw_reuse_sessions": [
                    day.isoformat() for day in sessions if (symbol, day) in reuse
                ],
                "tentative_gap_sessions": [
                    day.isoformat() for day in sessions if (symbol, day) not in reuse
                ],
            }
        )
    return {
        "status": "TENTATIVE_SCOPE_NO_DOWNLOAD",
        "label_horizon_proposal_sessions": 21,
        "label_lookahead_through": label_sessions[-1].isoformat(),
        "provider": "alpaca",
        "feed": "sip",
        "adjustment": "all",
        "timeframe": "1Day",
        "rows": rows,
    }


def active_sec_overlap(ciks):
    path = features.SNAPSHOT.parent.parent / "work.sqlite3"
    if not path.is_file() or any(
        path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-journal")
    ):
        return {"status": "WORK_CHECKPOINT_UNAVAILABLE"}
    before = path.stat()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        rows = list(db.execute("SELECT DISTINCT cik FROM filing WHERE cohort LIKE 'TASK99:%'"))
    after = path.stat()
    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size) or any(
        path.with_name(path.name + suffix).exists() for suffix in ("-wal", "-journal")
    ):
        return {"status": "WORK_CHECKPOINT_CHANGED_DURING_READ"}
    roster = {row[0] for row in rows}
    return {
        "status": "OBSERVED_WORK_CHECKPOINT",
        "cik_count": len(roster),
        "advanced_ciks_in_batch": sorted(roster.intersection(ciks)),
        "msft_in_batch": "0000789019" in roster,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--storage-seconds",
        type=int,
        default=0,
        help="storage checkpoint interval; zero scans all queued directories",
    )
    args = parser.parse_args(argv)
    if args.storage_seconds < 0:
        parser.error("--storage-seconds must be non-negative")
    ROOT.mkdir(exist_ok=True)
    now = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    log_path = ROOT / f"research-ready-{now}.log"
    with log_path.open("x", encoding="utf-8") as log:

        def emit(text):
            print(text, flush=True)
            log.write(text + "\n")
            log.flush()

        emit(f"Log: {log_path}")
        code = 3
        try:
            with stage_lock(ROOT / ".research-ready.lock"):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    stop = Event()
                    work = {
                        "storage": pool.submit(
                            storage.run, ROOT / "storage", args.storage_seconds, stop=stop
                        ),
                        "research": pool.submit(features.run, ROOT / "features"),
                    }
                    results = {}
                    names = {stage: name for name, stage in work.items()}
                    for stage in as_completed(names):
                        name = names[stage]
                        try:
                            results[name] = stage.result()
                            emit(f"{name}: {results[name]['status']}")
                        except KeyboardInterrupt:
                            stop.set()
                            raise
                        except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
                            results[name] = {"status": "BLOCKED", "reason": str(exc)}
                            emit(f"{name}: BLOCKED {exc}")
                storage_report = ROOT / "storage/cleanup_review.json"
                research_report = ROOT / "features/research_preflight.json"
                archives = existing_alpaca()
                planned = market_gaps(results["research"], archives)
                if planned:
                    storage.save(ROOT / "market_gap_preflight.json", planned)
                outstanding = results["research"].get("advanced_candidate") or {}
                handoff = {
                    "storage": {
                        "status": results["storage"]["status"],
                        "report": str(storage_report),
                    },
                    "research": {
                        "status": results["research"]["status"],
                        "report": str(research_report),
                    },
                    "sec_priority_queue": str(ROOT / "features/sec_evidence_queue.csv"),
                    "existing_alpaca_archives": archives,
                    "market_gap_preflight": str(ROOT / "market_gap_preflight.json")
                    if planned
                    else None,
                    "sec_active_batch_overlap": active_sec_overlap(outstanding.get("ciks", [])),
                    "alpaca_download_plan": None,
                    "alpaca_plan_blockers": [
                        "HISTORICAL_SECURITY_SCOPE_UNBOUND",
                        "RETURN_LABEL_HORIZON_PENDING",
                        "CHAMPION_JOINT_WINDOW_PENDING",
                    ],
                    "backtests": "NOT_EXECUTED",
                }
                handoff_path = ROOT / "handoff.json"
                storage.save(handoff_path, handoff)
                emit(f"Handoff: {handoff_path}")
                code = 3 if any(r["status"] == "BLOCKED" for r in results.values()) else 4
        except KeyboardInterrupt:
            code = 130
        except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
            emit(f"BLOCKED {exc}")
        finally:
            emit(f"EXIT_CODE={code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
