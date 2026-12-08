"""Plan and fill only the SIP gaps for a provisional Champion peer window."""

import json
from datetime import date
from pathlib import Path

import f01_advanced_holdout_market as pricing
import requests
import run_f01_alpaca_history as bars

from trading_system.data.market_sessions import daily_warmup_start, trading_sessions_between

labels = pricing.labels


def existing_sessions(target, calendar, advanced):
    observed = {symbol: set() for symbol in target}
    sources = []
    prior, _ = labels.member(advanced)
    for item in prior["market_pages"]:
        receipt, _ = labels.member(Path(item["receipt"]))
        query = receipt["query"]
        if query.get("feed") != "sip" or query.get("adjustment") != "all":
            continue
        matching = target.intersection(query["symbols"].split(","))
        if not matching:
            continue
        raw = Path(item["path"]).read_bytes()
        labels.verify(
            labels.sha(raw) == item["sha256"] == receipt["sha256"], "BT05_INPUT_PAGE_CHANGED"
        )
        payload = json.loads(raw)["bars"] or {}
        for symbol in matching:
            for bar in payload.get(symbol, []):
                if bar["v"] > 0:
                    d = pricing.stamp(bar["t"]).astimezone(bars.transport.NY).date()
                    if d in calendar:
                        observed[symbol].add(d)
        sources.append(item)
    path = bars.ROOT / bars.BT01_SHA / "result.json"
    baseline, binding = labels.member(path)
    for group in baseline["sections"]:
        symbol = group["query"]["symbols"]
        if (
            symbol not in target
            or group["query"]["feed"] != "sip"
            or group["query"]["adjustment"] != "all"
        ):
            continue
        for page in group["pages"]:
            raw = (path.parent / page["raw"]).read_bytes()
            receipt = (path.parent / page["receipt"]).read_bytes()
            labels.verify(
                labels.sha(raw) == page["raw_sha256"]
                and labels.sha(receipt) == page["receipt_sha256"],
                "BT01_INPUT_PAGE_CHANGED",
            )
            for bar in (json.loads(raw)["bars"] or {}).get(symbol, []):
                d = pricing.stamp(bar["t"]).astimezone(bars.transport.NY).date()
                if d in calendar and bar["v"] > 0:
                    observed[symbol].add(d)
    return observed, sources + [{"path": str(path), "sha256": binding}]


def gaps(calendar, observed):
    runs = []
    for d in calendar:
        needed = tuple(sorted(symbol for symbol, days in observed.items() if d not in days))
        if runs and runs[-1]["symbols"] == needed:
            runs[-1]["end"] = d.isoformat()
        else:
            runs.append({"start": d.isoformat(), "end": d.isoformat(), "symbols": needed})
    return [row for row in runs if row["symbols"]]


def collect(out, target, first, last, advanced, *, fetch_enabled):
    begin = daily_warmup_start(date.fromisoformat(first), 320)
    end = date.fromisoformat(last)
    calendar = trading_sessions_between(begin, end)
    observed, reused = existing_sessions(set(target) | {"SPY"}, set(calendar), advanced)
    coverage_before = {symbol: len(days) for symbol, days in observed.items()}
    plan = gaps(calendar, observed)
    # One-off holes outside the prolonged gaps are tracked by exact interval too.
    archive = out / "market"
    archive.mkdir(exist_ok=True)
    new = []
    with requests.Session() as session:
        fetch = labels.fetcher(session, fetch_enabled)
        for row in plan:
            plans, receipts = pricing.get_bars(
                archive,
                row["symbols"],
                date.fromisoformat(row["start"]),
                date.fromisoformat(row["end"]),
                "all",
                fetch,
            )
            for name, days in plans.items():
                observed[name].update(days)
            new.extend(receipts)
    report = {
        "status": "RAW_RESEARCH_ONLY",
        "start": begin.isoformat(),
        "end": last,
        "sessions": len(calendar),
        "coverage": {
            symbol: {
                "reused_sessions": coverage_before[symbol],
                "observed_sessions": len(days),
                "missing_sessions": [d.isoformat() for d in calendar if d not in days],
            }
            for symbol, days in sorted(observed.items())
        },
        "plan": plan,
        "prior_pages": reused,
        "acquired_pages": new,
        "qualification_pending": [
            "INDEPENDENT_IDENTITY_AND_RECONCILED_PRICE_BASIS",
            "CHAMPION_SEC_INPUTS_AND_ISSUER_SHARES",
        ],
    }
    labels.save(out / "target-market-coverage.json", report)
    return report
