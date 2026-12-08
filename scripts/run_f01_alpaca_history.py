#!/usr/bin/env python3
"""Check or acquire historical SIP daily bars into an isolated research archive."""

import argparse
import hashlib
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# The pilot module also establishes the script import paths used by the transport.
import run_f01_task1005 as pilot  # isort: split

import f01_task96_network as transport
from f01_task1005_provider import MAX_PAGES, MAX_SECTIONS, SYMBOL, VARIANT, page_sessions

from trading_system.data.market_sessions import trading_sessions_between
from trading_system.data.sec_sync_persistence import stage_lock

PLAN = "F01_ALPACA_HISTORY_PLAN_V1"
RECEIPT = "F01_ALPACA_HISTORY_RAW_PAGE_V1"
RESULT = "F01_ALPACA_HISTORY_RESULT_V1"
ROOT = pilot.ARTIFACTS / "f01-alpaca-history-raw-v1"
BT01_PLAN = pilot.OUTPUT / "9de123aa1465470a9bf3c4f7/provider_request_plan.json"
BT01_SHA = "46abaf035bb1638e10e645779995e59f3660effd248be1b33977d6d0c7105934"
MAX_PLAN_BYTES = 64 * 1024


def load_plan(path, expected_sha, now):
    with path.open("rb") as stream:
        raw = stream.read(MAX_PLAN_BYTES + 1)
    if len(raw) > MAX_PLAN_BYTES:
        raise ValueError("ALPACA_PLAN_TOO_LARGE")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha and digest != expected_sha.lower():
        raise ValueError("ALPACA_PLAN_SHA256_MISMATCH")
    plan = json.loads(raw)
    if plan["contract"] not in (PLAN, pilot.PLAN):
        raise ValueError("ALPACA_PLAN_CONTRACT_UNSUPPORTED")
    sections = plan["sections"]
    if not isinstance(sections, list) or not 1 <= len(sections) <= MAX_SECTIONS:
        raise ValueError("ALPACA_PLAN_SECTION_COUNT_INVALID")
    windows, previous = [], {}
    for row in sections:
        symbol = row["symbol"]
        start, end, asof = (date.fromisoformat(row[key]) for key in ("start", "end", "asof"))
        if (
            not SYMBOL.fullmatch(symbol)
            or row["request_variant"] != VARIANT
            or not date(2016, 1, 1) <= start <= end <= asof <= now.astimezone(transport.NY).date()
            or (end - start).days > 363
        ):
            raise ValueError("ALPACA_PLAN_WINDOW_INVALID")
        days = trading_sessions_between(start, end)
        if not days or days[0] != start or days[-1] != end or len(days) != row["sessions"]:
            raise ValueError("ALPACA_PLAN_SESSION_COUNT_INVALID")
        query = transport.spy_query([start.isoformat(), end.isoformat()], None)
        if datetime.fromisoformat(query["end"]) > now - timedelta(minutes=15):
            raise ValueError("ALPACA_BASIC_END_MUST_BE_HISTORICAL")
        seen = previous.setdefault(symbol, set())
        if not seen.isdisjoint(days):
            raise ValueError("ALPACA_PLAN_OVERLAPPING_WINDOWS")
        seen.update(days)
        windows.append((query | {"symbols": symbol, "asof": asof.isoformat()}, set(days)))
    return digest, windows


def read_page(folder, query, fetch):
    if not folder.exists():
        return fetch(query), None
    _, receipt = transport.task9.checked(folder / "receipt.json")
    body = folder / "raw.json"
    info = transport.task9.bulk.plain(body)
    if (
        receipt["contract"] != RECEIPT
        or receipt["query"] != query
        or receipt["endpoint"] != transport.SPY_ENDPOINT
        or info.st_size != receipt["bytes"]
        or info.st_size > transport.PAGE_BYTES
    ):
        raise ValueError("ALPACA_ARCHIVE_BINDING_CHANGED")
    with body.open("rb") as stream:
        raw = stream.read(transport.PAGE_BYTES + 1)
    if hashlib.sha256(raw).hexdigest() != receipt["sha256"]:
        raise ValueError("ALPACA_ARCHIVE_SHA256_MISMATCH")
    return raw, receipt


def acquire_window(job, index, base_query, days, fetch):
    query = base_query.copy()
    seen, zero_trade_days, tokens, pages = set(), set(), set(), []
    for index_page in range(MAX_PAGES):
        folder = job / f"window-{index:02d}-page-{index_page:02d}"
        raw, receipt = read_page(folder, query, fetch)
        found, token = page_sessions(
            raw, base_query["symbols"], days, seen, zero_trade_days=zero_trade_days
        )
        if token in tokens:
            raise ValueError("ALPACA_PAGINATION_LOOP")
        seen.update(found)
        if receipt is None:
            receipt = {
                "contract": RECEIPT,
                "endpoint": transport.SPY_ENDPOINT,
                "query": query.copy(),
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "retrieved_utc": datetime.now(UTC).isoformat(),
            }
            transport.save_page(job, folder, raw, receipt)
        pages.append(
            {
                "raw": f"{folder.name}/raw.json",
                "receipt": f"{folder.name}/receipt.json",
                "raw_sha256": receipt["sha256"],
                "receipt_sha256": transport.task9.sha((folder / "receipt.json").read_bytes()),
            }
        )
        if token is None:
            return {
                "query": base_query,
                "pages": pages,
                "expected_sessions": len(days),
                "received_sessions": len(seen),
                "missing_sessions": [day.isoformat() for day in sorted(days - seen)],
                **(
                    {"zero_trade_sessions": [day.isoformat() for day in sorted(zero_trade_days)]}
                    if zero_trade_days
                    else {}
                ),
            }
        tokens.add(token)
        query["page_token"] = token
    raise ValueError("ALPACA_PAGE_LIMIT_REACHED")


def acquire(root, plan_sha, windows, *, fetch=None):
    transport.SEC.safe_directory(root)
    job = root / plan_sha
    with stage_lock(root / ".alpaca-history.lock"):
        transport.SEC.safe_directory(job)
        binding = {"contract": RESULT, "plan_sha256": plan_sha}
        if fetch is None:
            limits = {
                "max_requests": len(windows) * MAX_PAGES * 3,
                "max_bytes": len(windows) * MAX_PAGES * 3 * transport.PAGE_BYTES,
                "requests_per_minute": 30,
            }
            budget = transport.Budget(
                job / "request-budget.json", binding | {"limits": limits}, limits
            )
            sdk = None

            def fetch(query):
                nonlocal sdk
                if sdk is None:
                    from alpaca.data.historical import StockHistoricalDataClient

                    from trading_system.config import load_settings

                    sdk = StockHistoricalDataClient(
                        *load_settings().require_alpaca_credentials(), raw_data=True
                    )
                return transport.alpaca_fetch(sdk, query, budget)

        results = []
        for index, (query, days) in enumerate(windows):
            print(
                f"{index + 1}/{len(windows)} {query['symbols']} {query['start']} {query['end']}",
                file=sys.stderr,
                flush=True,
            )
            results.append(acquire_window(job, index, query, days, fetch))
        status = "RAW_WITH_GAPS" if any(r["missing_sessions"] for r in results) else "RAW_COMPLETE"
        manifest = job / "result.json"
        transport.publish(
            manifest, binding | {"status": status, "sections": results, **pilot.sec.GATES}
        )
    return {"status": status, "manifest": str(manifest)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plan", type=Path, help="provider request plan (default: published BT-01)"
    )
    parser.add_argument("--plan-sha256", help="expected SHA-256 for an explicit plan")
    parser.add_argument("--download", action="store_true", help="fetch and store raw responses")
    args = parser.parse_args(argv)
    if args.plan_sha256 and not args.plan:
        parser.error("--plan-sha256 requires --plan")
    try:
        digest, windows = load_plan(
            args.plan or BT01_PLAN,
            args.plan_sha256 if args.plan else BT01_SHA,
            datetime.now(UTC),
        )
        result = {
            "status": "PLAN_VALID",
            "plan_sha256": digest,
            "sections": [{"query": query, "sessions": len(days)} for query, days in windows],
        }
        if args.download:
            result = acquire(ROOT, digest, windows)
    except KeyboardInterrupt:
        print(json.dumps({"status": "INTERRUPTED"}))
        return 130
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        return 3
    print(json.dumps(result, sort_keys=True))
    return 4 if result["status"] == "RAW_WITH_GAPS" else 0


if __name__ == "__main__":
    raise SystemExit(main())
