#!/usr/bin/env python3
"""Reconstruct the 2022 Advanced development universe and validate its inputs."""

import argparse
import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path
from zipfile import ZipFile

import f01_advanced_holdout_market as holdout_market
import requests
import run_f01_advanced_label_pilot as labels
import run_f01_advanced_security_scope as sec
import run_f01_advanced_walk_forward as walk

from trading_system.config import load_settings
from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.data.sec_client import SecClient, SecResourceNotFound
from trading_system.data.sec_sync_persistence import stage_lock

OUT = sec.ARTIFACTS / "f01-historical-backtest-2022-v1"
SEC_LISTS = [f"{year}q{q}" for year in (2021, 2022) for q in range(1, 5)] + ["2023q1"]
CUSIPS = sec.CUSIPS | {
    "BBBY": "075896100",
    "PXD": "723787107",
    "NVDA": "67066G104",
    "ED": "209115104",
    "CTXS": "177376100",
    "SAIL": "78781P105",
    "TWTR": "90184L102",
    "SPLK": "848637104",
    "SGEN": "81181C104",
}
CASH_EXITS = {
    "SAIL": (
        "2022-08-15",
        65.25,
        "https://www.sec.gov/Archives/edgar/data/2030781/000203078125000011/spparent-20250131x10k.htm",
    ),
    "CTXS": (
        "2022-09-29",
        104.00,
        "https://www.sec.gov/Archives/edgar/data/877890/000119312522256805/d393433d8k.htm",
    ),
    "TWTR": (
        "2022-10-27",
        54.20,
        "https://www.sec.gov/Archives/edgar/data/1418091/000119312522272772/d411753d8k.htm",
    ),
}
WBD = "https://www.sec.gov/Archives/edgar/data/1437107/000119312522103051/d328161d8k.htm"
WBD_START = date(2022, 4, 11)
HORIZON = 21
SPLITS = {
    "NVDA": (
        "b93f81c1-62e4-4584-aafe-40008e527d12",
        "2021-07-20",
        4,
        "https://www.sec.gov/Archives/edgar/data/1045810/000104581022000036/nvda-20220130.htm",
    ),
    "GOOGL": (
        "9fde6185-2545-454f-a181-7a81d7c94c0d",
        "2022-07-18",
        20,
        "https://www.sec.gov/Archives/edgar/data/1652044/000165204423000016/goog-20221231.htm",
    ),
}
AMD_ACQUISITION = {
    "id": "15459aa5-b297-4e33-9624-c9d59b75ba46",
    "effective_date": "2022-02-14",
    "acquiree_cusip": "983919101",
    "acquirer_cusip": "007903107",
    "acquirer_rate": 1.7234,
}
AMD_SOURCE = "https://www.sec.gov/Archives/edgar/data/2488/000000248822000031/amd-20220214.htm"
RENDERED_COVERS = {
    (
        "ED",
        "0001047862-21-000049",
    ): "6995a6ebe25e17ec763d6d7baf1e6028ec8669c9142b232b2a4dfc9bdde8d491",
    (
        "ED",
        "0001047862-22-000039",
    ): "7747f82448b6aac58744bfc0966ee68e448d70722257dcda7555db0d12f9fc5c",
    (
        "ED",
        "0001047862-23-000038",
    ): "0caf387560e09c7ed653ff07388e08c7a0c4d105a9eb1117808c77b2fd2f4f7f",
    (
        "NCSM",
        "0001692427-20-000055",
    ): "3f6cea5e4f8b0cc113646c5c84f87348a502759afeaca669f4e5e64e77d74be2",
    (
        "NCSM",
        "0001692427-21-000007",
    ): "bc1e9a6fa2482eb3fff50c38f4cd4ab14e8a9f8c2e5cfbf284b4b905cb680c1e",
    (
        "NCSM",
        "0001692427-21-000016",
    ): "26059e8c6ffe82ef04dcaa776838b2d82538e0531e6850f14147fbac216cb9f4",
}


def feature_inputs():
    before = OUT / "preflight.json"
    prior, prior_sha = labels.member(before)
    root = sec.RESEARCH / "features"
    pf, pf_sha = labels.member(root / "research_preflight.json")
    labels.verify(pf_sha == prior["feature_preflight_sha256"], "FEATURE_PREFLIGHT_CHANGED")
    full = trading_sessions_between(date(2021, 1, 1), date(2023, 2, 1))
    monthlies = {
        d.isoformat()
        for d, n in zip(full[:-1], full[1:], strict=True)
        if d.month != n.month and d.year <= 2022
    }
    coverage, cases = {}, {}
    feature_rows = defaultdict(dict)
    for year in (2021, 2022):
        source = root / f"features-{year}.json"
        chunk, digest = labels.member(source)
        labels.verify(
            chunk["binding"] == pf["binding"]
            and chunk["rows_sha256"] == walk.stable_hash(chunk["rows"]),
            "FEATURE_CHUNK_HASH_MISMATCH",
        )
        coverage[str(year)] = digest
        for row in chunk["rows"]:
            anchor = row["date"]
            if (
                anchor not in monthlies
                or row["mode"] != "expanded-research"
                or row["advanced_missing"]
            ):
                continue
            cik, symbol = row["cik"], row["issuer_catalog_label"]
            labels.verify(symbol not in feature_rows[anchor], "DUPLICATE_FEATURE")
            value = row["values"]
            assets = float(value["total_assets"])
            ratios = [float(value[key]) / assets for key in ("operating_cash_flow", "cash")]
            labels.verify(assets > 0 and all(map(math.isfinite, ratios)), "BAD_FEATURE_BASE")
            feature_rows[anchor][symbol] = ratios
            case = {"cik": cik, "cusip": CUSIPS[symbol], "request_symbol": symbol}
            labels.verify(cases.setdefault(symbol, case) == case, "SYMBOL_CIK_CONFLICT")
    ordered = dict(sorted(feature_rows.items()))
    labels.verify(len(ordered) == 24, "FEATURE_ANCHORS_INCOMPLETE")
    return (
        ordered,
        cases,
        full[full.index(date.fromisoformat(next(iter(ordered)))) :],
        {
            "initial_audit_sha256": prior_sha,
            "features_sha256": coverage,
            "sec_snapshot": pf["binding"]["snapshot_sha256"],
        },
    )


def interval(symbol, calendar):
    first = max(calendar[0], WBD_START) if symbol == "WBD" else calendar[0]
    last = date.fromisoformat(CASH_EXITS[symbol][0]) if symbol in CASH_EXITS else calendar[-1]
    return first, last


def quarter(day):
    return f"{day.year}q{1 + (day.month - 1) // 3}"


def lists_for_period(client):
    bindings, lists = {}, {}
    for q in SEC_LISTS:
        filename = f"13flist{q}.txt"
        url = f"https://www.sec.gov/files/investment/{filename}"
        path, receipt = OUT / filename, OUT / f"{filename}.receipt.json"
        if not path.exists():
            labels.verify(client is not None, f"SEC_LIST_NOT_CACHED: {q}")
            with client._get(url, resource_type="historical_2022_13f") as response:
                body = response.content
            labels.verify(100_000 < len(body) < 4_000_000, "SEC_LIST_SIZE_INVALID")
            with path.open("xb") as file:
                file.write(body)
            labels.save(receipt, {"url": url, "sha256": labels.sha(body)})
        body = path.read_bytes()
        binding, _ = labels.member(receipt)
        labels.verify(binding == {"url": url, "sha256": labels.sha(body)}, "SEC_LIST_HASH_CHANGED")
        bindings[q] = binding
        lists[q] = {
            ln[:9]: {
                "issuer": ln[10:40].strip(),
                "class": ln[40:67].strip(),
                "status": ln[67:70].strip(),
            }
            for ln in body.decode("latin-1").splitlines()
        }
    return lists, bindings


def all_filings(archive, cik):
    rows, digest = sec.filings_for(archive, cik)
    parent = json.loads(archive.read(f"CIK{cik}.json"))
    children = {}
    keys = (
        "accessionNumber",
        "primaryDocument",
        "filingDate",
        "form",
        "reportDate",
        "items",
        "acceptanceDateTime",
    )
    for member in parent["filings"]["files"]:
        if member["filingTo"] < "2020-06-01" or member["filingFrom"] > "2023-06-15":
            continue
        name = member["name"]
        labels.verify(name.startswith(f"CIK{cik}-submissions-"), "SEC_ARCHIVE_CIK_MISMATCH")
        raw = archive.read(name)
        history = json.loads(raw)
        rows.extend(zip(*(history[key] for key in keys), strict=True))
        children[name] = labels.sha(raw)
    unique = {}
    for row in rows:
        labels.verify(unique.setdefault(row[0], row) == row, "SEC_ACCESSION_CONFLICT")
    return list(unique.values()), {"recent": digest, "older": children}


def identity_evidence(cases, calendar, fetch):
    client = (
        SecClient(
            load_settings().sec_user_agent,
            request_interval_seconds=0.75,
            max_retries=0,
            timeout_seconds=18,
        )
        if fetch
        else None
    )
    lists, bindings = lists_for_period(client)
    manifest, manifest_sha = labels.member(sec.BULK / "f01_sec_bulk_source_manifest.json")
    path = sec.BULK / "submissions.zip"
    with path.open("rb") as file:
        archive_sha = hashlib.file_digest(file, "sha256").hexdigest()
    labels.verify(
        manifest_sha == sec.BULK_SHA
        and archive_sha == manifest["archives"]["submissions"]["sha256"],
        "SEC_SUBMISSIONS_HASH_CHANGED",
    )
    reviews = {}
    with ZipFile(path) as archive:
        for symbol, case in cases.items():
            first, last = interval(symbol, calendar)
            period_entries = {
                q: table.get(case["cusip"])
                for q, table in lists.items()
                if quarter(first) <= q <= quarter(last)
            }
            issues = [
                f"13F_CLASS_{q}"
                for q, entry in period_entries.items()
                if not entry or (entry["status"] == "*D*" and symbol not in CASH_EXITS)
            ]
            filings, submission_sha = all_filings(archive, case["cik"])
            periodic = sorted(
                (r for r in filings if r[3] in {"10-K", "10-Q", "20-F", "40-F"}),
                key=lambda r: r[2],
            )
            previous = (
                [r for r in periodic if r[2] <= first.isoformat()][-1:] if symbol != "WBD" else []
            )
            within = [r for r in periodic if first.isoformat() < r[2] <= last.isoformat()]
            following = (
                [r for r in periodic if last.isoformat() < r[2] <= "2023-06-15"][:1]
                if symbol not in CASH_EXITS
                else []
            )
            if not (
                within and (previous or symbol == "WBD") and (following or symbol in CASH_EXITS)
            ):
                issues.append("FILING_WITNESSES_DO_NOT_BRACKET_SCOPE")
            covers = []
            for filing in previous + within + following:
                try:
                    cover = sec.archive_cover(client, case["cik"], filing, cache_root=OUT)
                except (
                    ValueError,
                    KeyError,
                    OSError,
                    requests.RequestException,
                    SecResourceNotFound,
                ):
                    issues.append(f"COVER_UNAVAILABLE:{filing[0]}")
                    continue
                covers.append(cover)
                if RENDERED_COVERS.get((symbol, filing[0])) == cover["source_sha256"]:
                    cover["rendered_class_witness"] = symbol
                elif not any(
                    row["symbol"] == symbol
                    and re.search(r"\b(common|ordinary)\b", row["title"], re.I)
                    for row in cover["classes"]
                ):
                    issues.append(f"COVER_CLASS_UNRESOLVED:{filing[0]}")
            reviews[symbol] = case | {
                "first": first.isoformat(),
                "last": last.isoformat(),
                "issues": issues,
                "covers": covers,
                "sec_submissions_member_sha256": submission_sha,
                "entries": period_entries,
                "listing_event": WBD if symbol == "WBD" else None,
                "cash_exit": CASH_EXITS.get(symbol),
            }
    result = {
        "cases": reviews,
        "13f_sources": bindings,
        "sec_submissions_archive_sha256": archive_sha,
    }
    labels.save(OUT / "security_review.json", result)
    return result


def quote_bundle(cases, calendar, fetch_enabled, *, action_cases):
    root = OUT / "market"
    root.mkdir(exist_ok=True)
    buckets = defaultdict(list)
    for symbol in cases:
        buckets[interval(symbol, calendar)].append(symbol)
    raw, adjusted, actions, bindings = {}, {}, [], []
    with requests.Session() as session:
        fetch = labels.fetcher(session, fetch_enabled)
        params = {
            "start": "2021-01-01",
            "end": "2023-08-31",
            "data_quality": "all",
            "limit": 1000,
            "region": "all",
        }
        for field, names in (
            ("symbols", sorted(action_cases)),
            ("cusips", sorted(c["cusip"] for c in action_cases.values())),
        ):
            payloads, pinned = labels.pages(
                f"actions-{field}",
                labels.ENDPOINT,
                params | {field: ",".join(names)},
                fetch,
                archive=root,
            )
            actions.extend(payloads)
            bindings.extend(pinned)
        for (start, end), symbols in buckets.items():
            for basis, target in (("raw", raw), ("all", adjusted)):
                # The older horizon uses per-group pagination and historical symbol mapping.
                for i in range(0, len(symbols), 10):
                    page, pinned = holdout_market.get_bars(
                        root, symbols[i : i + 10], start, end, basis, fetch
                    )
                    target.update(page)
                    bindings.extend(pinned)
    return raw, adjusted, actions, bindings


def action_rows(actions, case, entry, end):
    events, undated = labels.window_actions(
        actions, case["request_symbol"], case["cusip"], [entry, end]
    )
    merged = defaultdict(list)
    for event in events:
        record = event["record"]
        if case["request_symbol"] == "AMD" and all(
            record.get(k) == v for k, v in AMD_ACQUISITION.items()
        ):
            continue
        merged[event["type"]].append(record)
    return {"corporate_actions": dict(merged)}, undated


def price_label(case, entry, exit_, raw, adjusted, actions):
    symbol = case["request_symbol"]
    if entry not in raw or entry not in adjusted:
        return None, "MISSING_ENTRY_PRICE"
    first, last = map(date.fromisoformat, (case["first"], case["last"]))
    if not first <= entry <= last:
        return None, "OUTSIDE_SECURITY_WINDOW"
    if exit_ > last:
        cash_exit = CASH_EXITS.get(symbol)
        if not cash_exit:
            return None, "EXIT_UNRESOLVED"
        events, undated = labels.window_actions(actions, symbol, case["cusip"], [entry, exit_])
        cash = Decimal(str(cash_exit[1]))
        closing = [
            e
            for e in events
            if e["type"] == "cash_mergers"
            and e["record"].get("acquiree_cusip") == case["cusip"]
            and Decimal(str(e["record"].get("rate"))) == cash
            and e["effective"] > last
        ]
        if undated or len(closing) != 1 or len(events) != 1:
            return None, "EXIT_CONSIDERATION_REQUIRES_REVIEW"
        return float(cash / raw[entry]["o"] - 1), "REVIEWED_CASH_CONSIDERATION"
    if exit_ not in raw or exit_ not in adjusted:
        return None, "MISSING_EXIT_PRICE"
    events, undated = action_rows(actions, case, entry, exit_)
    split = {}
    if symbol in SPLITS:
        uid, day, ratio, _ = SPLITS[symbol]
        if entry <= date.fromisoformat(day) <= exit_:
            split[uid] = {
                "effective_date": day,
                "raw_price_factor": str(Decimal(1) / ratio),
                "provider_fields": {"old_rate": 1, "new_rate": ratio},
            }
    reduced_raw = {d: row for d, row in raw.items() if entry <= d <= exit_}
    reduced_adjusted = {d: row for d, row in adjusted.items() if entry <= d <= exit_}
    if undated or not holdout_market.reconcile_continuous(
        {"corporate_actions": events, "splits": split},
        {"symbol": symbol, "cusip": case["cusip"]},
        entry,
        exit_,
        reduced_raw,
        reduced_adjusted,
    ):
        return None, "CORPORATE_ACTION_OR_PRICE_BASIS_UNRECONCILED"
    return float(adjusted[exit_]["c"] / adjusted[entry]["o"] - 1), "ADJUSTED_SIP_OPEN_CLOSE"


def make_panel(features, calendar, reviews, raw, adjusted, actions):
    panel, coverage = {}, {}
    for anchor, group in features.items():
        decision = date.fromisoformat(anchor)
        i = calendar.index(decision)
        entry, exit_ = calendar[i + 1], calendar[i + HORIZON]
        panel[anchor] = {}
        blocked = {}
        for symbol, values in group.items():
            case = reviews[symbol]
            first, last = map(date.fromisoformat, (case["first"], case["last"]))
            if not first <= decision <= last or not first <= entry <= last:
                blocked[symbol] = "NOT_TRADABLE_AT_DECISION_OR_ENTRY"
                continue
            if case["issues"]:
                blocked[symbol] = "IDENTITY_EVIDENCE_INCOMPLETE"
                continue
            gross, reason = price_label(case, entry, exit_, raw[symbol], adjusted[symbol], actions)
            panel[anchor][symbol] = {
                "features": values,
                "gross": gross,
                "issues": [] if gross is not None else [reason],
                "label_available_utc": regular_session_bounds(exit_)[1].isoformat(),
                "entry": entry.isoformat(),
                "exit": exit_.isoformat(),
                "treatment": reason,
            }
        coverage[anchor] = {
            "feature_candidates": len(group),
            "eligible_candidates": len(panel[anchor]),
            "available_labels": sum(d["gross"] is not None for d in panel[anchor].values()),
            "excluded_at_signal": blocked,
        }
    return panel, coverage


def champion_check():
    # Upstream records feed both quality modes. Count qualified Shares across
    # the complete 2022 window without opening a market replay.
    from f01_research_ready_features import SNAPSHOT
    from f01_task1001_export import Published

    snapshot, snapshot_sha = labels.member(SNAPSHOT)
    preflight, _ = labels.member(OUT / "preflight.json")
    compare, _ = labels.member(sec.RESEARCH / "features/research_preflight.json")
    labels.verify(
        snapshot_sha == compare["binding"]["snapshot_sha256"], "CHAMPION_SOURCE_HASH_CHANGED"
    )
    source = Published(sec.ARTIFACTS, SNAPSHOT)
    books, _, issuers = source.facts(["strict", "expanded-research"])
    days = trading_sessions_between(date(2022, 1, 1), date(2022, 12, 31))
    eligible = {}
    for mode, book in books.items():
        shares = [
            (cik, item)
            for cik, rows in book.by_cik.items()
            for item in rows
            if item.fact.metric == "shares_outstanding"
        ]
        eligible[mode] = {
            "shares_witnesses_in_reader_before_session_filter": len(shares),
            "decisions_with_any_selected_shares": sum(
                any(
                    item.fact.metric == "shares_outstanding"
                    for cik in {key for key, _ in shares}
                    for item in book.select(cik, day).rows
                )
                for day in days
            ),
        }
    return {
        "status": "NOT_EXECUTED",
        "decision_sessions_checked": len(days),
        "sec_scope_through": snapshot["binding"]["end"],
        "issuers": len(issuers),
        "qualified_shares": eligible,
        "market_coverage": preflight["alpaca_coverage"],
        "blockers": ["HISTORICAL_SIC_PEER_GROUPS_UNBOUND", "JOINT_MARKET_SCOPE_UNQUALIFIED"]
        + (
            ["ISSUER_SHARES_UNAVAILABLE"]
            if not any(val["decisions_with_any_selected_shares"] for val in eligible.values())
            else []
        ),
    }


def evaluate(cases, feature_rows, calendar, security, market_data, inputs):
    raw, adjusted, actions, bindings = market_data
    reviews = security["cases"]
    panel, scope = make_panel(feature_rows, calendar, reviews, raw, adjusted, actions)
    binding = walk.stable_hash(
        {
            "inputs": inputs,
            "security": security,
            "market_pages": bindings,
            "code": {
                path.name: labels.sha(path.read_bytes())
                for path in map(
                    Path, (__file__, holdout_market.__file__, walk.__file__, labels.__file__)
                )
            },
            "model": walk.CONFIG,
            "panel": panel,
        }
    )
    out = OUT / binding
    out.mkdir(exist_ok=True)
    labels.save(out / "panel.json", panel)
    months, resumed = [], 0
    for anchor in (a for a in feature_rows if a.startswith("2022-")):
        path = out / f"fold-{anchor}.json"
        if path.is_file():
            checkpoint, _ = labels.member(path)
            fold = checkpoint["fold"]
            labels.verify(
                checkpoint["sha256"] == walk.stable_hash(fold) and fold["anchor"] == anchor,
                "FOLD_CHECKPOINT_MISMATCH",
            )
            resumed += 1
        else:
            fold = walk.fold(anchor, panel)
            labels.save(path, {"fold": fold, "sha256": walk.stable_hash(fold)})
        months.append(fold)
    paired = [r for r in months if r["status"] == "PAIRED"]
    result = {
        "status": "DEVELOPMENT_PAIRED" if len(paired) == 12 else "DEVELOPMENT_WITH_GAPS",
        "year": 2022,
        "training_start": next(iter(feature_rows)),
        "last_label_date": calendar[-1].isoformat(),
        "input_sha256": inputs,
        "security_review_sha256": walk.stable_hash(security),
        "market_pages": bindings,
        "identity_pass": sorted(s for s in cases if not reviews[s]["issues"]),
        "events": {"cash_exits": CASH_EXITS, "splits": SPLITS, "amd_acquisition": AMD_SOURCE},
        "model": walk.CONFIG,
        "feature_and_label_coverage": scope,
        "folds": months,
        "paired_2022_months": len(paired),
        "reused_fold_checkpoints": resumed,
        "mean_paired_net": {
            k: sum(f[k]["net"] for f in paired) / len(paired) if paired else None
            for k in ("model", "baseline")
        },
        "champion_f": champion_check(),
    }
    path = out / "result.json"
    labels.save(path, result)
    print(
        json.dumps(
            {
                key: result[key]
                for key in (
                    "status",
                    "paired_2022_months",
                    "mean_paired_net",
                    "reused_fold_checkpoints",
                    "champion_f",
                )
            }
            | {"result": str(path)}
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--offline", action="store_true", help="use only previously archived inputs"
    )
    args = parser.parse_args()
    with stage_lock(OUT / ".historical-2022.lock"):
        features, cases, calendar, source = feature_inputs()
        security = identity_evidence(cases, calendar, not args.offline)
        admitted = {
            symbol: case
            for symbol, case in cases.items()
            if not security["cases"][symbol]["issues"]
        }
        evaluate(
            cases,
            features,
            calendar,
            security,
            quote_bundle(admitted, calendar, not args.offline, action_cases=cases),
            source,
        )


if __name__ == "__main__":
    main()
