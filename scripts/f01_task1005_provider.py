"""Explicitly authorized Alpaca-only acquisition for a pinned, bounded pilot plan."""

import json
import re
import shutil
from datetime import UTC, date, datetime
from datetime import time as clock
from decimal import Decimal
from pathlib import Path

import f01_task96_network as transport
from f01_task100_sources import GATES, require, sha, stamp
from f01_task1004_sources import json_bound, local_evidence
from run_f01_task1005 import PLAN, require_output

from trading_system.data.market_sessions import trading_sessions_between
from trading_system.data.sec_sync_persistence import stage_lock

AUTHORIZATION = "F01_TASK1005_ALPACA_PILOT_AUTHORIZATION_V1"
MAX_SECTIONS = 16
MAX_PAGES = 4
REQUESTS = 24
LIMITS = {
    "max_requests": REQUESTS,
    "max_bytes": REQUESTS * transport.PAGE_BYTES,
    "requests_per_minute": 30,
}
VARIANT = {"provider": "alpaca", "feed": "sip", "adjustment": "all", "timeframe": "1Day"}
SYMBOL = re.compile(r"[A-Z][A-Z0-9.\-]{0,9}")


def authorized_scope(args):
    plan = json_bound(args.request_plan, args.request_plan_sha256)
    auth = json_bound(args.authorization, args.authorization_sha256)
    require(
        plan["contract"] == PLAN
        and plan["status"] == "PLAN_ONLY_PENDING_EXPLICIT_AUTHORIZATION"
        and all(plan[k] is False for k in GATES)
        and auth["contract"] == AUTHORIZATION
        and auth["decision"] == "AUTHORIZED_BOUNDED_ALPACA_PILOT"
        and auth["plan_sha256"] == args.request_plan_sha256
        and auth["authorized_by"].strip()
        and stamp(auth["authorized_at"]) <= datetime.now(UTC),
        "PILOT_PROVIDER_EXPLICIT_SCOPE_AUTHORIZATION_REQUIRED",
    )
    symbols = {"SPY", plan["symbol"]}
    require(
        plan["benchmark"] == "SPY"
        and len(symbols) == 2
        and SYMBOL.fullmatch(plan["symbol"])
        and set(auth["security_ids"]) == symbols
        and all(isinstance(value, str) and value.strip() for value in auth["security_ids"].values())
        and len(set(auth["security_ids"].values())) == 2,
        "PILOT_PROVIDER_SECURITY_BINDING_INVALID",
    )
    for key in (
        "historical_sip_entitlement",
        "archival_rights",
        "security_identity_and_price_basis",
    ):
        member = auth["evidence"][key]
        name = member["file"]
        require(
            Path(name).name == name
            and sha(local_evidence(args.authorization.with_name(name))) == member["sha256"],
            f"PILOT_PROVIDER_EVIDENCE_HASH_CHANGED: {key}",
        )
    basis = date.fromisoformat(auth["adjustment_basis_date"])
    valuation = date.fromisoformat(plan["eligibility_probe"]["session"])
    begin = date.fromisoformat(plan["warmup_start"])
    end = date.fromisoformat(plan["execution_end"])
    requested = plan["sections"]
    require(
        0 < len(requested) <= MAX_SECTIONS
        and plan["eligibility_probe"]["symbol"] == "SPY"
        and begin <= valuation <= end <= basis <= datetime.now(UTC).date()
        and (end - begin).days <= 550,
        "PILOT_PROVIDER_SCOPE_LIMIT",
    )
    windows = []
    seen = {symbol: set() for symbol in symbols}
    for section in requested:
        symbol = section["symbol"]
        start, stop, asof = (date.fromisoformat(section[k]) for k in ("start", "end", "asof"))
        require(
            symbol in symbols
            and begin <= start <= stop <= asof == end
            and (stop - start).days <= 363
            and section["request_variant"] == VARIANT,
            "PILOT_PROVIDER_SECTION_OUTSIDE_AUTHORIZED_SCOPE",
        )
        days = trading_sessions_between(start, stop)
        require(
            days
            and days[0] == start
            and days[-1] == stop
            and len(days) == section["sessions"]
            and seen[symbol].isdisjoint(days),
            "PILOT_PROVIDER_SESSION_SCOPE_INVALID",
        )
        seen[symbol].update(days)
        windows.append((symbol, days))
    # One day of SPY tests actual entitlement before any larger section.
    # If SPY is missing, use its first missing day for the check and archive it once.
    probe = min(seen["SPY"], default=valuation)
    remaining = [
        (symbol, days[1:] if symbol == "SPY" and days[0] == probe else days)
        for symbol, days in windows
    ]
    return auth, end, basis, [("SPY", [probe]), *((s, d) for s, d in remaining if d)]


def page_sessions(raw, symbol, days, seen, *, zero_trade_days=None):
    payload = json.loads(raw, parse_float=Decimal)
    bars = payload["bars"] or {}
    require(isinstance(bars, dict) and set(bars) <= {symbol}, "PILOT_PROVIDER_UNEXPECTED_SYMBOL")
    found = set()
    for row in bars.get(symbol, []):
        local = stamp(row["t"]).astimezone(transport.NY)
        day = local.date()
        require(
            day in days
            and day not in seen
            and day not in found
            and (zero_trade_days is None or day not in zero_trade_days)
            and local.time() == clock.min,
            "PILOT_PROVIDER_INVALID_DUPLICATE_OR_OUT_OF_SCOPE_BAR",
        )
        prices = tuple(row[key] for key in ("o", "h", "l", "c"))
        if transport.valid_bar((row["t"], *prices, row["v"])):
            found.add(day)
            continue
        # A flat provider observation with no trades is evidence of a gap.
        # The strict pilot caller leaves this option disabled.
        require(
            zero_trade_days is not None
            and all(
                type(row.get(key)) in (int, Decimal) and row[key] == 0 for key in ("v", "n", "vw")
            )
            and len(set(prices)) == 1
            and transport.valid_bar((row["t"], *prices, 1)),
            "PILOT_PROVIDER_INVALID_DUPLICATE_OR_OUT_OF_SCOPE_BAR",
        )
        zero_trade_days.add(day)
    cursor = payload.get("next_page_token")
    require(
        cursor is None
        or (
            isinstance(cursor, str)
            and 0 < len(cursor) <= 4096
            and cursor.isascii()
            and not any(c.isspace() for c in cursor)
        ),
        "PILOT_PROVIDER_INVALID_CONTINUATION",
    )
    return found, cursor


def archive_window(job, index, symbol, days, asof, basis, security_id, fetch):
    token, previous, seen = None, set(), set()
    for page in range(MAX_PAGES):
        query = transport.spy_query([d.isoformat() for d in days], token)
        query.update(symbols=symbol, asof=asof.isoformat())
        archive = job / f"window-{index:02d}-page-{page:02d}"
        if archive.exists():
            path = local_evidence(archive / "receipt.json")
            receipt = transport.task9.checked(path)[1]
            body = local_evidence(archive / "raw.json")
            require(
                receipt["sha256"] == sha(body)
                and receipt["query"] == query
                and receipt["endpoint"] == transport.SPY_ENDPOINT
                and receipt["security_ids"] == {symbol: security_id}
                and receipt["adjustment_basis_date"] == basis.isoformat(),
                "PILOT_PROVIDER_ARCHIVE_BINDING_CHANGED",
            )
            raw = body.read_bytes()
        else:
            raw = fetch(query)
        found, token = page_sessions(raw, symbol, days, seen)
        seen.update(found)
        if not archive.exists():
            receipt = {
                "query": query,
                "endpoint": transport.SPY_ENDPOINT,
                "sha256": transport.task9.sha(raw),
                "bytes": len(raw),
                "retrieved_utc": datetime.now(UTC).isoformat(),
                "security_ids": {symbol: security_id},
                "adjustment_basis_date": basis.isoformat(),
            }
            transport.save_page(job, archive, raw, receipt)
        if token is None:
            return sorted(set(days) - seen)
        require(token not in previous, "PILOT_PROVIDER_PAGINATION_LOOP")
        previous.add(token)
    raise ValueError("PILOT_PROVIDER_PAGE_LIMIT_REACHED")


def acquire(args, root, *, fetch=None):
    auth, asof, basis, windows = authorized_scope(args)
    require_output(root)
    root.mkdir(exist_ok=True)
    require(
        shutil.disk_usage(root).free >= LIMITS["max_bytes"] + 1024**3,
        "PILOT_PROVIDER_STORAGE_RESERVE",
    )
    folder = root / "acquisition"
    transport.SEC.safe_directory(folder)
    job = folder / args.authorization_sha256[:24]
    transport.SEC.safe_directory(job)
    binding = {"authorization": args.authorization_sha256, "plan": args.request_plan_sha256}
    sdk = None
    with stage_lock(folder / ".alpaca-pilot.lock"):
        budget = transport.Budget(job / "request-budget.json", binding, LIMITS)

        def request(query):
            nonlocal sdk
            if fetch is not None:
                return fetch(query)
            if sdk is None:
                from alpaca.data.historical import StockHistoricalDataClient

                from trading_system.config import load_settings

                sdk = StockHistoricalDataClient(
                    *load_settings().require_alpaca_credentials(), raw_data=True
                )
            return transport.alpaca_fetch(sdk, query, budget)

        gaps = []
        for index, (symbol, days) in enumerate(windows):
            missing = archive_window(
                job, index, symbol, days, asof, basis, auth["security_ids"][symbol], request
            )
            require(index != 0 or not missing, "PILOT_HISTORICAL_SIP_ENTITLEMENT_NOT_DEMONSTRATED")
            if missing:
                gaps.append({"symbol": symbol, "sessions": [day.isoformat() for day in missing]})
        result = {
            "status": "ACQUIRED_WITH_GAPS" if gaps else "ACQUIRED_PENDING_INDEPENDENT_REVIEW",
            "directory": str(job),
            "binding": binding,
            "missing": gaps,
            **GATES,
        }
        transport.publish(job / "result.json", result)
        return result
