#!/usr/bin/env python3
"""Bind dated SEC security witnesses and prepare the Advanced raw-bar requests."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

import requests
import run_f01_alpaca_history as alpaca
from f01_research_ready_storage import save

from trading_system.config import load_settings
from trading_system.data.market_sessions import trading_sessions_between
from trading_system.data.sec_client import SecClient, SecResourceNotFound
from trading_system.data.sec_identity_research import filing_url

ARTIFACTS = alpaca.pilot.ARTIFACTS
OUT = ARTIFACTS / "f01-advanced-security-2024-v1"
RESEARCH = ARTIFACTS / "f01-research-ready-v1"
BULK = ARTIFACTS.parent / "sec-originals/pilot01-20261121-175840"
BULK_SHA = "d0392ebbba463b4da8485e786c9986d163e02a57532197fb84c33491b27dbc20"
TASK97 = ARTIFACTS / "f01-task97-historical-sec-backfill-v1"
REASON = "DATED_SEC_COVER_AND_13F_CLASS_MATCH"
LIST_SHA = (
    "c26e656737165fc88db30ae089a6c53dff8beae81cd7113d6413e6c85cc1eacc",
    "393c335627fde751b5390da710a36a1b094194bc1c3481b1aa4f40c23291705e",
    "b47a825692e0fc4d32f486434a1c4354ce61b3348563f88137285220e42157ad",
    "082a2eada48a065cd648d9853e172e7c4728a5e4d0653f49bc02b2cc4be3f60a",
)
CUSIPS = {
    "ABT": "002824100",
    "AMD": "007903107",
    "ALOT": "04638F108",
    "CLX": "189054109",
    "KR": "501044101",
    "LLY": "532457108",
    "PG": "742718109",
    "TXN": "882508104",
    "HD": "437076102",
    "VZ": "92343V104",
    "NEE": "65339F101",
    "ALK": "011659109",
    "COST": "22160K105",
    "ANSS": "03662Q105",
    "FDX": "31428X106",
    "AMT": "03027X100",
    "ORCL": "68389X105",
    "WBD": "934423104",
    "GOOGL": "02079K305",
    "NCSM": "628877201",
    "ZURA": "G9TY5A101",
}
EXITS = {
    "CTXS": ("2022-09-30", "MERGER", "877890/000119312522256805/d393433d8k.htm"),
    "SAIL": ("2022-08-16", "MERGER", "1627857/000119312522222355/d477742dex991.htm"),
    "TWTR": ("2022-10-28", "TRADING_SUSPENDED", "1418091/000119312522272772/d411753d8k.htm"),
    "SGEN": ("2023-12-14", "MERGER", "1060736/000119312523294938/d557257d8k.htm"),
    "BG": (
        "2023-11-01",
        "SUCCESSOR_ISSUER_CIK_0001996862",
        "1144519/000110465923113122/tm2329110d1_8k.htm",
    ),
    "SPLK": ("2024-03-18", "MERGER", "1353283/000110465924035289/tm248979d1_8k.htm"),
}
ARCHIVES = "https://www.sec.gov/Archives/edgar/data"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def listed_class(title, exchange):
    title = re.split(r"[,;]\s*par value\b", title, maxsplit=1, flags=re.I)[0]
    title = " ".join(re.findall(r"[a-z0-9]+", title.casefold()))
    exchange = exchange.casefold()
    if exchange == "new york stock exchange":
        exchange = "nyse"
    return title, exchange


class CoverTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = None
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        name = attrs.get("name", "").lower()
        if tag == "ix:nonnumeric" and name in {
            "dei:tradingsymbol",
            "dei:security12btitle",
            "dei:securityexchangename",
        }:
            self.active = attrs.get("contextref"), name, []

    def handle_data(self, data):
        if self.active:
            self.active[2].append(data)

    def handle_endtag(self, tag):
        if tag == "ix:nonnumeric" and self.active:
            context, name, chunks = self.active
            self.fields.setdefault(context, {}).setdefault(name, set()).add(
                " ".join("".join(chunks).split())
            )
            self.active = None


def cover_classes(html, cik):
    table = CoverTable()
    table.feed(html)
    groups = {}
    for context_id, content in re.findall(
        r'<xbrli:context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</xbrli:context>', html, re.S | re.I
    ):
        fields = table.fields.get(context_id)
        if not fields or not re.search(
            rf'<xbrli:identifier\s+scheme="https?://www\.sec\.gov/CIK"\s*>0*{int(cik)}</xbrli:identifier>',
            content,
            re.I,
        ):
            continue
        # Combine fields for the same issuer, period and class when only the
        # exchange dimension differs. Keep the underlying context IDs.
        key = re.sub(
            r'<xbrldi:explicitMember\s+dimension="dei:EntityListingsExchangeAxis"\s*>'
            r"[^<]+</xbrldi:explicitMember>",
            "",
            content,
            flags=re.I,
        )
        key = re.sub(r"<xbrli:segment>\s*</xbrli:segment>|\s+", "", key, flags=re.I)
        contexts, grouped_fields = groups.setdefault(key, ([], {}))
        contexts.append(context_id)
        for field, values in fields.items():
            grouped_fields.setdefault(field, set()).update(values)
    return [
        {"symbol": symbols[0], "title": titles[0], "exchange": exchange, "contexts": contexts}
        for contexts, fields in groups.values()
        if len(titles := sorted(fields.get("dei:security12btitle", []))) == 1
        and len(symbols := sorted(fields.get("dei:tradingsymbol", []))) == 1
        for exchange in sorted(fields.get("dei:securityexchangename", []))
    ]


def json_member(path):
    raw = path.read_bytes()
    return json.loads(raw), sha(raw)


def archive_cover(client, cik, filing, *, cache_root=OUT):
    acc, name, filed, form, period, _, accepted = filing
    url = filing_url(cik, acc, name)
    receipt = TASK97 / "receipts" / f"{cik}-{acc}.json"
    if receipt.is_file():
        record, receipt_sha = json_member(receipt)
        if record["filing"] != [cik, acc]:
            raise ValueError(f"TASK97_RECEIPT_FILING_MISMATCH: {acc}")
        directory = TASK97 / "originals" / cik / acc / name
        cached = [d for d in record["original"]["documents"] if d["filename"] == name]
        if len(cached) != 1 or cached[0]["url"] != url:
            raise ValueError(f"TASK97_COVER_UNBOUND: {acc}")
        raw = (directory / "content").read_bytes()
        if len(raw) != cached[0]["bytes"] or sha(raw) != cached[0]["sha256"]:
            raise ValueError(f"TASK97_COVER_HASH_MISMATCH: {acc}")
        provenance = {"receipt": str(receipt), "receipt_sha256": receipt_sha}
    else:
        cache = cache_root / "sec-covers"
        cache.mkdir(exist_ok=True)
        path = cache / f"{cik}-{acc}-{name}"
        if not path.exists():
            if client is None:
                raise ValueError(f"SEC_COVER_NOT_CACHED: {acc}")
            with client._get(url, resource_type="advanced_identity_cover", cik=cik) as response:
                raw = response.content
            if not raw or len(raw) > 12_000_000:
                raise ValueError(f"SEC_COVER_SIZE_REFUSED: {acc}")
            with path.open("xb") as stream:
                stream.write(raw)
        raw = path.read_bytes()
        provenance = {"saved_original": str(path)}
    # Read the structured cover fields from the first part of the verified filing.
    # A missing class in the cover is reported for review.
    html = raw[:750_000].decode("utf-8-sig", errors="replace")
    return {
        "filing": acc,
        "form": form,
        "filed": filed,
        "period": period,
        "acceptance": accepted,
        "url": url,
        "source_sha256": sha(raw),
        "classes": cover_classes(html, cik),
        **provenance,
    }


def filings_for(zip_file, cik):
    raw = zip_file.read(f"CIK{cik}.json")
    result = json.loads(raw)
    if int(result["cik"]) != int(cik):
        raise ValueError(f"SEC_SUBMISSIONS_CIK_MISMATCH: {cik}")
    rec = result["filings"]["recent"]
    keys = (
        "accessionNumber",
        "primaryDocument",
        "filingDate",
        "form",
        "reportDate",
        "items",
        "acceptanceDateTime",
    )
    return list(zip(*(rec[key] for key in keys), strict=True)), sha(raw)


def event_review(client, cik, row):
    accession, name, filed, form, _, items, _ = row
    base = f"{ARCHIVES}/{int(cik)}/{accession.replace('-', '')}"
    if form.startswith("25"):
        filename = Path(name).name
        url = f"{base}/{filename}"
        path = OUT / "sec-events" / f"{cik}-{accession}-{filename}"
        try:
            if path.exists():
                raw = path.read_bytes()
            else:
                with client._get(
                    url, resource_type="advanced_identity_form25", cik=cik
                ) as response:
                    raw = response.content
                path.parent.mkdir(exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(raw)
            match = re.search(rb"<descriptionClassSecurity>([^<]+)", raw, re.I)
        except (requests.RequestException, SecResourceNotFound):
            match = None
        title = match.group(1).decode().strip() if match else None
        non_equity = bool(title and re.search(r"\b(?:notes?|debentures?|warrants?)\b", title, re.I))
        return {
            "form": form,
            "filed": filed,
            "url": url,
            "class": title,
            "non_target_class": non_equity,
            "sha256": sha(raw) if match else None,
            "saved_original": str(path) if path.exists() else None,
        }
    return {
        "form": form,
        "filed": filed,
        "url": f"{base}/{name}",
        "items": items,
        "non_target_class": False,
    }


def quarter_lists():
    rows = {}
    for n, expected in enumerate(LIST_SHA, 1):
        path = OUT / f"13flist2024q{n}.txt"
        raw = path.read_bytes()
        if sha(raw) != expected:
            raise ValueError(f"SEC_13F_LIST_SHA_MISMATCH: Q{n}")
        rows[f"2024-Q{n}"] = {
            line[:9]: {
                "issuer": line[10:40].strip(),
                "class": line[40:67].strip(),
                "status": line[67:70].strip(),
            }
            for line in raw.decode("ascii").splitlines()
        }
    return rows


def prepare():
    research, research_sha = json_member(RESEARCH / "features/research_preflight.json")
    gap, gap_sha = json_member(RESEARCH / "market_gap_preflight.json")
    candidate = research["advanced_candidate"]
    start, end = candidate["anchors"][0], gap["label_lookahead_through"]
    days = trading_sessions_between(date.fromisoformat(start), date.fromisoformat(end))
    bulk, bulk_sha = json_member(BULK / "f01_sec_bulk_source_manifest.json")
    archive_path = BULK / "submissions.zip"
    with archive_path.open("rb") as stream:
        archive_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if bulk_sha != BULK_SHA or archive_sha != bulk["archives"]["submissions"]["sha256"]:
        raise ValueError("SEC_SUBMISSIONS_ARCHIVE_BINDING_MISMATCH")
    lists = quarter_lists()
    client = SecClient(
        load_settings().sec_user_agent,
        request_interval_seconds=0.75,
        max_retries=0,
        timeout_seconds=15,
    )
    cases, sections = [], []
    with ZipFile(archive_path) as archive:
        for cik in candidate["ciks"]:
            hint = research["issuer_catalog"][cik]
            row = {"cik": cik, "catalog_symbol": hint, "qualified_epoch": False}
            cases.append(row)
            if hint in EXITS:
                when, kind, ref = EXITS[hint]
                row.update(
                    status="EXCLUDED_PRE_WINDOW",
                    effective_date=when,
                    reason=kind,
                    source=f"{ARCHIVES}/{ref}",
                )
                continue
            symbol = "ZURA" if hint == "JATT" else hint
            cusip = CUSIPS[symbol]
            filings, submission_sha = filings_for(archive, cik)
            periodic = sorted(
                (r for r in filings if r[3] in {"10-K", "10-Q", "20-F", "40-F"}),
                key=lambda r: r[2],
            )
            previous = [r for r in periodic if "2023-12-01" <= r[2] <= start][-1:]
            within = [r for r in periodic if start < r[2] <= end]
            following = [r for r in periodic if end < r[2] <= "2024-12-31"][:1]
            observed = []
            for filing in previous + within + following:
                try:
                    observed.append(archive_cover(client, cik, filing))
                except (OSError, ValueError, requests.RequestException, SecResourceNotFound) as exc:
                    observed.append({"filing": filing[0], "error": str(exc), "classes": []})
            events = [
                event_review(client, cik, r)
                for r in filings
                if start <= r[2] <= end
                and (
                    r[3].startswith("25")
                    or "3.01" in (r[5] or "").split(",")
                    or "5.01" in (r[5] or "").split(",")
                )
            ]
            listing = [
                entry
                for entry in lists.values()
                if cusip in entry and entry[cusip]["status"] != "*D*"
            ]
            matching = [
                {
                    listed_class(v["title"], v["exchange"])
                    for v in obs["classes"]
                    if v["symbol"] == symbol
                    and re.search(r"\b(?:common|ordinary)\b", v["title"], re.I)
                }
                for obs in observed
            ]
            row.update(
                request_symbol=symbol,
                cusip=cusip,
                sec_submissions_member_sha256=submission_sha,
                covers=observed,
                events=events,
                lists={k: v.get(cusip) for k, v in lists.items()},
            )
            if hint == "JATT":
                row["symbol_change"] = {
                    "from": "JATT",
                    "to": "ZURA",
                    "effective_date": "2023-03-21",
                    "source": "https://www.nasdaqtrader.com/TraderNews.aspx?id=dtn2023-7",
                }
            if not (
                previous
                and within
                and following
                and matching
                and len({title for title, _ in set.intersection(*matching)}) == 1
                and len(listing) == len(lists)
                and all(e["non_target_class"] for e in events)
            ):
                row.update(
                    status="HOLD_FOR_IDENTITY_REVIEW", reason="COVER_CLASS_OR_EVENT_UNRESOLVED"
                )
                continue
            row.update(status="RAW_PLAN_CANDIDATE", reason=REASON)
            sections.append(
                {
                    "symbol": symbol,
                    "start": start,
                    "end": end,
                    "asof": end,
                    "sessions": len(days),
                    "request_variant": alpaca.VARIANT,
                }
            )
    plans = []
    for i in range(0, len(sections), alpaca.MAX_SECTIONS):
        path = OUT / f"alpaca-plan-{i // alpaca.MAX_SECTIONS + 1:02d}.json"
        save(path, {"contract": alpaca.PLAN, "sections": sections[i : i + alpaca.MAX_SECTIONS]})
        digest = sha(path.read_bytes())
        alpaca.load_plan(path, digest, datetime.now(UTC))
        plans.append({"path": str(path), "sha256": digest})
    report = {
        "status": "RAW_PLANS_READY" if plans else "IDENTITY_EVIDENCE_INCOMPLETE",
        "scope": {"start": start, "end": end, "sessions": len(days)},
        "research_preflight_sha256": research_sha,
        "market_gap_preflight_sha256": gap_sha,
        "sec_submissions_archive_sha256": archive_sha,
        "sec_lists": {
            f"https://www.sec.gov/files/investment/13flist2024q{i}.txt": digest
            for i, digest in enumerate(LIST_SHA, 1)
        },
        "cases": cases,
        "plans": plans,
    }
    save(OUT / "security_scope.json", report)
    return {
        "manifest": str(OUT / "security_scope.json"),
        "status": report["status"],
        "plans": len(plans),
        "symbols": len(sections),
        "http_requests": client.request_counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download", action="store_true", help="run the published raw price plans")
    mode.add_argument("--check-plans", action="store_true", help="validate plans offline")
    args = parser.parse_args()
    if not (args.download or args.check_plans):
        print(json.dumps(prepare()))
        return 0
    report, _ = json_member(OUT / "security_scope.json")
    if report["status"] != "RAW_PLANS_READY":
        raise ValueError("ADVANCED_RAW_PLANS_NOT_READY")
    scope = report["scope"]
    expected_days = set(
        trading_sessions_between(
            date.fromisoformat(scope["start"]), date.fromisoformat(scope["end"])
        )
    )
    if len(expected_days) != scope["sessions"]:
        raise ValueError("ADVANCED_SCOPE_SESSION_COUNT_MISMATCH")
    symbols = set()
    for plan in report["plans"]:
        path = Path(plan["path"])
        if path.parent != OUT or not re.fullmatch(r"alpaca-plan-[0-9]{2}\.json", path.name):
            raise ValueError("ADVANCED_RAW_PLAN_PATH_MISMATCH")
        _, windows = alpaca.load_plan(path, plan["sha256"], datetime.now(UTC))
        for query, days in windows:
            symbol = query["symbols"]
            if symbol in symbols or days != expected_days or query["asof"] != scope["end"]:
                raise ValueError("ADVANCED_RAW_PLAN_WINDOW_MISMATCH")
            symbols.add(symbol)
    if symbols != {
        r["request_symbol"] for r in report["cases"] if r["status"] == "RAW_PLAN_CANDIDATE"
    }:
        raise ValueError("ADVANCED_RAW_PLAN_SCOPE_MISMATCH")
    if args.check_plans:
        print(
            json.dumps(
                {"status": "PLANS_VALID", "plans": len(report["plans"]), "symbols": len(symbols)}
            )
        )
        return 0
    code = 0
    for plan in report["plans"]:
        status = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(alpaca.__file__)),
                "--plan",
                plan["path"],
                "--plan-sha256",
                plan["sha256"],
                "--download",
            ],
            check=False,
        ).returncode
        if status not in (0, 4):
            return status
        code = max(code, status)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
