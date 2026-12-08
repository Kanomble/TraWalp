#!/usr/bin/env python3
"""Audit the historical Champion F valuation inputs for the BT-05 SIC 7372 cohort."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import f01_advanced_holdout_market as pricing
import f01_bt05_shares as shares
import f01_task1001_rules as rules
import requests
import run_f01_bt05_sic as sic

from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.fundamentals.quality import accounting_state_as_of
from trading_system.models.fundamentals import FundamentalFact

OUT = sic.OUT.parent / "f01-bt06-valuation-2022-v1"
FIRST, LAST = date(2022, 1, 3), date(2022, 8, 15)
TARGET = ("ATVI", "MSFT", "CTXS", "ANSS", "ORCL", "SPLK", "DOMO", "SAIL")
MODES = ("strict", "expanded-research")
ALTERNATIVES = {
    "CRM": ("0001108524", "79466L302"),
    "ADBE": ("0000796343", "00724F101"),
}
OCF_TURNING_FILINGS = {
    "SPLK": "0001353283-22-000011",
    "SAIL": "0001627857-22-000030",
}
MISSING_ADMISSION = {
    "ATVI": "Kapitalstruktur und Corporate Actions zum Kursmaßstab nachweisen.",
    "MSFT": "Kapitalstruktur und Corporate Actions zum Kursmaßstab nachweisen.",
    "CTXS": "Kapitalstruktur und Behandlung der archivierten Bardividende prüfen.",
    "ANSS": "Kapitalstruktur und Investitionsausgaben für die FCF-Berechnung prüfen.",
    "ORCL": "Kapitalstruktur und Behandlung der drei archivierten Bardividenden prüfen.",
    "SPLK": "Kapitalstruktur belegen. Positiver TTM-OCF liegt ab 25.03. vor.",
    "DOMO": "Wirtschaftlichen Umfang der Klassen A und B und Kurszuordnung zu B prüfen.",
    "SAIL": "Kapitalstruktur belegen. TTM-OCF ist ab 01.03. negativ.",
}
DOMO_CLASS_ECONOMICS = (
    "https://www.sec.gov/Archives/edgar/data/1505952/000150595221000034/domo10q-20211031.htm"
)
member, sha, verify = sic.member, sic.sha, sic.verify
sec = sic.historical.sec


def original_cover(cik, filing, previous):
    cover = sec.archive_cover(None, cik, filing, cache_root=sic.OUT)
    verify(
        (cover["source_sha256"], cover["url"], cover["acceptance"])
        == (previous["sha256"], previous["source"], previous["accepted"]),
        "BT06_COVER_BINDING_CHANGED",
    )
    raw = shares.cover_bytes(cover, cik)
    observations = shares.extract(raw)
    verify(observations == previous["observations"], "BT06_COVER_OBSERVATIONS_CHANGED")
    units = dict(
        re.findall(
            rb'<xbrli:unit\b[^>]*\bid="([^"]+)"[^>]*>\s*'
            rb"<xbrli:measure>\s*([^<>\s]+)\s*</xbrli:measure>\s*</xbrli:unit>",
            raw[:1_000_000],
            flags=re.I,
        )
    )
    values = {}
    for row in observations:
        identifiers, instants = row["context_identifiers"], row["context_instants"]
        verify(
            len(identifiers) == 1
            and identifiers[0].zfill(10) == cik
            and len(instants) == 1
            and instants[0] <= cover["acceptance"][:10],
            "BT06_COVER_CONTEXT_MISMATCH",
        )
        attrs = row["attributes"]
        verify(
            units.get(attrs["unitref"].encode()) == b"xbrli:shares"
            and attrs.get("scale", "0") == "0"
            and not attrs.get("sign"),
            "BT06_UNSUPPORTED_SHARE_UNIT",
        )
        amount = int(row["filed_text"].replace(",", ""))
        key = (instants[0], tuple(row["context_members"]))
        verify(amount > 0 and values.setdefault(key, amount) == amount, "BT06_COVER_CONFLICT")
    verify(
        bool(values) and len({instant for instant, _ in values}) == 1, "BT06_SHARE_DATE_AMBIGUOUS"
    )
    return cover | {
        "published_tag_instances": len(observations),
        "distinct_share_counts": [
            {"date": instant, "members": dims, "unit": "shares", "shares": amount}
            for (instant, dims), amount in values.items()
        ],
        "arithmetic_sum": sum(values.values()),
        "admitted": False,
    }


def original_period_facts(raw, cik, symbol, filings):
    """Narrow Companyfacts to original-period observations, with exact submission times."""
    data = json.loads(raw, parse_float=Decimal)
    verify(int(data["cik"]) == int(cik), "BT06_COMPANYFACT_CIK_MISMATCH")
    observed = {}
    for tag, concept in data["facts"]["us-gaap"].items():
        metric = rules.ALIASES.get(("us-gaap", tag))
        if not metric or metric == "shares_outstanding" or not rules.definition(metric, tag):
            continue
        unit = rules.expected_unit(metric)
        for item in concept["units"].get(unit, []):
            filing = filings.get(item["accn"])
            if not filing:
                continue
            accession, _, filed, form, period, _, accepted = filing
            if (
                form not in {"10-K", "10-Q"}
                or filed != item["filed"]
                or form != item["form"]
                or period != item["end"]
                or not ("2019-01-01" <= period <= LAST.isoformat())
                or not accepted
            ):
                continue
            fact = FundamentalFact(
                cik=cik,
                symbol=symbol,
                metric=metric,
                tag=tag,
                unit=unit,
                value=item["val"],
                filed=filed,
                form=form,
                accession_number=accession,
                period_start=item.get("start"),
                period_end=period,
                fiscal_year=item.get("fy"),
                fiscal_period=item.get("fp"),
                frame=item.get("frame"),
            )
            key = (accession, tag, fact.period_start, fact.period_end, fact.value)
            observed[key] = (pricing.stamp(accepted), fact)
    return list(observed.values())


class OperatingCashFlowTags(shares.SharedCover):
    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if (
            tag == "ix:nonfraction"
            and attr.get("name", "").lower() == "us-gaap:netcashprovidedbyusedinoperatingactivities"
        ):
            self.active = attr, []


def original_turning_filing(filing, facts, cik):
    cover = sec.archive_cover(None, cik, filing, cache_root=sic.OUT)
    html = shares.cover_bytes(cover, cik).decode("utf-8-sig")
    parser = OperatingCashFlowTags()
    parser.feed(html)
    contexts = dict(
        re.findall(
            r'<xbrli:context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</xbrli:context>',
            html,
            re.I | re.S,
        )
    )
    expected = [
        fact
        for _, fact in facts
        if fact.accession_number == filing[0] and fact.metric == "operating_cash_flow"
    ]
    values = set()
    for row in parser.values:
        attrs = row["attributes"]
        context = contexts[attrs["contextref"]]
        for fact in expected:
            if (
                f"<xbrli:startDate>{fact.period_start}</xbrli:startDate>" not in context
                or f"<xbrli:endDate>{fact.period_end}</xbrli:endDate>" not in context
                or "xbrldi:" in context
            ):
                continue
            sign = -1 if attrs.get("sign") == "-" else 1
            value = Decimal(row["filed_text"].replace(",", "")) * sign
            values.add(value.scaleb(int(attrs.get("scale", 0))))
    verify(
        bool(expected) and values == {fact.value for fact in expected},
        "BT06_ORIGINAL_CASHFLOW_MISMATCH",
    )
    return cover | {"operating_cash_flow": sorted(values)}


def basis_at_anchor(market, advanced, fetch):
    pages = {p["path"]: p for p in advanced["market_pages"] + market["acquired_pages"]}
    found = {symbol: {} for symbol in (*TARGET, "SPY")}
    action_pages = []
    for page in pages.values():
        receipt, receipt_sha = member(Path(page["receipt"]))
        raw = Path(page["path"]).read_bytes()
        verify(sha(raw) == page["sha256"] == receipt["sha256"], "BT06_MARKET_PAGE_CHANGED")
        query = receipt["query"]
        payload = json.loads(raw, parse_float=Decimal)
        if "corporate_actions" in payload:
            action_pages.append(page | {"receipt_sha256": receipt_sha, "query": query})
        if query.get("feed") != "sip" or query.get("adjustment") not in {"raw", "all"}:
            continue
        for symbol, rows in (payload["bars"] or {}).items():
            if symbol not in found:
                continue
            for row in rows:
                session = pricing.stamp(row["t"]).astimezone(sic.NY).date()
                if session != FIRST or row["v"] <= 0:
                    continue
                entry = {"close": str(row["c"]), "source": page, "receipt_sha256": receipt_sha}
                prior = found[symbol].setdefault(query["adjustment"], entry)
                verify(Decimal(prior["close"]) == row["c"], "BT06_DUPLICATE_PRICE_CONFLICT")
    missing_raw = [s for s, row in found.items() if "raw" not in row]
    new = []
    if missing_raw and fetch:
        with requests.Session() as session:
            _, new = pricing.get_bars(
                OUT, missing_raw, FIRST, FIRST, "raw", pricing.labels.fetcher(session, True)
            )
        advanced = advanced | {"market_pages": advanced["market_pages"] + new}
        found, _, _ = basis_at_anchor(market, advanced, False)
    for quote in found.values():
        if "all" in quote and "raw" in quote:
            quote["all_over_raw"] = str(
                Decimal(quote["all"]["close"]) / Decimal(quote["raw"]["close"])
            )
    return found, action_pages, new


def replay_sip_coverage(market):
    symbols = set(TARGET) | {"SPY"}
    calendar = set(trading_sessions_between(date.fromisoformat(market["start"]), LAST))
    observed, _ = sic.target_market.existing_sessions(symbols, calendar, sic.ADVANCED_2022)
    for page in market["acquired_pages"]:
        receipt, _ = member(Path(page["receipt"]))
        payload, digest = member(Path(page["path"]))
        query = receipt["query"]
        verify(
            digest == receipt["sha256"] == page["sha256"]
            and query["feed"] == "sip"
            and query["adjustment"] == "all",
            "BT06_MARKET_PAGE_CHANGED",
        )
        for symbol, bars in (payload["bars"] or {}).items():
            verify(symbol in symbols, "BT06_UNEXPECTED_MARKET_SYMBOL")
            for bar in bars:
                session = pricing.stamp(bar["t"]).astimezone(sic.NY).date()
                if session in calendar and bar["v"] > 0:
                    observed[symbol].add(session)
    verify(
        len(calendar) == 474 and all(days == calendar for days in observed.values()),
        "BT06_MARKET_COVERAGE_CHANGED",
    )
    return {symbol: len(observed[symbol]) for symbol in sorted(symbols)}


def accounting_row(state):
    current, balance = state.current, state.balance
    return {
        "issuer_shares": balance.shares_outstanding,
        "diluted_eps_ttm": current.eps_diluted,
        "operating_cash_flow_ttm": current.operating_cash_flow,
        "capex_ttm": current.capital_expenditures,
        "free_cash_flow_ttm": current.free_cash_flow,
        "ebit_ttm": current.ebit,
        "ebitda_ttm": current.ebitda,
        "cash": balance.cash,
        "debt": balance.total_debt,
    }


def analyze_actions(action_pages, legacy, issuer, symbol):
    if symbol not in legacy:
        return {"status": "NO_TARGETED_ACTION_QUERY", "events": [], "undated": []}
    payloads = [member(Path(page["path"]))[0] for page in action_pages]
    measured = date.fromisoformat(issuer["cover"]["distinct_share_counts"][0]["date"])
    events, undated = pricing.labels.window_actions(
        payloads, symbol, legacy[symbol]["cusip"], [measured, LAST]
    )
    return {
        "status": "PROVIDER_OBSERVATIONS_FOR_REVIEW",
        "cusip": legacy[symbol]["cusip"],
        "events": events,
        "undated": undated,
    }


def verified_archive(manifest, name):
    path = sec.BULK / f"{name}.zip"
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    verify(digest == manifest["archives"][name]["sha256"], "BT06_SEC_ARCHIVE_CHANGED")
    return path, digest


def write_report(result):
    lines = [
        "# BT-06 · Historische Champion-F-Bewertung für SIC 7372",
        "",
        "Ergebnis BLOCKED_NO_QUALIFIED_DECISION. Champion F NOT_EXECUTED.",
        "",
        "Vom 03.01. bis 15.08.2022 erfüllen an allen 155 Sitzungen je 0 von 8 Titeln "
        "die Bewertungsvoraussetzungen in den Modi strict und expanded-research. "
        "Die archivierte SIP/all-Abdeckung umfasst je 474 Sitzungen mit Vorlauf und SPY.",
        "",
        "Aktienzahlen und Kursvergleich gelten für den vorab gewählten ersten Prüfungsstichtag. "
        "Die täglichen zugelassenen Eingaben und die getrennten Companyfacts-Befunde stehen in "
        "result.json. Companyfacts-Zeilen sind nach Originalperiode und SEC-Acceptance gefiltert.",
        "",
        "| Titel | Aktienzahl am Messdatum | SIP-Schluss raw / all | "
        "Tage mit positivem OCF im SEC-Abgleich | Erforderliche Nachlieferung |",
        "| --- | ---: | --- | ---: | --- |",
    ]
    for symbol in TARGET:
        row = result["issuers"][symbol]
        cover = row["cover"]
        amounts = " + ".join(f"{r['shares']:,}" for r in cover["distinct_share_counts"])
        measured = cover["distinct_share_counts"][0]["date"]
        quote = result["anchor_market"][symbol]
        closes = " / ".join(quote.get(mode, {}).get("close", "offen") for mode in ("raw", "all"))
        days = row["positive_ocf_sessions"]
        lines.append(
            f"| {symbol} | [{amounts} ({measured})]({cover['url']}) | "
            f"{closes} | {days} von 155 | {row['next']} |"
        )
    lines.extend(
        [
            "",
            "Alle acht Aktienzahlen benötigen eine zugelassene Task-10.0.4-Aufnahme. "
            "Im gebundenen Task-10.0.4-Audit scheiterte der Shard-Zugriff mit Windows WinError 5. "
            "Die Marktfreigabe braucht historische Security-Identität und eine gemeinsame Basis "
            "für Kurse, Aktienzahlen und EPS. Der Preisquotient zeigt den Unterschied der Serien.",
            "",
            "DOMO meldete im 10-Q 3.263.659 Aktien der Klasse A und 29.346.492 der Klasse B. "
            "Die Börsennotierung betrifft B. Das Filing beschreibt gleiche Dividenden- und "
            "Liquidationsrechte beider Klassen bei unterschiedlichen Stimmrechten. "
            f"[SEC-Original]({DOMO_CLASS_ECONOMICS})",
            "",
            "Der SEC-Abgleich findet keinen gemeinsamen Schluss mit acht positiven OCF-Werten. "
            "SPLK wechselt auf positiv am 25.03.2022, SAIL auf negativ am 01.03.2022. "
            "Die jeweiligen 10-K wurden erst nach dem vorangehenden Handelsschluss angenommen. "
            "Die Jahreswerte sind zusätzlich in den gebundenen Originalen nachgeprüft. "
            f"[SPLK]({result['ocf_turning_filings']['SPLK']['url']}) · "
            f"[SAIL]({result['ocf_turning_filings']['SAIL']['url']})",
            "",
            "Salesforce und Adobe stehen für eine Erweiterung des zeitgenössischen "
            "SIC-Kandidatenbestands zur Prüfung. Die 13F-Liste enthält ihre Common-Aktien. "
            "Der Bericht enthält die OCF-Prüfung sowie die noch benötigten Markt-/SEC-Nachweise.",
            "",
        ]
    )
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")


def inspect_issuers(cohort, cover_set, books, dates, submissions, companyfacts):
    cutoffs = {day: regular_session_bounds(day)[1] for day in dates}
    daily = {
        day.isoformat(): {"modes": {mode: {"scoreable": 0, "inputs": {}} for mode in MODES}}
        for day in dates
    }
    issuers = {}
    turning_filings = {}
    with ZipFile(submissions) as filing_zip, ZipFile(companyfacts) as facts_zip:
        for symbol, cik in cohort.items():
            rows, filing_binding = sic.historical.all_filings(filing_zip, cik)
            filings = {r[0]: r for r in rows}
            witness = cover_set["cases"][cik]
            cover = original_cover(cik, filings[witness["filing"]], witness)
            verify(pricing.stamp(cover["acceptance"]) <= cutoffs[FIRST], "BT06_LATE_SHARE_COVER")
            raw = facts_zip.read(f"CIK{cik}.json")
            facts = original_period_facts(raw, cik, symbol, filings)
            if symbol in OCF_TURNING_FILINGS:
                filing = filings[OCF_TURNING_FILINGS[symbol]]
                turning_filings[symbol] = original_turning_filing(filing, facts, cik)
            diagnostic = {}
            for day, close in cutoffs.items():
                key = day.isoformat()
                for mode, book in books.items():
                    selection = book.select(cik, day)
                    state = accounting_state_as_of([row.fact for row in selection.rows], day)
                    inputs = accounting_row(state)
                    verify(
                        inputs["issuer_shares"] is None, "BT06_NEW_ADMITTED_SHARES_REVIEW_REQUIRED"
                    )
                    daily[key]["modes"][mode]["inputs"][symbol] = inputs
                state = accounting_state_as_of(
                    [fact for accepted, fact in facts if accepted <= close], day
                )
                diagnostic[key] = accounting_row(state)
            positive = sum((row["operating_cash_flow_ttm"] or 0) > 0 for row in diagnostic.values())
            issuers[symbol] = {
                "cik": cik,
                "cover": cover,
                "submissions_members": filing_binding,
                "companyfacts_member_sha256": sha(raw),
                "original_period_observations": [
                    {
                        "accepted": accepted.isoformat(),
                        "source": sec.filing_url(
                            cik, fact.accession_number, filings[fact.accession_number][1]
                        ),
                        "fact": fact.model_dump(mode="json"),
                    }
                    for accepted, fact in facts
                    if accepted <= cutoffs[LAST]
                ],
                "companyfacts_diagnostic_by_day": diagnostic,
                "positive_ocf_sessions": positive,
                "next": MISSING_ADMISSION[symbol],
            }
    return daily, issuers, turning_filings


def inspect_alternatives(census, dates, submissions, companyfacts):
    """Check original SIC, 13F class and OCF before asking for other inputs."""
    lists, bindings = sic.historical.lists_for_period(None)
    shortlist = {r["cik"]: r for r in census["result"]["expansion_shortlist"]}
    candidates = {}
    with ZipFile(submissions) as filing_zip, ZipFile(companyfacts) as facts_zip:
        for symbol, (cik, cusip) in ALTERNATIVES.items():
            filings, submission_binding = sic.historical.all_filings(filing_zip, cik)
            raw = facts_zip.read(f"CIK{cik}.json")
            facts = original_period_facts(raw, cik, symbol, {r[0]: r for r in filings})
            daily_ocf = {}
            for day in dates:
                close = regular_session_bounds(day)[1]
                selection = [fact for accepted, fact in facts if accepted <= close]
                daily_ocf[day.isoformat()] = accounting_state_as_of(
                    selection, day
                ).current.operating_cash_flow
            candidates[symbol] = {
                "historical_sic_witness": shortlist[cik],
                "cusip": cusip,
                "13f_class": {q: lists[q].get(cusip) for q in ("2021q4", "2022q1", "2022q2")},
                "companyfacts_member_sha256": sha(raw),
                "submissions_members": submission_binding,
                "positive_ocf_sessions": sum((value or 0) > 0 for value in daily_ocf.values()),
                "daily_diagnostic_ocf": daily_ocf,
                "status": "NEEDS_DATED_SECURITY_SHARE_ACCOUNTING_AND_MARKET_ADMISSION",
            }
    return {"by_symbol": candidates, "13f_source_bindings": bindings}


def run(fetch):
    OUT.mkdir(exist_ok=True)
    census, census_sha = member(sic.OUT / "sic-census.json")
    dates = trading_sessions_between(FIRST, LAST)
    scoped = {
        row["day"]: row
        for row in census["days"]
        if FIRST.isoformat() <= row["day"] <= LAST.isoformat()
    }
    ciks = set(census["result"]["target_ciks"])
    verify(
        set(scoped) == {day.isoformat() for day in dates}
        and all(
            set(row["groups"]["sic4:7372"]["assigned_by_existing_logic"]) == ciks
            for row in scoped.values()
        ),
        "BT06_SIC_WINDOW_CHANGED",
    )
    cohort = {
        r["symbol"]: r["cik"] for r in scoped[FIRST.isoformat()]["candidates"] if r["cik"] in ciks
    }
    verify(set(cohort) == set(TARGET), "BT06_SIC_TARGET_CHANGED")
    cover_set, cover_sha = member(sic.OUT / "target-share-cover-witnesses.json")
    market, market_sha = member(sic.OUT / "target-market-coverage.json")
    advanced, advanced_sha = member(sic.ADVANCED_2022)
    coverage = replay_sip_coverage(market)
    quotes, actions, new_pages = basis_at_anchor(market, advanced, fetch)
    manifest, manifest_sha = member(sec.BULK / "f01_sec_bulk_source_manifest.json")
    verify(manifest_sha == sec.BULK_SHA, "BT06_SEC_BULK_MANIFEST_CHANGED")
    submissions, submissions_sha = verified_archive(manifest, "submissions")
    companyfacts, companyfacts_sha = verified_archive(manifest, "companyfacts")
    source = sic.Published(sec.ARTIFACTS, sic.feature_source.SNAPSHOT)
    books, _, _ = source.facts(MODES)
    process = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).with_name("run_f01_backtest_local.py"))],
        capture_output=True,
        text=True,
        check=True,
    )
    log, output = process.stdout.strip().split("\n", 1)
    preflight = json.loads(output)
    verify(preflight["backtest"] == "NOT_EXECUTED", "BT06_PREFLIGHT_CHANGED_REVIEW_REQUIRED")
    baseline_path = Path(preflight["preflight"]) / "baseline_manifest.json"
    _, preflight_sha = member(baseline_path)
    daily, issuers, turning = inspect_issuers(
        cohort, cover_set, books, dates, submissions, companyfacts
    )
    security_review, security_sha = member(sic.historical.OUT / "security_review.json")
    for symbol, issuer in issuers.items():
        issuer["corporate_actions"] = analyze_actions(
            actions, security_review["cases"], issuer, symbol
        )
    for day, point in daily.items():
        point["positive_ocf_in_companyfacts_diagnostic"] = [
            symbol
            for symbol, issuer in issuers.items()
            if (issuer["companyfacts_diagnostic_by_day"][day]["operating_cash_flow_ttm"] or 0) > 0
        ]
    alternatives = inspect_alternatives(census, dates, submissions, companyfacts)
    result = {
        "status": "BLOCKED_NO_QUALIFIED_DECISION",
        "first_qualifying_decision": None,
        "daily": daily,
        "issuers": issuers,
        "anchor_market": quotes,
        "ocf_turning_filings": turning,
        "same_sic_coverage_candidates": alternatives,
        "sip_sessions_by_symbol": coverage,
        "corporate_action_receipts": actions,
        "new_market_pages": new_pages,
        "bindings": {
            "sic_census_sha256": census_sha,
            "cover_review_sha256": cover_sha,
            "market_coverage_sha256": market_sha,
            "advanced_2022_sha256": advanced_sha,
            "advanced_2022_security_review_sha256": security_sha,
            "sec_manifest_sha256": manifest_sha,
            "submissions_zip_sha256": submissions_sha,
            "companyfacts_zip_sha256": companyfacts_sha,
            "fundamentals": source.binding,
            "preflight_sha256": preflight_sha,
        },
        "preflight": preflight | {"log": log.removeprefix("Log: ")},
    }
    (OUT / "result.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
    )
    write_report(result)
    print(
        json.dumps(
            {"status": result["status"], "report": str(OUT / "report.md"), "sessions": len(dates)}
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch-anchor-raw",
        action="store_true",
        help="Fill only absent raw SIP quotes at the anchor.",
    )
    run(parser.parse_args().fetch_anchor_raw)
