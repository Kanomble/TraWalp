#!/usr/bin/env python3
"""Stage verified Alpaca originals for Task 10.0.3 without assigning market evidence."""

import argparse
import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import run_f01_alpaca_history as archive  # isort: split

from f01_task1003_evidence import PACK
from f01_task1005_provider import page_sessions

from trading_system.data.market_sessions import trading_sessions_between

ROOT = archive.pilot.ARTIFACTS / "f01-alpaca-market-pack-drafts-v1"
FIELDS = (
    "symbol",
    "session",
    "security_id",
    "source_reference",
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
)
PAGE = re.compile(r"window-\d{2}-page-\d{2}/raw\.json")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_member(root, name, sha):
    path = root / name
    archive.pilot.sec.file_state(path)
    raw = path.read_bytes()
    if digest(raw) != sha:
        raise ValueError(f"ALPACA_MEMBER_SHA256_MISMATCH: {name}")
    return raw


def collect(source, expected_sha, end):
    result = json.loads(read_member(source.parent, source.name, expected_sha))
    if result["contract"] != archive.RESULT or result["status"] != "RAW_COMPLETE":
        raise ValueError("COMPLETE_ALPACA_RAW_ARCHIVE_REQUIRED")
    members, references, rows, observed = {}, {}, [], set()
    for section in result["sections"]:
        base = section["query"]
        symbol = base["symbols"]
        begin, finish = (archive.pilot.sec.stamp(base[key]) for key in ("start", "end"))
        days = set(
            trading_sessions_between(
                begin.astimezone(archive.transport.NY).date(),
                finish.astimezone(archive.transport.NY).date(),
            )
        )
        found, token, cursors = set(), None, set()
        for page in section["pages"]:
            raw_path = page["raw"]
            if not PAGE.fullmatch(raw_path) or page["receipt"] != raw_path.replace(
                "raw.json", "receipt.json"
            ):
                raise ValueError("ALPACA_ARCHIVE_MEMBER_NAME_INVALID")
            raw = read_member(source.parent, raw_path, page["raw_sha256"])
            receipt_raw = read_member(source.parent, page["receipt"], page["receipt_sha256"])
            receipt = json.loads(receipt_raw)
            query = base | ({"page_token": token} if token else {})
            if (
                receipt["contract"] != archive.RECEIPT
                or receipt["query"] != query
                or receipt["endpoint"] != archive.transport.SPY_ENDPOINT
                or receipt["sha256"] != page["raw_sha256"]
                or receipt["bytes"] != len(raw)
                or (query["feed"], query["adjustment"], query["timeframe"])
                != ("sip", "all", "1Day")
                or token in cursors
            ):
                raise ValueError("ALPACA_EVIDENCE_RECEIPT_MISMATCH")
            cursors.add(token)
            seen, token = page_sessions(raw, symbol, days, found)
            found.update(seen)
            reference = raw_path.split("/")[0]
            if reference in references:
                raise ValueError("ALPACA_DUPLICATE_SOURCE_PAGE")
            raw_name, receipt_name = f"{reference}.json", f"{reference}-receipt.json"
            members.update({raw_name: raw, receipt_name: receipt_raw})
            references[reference] = {"kind": "BAR_PAGE", "file": raw_name, "receipt": receipt_name}
            for bar in (json.loads(raw, parse_float=str)["bars"] or {}).get(symbol, []):
                day = archive.pilot.sec.stamp(bar["t"]).astimezone(archive.transport.NY).date()
                if day > end or (symbol, day) in observed:
                    raise ValueError("ALPACA_OUT_OF_RANGE_OR_DUPLICATE_SESSION")
                observed.add((symbol, day))
                rows.append(
                    (
                        symbol,
                        day,
                        "",
                        reference,
                        bar["t"],
                        *(bar[key] for key in ("o", "h", "l", "c", "v")),
                    )
                )
        if token is not None or found != days or section["received_sessions"] != len(found):
            raise ValueError("ALPACA_ARCHIVE_SECTION_COVERAGE_MISMATCH")
    symbols = sorted({symbol for symbol, _ in observed})
    if not 2 <= len(symbols) <= 6 or "SPY" not in symbols:
        raise ValueError("TASK1003_PILOT_REQUIRES_SPY_AND_ONE_TO_FIVE_SECURITIES")
    return symbols, members, references, sorted(rows)


def stage(source, expected_sha, start, end, root=ROOT):
    symbols, members, references, rows = collect(source, expected_sha, end)
    root.mkdir(exist_ok=True)
    published = root / f"{expected_sha[:16]}-{start}-{end}"
    with TemporaryDirectory(prefix=".market-pack-", dir=root) as work:
        draft = Path(work) / "pack"
        draft.mkdir()
        for name, raw in members.items():
            (draft / name).write_bytes(raw)
        (draft / "security.json").write_text("[]\n", encoding="utf-8")
        (draft / "corporate_actions.json").write_text("{}\n", encoding="utf-8")
        with (draft / "daily_bars.csv").open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(FIELDS)
            writer.writerows(rows)
        manifest = {
            "contract": PACK,
            "prepared_by": "Codex",
            "status": "UNREVIEWED_RAW_DRAFT",
            "source": {"manifest": str(source.absolute()), "sha256": expected_sha},
            "requested_start": start.isoformat(),
            "requested_end": end.isoformat(),
            "symbols": symbols,
            "provider": "alpaca",
            "feed": "sip",
            "adjustment": "all",
            "timeframe": "1d",
            "references": references,
            "files": {p.name: digest(p.read_bytes()) for p in sorted(draft.iterdir())},
        }
        name = "evidence_manifest.json"
        body = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
        (draft / name).write_bytes(body)
        if published.exists():
            for member in draft.iterdir():
                read_member(published, member.name, digest(member.read_bytes()))
        else:
            draft.rename(published)
    return {
        "status": manifest["status"],
        "manifest": str(published / name),
        "sha256": digest(body),
        "bars": len(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    if args.start > args.end:
        parser.error("--start must be on or before --end")
    try:
        print(json.dumps(stage(args.source, args.sha256.lower(), args.start, args.end)))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
