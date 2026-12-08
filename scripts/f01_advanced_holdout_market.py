"""Verify point-in-time security evidence and acquire bounded SIP observations."""

import json
import re
from datetime import date
from decimal import Decimal
from math import prod
from pathlib import Path
from statistics import median

import run_f01_advanced_label_pilot as labels
import run_f01_alpaca_history as bars
from f01_task100_sources import stamp

from trading_system.data.market_sessions import trading_sessions_between

PACKET = "F01_ADVANCED_HOLDOUT_EVIDENCE_V1"
LIFECYCLE = "AUTHORITATIVE_COMMON_STOCK_SYMBOL_LIFECYCLE"


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def reviewed_sources(sources):
    check(bool(sources), "MISSING_REVIEW_SOURCE")
    for source in sources:
        path = Path(source["path"])
        check(
            path.is_absolute()
            and source["reference"].startswith("https://")
            and labels.sha(path.read_bytes()) == source["sha256"],
            "REVIEW_SOURCE_HASH_MISMATCH",
        )


def packet(file, anchor, purpose):
    if not file.exists():
        return {}, None
    data, digest = labels.member(file)
    check(
        data["contract"] == PACKET and data["anchor"] == anchor and data["purpose"] == purpose,
        "REVIEW_PACKET_SCOPE_MISMATCH",
    )
    return data, digest


def identity(row, anchor):
    reviewed_sources(row["sources"])
    cutoff = date.fromisoformat(anchor)
    check(
        row["evidence_type"] == LIFECYCLE and date.fromisoformat(row["public_since"]) <= cutoff,
        "IDENTITY_NOT_POINT_IN_TIME",
    )
    start = date.fromisoformat(row["effective_start"])
    end = date.fromisoformat(row["effective_end"]) if row.get("effective_end") else None
    check(end is None or start < end, "IDENTITY_INTERVAL_INVALID")
    if cutoff < start or (end and cutoff >= end):
        return "OUTSIDE_VERIFIED_LISTING"
    check(
        re.fullmatch(r"[A-Z0-9]{9}", row["cusip"]) and bars.SYMBOL.fullmatch(row["symbol"]),
        "IDENTITY_CLASS_OR_SYMBOL_INVALID",
    )
    return "ELIGIBLE"


def get_bars(root, names, first, last, basis, fetch):
    days = set(trading_sessions_between(first, last))
    query = bars.transport.spy_query([first.isoformat(), last.isoformat()], None)
    query.update(
        symbols=",".join(sorted(names)), asof=last.isoformat(), adjustment=basis, limit=10000
    )
    key = labels.sha(json.dumps(query, sort_keys=True).encode())[:24]
    pages, bindings = labels.pages(
        f"sip-{key}", bars.transport.SPY_ENDPOINT, query, fetch, archive=root
    )
    values = {name: {} for name in names}
    zeros = {name: set() for name in names}
    for page in pages:
        for name, rows in (page["bars"] or {}).items():
            check(name in values, "UNEXPECTED_MARKET_SYMBOL")
            present = labels.day_bars(rows, name, days, values[name], zeros[name])
            volumes = {
                stamp(row["t"]).astimezone(bars.transport.NY).date(): row["v"] for row in rows
            }
            values[name].update({d: value | {"v": volumes[d]} for d, value in present.items()})
    return values, bindings


def liquidity(rows, lookback, order_notional):
    if not all(day in rows for day in lookback):
        return "MISSING_LIQUIDITY_BARS", None
    amount = median(rows[d]["c"] * rows[d]["v"] for d in lookback)
    return (
        "ELIGIBLE" if amount * Decimal("0.01") >= order_notional else "LIQUIDITY_EXCLUDED"
    ), amount


def reconcile_continuous(row, subject, entry, end, raw, adjusted):
    days = trading_sessions_between(entry, end)
    actions = row["corporate_actions"]["corporate_actions"]
    events, undated = labels.window_actions(
        [row["corporate_actions"]], subject["symbol"], subject["cusip"], days
    )
    reviews = row.get("splits", {})
    splits = {}
    for event in events:
        uid = event["record"]["id"]
        if event["type"] not in {"forward_splits", "reverse_splits"}:
            continue
        if uid not in reviews:
            return False
        verified = reviews[uid]
        factor = Decimal(str(verified["raw_price_factor"]))
        check(
            verified["effective_date"] == event["effective"].isoformat()
            and factor.is_finite()
            and factor > 0
            and factor != 1
            and bool(verified["provider_fields"])
            and all(event["record"].get(k) == v for k, v in verified["provider_fields"].items()),
            "SPLIT_REVIEW_MISMATCH",
        )
        splits[uid] = (event["effective"], factor)
    if undated or set(reviews) != set(splits):
        return False

    def before(day):
        return prod(
            (factor for effective, factor in splits.values() if day < effective), start=Decimal(1)
        )

    # Restate raw prices and cash distributions on the final share basis.
    rebased = {d: {k: values[k] * before(d) for k in ("o", "c")} for d, values in raw.items()}
    clean = {}
    for kind, records in actions.items():
        clean[kind] = [
            record
            | {
                "rate": str(
                    Decimal(str(record["rate"])) * before(date.fromisoformat(record["ex_date"]))
                )
            }
            if kind == "cash_dividends"
            and record.get("ex_date")
            and record.get("rate") is not None
            and (
                record.get("symbol") == subject["symbol"]
                and record.get("cusip") == subject["cusip"]
            )
            else record
            for record in records
            if record["id"] not in splits
        ]
    events, undated, review, _ = labels.reconcile(
        adjusted,
        rebased,
        [{"corporate_actions": clean}],
        {"request_symbol": subject["symbol"], "cusip": subject["cusip"]},
        days,
    )
    return not (
        undated
        or review
        or any(e["type"] != "cash_dividends" and not e["sec_review"] for e in events)
    )


def security_outcome(row, subject, entry, end, raw, adjusted, successor):
    reviewed_sources(row["sources"])
    check(
        row["cusip"] == subject["cusip"]
        and row["symbol"] == subject["symbol"]
        and row["start"] <= entry.isoformat() <= end.isoformat() <= row["end"],
        "OUTCOME_SECURITY_OR_INTERVAL_MISMATCH",
    )
    until = subject.get("effective_end")
    if row["type"] == "CONTINUOUS":
        check(not until or end.isoformat() < until, "EXIT_MISSING_SETTLEMENT")
        if not reconcile_continuous(row, subject, entry, end, raw, adjusted):
            return None, "CAPITAL_ACTION_REVIEW_REQUIRED"
        if any(day not in adjusted or day not in raw for day in (entry, end)):
            return None, "MISSING_EXECUTION_BAR"
        return float(adjusted[end]["c"] / adjusted[entry]["o"] - 1), "SIP_DAILY_OPEN_CLOSE_PROXY"
    check(row["type"] == "MERGER_CONSIDERATION", "OUTCOME_TYPE_UNSUPPORTED")
    check(
        (until is None or until == row["effective_date"])
        and entry.isoformat() < row["effective_date"] <= end.isoformat()
        and row["no_other_entitlements"] is True,
        "EXIT_TERMS_INCOMPLETE",
    )
    cash, ratio = Decimal(str(row["cash_usd"])), Decimal(str(row["successor_ratio"]))
    check(cash.is_finite() and ratio.is_finite() and min(cash, ratio) >= 0, "EXIT_TERMS_INVALID")
    if entry not in raw or (ratio and end not in successor):
        return None, "MISSING_SETTLEMENT_BAR"
    stock = ratio * successor[end]["c"] if ratio else Decimal(0)
    return float((cash + stock) / raw[entry]["o"] - 1), "CASH_AND_SUCCESSOR_CLOSE_PROXY"
