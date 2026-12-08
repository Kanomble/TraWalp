#!/usr/bin/env python3
"""Reconcile Advanced market evidence and calculate development-only labels."""

import argparse
import json
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import requests
import run_f01_advanced_security_scope as scope_runner
import run_f01_alpaca_history as bars_runner

from trading_system.config import load_settings
from trading_system.data.alpaca_corporate_actions import ENDPOINT
from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between

OUT = scope_runner.OUT / "label-pilot"
END_PROCESS = "2026-12-07"
MAX_BYTES = 2_000_000
USD_HALF_CENT = Decimal("0.005")
REVIEWED_ACTIONS = {
    ("LLY", "131650e0-0f01-440b-a0d9-3c2d7349f59d"): {
        "conclusion": "CASH_PURCHASE_OF_MORF_NO_EXCHANGE_OF_LLY_SHARES",
        "source": "https://www.sec.gov/Archives/edgar/data/59478/000119312524201684/d873721dsctota.htm",
        "provider_fields": {
            "acquiree_cusip": "61775R105",
            "acquirer_cusip": "532457108",
            "rate": 57,
            "effective_date": "2024-08-16",
        },
    },
    ("ZURA", "151bd369-4d7f-4ff5-b336-fe84961da751"): {
        "conclusion": "ZURAW_EXCHANGED_FOR_ORDINARY_SHARES_EXISTING_ZURA_SHARES_CONTINUE",
        "source": "https://www.sec.gov/Archives/edgar/data/1855644/000141057825000443/zura-20241231x10k.htm",
        "sec_effective": "2024-08-27",
        "provider_fields": {
            "acquiree_cusip": "G9TY5A119",
            "acquirer_cusip": "G9TY5A101",
            "acquirer_rate": 0.27,
            "effective_date": "2024-08-28",
        },
    },
}
sha = scope_runner.sha
member = scope_runner.json_member
save = scope_runner.save


def verify(condition, code):
    if not condition:
        raise ValueError(code)


def pages(name, url, query, fetch, *, archive=OUT):
    params, seen, bindings, payloads = query.copy(), set(), [], []
    for index in range(8):
        body = archive / f"{name}-{index}.json"
        receipt = archive / f"{name}-{index}-receipt.json"
        if receipt.is_file():
            saved, _ = member(receipt)
            data = body.read_bytes()
            verify(
                saved == {"endpoint": url, "query": params, "sha256": sha(data)},
                f"ARCHIVE_MISMATCH: {name}",
            )
        else:
            verify(not body.exists(), f"INCOMPLETE_ARCHIVE: {body}")
            data = fetch(url, params)
            json.loads(data)
            with body.open("xb") as stream:
                stream.write(data)
            save(receipt, {"endpoint": url, "query": params, "sha256": sha(data)})
        bindings.append({"path": str(body), "sha256": sha(data), "receipt": str(receipt)})
        payload = json.loads(data)
        payloads.append(payload)
        token = payload.get("next_page_token")
        if token is None:
            return payloads, bindings
        verify(
            isinstance(token, str) and 0 < len(token) <= 4096 and token not in seen,
            f"INVALID_CONTINUATION: {name}",
        )
        seen.add(token)
        params["page_token"] = token
    raise ValueError(f"PAGE_LIMIT: {name}")


def fetcher(session, allow_fetch):
    def fetch(url, query):
        verify(allow_fetch, "ARCHIVE_MISSING_RUN_WITH_FETCH")
        if not session.headers.get("APCA-API-KEY-ID"):
            key, secret = load_settings().require_alpaca_credentials()
            session.headers.update({"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret})
        try:
            with session.get(
                url, params=query, timeout=(5, 25), allow_redirects=False, stream=True
            ) as response:
                verify(response.status_code == 200, f"ALPACA_HTTP_{response.status_code}")
                body = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    body.extend(chunk)
                    verify(len(body) <= MAX_BYTES, "ALPACA_RESPONSE_TOO_LARGE")
                return bytes(body)
        except requests.RequestException:
            raise ValueError("ALPACA_NETWORK_FAILED") from None

    return fetch


def pilot_inputs():
    scope, scope_sha = member(scope_runner.OUT / "security_scope.json")
    coverage, coverage_sha = member(scope_runner.OUT / "alpaca_coverage_review.json")
    features, feature_sha = member(scope_runner.RESEARCH / "features/research_preflight.json")
    gap, gap_sha = member(scope_runner.RESEARCH / "market_gap_preflight.json")
    verify(
        scope_sha == coverage["source_scope_sha256"]
        and feature_sha == scope["research_preflight_sha256"]
        and gap_sha == scope["market_gap_preflight_sha256"],
        "PILOT_INPUT_BINDING_MISMATCH",
    )
    dates = scope["scope"]
    start, end = dates["start"], dates["end"]
    calendar = trading_sessions_between(date.fromisoformat(start), date.fromisoformat(end))
    cases = {
        row["request_symbol"]: row
        for row in scope["cases"]
        if row["status"] == "RAW_PLAN_CANDIDATE"
    }
    verify(set(cases) == set(coverage["symbols"]), "PILOT_SYMBOL_MISMATCH")
    return (
        cases,
        dates,
        calendar,
        features["advanced_candidate"]["anchors"],
        gap,
        coverage,
        {
            "security_scope_sha256": scope_sha,
            "coverage_sha256": coverage_sha,
            "research_preflight_sha256": feature_sha,
            "market_gap_preflight_sha256": gap_sha,
        },
    )


def day_bars(rows, symbol, calendar, seen, zero_days):
    # Validate exactly the same observations as the original daily archive.
    new, _ = bars_runner.page_sessions(
        json.dumps({"bars": {symbol: rows}}),
        symbol,
        calendar,
        set(seen),
        zero_trade_days=zero_days,
    )
    return {
        day: {key: Decimal(str(row[key])) for key in ("o", "c")}
        for row in rows
        if (day := datetime.fromisoformat(row["t"]).astimezone(bars_runner.transport.NY).date())
        in new
    }


def archived_adjusted(coverage, calendar):
    result = {}
    for binding in coverage["manifests"]:
        manifest_path = Path(binding["path"])
        manifest, digest = member(manifest_path)
        verify(digest == binding["sha256"], "ADJUSTED_RESULT_HASH_MISMATCH")
        for section in manifest["sections"]:
            symbol = section["query"]["symbols"]
            values, zeros = {}, set()
            for page in section["pages"]:
                raw = (manifest_path.parent / page["raw"]).read_bytes()
                verify(sha(raw) == page["raw_sha256"], "ADJUSTED_BAR_HASH_MISMATCH")
                rows = json.loads(raw)["bars"].get(symbol, [])
                values.update(day_bars(rows, symbol, calendar, values, zeros))
            verify(len(values) == section["received_sessions"], "ADJUSTED_COUNT_MISMATCH")
            result[symbol] = values
    return result


def window_actions(payloads, symbol, cusip, calendar, *, reviewed=REVIEWED_ACTIONS):
    seen, relevant, unbound = {}, {}, {}
    for payload in payloads:
        for kind, records in payload["corporate_actions"].items():
            for record in records:
                # The endpoint can return several listings for one CUSIP.
                symbols = {v for k, v in record.items() if k.endswith("symbol") and v}
                identifiers = {v for k, v in record.items() if k.endswith("cusip") and v}
                if symbol not in symbols and (
                    cusip not in identifiers or (symbols and all(":" in s for s in symbols))
                ):
                    continue
                uid = record["id"]
                verify(seen.setdefault(uid, (kind, record)) == (kind, record), "ACTION_ID_CONFLICT")
                effective = record.get("ex_date") or record.get("effective_date")
                if effective is None:
                    check = record.get("process_date")
                    if check and calendar[0].isoformat() <= check <= calendar[-1].isoformat():
                        unbound[uid] = {"type": kind, "record": record}
                    continue
                effective = date.fromisoformat(effective)
                if calendar[0] <= effective <= calendar[-1]:
                    review = reviewed.get((symbol, uid))
                    if review and any(
                        record.get(k) != v for k, v in review["provider_fields"].items()
                    ):
                        review = None
                    relevant[uid] = {
                        "type": kind,
                        "effective": effective,
                        "record": record,
                        "sec_review": review,
                    }
    return list(relevant.values()), list(unbound.values())


def reconcile(prices, raw, actions, case, calendar, *, reviewed=REVIEWED_ACTIONS):
    symbol, cusip = case["request_symbol"], case["cusip"]
    events, undated = window_actions(actions, symbol, cusip, calendar, reviewed=reviewed)
    review, dividends, transitions = [], defaultdict(list), []
    for event in events:
        day, record = event["effective"], event["record"]
        if event["sec_review"]:
            continue
        currency = record.get("currency")
        if (
            event["type"] != "cash_dividends"
            or record.get("cusip") != cusip
            or record.get("symbol") != symbol
            or not (currency == "USD" or (currency is None and record.get("foreign") is False))
            or record.get("rate") is None
        ):
            review.append((day, "ACTION_REQUIRES_REVIEW"))
        else:
            dividends[day].append(Decimal(str(record["rate"])))
    shared = sorted(set(raw) & set(prices))
    for day in sorted(set(raw) ^ set(prices)):
        review.append((day, "RAW_ADJUSTED_SESSION_MISMATCH"))
    for day in shared:
        # A single adjustment multiplier must reproduce both endpoint fields.
        # Compare USD adjusted prices with half-cent rounding at each endpoint.
        close_low, close_high = scale_bounds(prices[day]["c"], raw[day]["c"])
        open_low, open_high = scale_bounds(prices[day]["o"], raw[day]["o"])
        if close_high < open_low or open_high < close_low:
            review.append((day, "OPEN_CLOSE_FACTOR_MISMATCH"))
    for before, after in pairwise(shared):
        factor = Decimal(1)
        for day in sorted(d for d in dividends if before < d <= after):
            previous = calendar[calendar.index(day) - 1] if day in calendar else None
            if previous not in raw:
                review.append((day, "NO_PRE_DIVIDEND_CLOSE"))
                continue
            factor *= 1 - sum(dividends[day]) / raw[previous]["c"]
        before_low, before_high = scale_bounds(prices[before]["c"], raw[before]["c"])
        after_low, after_high = scale_bounds(prices[after]["c"], raw[after]["c"])
        min_factor, max_factor = before_low / after_high, before_high / after_low
        mismatch = not min_factor <= factor <= max_factor
        if factor != 1 or mismatch:
            transitions.append(
                {
                    "before": before.isoformat(),
                    "after": after.isoformat(),
                    "expected": str(factor),
                    "observed_range": [str(min_factor), str(max_factor)],
                }
            )
        if mismatch:
            review.append((after, "ADJUSTMENT_FACTOR_MISMATCH"))
    return events, undated, review, transitions


def scale_bounds(adjusted, raw):
    rounding = min(USD_HALF_CENT, adjusted / 2)
    return (adjusted - rounding) / raw, (adjusted + rounding) / raw


def check_cover_originals(case):
    for cover in case["covers"]:
        if "saved_original" in cover:
            path = Path(cover["saved_original"])
        else:
            receipt, digest = member(Path(cover["receipt"]))
            verify(digest == cover["receipt_sha256"], "SEC_COVER_RECEIPT_MISMATCH")
            doc = next(d for d in receipt["original"]["documents"] if d["url"] == cover["url"])
            path = (
                scope_runner.TASK97
                / "originals"
                / case["cik"]
                / cover["filing"]
                / doc["filename"]
                / "content"
            )
        verify(sha(path.read_bytes()) == cover["source_sha256"], "SEC_COVER_HASH_MISMATCH")
    for event in case["events"]:
        verify(
            event["non_target_class"]
            and sha(Path(event["saved_original"]).read_bytes()) == event["sha256"],
            "SEC_EVENT_REVIEW_MISMATCH",
        )


def evaluate(cases, calendar, anchors, horizon, adjusted, raw_pages, actions):
    raw = {symbol: {} for symbol in cases}
    zeros = {symbol: set() for symbol in cases}
    days = set(calendar)
    for payload in raw_pages:
        for symbol, rows in (payload["bars"] or {}).items():
            verify(symbol in raw, "UNEXPECTED_RAW_SYMBOL")
            raw[symbol].update(day_bars(rows, symbol, days, raw[symbol], zeros[symbol]))
    result, labels = {}, []
    for symbol, case in cases.items():
        check_cover_originals(case)
        prices = adjusted[symbol]
        events, undated, issues, transitions = reconcile(
            prices, raw[symbol], actions, case, calendar
        )
        result[symbol] = {
            "cik": case["cik"],
            "cusip": case["cusip"],
            "identity_scope": "SEC_COVER_13F_AND_PROVIDER_EVENT_RESEARCH_ONLY",
            "sec_covers": [cover["url"] for cover in case["covers"]],
            "in_window_actions": [
                event | {"effective": event["effective"].isoformat()} for event in events
            ],
            "undated_actions": undated,
            "review": [{"date": day.isoformat(), "reason": code} for day, code in issues],
            "transitions": transitions,
            "raw_sessions": len(raw[symbol]),
            "adjusted_sessions": len(prices),
        }
        for anchor in anchors:
            decision = date.fromisoformat(anchor)
            index = calendar.index(decision)
            entry, exit_ = calendar[index + 1], calendar[index + horizon]
            reasons = []
            if any(d not in prices or d not in raw[symbol] for d in (entry, exit_)):
                reasons.append("MISSING_ENTRY_OR_EXIT")
            if undated:
                reasons.append("UNDATED_ACTION")
            reasons.extend(code for day, code in issues if entry <= day <= exit_)
            reasons.extend(
                "LIFECYCLE_ACTION_REQUIRES_IDENTITY_REVIEW"
                for event in events
                if event["type"] != "cash_dividends"
                and event["sec_review"] is None
                and event["effective"] <= exit_
            )
            labels.append(
                {
                    "cik": case["cik"],
                    "symbol": symbol,
                    "anchor": anchor,
                    "decision": regular_session_bounds(decision)[1].isoformat(),
                    "entry": regular_session_bounds(entry)[0].isoformat(),
                    "exit": regular_session_bounds(exit_)[1].isoformat(),
                    "reasons": sorted(set(reasons)),
                    "adjusted_entry_open": str(prices[entry]["o"]) if entry in prices else None,
                    "adjusted_exit_close": str(prices[exit_]["c"]) if exit_ in prices else None,
                    "gross_return": None
                    if reasons
                    else str(prices[exit_]["c"] / prices[entry]["o"] - 1),
                }
            )
    return {
        "status": "DEVELOPMENT_PILOT_ONLY",
        "definition": "MONTH_END_CLOSE_SIGNAL_NEXT_XNYS_OPEN_TO_21ST_XNYS_CLOSE_ADJUSTED_GROSS",
        "costs_applied": False,
        "event_scan_process_through": END_PROCESS,
        "production_identity_epochs": 0,
        "counts": {
            "symbols": len(result),
            "candidates": len(labels),
            "returns": sum(row["gross_return"] is not None for row in labels),
            "cash_dividends": sum(
                e["type"] == "cash_dividends"
                for data in result.values()
                for e in data["in_window_actions"]
            ),
        },
        "evidence": result,
        "labels": labels,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="fill gaps in the research archive")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    cases, dates, calendar, anchors, gap, coverage, bindings = pilot_inputs()
    action_params = {
        "start": "2024-01-01",
        "end": END_PROCESS,
        "region": "all",
        "limit": 1000,
        "data_quality": "all",
    }
    raw_params = bars_runner.transport.spy_query([dates["start"], dates["end"]], None)
    raw_params.update(
        symbols=",".join(sorted(cases)),
        asof=dates["end"],
        adjustment="raw",
        limit=10000,
    )
    with requests.Session() as session:
        fetch = fetcher(session, args.fetch)
        actions_by_id, action_bindings = pages(
            "actions-cusip",
            ENDPOINT,
            action_params | {"cusips": ",".join(sorted(row["cusip"] for row in cases.values()))},
            fetch,
        )
        actions_by_symbol, symbol_bindings = pages(
            "actions-symbol", ENDPOINT, action_params | {"symbols": raw_params["symbols"]}, fetch
        )
        raw_pages, raw_bindings = pages(
            "raw-bars", bars_runner.transport.SPY_ENDPOINT, raw_params, fetch
        )
    report = evaluate(
        cases,
        calendar,
        anchors,
        gap["label_horizon_proposal_sessions"],
        archived_adjusted(coverage, set(calendar)),
        raw_pages,
        actions_by_id + actions_by_symbol,
    )
    save(
        OUT / "result.json",
        report
        | {
            "inputs": bindings,
            "additional_pages": action_bindings + symbol_bindings + raw_bindings,
        },
    )
    print(json.dumps({"report": str(OUT / "result.json"), **report["counts"]}))


if __name__ == "__main__":
    main()
