"""Build a finite SEC original-filing plan from a published local Submissions ZIP."""

import csv
import hashlib
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import run_f01_historical_50_manual as task9

from trading_system.data.canonical_paths import pinned_files

CONTRACT = "F01_TASK99_SEC_EXPANSION_V1"
SOURCE = task9.SOURCE_ROOT / task9.bulk.MANIFEST_NAME
SOURCE_SHA = "d0392ebbba463b4da8485e786c9986d163e02a57532197fb84c33491b27dbc20"
BASELINE = task9.d6.REPO / "reports/f01_historical_50_pilot.csv"
START = date(2010, 1, 1)
BATCH_SIZE = 40
ANNUALS = {"10-K", "20-F", "40-F"}
PERIODIC = ANNUALS | {"10-Q"}
AMENDMENTS = {form + "/A" for form in PERIODIC}
EXCHANGES = {"NYSE", "NASDAQ", "NYSE AMERICAN", "NYSE MKT", "NYSE ARCA", "CBOE"}
TICKER = re.compile(r"[A-Z0-9][A-Z0-9.-]{0,15}")
MEMBER = re.compile(r"CIK(\d{10})\.json")
NY = ZoneInfo("America/New_York")


def baseline():
    raw, _ = task9.d6.read_bound(BASELINE, task9.d6.D6_SHA[0])
    firms = {
        row["planning_cik"]: row["symbol_label"]
        for row in csv.DictReader(raw.decode("utf-8-sig").splitlines())
    }
    task9.require(len(firms) == 50, "TASK99_BASELINE_CIK_SCOPE_MISMATCH")
    return firms, task9.sha(raw)


def local_source(path):
    source_sha = SOURCE_SHA if path == SOURCE else None
    raw, record = task9.checked(path, source_sha)
    item = record["archives"]["submissions"]
    archive_path = path.with_name("submissions.zip")
    integrity = item["integrity"]
    retrieved = task9.review.instant(item["retrieval_ended_at_utc"])
    task9.require(
        record["contract"] == task9.bulk.MANIFEST_CONTRACT
        and record["generation"] == path.parent.name
        and record["trading_universe_qualified"] is False
        and item["url"] == task9.bulk.URLS["submissions"]
        and archive_path == Path(item["local_path"])
        and integrity["status"] == "VERIFIED"
        and item["bytes"] == task9.bulk.plain(archive_path).st_size
        and re.fullmatch(r"[a-f0-9]{64}", item["sha256"]),
        "TASK99_UNVERIFIED_SUBMISSIONS_SOURCE",
    )
    return (
        archive_path,
        {
            "manifest_path": str(path),
            "manifest_sha256": task9.sha(raw),
            "archive_path": str(archive_path),
            "archive_sha256": item["sha256"],
            "archive_bytes": item["bytes"],
            "retrieved_at": retrieved.isoformat(),
            "filed_through": retrieved.astimezone(NY).date().isoformat(),
        },
        {item["member"] for item in integrity["excluded_members"]},
    )


def issuer_labels(main):
    tickers = main.get("tickers")
    exchanges = main.get("exchanges")
    if not isinstance(tickers, list) or not isinstance(exchanges, list):
        return []
    if len(tickers) != len(exchanges):
        return []
    return sorted(
        {
            (symbol.upper(), exchange.upper())
            for symbol, exchange in zip(tickers, exchanges, strict=True)
            if isinstance(symbol, str)
            and isinstance(exchange, str)
            and TICKER.fullmatch(symbol.upper())
            and exchange.upper() in EXCHANGES
        }
    )


def historical_members(archive, main, cik, excluded):
    refs = task9.bulk.submissions_filing_index(main)
    task9.require(refs is not None, f"TASK99_SUBMISSIONS_INDEX_INVALID: {cik}")
    history = {}
    for ref in refs:
        name = task9.bulk.submission_reference(ref, cik)
        task9.require(name and name not in history, f"TASK99_SUBMISSIONS_REFERENCE_INVALID: {cik}")
        payload, digest = task9.pilot.zip_member(archive, name, "submissions", excluded)
        task9.require(
            "cik" not in payload or task9.bulk.matches_cik(payload["cik"], cik),
            f"TASK99_SUBMISSIONS_HISTORY_CIK_MISMATCH: {cik}",
        )
        history[name] = {"member": name, "sha256": digest, "payload": payload}
    return list(history.values())


def filing_scope(main, history, cik, label, name, retrieved):
    horizon = retrieved.astimezone(NY).date()
    index, conflicting, malformed = task9.pilot.filing_index(main, history)
    docs, periods = task9.filing_documents(main, history)
    eligible, deferred = [], []
    for accession, (filed, form, accepted) in sorted(index.items()):
        if form not in PERIODIC | AMENDMENTS or not START <= filed <= horizon:
            continue
        reports = periods[accession]
        if len(reports) == 1 and next(iter(reports)) < START.isoformat():
            continue
        row = {"cik": cik, "accession": accession, "filed": filed.isoformat(), "form": form}
        if form in AMENDMENTS:
            deferred.append(row | {"reason": "AMENDMENT_MANUAL_REVIEW"})
            continue
        primary = docs[accession]
        if not (
            len(primary) == len(reports) == 1 and accepted is not None and accepted <= retrieved
        ):
            deferred.append(row | {"reason": "METADATA_UNRESOLVED"})
            continue
        try:
            report_end = date.fromisoformat(next(iter(reports)))
            task9.require(START <= report_end <= filed, "INVALID_REPORT_PERIOD")
            row |= {
                "symbol": label,
                "registrant": name,
                "report_date": report_end.isoformat(),
                "primary": next(iter(primary)),
                "acceptance": accepted.isoformat(),
            }
            task9.filing.validate_rows([row])
        except (ValueError, TypeError):
            deferred.append(row | {"reason": "METADATA_UNRESOLVED"})
        else:
            eligible.append(row)
    for columns in (main["filings"]["recent"], *(part["payload"] for part in history)):
        accessions = columns.get("accessionNumber")
        filings, forms = columns.get("filingDate"), columns.get("form")
        if not all(isinstance(values, list) for values in (accessions, filings, forms)):
            continue
        for accession, filed, form in zip(accessions, filings, forms, strict=False):
            if (
                isinstance(accession, str)
                and accession in conflicting
                and isinstance(form, str)
                and form in PERIODIC | AMENDMENTS
                and isinstance(filed, str)
                and START.isoformat() <= filed <= horizon.isoformat()
            ):
                deferred.append(
                    {
                        "cik": cik,
                        "accession": accession,
                        "filed": filed,
                        "form": form,
                        "reason": "CONFLICTING_FILING_METADATA",
                    }
                )
    # Do not silently choose one of several originals claiming the same reporting slot.
    counts = Counter((row["form"], row["report_date"]) for row in eligible)
    rows = []
    for row in eligible:
        if counts[row["form"], row["report_date"]] == 1:
            rows.append(row)
        else:
            deferred.append(row | {"reason": "MULTIPLE_ORIGINALS_FOR_PERIOD"})
    by_id = {row["accession"]: row for row in deferred}
    return (
        sorted(rows, key=lambda row: (row["filed"], row["accession"])),
        list(by_id.values()),
        malformed,
    )


def select(archive, source, excluded_members, registered, limit):
    retrieved = task9.review.instant(source["retrieved_at"])
    selected, unavailable = [], []
    scanned = 0
    for entry in sorted(archive.NameToInfo):
        match = MEMBER.fullmatch(entry)
        if not match or entry in excluded_members:
            continue
        cik = match[1]
        if cik in registered:
            continue
        scanned += 1
        main, member = task9.pilot.zip_member(archive, entry, "submissions", excluded_members)
        task9.require(task9.bulk.matches_cik(main.get("cik"), cik), f"TASK99_CIK_MISMATCH: {cik}")
        labels, name = issuer_labels(main), main.get("name")
        if not labels or not isinstance(name, str) or not name.strip():
            continue
        try:
            history = historical_members(archive, main, cik, excluded_members)
        except (KeyError, ValueError) as exc:
            unavailable.append({"cik": cik, "reason": str(exc)})
            continue
        filings, deferred, malformed = filing_scope(
            main, history, cik, labels[0][0], name, retrieved
        )
        if not any(row["form"] in ANNUALS for row in filings):
            unavailable.append({"cik": cik, "reason": "NO_UNAMBIGUOUS_ANNUAL_IN_SCOPE"})
            continue
        selected.append(
            {
                "cik": cik,
                "label": labels[0][0],
                "name": name,
                "labels": [list(x) for x in labels],
                "submissions_member_sha256": member,
                "history_sha256": {item["member"]: item["sha256"] for item in history},
                "filings": filings,
                "metadata_review": deferred,
                "malformed_records": malformed,
            }
        )
        if len(selected) == limit:
            break
    return selected, {"main_members_read": scanned, "listed_candidates_skipped": unavailable}


def build_plan(manifest, registered, baseline_sha, *, limit=BATCH_SIZE):
    archive_path, source, excluded = local_source(manifest)
    # The existing pin denies concurrent mutation while hashing and reading the ZIP.
    with pinned_files({"submissions": archive_path}) as files:
        stream = files["submissions"]
        task9.require(
            os.fstat(stream.fileno()).st_size == source["archive_bytes"]
            and hashlib.file_digest(stream, "sha256").hexdigest() == source["archive_sha256"],
            "TASK99_SUBMISSIONS_ARCHIVE_HASH_MISMATCH",
        )
        stream.seek(0)
        with ZipFile(stream) as archive:
            selected, diagnostics = select(archive, source, excluded, registered, limit)
    return {
        "contract": CONTRACT,
        "baseline_sha256": baseline_sha,
        "source": source,
        "period_start": START.isoformat(),
        "selection_policy": "CIK_ASC_LISTED_AND_AT_LEAST_ONE_BOUND_ANNUAL",
        "requested": limit,
        "issuers": selected,
        "diagnostics": diagnostics,
    }
