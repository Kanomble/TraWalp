#!/usr/bin/env python3
"""Reconstruct Champion F's historical SIC peer census from SEC filing records."""

import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import f01_bt05_market as target_market
import f01_bt05_shares as share_witnesses
import f01_research_ready_features as feature_source
import pandas as pd
import requests
import run_f01_historical_2022 as historical
from f01_readiness_inventory import read_database
from f01_task1001_export import Published

from trading_system.config import load_settings, load_strategy_config
from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.data.sec_client import SecClient, SecResourceNotFound
from trading_system.data.sec_sync_persistence import stage_lock
from trading_system.fundamentals.peers import assign_peer_groups
from trading_system.fundamentals.quality import accounting_state_as_of
from trading_system.strategy.screener import is_financial_or_reit, is_reit

OUT = historical.sec.ARTIFACTS / "f01-bt05-sic-2022-v1"
SEC_ROOT = "https://www.sec.gov/files/dera/data/financial-statement-data-sets"
QUARTERS = ("2021q3", "2021q4", "2022q1", "2022q2", "2022q3", "2022q4", "2023q1")
FORMS = {"10-K", "10-Q", "20-F", "40-F"}
NY = ZoneInfo("America/New_York")
AS_OF = date(2026, 12, 8)
FIRST, LAST = date(2022, 1, 3), date(2022, 12, 30)
ADVANCED_2022 = (
    historical.OUT / "61988504b4202e4c17019b0fd7139a9b390ab8b808d6e5e641545df82ae377b2/result.json"
)
ADVANCED_2024 = historical.sec.OUT / (
    "walk-forward/155148e9972be4a1b11dd77afde091cd8f4b728ce8b7dd3da52c14917b9c3e25/result.json"
)
save, member, sha, verify = (
    historical.labels.save,
    historical.labels.member,
    historical.labels.sha,
    historical.labels.verify,
)


def load_sub(client, quarter):
    dest, receipt = OUT / f"{quarter}-sub.txt", OUT / f"{quarter}-source.json"
    url = f"{SEC_ROOT}/{quarter}.zip"
    if not receipt.exists():
        verify(not dest.exists(), f"UNCERTIFIED_SUB_CACHE: {quarter}")
        verify(client is not None, f"SUB_CACHE_REQUIRED: {quarter}")
        with client._get(url, resource_type="bt05_sec_financial_statements") as response:
            data = response.content
        verify(20_000_000 < len(data) < 160_000_000, f"UNEXPECTED_ZIP_SIZE: {quarter}")
        with ZipFile(io.BytesIO(data)) as archive:
            meta = archive.getinfo("sub.txt")
            verify(meta.file_size <= 16_000_000, "SUB_FILE_TOO_LARGE")
            raw = archive.read(meta)
        binding = {
            "url": url,
            "zip_bytes": len(data),
            "zip_sha256": sha(data),
            "sub_sha256": sha(raw),
        }
        with dest.open("xb") as file:
            file.write(raw)
        save(receipt, binding)
    raw = dest.read_bytes()
    binding, _ = member(receipt)
    verify(binding["url"] == url and binding["sub_sha256"] == sha(raw), "SUB_BINDING_CHANGED")
    return raw, binding


def parse_sub(raw, quarter):
    lines = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), delimiter="\t")
    verify(
        {"adsh", "cik", "name", "sic", "form", "filed", "accepted"} <= set(lines.fieldnames),
        "SEC_SUB_SCHEMA_CHANGED",
    )
    for row in lines:
        if row["form"] not in FORMS or not row["sic"] or not row["accepted"]:
            continue
        yield {
            "cik": row["cik"].zfill(10),
            "name": row["name"],
            "sic": row["sic"].zfill(4),
            "form": row["form"],
            "accession": row["adsh"],
            "filed": datetime.strptime(row["filed"], "%Y%m%d").date().isoformat(),
            "accepted_sec_local": row["accepted"],
            "source_quarter": quarter,
        }


def sources(fetch):
    OUT.mkdir(exist_ok=True)
    client = (
        SecClient(
            load_settings().sec_user_agent,
            request_interval_seconds=0.75,
            max_retries=1,
            timeout_seconds=90,
        )
        if fetch
        else None
    )
    records, bindings = defaultdict(list), {}
    seen = set()
    for quarter in QUARTERS:
        raw, bindings[quarter] = load_sub(client, quarter)
        for item in parse_sub(raw, quarter):
            key = (item["cik"], item["accession"])
            if key not in seen:
                seen.add(key)
                records[item["cik"]].append(item)
    return records, bindings


def accepted(row):
    # SUB timestamps are rounded to the minute. A one-minute upper bound
    # prevents a filing rounded to the decision close from entering early.
    return datetime.fromisoformat(row["accepted_sec_local"]).replace(tzinfo=NY) + timedelta(
        minutes=1
    )


def witness_lookup(rows):
    timeline = sorted((accepted(r), r["accession"], r) for r in rows)
    return [t[0] for t in timeline], [t[2] for t in timeline]


def known_sic(series, cutoff):
    times, rows = series
    i = bisect_right(times, cutoff) - 1
    if i < 0 or cutoff - times[i] > timedelta(days=185):
        return None
    # Differing same-timestamp witnesses are unresolved rather than ordered by accession.
    peers = {
        rows[j]["sic"]
        for j in range(bisect_right(times, times[i] - timedelta(microseconds=1)), i + 1)
    }
    return rows[i] if len(peers) == 1 else None


def supplemental_covers(catalog, baseline, client):
    results = {}
    package = historical.sec.BULK / "submissions.zip"
    manifest, manifest_sha = member(historical.sec.BULK / "f01_sec_bulk_source_manifest.json")
    with package.open("rb") as stream:
        zip_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    verify(
        manifest_sha == historical.sec.BULK_SHA
        and zip_sha == manifest["archives"]["submissions"]["sha256"],
        "SUBMISSIONS_ZIP_MISMATCH",
    )
    with ZipFile(package) as archive:
        for cik, symbol in catalog.items():
            if cik in baseline:
                continue
            all_rows, _ = historical.all_filings(archive, cik)
            periodic = sorted(
                (r for r in all_rows if r[3] in FORMS and r[2] <= "2023-05-01"),
                key=lambda r: r[6],
            )
            previous = [r for r in periodic if r[2] < "2022-01-03"][-1:]
            within = [r for r in periodic if "2022-01-03" <= r[2] <= "2022-12-30"]
            following = [r for r in periodic if r[2] > "2022-12-30"][:1]
            collected = []
            for filing in previous + within + following:
                try:
                    cover = historical.sec.archive_cover(client, cik, filing, cache_root=OUT)
                except (
                    ValueError,
                    KeyError,
                    OSError,
                    requests.RequestException,
                    SecResourceNotFound,
                ):
                    collected.append(
                        {"filing": filing[0], "acceptance": filing[6], "error": "COVER_UNAVAILABLE"}
                    )
                    continue
                collected.append(cover)
            results[cik] = {"catalog_symbol": symbol, "covers": collected}
    return results


def listing_at(cik, day, close, baseline, supplemental):
    if cik in baseline:
        case = baseline[cik]
        if case["issues"]:
            return "IDENTITY_OPEN", None
        if not case["first"] <= day.isoformat() <= case["last"]:
            return "OUTSIDE_KNOWN_LISTING", None
        return "BOUNDED_RESEARCH_IDENTITY", case["request_symbol"]
    # Filing covers are dated class observations for screening. The full
    # interval and adjustments still need review before market admission.
    rows = supplemental[cik]["covers"]
    prior = [row for row in rows if datetime.fromisoformat(row["acceptance"]) <= close]
    if not prior:
        return "IDENTITY_OPEN", None
    use_symbol = supplemental[cik]["catalog_symbol"]
    if cik == "0001823466" and day >= date(2022, 8, 1):
        use_symbol = "NOTE"
    latest = prior[-1]
    common = [
        row
        for row in latest.get("classes", [])
        if row["symbol"] == use_symbol and re.search(r"\b(common|ordinary)\b", row["title"], re.I)
    ]
    if common and close - datetime.fromisoformat(latest["acceptance"]) <= timedelta(days=185):
        return "SEC_COVER_CLASS_OBSERVED", use_symbol
    return "IDENTITY_OPEN", None


def quality_inputs(book, cik, day):
    selection = book.select(cik, day)
    state = accounting_state_as_of([row.fact for row in selection.rows], day)
    current, balance = state.current, state.balance
    return {
        "positive_ocf": current.operating_cash_flow is not None and current.operating_cash_flow > 0,
        "positive_eps": current.eps_diluted is not None and current.eps_diluted > 0,
        "positive_ebitda_or_ebit": any(
            v is not None and v > 0 for v in (current.ebitda, current.ebit)
        ),
        "cash_and_debt": balance.cash is not None and balance.total_debt is not None,
        "free_cash_flow": current.free_cash_flow is not None,
        "issuer_shares": balance.shares_outstanding is not None and balance.shares_outstanding > 0,
    }


def census(records, catalog, baseline, supplement, books, config):
    timeline = {cik: witness_lookup(records.get(cik, [])) for cik in catalog}
    days, per_day = trading_sessions_between(FIRST, LAST), []
    peaks = {}
    for day in days:
        close = regular_session_bounds(day)[1]
        candidates, unknown = [], []
        for cik, hint in catalog.items():
            point = known_sic(timeline[cik], close)
            state, symbol = listing_at(cik, day, close, baseline, supplement)
            if state == "OUTSIDE_KNOWN_LISTING":
                continue
            if point and (
                (config.universe.exclude_reits and is_reit(point["sic"]))
                or (config.universe.exclude_financials and is_financial_or_reit(point["sic"]))
            ):
                continue
            if point is None or symbol is None:
                unknown.append(
                    {
                        "cik": cik,
                        "catalog_symbol": hint,
                        "sic": point["sic"] if point else None,
                        "state": state if symbol is None else "SIC_OPEN",
                    }
                )
                continue
            candidates.append(
                {"cik": cik, "symbol": symbol, "sic": point["sic"], "witness": point["accession"]}
            )
        actual = assign_peer_groups(
            pd.DataFrame(candidates, columns=["sic", "cik", "symbol", "witness"]),
            config.peers.min_peer_count,
        )
        prefix_groups = defaultdict(list)
        for row in actual.to_dict("records"):
            for width in (2, 3, 4):
                group = f"sic{width}:{row['sic'][:width]}"
                prefix_groups[group].append(row)
        features = {
            mode: {c["cik"]: quality_inputs(book, c["cik"], day) for c in candidates}
            for mode, book in books.items()
        }
        groups = {}
        for group, rows in prefix_groups.items():
            ciks = [r["cik"] for r in rows]
            size = len(ciks)
            assigned = [r["cik"] for r in rows if r["peer_group"] == group]
            group_row = {
                "observed_count": size,
                "upper_bound_if_unresolved_eligible": size
                + sum(
                    r["sic"] is None or r["sic"].startswith(group.split(":")[1]) for r in unknown
                ),
                "members": ciks,
                "assigned_by_existing_logic": assigned,
                "quality": {
                    mode: {
                        key: sum(features[mode][c][key] for c in ciks)
                        for key in next(iter(features[mode].values()))
                    }
                    for mode in books
                },
                "fully_valued": 0,  # The census has no admitted market join.
            }
            groups[group] = group_row
            if size > peaks.get(group, {}).get("observed_count", 0):
                peaks[group] = group_row | {"peak_date": day.isoformat()}
        per_day.append(
            {
                "day": day.isoformat(),
                "candidates": candidates,
                "unresolved": unknown,
                "groups": groups,
            }
        )
    for group, peak in peaks.items():
        longest = active = 0
        for row in per_day:
            if (
                len(row["groups"].get(group, {}).get("assigned_by_existing_logic", []))
                >= config.peers.min_peer_count
            ):
                active += 1
                longest = max(longest, active)
            else:
                active = 0
        peak["longest_sufficient_assigned_run"] = longest
    return per_day, peaks


def targeted_shares(source, date_, ciks):
    _, close = regular_session_bounds(date.fromisoformat(date_))
    binding = source.binding["task1001"]
    result = defaultdict(list)
    if not ciks:
        return {}
    with read_database(Path(binding["database"]), {}, binding["db_sha256"]) as db:
        rows = db.execute(
            "SELECT o.filing, o.id, o.status, o.evidence, f.metadata "
            "FROM observation o JOIN filing f ON f.id=o.filing "
            "WHERE o.metric='shares_outstanding' AND json_extract(o.evidence,'$.taxonomy')='dei' "
            "AND json_extract(o.evidence,'$.tag')='EntityCommonStockSharesOutstanding' "
            f"AND f.cik IN ({','.join('?' for _ in ciks)}) "
            "AND json_extract(f.metadata,'$.filed') BETWEEN '2021-01-01' AND ?",
            (*ciks, date_),
        )
        for filing, oid, status, raw, metadata in rows:
            data, filing_meta = json.loads(raw), json.loads(metadata)
            end, published = data.get("period_end"), filing_meta.get("acceptance_utc")
            if not isinstance(end, str) or not published:
                continue
            known = datetime.fromisoformat(published)
            if not (known <= close and end <= date_ and filing_meta.get("filed") <= date_):
                continue
            result[filing.split("/")[0]].append(
                {
                    "filing": filing,
                    "observation_id": oid,
                    "published": published,
                    "measurement": end,
                    "tag": data.get("tag"),
                    "status": status,
                    "reason": data.get("reason"),
                    "source": data.get("source"),
                }
            )
    return {
        cik: sorted(result[cik], key=lambda v: (v["measurement"], v["published"]), reverse=True)[
            :12
        ]
        for cik in ciks
    }


def decision_and_intake(peaks, per_day, records, catalog, source, floor):
    if not peaks:
        return {"decision": "HISTORICAL_SIC_EVIDENCE_INCOMPLETE"}
    # Prefer the exact group with longest verified simultaneous assignment. If
    # no group meets the threshold, rank by observed prefix membership.
    ordered = sorted(
        peaks,
        key=lambda k: (
            -peaks[k]["longest_sufficient_assigned_run"],
            -peaks[k]["observed_count"],
            k,
        ),
    )
    key = ordered[0]
    with_width = next(
        (name for name in ordered if peaks[name]["longest_sufficient_assigned_run"]), None
    )
    if with_width:
        key = with_width
    peak = peaks[key]
    observed = peak["observed_count"]
    longest = peak["longest_sufficient_assigned_run"]
    if longest:
        state = "TARGET_GROUP_FOR_ISSUER_SHARES_AND_MARKET_QUALIFICATION"
        window = next(
            r
            for r in per_day
            if len(r["groups"].get(key, {}).get("assigned_by_existing_logic", [])) >= floor
        )
        ciks = window["groups"][key]["assigned_by_existing_logic"]
    else:
        bound = max(
            (
                g["upper_bound_if_unresolved_eligible"]
                for d in per_day
                for g in d["groups"].values()
            ),
            default=0,
        )
        state = (
            "HISTORICAL_SIC_EVIDENCE_INCOMPLETE" if bound >= floor else "EXPAND_RESEARCH_UNIVERSE"
        )
        window = next(r for r in per_day if r["day"] == peak["peak_date"])
        ciks = peak["members"]
    cutoff = regular_session_bounds(date.fromisoformat(window["day"]))[1]
    prefix = key.split(":")[1]
    outside = []
    for cik, observations in records.items():
        if cik in catalog:
            continue
        point = known_sic(witness_lookup(observations), cutoff)
        if point and point["sic"].startswith(prefix):
            filings_2022 = sum(v["filed"].startswith("2022-") for v in observations)
            outside.append(
                point
                | {
                    "periodic_filings_2022": filings_2022,
                    "reason": "SAME_HISTORICAL_SIC_REVIEW_CLASS_MARKET_AND_SHARES",
                }
            )
    outside.sort(key=lambda r: (-r["periodic_filings_2022"], r["name"], r["cik"]))
    queue = targeted_shares(source, window["day"], ciks)
    return {
        "decision": state,
        "group": key,
        "minimum_peers": floor,
        "first_target_date": window["day"],
        "target_ciks": ciks,
        "known_listed_peak": observed,
        "missing_to_threshold": max(0, floor - observed),
        "longest_assigned_run": longest,
        "assigned_counts_at_target": window["groups"][key]["quality"],
        "prospective_issuer_shares": queue,
        "expansion_shortlist": outside[:12],
        "shortlist_scope": "HISTORICAL_SIC_ONLY_LISTING_AND_CLASS_REQUIRE_INDEPENDENT_REVIEW",
    }


def qualify_target(outcome, days, source, listing, fetch):
    if outcome["decision"] != "TARGET_GROUP_FOR_ISSUER_SHARES_AND_MARKET_QUALIFICATION":
        return None
    ciks = set(outcome["target_ciks"])
    group = outcome["group"]
    window = []
    for day in days:
        if day["day"] < outcome["first_target_date"]:
            continue
        if set(day["groups"].get(group, {}).get("assigned_by_existing_logic", [])) != ciks:
            break
        window.append(day)
    symbols = [row["symbol"] for row in window[0]["candidates"] if row["cik"] in ciks]
    cover = share_witnesses.witnesses(outcome["prospective_issuer_shares"], listing)
    cover_path = OUT / "target-share-cover-witnesses.json"
    save(cover_path, {"cases": cover, "status": "RESEARCH_REVIEW_ONLY"})
    pricing = target_market.collect(
        OUT, symbols, window[0]["day"], window[-1]["day"], ADVANCED_2022, fetch_enabled=fetch
    )
    args = [
        sys.executable,
        "-B",
        str(Path(__file__).with_name("run_f01_task1004.py")),
        "--manifest",
        str(feature_source.SNAPSHOT),
        "--sha256",
        source.binding["task1001"]["sha256"],
    ]
    for rows in outcome["prospective_issuer_shares"].values():
        if rows:
            args.extend(["--filing", rows[0]["filing"]])
    verify(len(args) > 7, "TARGET_ISSUER_SHARE_ORIGINALS_REQUIRED")
    process = subprocess.run(args, capture_output=True, text=True, check=False)
    review = json.loads(process.stdout)
    verify(
        process.returncode == 0 and review["status"] == "COMPLETE_RESEARCH_AUDIT",
        "TARGET_ISSUER_SHARE_AUDIT_FAILED",
    )
    path = Path(review["directory"]) / "manifest.json"
    _, review_sha = member(path)
    return {
        "symbols": symbols,
        "first_decision": window[0]["day"],
        "last_decision": window[-1]["day"],
        "decision_sessions": len(window),
        "issuer_shares_audit": {"manifest": str(path), "sha256": review_sha},
        "issuer_shares_cover_witnesses": {
            "path": str(cover_path),
            "sha256": sha(cover_path.read_bytes()),
            "filings_with_cover_facts": sum(
                row["status"] == "DATED_DEI_COVER_WITNESS" for row in cover.values()
            ),
        },
        "raw_sip_coverage": {
            "report": str(OUT / "target-market-coverage.json"),
            "sessions": pricing["sessions"],
            "acquired_pages": len(pricing["acquired_pages"]),
            "gaps": {s: len(row["missing_sessions"]) for s, row in pricing["coverage"].items()},
        },
        "champion_f_status": "NOT_EXECUTED",
    }


def supplemental_advanced():
    # Reuse the reviewed later panel and earlier observations from the same
    # share classes. The 2023 training interval remains unobserved.
    old_securities, old_sha = member(historical.OUT / "security_review.json")
    new_securities, new_sha = member(ADVANCED_2024.parent.parent / "security_review.json")
    matching = {
        symbol
        for symbol, row in new_securities["cases"].items()
        if symbol in old_securities["cases"]
        and not row["issues"]
        and not old_securities["cases"][symbol]["issues"]
        and all(old_securities["cases"][symbol][k] == row[k] for k in ("cik", "cusip"))
    }
    earlier, earlier_sha = member(ADVANCED_2022.parent / "panel.json")
    later, later_sha = member(ADVANCED_2024.parent / "panel.json")
    later_result, _ = member(ADVANCED_2024)
    verify(
        earlier_sha == "fd63e6c0d00a0838568ff29cd05a5bc1b61da4543e186bb34496b13a771161a8"
        and historical.walk.stable_hash(later) == later_result["inputs"]["panel_sha256"]
        and not set(earlier).intersection(later),
        "ADVANCED_PANEL_BINDING_CHANGED",
    )
    training = {
        day: {symbol: row for symbol, row in group.items() if symbol in matching}
        for day, group in earlier.items()
    }
    panel = training | later
    report = {
        "status": "ADDITIONAL_HISTORICAL_DEVELOPMENT_REPLAY",
        "scope": "BT_03_1_COHORT_WITH_MATCHED_2021_2022_TRAINING_AND_LATER_MATURE_LABELS",
        "missing_training_year": 2023,
        "early_training_symbols": sorted(matching),
        "input_sha256": {
            "earlier_panel": earlier_sha,
            "later_panel": later_sha,
            "earlier_security": old_sha,
            "later_security": new_sha,
        },
        "comparison": historical.walk.CONFIG,
        "folds": [historical.walk.fold(day, panel) for day in sorted(later) if day <= "2026-08-12"],
    }
    path = OUT / "advanced-additional-replay.json"
    save(path, report)
    return report, {"manifest": str(path), "sha256": sha(path.read_bytes())}


def annual_reports():
    root = historical.sec.RESEARCH / "features"
    catalog, catalog_sha = member(root / "research_preflight.json")
    stages = []
    for path in (ADVANCED_2022, ADVANCED_2024):
        payload, digest = member(path)
        stages.append((payload, {"manifest": str(path), "sha256": digest}))
    extra, binding = supplemental_advanced()
    stages.append((extra, binding | {"training_variant": "MATCHED_2021_2022_PLUS_MATURE_LATER"}))
    output = {}
    for year in range(2021, 2027):
        source, digest = member(root / f"features-{year}.json")
        verify(
            source["binding"] == catalog["binding"]
            and source["rows_sha256"] == historical.walk.stable_hash(source["rows"]),
            "YEAR_FEATURE_HASH_MISMATCH",
        )
        annual = trading_sessions_between(date(year, 1, 1), date(year, 12, 31))
        month_ends = {d.month: d.isoformat() for d in annual}.values()
        confirmed = []
        for result, evidence in stages:
            matching = [
                f
                for f in result["folds"]
                if f["status"] == "PAIRED" and f["anchor"].startswith(str(year))
            ]
            if matching:
                confirmed.append(
                    evidence
                    | {
                        "months": [m["anchor"] for m in matching],
                        "net": {
                            mode: sum(f[mode]["net"] for f in matching) / len(matching)
                            for mode in ("model", "baseline")
                        },
                    }
                )
        done = {d for r in confirmed for d in r["months"]}
        attempted = {row["anchor"]: row for row in extra["folds"]}
        coverage = {}
        champion = {}
        for mode in ("strict", "expanded-research"):
            groups = {
                day: [r for r in source["rows"] if r["mode"] == mode and r["date"] == day]
                for day in month_ends
            }
            coverage[mode] = {
                day: sum(not r["advanced_missing"] for r in rows)
                for day, rows in groups.items()
                if rows
            }
            champion[mode] = {
                day: sum(r["values"]["shares_outstanding"] is not None for r in rows)
                for day, rows in groups.items()
                if rows
            }
        open_advanced = []
        for day in month_ends:
            if day in done:
                continue
            fold = attempted.get(day)
            if fold is not None:
                open_advanced.append(
                    {
                        "anchor": day,
                        "status": fold["status"],
                        "selected_outcomes_missing": {
                            k: fold.get(k, {}).get("missing_outcomes", {})
                            for k in ("model", "baseline")
                        },
                    }
                )
                continue
            if year == 2026 and day == "2026-12-31":
                reason = "SEALED_PROSPECTIVE_HOLDOUT"
            elif day > AS_OF.isoformat():
                reason = "FUTURE_SIGNAL"
            elif day not in coverage["expanded-research"]:
                reason = "UNAVAILABLE_FEATURE_PREFLIGHT_FOR_MONTH"
            elif year == 2021:
                reason = "PRE_2021_MATURE_TRAINING_AND_YEAR_REPLAY_NOT_BOUND"
            else:
                reason = "CONTIGUOUS_HISTORICAL_SECURITY_MARKET_AND_TRAINING_REPLAY_NOT_BOUND"
            open_advanced.append({"anchor": day, "status": reason})
        record = {
            "year": year,
            "feature_preflight_sha256": catalog_sha,
            "feature_year_sha256": digest,
            "xnys_sessions": len(annual),
            "first_session": annual[0].isoformat(),
            "last_session": annual[-1].isoformat(),
            "advanced": {
                "paired_count": len(done),
                "available_feature_counts": coverage,
                "paired_replays": confirmed,
                "open_months": open_advanced,
            },
            "champion_f": {
                "status": "NOT_EXECUTED",
                "monthly_qualified_shares": champion,
                "blockers": [
                    "QUALIFIED_ISSUER_SHARES_AND_MATCHED_MARKET_REQUIRED",
                    "HISTORICAL_PEER_QUALIFICATION_REQUIRED",
                ],
            },
        }
        if year == 2026:
            record["champion_f"]["development_through"] = "2026-08-12"
            record["champion_f"]["holdout_after"] = "2026-08-12"
        path = OUT / f"coverage-{year}.json"
        save(path, record)
        output[str(year)] = {
            "path": str(path),
            "advanced_paired_months": len(done),
            "champion_f": "NOT_EXECUTED",
        }
    return output


def run(fetch):
    p, pf_sha = member(historical.sec.RESEARCH / "features/research_preflight.json")
    baseline, identity_sha = member(historical.OUT / "security_review.json")
    cases = {item["cik"]: item for item in baseline["cases"].values()}
    catalog = p["issuer_catalog"]
    config = load_strategy_config(feature_source.runner.CONFIG)
    records, bindings = sources(fetch)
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
    cover = supplemental_covers(catalog, cases, client)
    save(
        OUT / "listing_review.json",
        {
            "prior_sha256": identity_sha,
            "supplemental_cover": cover,
            "events": {
                "DSAC_TO_NOTE": "https://www.sec.gov/Archives/edgar/data/1823466/000119312522210160/d349681d8k.htm"
            },
        },
    )
    verify(
        sha(feature_source.SNAPSHOT.read_bytes()) == p["binding"]["snapshot_sha256"],
        "SNAPSHOT_CHANGED",
    )
    source = Published(historical.sec.ARTIFACTS, feature_source.SNAPSHOT)
    books, _, _ = source.facts(["strict", "expanded-research"])
    days, peaks = census(records, catalog, cases, cover, books, config)
    outcome = decision_and_intake(
        peaks, days, records, catalog, source, config.peers.min_peer_count
    )
    target_evidence = qualify_target(outcome, days, source, cases | cover, fetch)
    witnesses = {cik: records.get(cik, []) for cik in catalog}
    yearly = annual_reports()
    result = {
        "sources": bindings,
        "historical_class_input_sha256": identity_sha,
        "feature_source_sha256": pf_sha,
        "periodic_witnesses": witnesses,
        "sessions": len(days),
        "days": days,
        "peaks": peaks,
        "result": outcome,
        "target_evidence": target_evidence,
        "annual_reports": yearly,
    }
    save(OUT / "sic-census.json", result)
    print(
        json.dumps(
            {
                "report": str(OUT / "sic-census.json"),
                "sessions": len(days),
                "witness_ciks": sum(bool(r) for r in witnesses.values()),
                "result": {
                    k: v
                    for k, v in outcome.items()
                    if k not in {"prospective_issuer_shares", "expansion_shortlist"}
                },
                "annual_reports": yearly,
            }
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="reuse existing SEC originals only")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    with stage_lock(OUT / ".sic.lock"):
        run(not args.offline)


if __name__ == "__main__":
    main()
