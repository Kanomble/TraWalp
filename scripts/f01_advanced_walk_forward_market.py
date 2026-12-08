"""Extend the pinned Advanced market archive for the walk-forward pilot."""

import hashlib
import re
from datetime import date
from pathlib import Path
from zipfile import ZipFile

import requests
import run_f01_advanced_label_pilot as labels
import run_f01_advanced_security_scope as identity
import run_f01_alpaca_history as bars

from trading_system.config import load_settings
from trading_system.data.market_sessions import trading_sessions_between
from trading_system.data.sec_client import SecClient, SecResourceNotFound

QUARTERS = (
    "2025q1",
    "2025q2",
    "2025q3-txt",
    "2025q4",
    "2026q1",
)
EXIT = {
    "ANSS": (
        date(2025, 7, 16),
        "https://www.sec.gov/Archives/edgar/data/1013462/000114036125026141/ef20052066_8k.htm",
        "https://www.nasdaqtrader.com/TraderNews.aspx?id=ECA2025-373",
    ),
}
ANSS_TERMS = {"cash_rate": 199.91, "acquirer_rate": 0.3399}
REVIEWED = labels.REVIEWED_ACTIONS | {
    ("HD", "e82bf905-289b-4e35-8c4c-ed3b257e9ee9"): {
        "conclusion": "GMS_SHAREHOLDERS_RECEIVE_CASH_HD_COMMON_CONTINUES",
        "source": "https://www.sec.gov/Archives/edgar/data/354950/000162828026019436/R21.htm",
        "provider_fields": {
            "acquiree_cusip": "36251C103",
            "acquirer_cusip": "437076102",
            "effective_date": "2025-09-04",
            "rate": 110,
        },
    },
    ("VZ", "222b04e1-dc7a-46fa-900b-6f069046c3e0"): {
        "conclusion": "FRONTIER_SHAREHOLDERS_RECEIVE_CASH_VZ_COMMON_CONTINUES",
        "source": "https://www.sec.gov/Archives/edgar/data/732712/000119312526016059/d198618d8k.htm",
        "provider_fields": {
            "acquiree_cusip": "35909D109",
            "acquirer_cusip": "92343V104",
            "effective_date": "2026-01-20",
            "rate": 38.5,
        },
    },
    ("NEE", "3ae851c0-2be0-477a-bbea-36bdda95507a"): {
        "conclusion": "NEE_PRR_STOCK_PURCHASE_CONTRACT_SETTLES_EXISTING_NEE_COMMON_CONTINUES",
        "source": "https://www.investor.nexteraenergy.com/news-and-events/news-releases/2025/08-28-2025-123053633",
        "provider_fields": {
            "acquiree_cusip": "65339F713",
            "acquirer_cusip": "65339F101",
            "effective_date": "2025-09-02",
            "acquirer_rate": 0.5705,
        },
    },
    ("ANSS", "945b474d-5b29-4f86-a71b-8fc0bae5bae3"): {
        "conclusion": "ANSS_CASH_AND_SNPS_CONSIDERATION",
        "source": EXIT["ANSS"][1],
        "sec_effective": "2025-07-17",
        "provider_fields": {
            "acquiree_cusip": "03662Q105",
            "acquirer_cusip": "871607107",
            "effective_date": "2025-07-18",
            **ANSS_TERMS,
        },
    },
}


def through(symbol, end):
    return min(end, EXIT[symbol][0]) if symbol in EXIT else end


def sec_evidence(out, cases, first, last, *, fetch_enabled):
    client = (
        SecClient(
            load_settings().sec_user_agent,
            request_interval_seconds=0.75,
            max_retries=0,
            timeout_seconds=15,
        )
        if fetch_enabled
        else None
    )
    lists = identity.quarter_lists()
    list_bindings = {}
    for quarter in QUARTERS:
        filename = f"13flist{quarter}.txt"
        url = f"https://www.sec.gov/files/investment/{filename}"
        payload_path = out / filename
        receipt_path = out / f"{filename}.receipt.json"
        if not payload_path.exists():
            labels.verify(client is not None, f"SEC_LIST_NOT_CACHED: {filename}")
            with client._get(url, resource_type="walk_forward_13f") as response:
                data = response.content
            labels.verify(100_000 < len(data) < 4_000_000, "13F_LIST_SIZE_INVALID")
            with payload_path.open("xb") as stream:
                stream.write(data)
            labels.save(receipt_path, {"source": url, "sha256": labels.sha(data)})
        data = payload_path.read_bytes()
        receipt, _ = labels.member(receipt_path)
        labels.verify(
            receipt == {"source": url, "sha256": labels.sha(data)}, "13F_LIST_HASH_MISMATCH"
        )
        key = f"{quarter[:4]}-Q{quarter[5]}"
        list_bindings[key] = receipt
        lists[key] = {
            ln[:9]: {"class": ln[40:67].strip(), "status": ln[67:70].strip()}
            for ln in data.decode("ascii").splitlines()
        }
    manifest, manifest_sha = labels.member(identity.BULK / "f01_sec_bulk_source_manifest.json")
    archive = identity.BULK / "submissions.zip"
    with archive.open("rb") as stream:
        archive_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    labels.verify(
        manifest_sha == identity.BULK_SHA
        and archive_sha == manifest["archives"]["submissions"]["sha256"],
        "SEC_SUBMISSIONS_ARCHIVE_MISMATCH",
    )
    admitted, findings = set(), {}
    with ZipFile(archive) as zip_file:
        for symbol, row in cases.items():
            cik, cusip = row["cik"], row["cusip"]
            original, submission_sha = identity.filings_for(zip_file, cik)
            holdings_end = through(symbol, last)
            start_quarter = f"{first.year}-Q{(first.month - 1) // 3 + 1}"
            end_quarter = f"{holdings_end.year}-Q{(holdings_end.month - 1) // 3 + 1}"
            memberships = {
                q: table.get(cusip)
                for q, table in lists.items()
                if start_quarter <= q <= end_quarter
            }
            issues = [
                f"CUSIP_LIST_{quarter}"
                for quarter, record in memberships.items()
                if not record or (record["status"] == "*D*" and symbol not in EXIT)
            ]
            periodic = sorted(
                (r for r in original if r[3] in {"10-K", "10-Q", "20-F", "40-F"}),
                key=lambda r: r[2],
            )
            previous = [r for r in periodic if r[2] <= first.isoformat()][-1:]
            within = [r for r in periodic if first.isoformat() < r[2] <= holdings_end.isoformat()]
            following = [r for r in periodic if holdings_end.isoformat() < r[2] <= "2026-06-30"][:1]
            if not (previous and within and (following or symbol in EXIT)):
                issues.append("PERIODIC_COVERS_DO_NOT_BRACKET_WINDOW")
            covers = []
            known = {cover.get("filing"): cover for cover in row["covers"]}
            for filing in previous + within + following:
                try:
                    cover = known.get(filing[0])
                    if cover:
                        labels.check_cover_originals(row | {"covers": [cover], "events": []})
                    else:
                        cover = identity.archive_cover(client, cik, filing, cache_root=out)
                    covers.append(cover)
                    if not any(
                        c["symbol"] == symbol
                        and re.search(r"\b(common|ordinary)\b", c["title"], re.I)
                        for c in cover["classes"]
                    ):
                        issues.append(f"COVER_CLASS_UNRESOLVED:{filing[0]}")
                except (
                    ValueError,
                    OSError,
                    KeyError,
                    requests.RequestException,
                    SecResourceNotFound,
                ):
                    issues.append(f"COVER_UNAVAILABLE:{filing[0]}")
            if not issues:
                admitted.add(symbol)
            findings[symbol] = {
                "cik": cik,
                "cusip": cusip,
                "issues": issues,
                "covers": covers,
                "13f_entries": memberships,
                "submissions_sha256": submission_sha,
                "exit": [holdings_end.isoformat(), *EXIT[symbol][1:]] if symbol in EXIT else None,
            }
    evidence = {
        "13f": list_bindings,
        "sec_submissions_archive_sha256": archive_sha,
        "cases": findings,
    }
    labels.save(out / "security_review.json", evidence)
    return admitted, evidence


def quote_plan(symbols, calendar, reused):
    runs = []
    for day in calendar:
        needed = tuple(
            symbol
            for symbol in sorted(symbols)
            if day not in reused and day <= through(symbol, calendar[-1])
        )
        if not needed:
            continue
        if runs and runs[-1][2] == needed and calendar.index(day) == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], calendar.index(day), needed)
        else:
            runs.append((calendar.index(day), calendar.index(day), needed))
    return [(calendar[start : end + 1], names) for start, end, names in runs]


def market_data(out, cases, calendar, coverage, *, fetch_enabled):
    pilot, pilot_sha = labels.member(labels.OUT / "result.json")
    adjusted = labels.archived_adjusted(coverage, set(calendar))
    raw = {symbol: {} for symbol in cases}
    originals = [item for item in pilot["additional_pages"] if item["path"]]
    actions = []
    for item in originals:
        path = Path(item["path"])
        payload, digest = labels.member(path)
        labels.verify(digest == item["sha256"], "PRIOR_MARKET_INPUT_HASH_MISMATCH")
        if path.name.startswith("raw-bars-"):
            for symbol, rows in payload["bars"].items():
                raw[symbol].update(labels.day_bars(rows, symbol, set(calendar), raw[symbol], set()))
        else:
            actions.append(payload)
    reused = set(
        day
        for day in calendar
        if coverage["scope"]["start"] <= day.isoformat() <= coverage["scope"]["end"]
    )
    runs = quote_plan(cases, calendar, reused)
    bindings = []
    with requests.Session() as session:
        fetch = labels.fetcher(session, fetch_enabled)
        for index, (days, names) in enumerate(runs):
            start, end = days[0].isoformat(), days[-1].isoformat()
            query = bars.transport.spy_query([start, end], None)
            query.update(symbols=",".join(names), asof=end, limit=10000)
            for basis, target in (("raw", raw), ("all", adjusted)):
                pages, pages_binding = labels.pages(
                    f"bars-{index}-{basis}",
                    bars.transport.SPY_ENDPOINT,
                    query | {"adjustment": basis},
                    fetch,
                    archive=out,
                )
                bindings.extend(pages_binding)
                zeros = {symbol: set() for symbol in names}
                for page in pages:
                    for symbol, rows in (page["bars"] or {}).items():
                        labels.verify(symbol in zeros, "UNEXPECTED_BAR_SYMBOL")
                        target[symbol].update(
                            labels.day_bars(rows, symbol, set(days), target[symbol], zeros[symbol])
                        )
    return (
        raw,
        adjusted,
        actions,
        {
            "reused_sessions": len(reused),
            "new_pages": bindings,
            "prior_label_pilot_sha256": pilot_sha,
            "quotes": [
                {"start": days[0].isoformat(), "end": days[-1].isoformat(), "symbols": names}
                for days, names in runs
            ],
        },
    )


def merger_proceeds_quotes(out, end, *, fetch_enabled):
    start = date(2025, 7, 17)
    days = set(trading_sessions_between(start, end))
    query = bars.transport.spy_query([start.isoformat(), end.isoformat()], None)
    query.update(symbols="SNPS", asof=end.isoformat(), adjustment="raw")
    with requests.Session() as session:
        fetch = labels.fetcher(session, fetch_enabled)
        quotes, quote_bindings = labels.pages(
            "anss-snps-settlement", bars.transport.SPY_ENDPOINT, query, fetch, archive=out
        )
        events, event_bindings = labels.pages(
            "anss-snps-events",
            labels.ENDPOINT,
            {
                "symbols": "SNPS",
                "start": "2025-01-01",
                "end": labels.END_PROCESS,
                "region": "all",
                "data_quality": "all",
                "limit": 1000,
            },
            fetch,
            archive=out,
        )
    events, undated = labels.window_actions(events, "SNPS", "871607107", sorted(days))
    # The explicitly bound conversion is the only allowed event in this holding interval.
    labels.verify(
        not undated
        and all(e["record"]["id"] == "945b474d-5b29-4f86-a71b-8fc0bae5bae3" for e in events),
        "UNRECONCILED_SNPS_SETTLEMENT_ACTION",
    )
    prices, zeros = {}, set()
    for payload in quotes:
        prices.update(labels.day_bars(payload["bars"]["SNPS"], "SNPS", days, prices, zeros))
    return prices, {
        "price_and_event_pages": quote_bindings + event_bindings,
        "security_source": "https://www.sec.gov/Archives/edgar/data/883241/000088324125000024/snps-20250731.htm",
        "consideration": ANSS_TERMS,
        "policy": "MARK_CASH_AND_FRACTIONAL_SNPS_AT_SCHEDULED_EXIT_NO_INTEREST",
    }
