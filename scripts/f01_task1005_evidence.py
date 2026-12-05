"""Select and verify a single historical issuer-shares valuation window."""

import json
from datetime import date, timedelta
from pathlib import Path

import f01_task1003_evidence as market_sources
import f01_task1003_market as market_checks
import f01_task1004_shares as shares
import f01_task1004_sources as bindings
import run_f01_task1003 as market_audit
import run_f01_task1004 as shares_audit
from f01_task100_sources import GATES, require, stamp

from trading_system.data.market_sessions import (
    daily_warmup_start,
    regular_session_bounds,
    trading_sessions_between,
)

DEI_RULE = "F01_TASK1004_DEI_SINGLE_CLASS_ORIGINAL_V1"
ADMISSION_BLOCKER = "NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION"


def audit_manifest(path, digest, contract):
    record = bindings.json_bound(path, digest)
    require(
        record["contract"] == contract and all(record[k] is False for k in GATES),
        "PILOT_AUDIT_CONTRACT_OR_GATES_INVALID",
    )
    return record


def rows(path, manifest, name):
    return list(bindings.csv_bound(path.with_name(name), manifest["files"][name]))


def window(signal, req):
    regular_session_bounds(signal)
    after = trading_sessions_between(signal + timedelta(days=1), signal + timedelta(days=40))
    end = after[req["post_signal_execution_sessions"] - 1]
    require(
        (signal <= req["development_cutoff"]) == (end <= req["development_cutoff"]),
        "PILOT_WINDOW_CROSSES_FROZEN_DEVELOPMENT_CUTOFF",
    )
    start = daily_warmup_start(signal, req["bundle_prior_sessions"])
    return start, after[0], end


def market_census(path, manifest, symbols):
    """Use only the exact archived market census member to count technical overlap."""
    inventory = {symbol: {"sip": set(), "legacy": set()} for symbol in symbols}
    matches = [
        (Path(name), sha)
        for name, sha in manifest["binding"]["inputs"].items()
        if Path(name).name == "market_coverage.csv"
    ]
    require(len(matches) == 1, "PILOT_SESSION_CENSUS_NOT_BOUND")
    member, digest = matches[0]
    evidence = market_sources.Evidence()
    for row in evidence.records(member, digest):
        symbol = row["symbol"]
        if symbol not in symbols or row["research_usable"] != "True":
            continue
        variant = tuple(row[k] for k in ("provider", "feed", "adjustment", "granularity"))
        day = date.fromisoformat(row["session"])
        if variant == market_sources.SIP:
            inventory[symbol]["sip"].add(day)
        elif row["source"] in {"legacy", "u0_snapshot"}:
            inventory[symbol]["legacy"].add(day)
    probes = rows(path, manifest, "market_session_coverage.csv")
    for row in probes:
        if (
            row["source"] == "probe"
            and row["symbol"] in symbols
            and tuple(row[k] for k in ("provider", "feed", "adjustment", "timeframe"))
            == market_sources.SIP
        ):
            days = trading_sessions_between(
                date.fromisoformat(row["start"]), date.fromisoformat(row["end"])
            )
            if len(days) == int(row["sessions"]):
                inventory[row["symbol"]]["sip"].update(days)
    return inventory


def split_reviews(action_rows, symbol, start, end):
    result = []
    for row in action_rows:
        if row["symbol"] != symbol:
            continue
        observed = json.loads(row["observation"])
        query = observed.get("probe", {}).get("query", {})
        if query.get("types") != "forward_split" and "execution_date.gte" not in query:
            continue
        first = date.fromisoformat(query.get("start") or query["execution_date.gte"])
        last = date.fromisoformat(query.get("end") or query["execution_date.lte"])
        if first <= end and last >= start:
            result.append(
                {
                    "from": first,
                    "through": last,
                    "status": row["status"],
                    "provider": observed["probe"]["origin"],
                    "sha256": observed["body_sha256"],
                }
            )
    return result


def select_candidates(shares_path, share_doc, market_path, market_doc, req):
    require(
        share_doc["status"] == "COMPLETE_RESEARCH_AUDIT"
        and share_doc["binding"]["recheck_archived_shards"],
        "PILOT_REQUIRES_COMPLETED_ORIGINAL_SHARES_AUDIT",
    )
    name = "coverage_improvement_scenarios.json"
    scenario = bindings.json_bound(shares_path.with_name(name), share_doc["files"][name])[
        "hypothetical"
    ][DEI_RULE]
    require(scenario["status"] == "HYPOTHETICAL_NOT_ACTIVATED", "PILOT_DEI_RULE_MUST_BE_INACTIVE")
    ciks = set(scenario["candidate_issuers"])
    registered = {
        row["filing"]: row
        for row in rows(shares_path, share_doc, "issuer_share_class_matrix.csv")
        if row["cik"] in ciks
        and row["shard_rechecked"] == "True"
        and row["status"]
        in {"ONE_REGISTERED_COMMON_TITLE_ONLY", "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"}
    }
    comparisons = {
        row["filing"]: row for row in rows(shares_path, share_doc, "dei_gaap_date_comparison.csv")
    }
    timings = {
        row["observation_id"]: row
        for row in rows(shares_path, share_doc, "shares_pit_coverage.csv")
    }
    candidates = []
    rejected = []
    for row in rows(shares_path, share_doc, "shares_raw_inventory.csv"):
        if row["cik"] not in ciks or row["category"] != "DEI_ENTITY_OUTSTANDING":
            continue
        time = timings[row["observation_id"]]
        pair = comparisons[row["filing"]]
        reasons = set(json.loads(row["reasons"]))
        if not (
            row["filing"] in registered
            and row["original_status"] == "BOUND"
            and row["period_kind"] == "INSTANT"
            and row["unit"] == "shares"
            and row["instant_or_period_end"] in json.loads(pair["dei_measurement_dates"])
            and not json.loads(pair["conflicting_dates"])
            and time["pit_status"] == "DIAGNOSTIC_FIRST_ORIGINAL_ONLY"
            and time["first_xnys_close_session"]
            and not json.loads(row["dimensions"])
            and not reasons.intersection({"NOT_POSITIVE_WHOLE_SHARES", "COMPARATIVE_PERIOD_ONLY"})
        ):
            rejected.append(
                {
                    "filing": row["filing"],
                    "observation_id": row["observation_id"],
                    "reasons": sorted(reasons | {"STRUCTURAL_DEI_PREREQUISITES_UNPROVEN"}),
                }
            )
            continue
        signal = date.fromisoformat(time["first_xnys_close_session"])
        close = regular_session_bounds(signal)[1]
        require(
            stamp(time["available_from"]) <= close
            and (not time["visible_until"] or close < stamp(time["visible_until"])),
            "PILOT_DIAGNOSTIC_INTERVAL_NOT_VISIBLE_AT_CLOSE",
        )
        start, entry, end = window(signal, req)
        candidates.append(
            {
                "filing": row["filing"],
                "cik": row["cik"],
                "symbol": row["issuer"],
                "observation_id": row["observation_id"],
                "concept": row["concept"],
                "shares_diagnostic": row["original_value"],
                "security_id": None,
                "common_titles": json.loads(registered[row["filing"]]["common_titles"]),
                "original_document": row["original_document"],
                "original_sha256": row["original_sha256"],
                "shard_sha256": row["shard_sha256"],
                "measurement": row["instant_or_period_end"],
                "gaap_dates": json.loads(pair["gaap_measurement_dates"]),
                "acceptance": row["acceptance_utc"],
                "filed": row["filed"],
                "visible_until": time["visible_until"],
                "warmup_start": start,
                "valuation": signal,
                "valuation_close_utc": close.isoformat(),
                "next_open": entry,
                "execution_end": end,
            }
        )
    require(
        len(candidates) <= 2 and len({c["cik"] for c in candidates}) == len(candidates),
        "PILOT_MAX_TWO_DISTINCT_ISSUERS_OR_UNRESOLVED_COMPETITION",
    )
    inventory = market_census(market_path, market_doc, {"SPY", *(c["symbol"] for c in candidates)})
    actions = rows(market_path, market_doc, "corporate_actions_review.csv")
    epochs = rows(market_path, market_doc, "historical_security_epochs.csv")
    for candidate in candidates:
        symbol = candidate["symbol"]
        begin, end = candidate["warmup_start"], candidate["execution_end"]
        sessions = set(trading_sessions_between(begin, end))
        candidate["expected_sessions_per_symbol"] = len(sessions)
        candidate["split_probe_evidence"] = split_reviews(actions, symbol, begin, end)
        candidate["dated_security_witnesses_in_window"] = [
            item
            for item in epochs
            if item["symbol"] == symbol
            and item["status"] == "DATED_WITNESS_ONLY"
            and begin.isoformat() <= item["from"] <= end.isoformat()
        ]
        candidate["technical_overlap"] = {
            ticker: {key: len(days & sessions) for key, days in inventory[ticker].items()}
            for ticker in (symbol, "SPY")
        }
    candidates.sort(
        key=lambda c: (
            bool(c["split_probe_evidence"]),
            -sum(counts["sip"] for counts in c["technical_overlap"].values()),
            -len(c["dated_security_witnesses_in_window"]),
            c["cik"],
        )
    )
    return candidates, rejected, inventory


def reviewed_market(candidate, req, evidence, pack_path, pack_sha, review_path, review_sha):
    pack = market_sources.Pack(evidence, pack_path, pack_sha, review_path, review_sha)
    document = pack.manifest
    require(
        document["requested_start"] == candidate["valuation"].isoformat()
        and document["requested_end"] == candidate["execution_end"].isoformat()
        and sorted(document["symbols"]) == sorted([candidate["symbol"], "SPY"]),
        "PILOT_MARKET_PACKAGE_MUST_MATCH_EXACT_WINDOW_AND_SYMBOLS",
    )
    return market_checks.pilot(pack, {candidate["symbol"]: candidate["cik"]}, req)


def review_shares(candidate, req, share_doc, market_path, market_sha, class_path, class_sha):
    bound = share_doc["binding"]["snapshot"]
    snapshot = bindings.Snapshot(Path(bound["path"]), bound["sha256"])
    require(
        snapshot.files[bindings.expansion.DATABASE] == bound["sqlite_sha256"],
        "PILOT_SNAPSHOT_SQLITE_BINDING_CHANGED",
    )
    proofs = bindings.class_evidence(class_path, class_sha, snapshot.sha)
    witness = proofs.get(candidate["filing"])
    with snapshot.database() as db:
        issuers = dict(db.execute("SELECT cik,min(issuer) FROM filing GROUP BY cik"))
        horizon = date.fromisoformat(snapshot.manifest["binding"]["end"])
        market = bindings.Market(
            market_path, market_sha, issuers, horizon, req["bundle_prior_sessions"]
        )
        if market.status == "MARKET_SECURITY_READY":
            require(
                set(market.securities) == {candidate["cik"]}
                and market.securities[candidate["cik"]].company.symbol == candidate["symbol"]
                and market.start == candidate["valuation"]
                and market.end == candidate["execution_end"],
                "PILOT_PUBLISHED_MARKET_WINDOW_MISMATCH",
            )
            sessions = set(
                trading_sessions_between(candidate["warmup_start"], candidate["execution_end"])
            )
            require(
                set(market.bars) == {candidate["symbol"], "SPY"}
                and all(set(bars) == sessions for bars in market.bars.values()),
                "PILOT_PUBLISHED_MARKET_HAS_SESSION_GAPS",
            )
        filing = db.execute("SELECT * FROM filing WHERE id=?", (candidate["filing"],)).fetchone()
        require(filing is not None, "PILOT_SEALED_FILING_MISSING")
        report = shares_audit.describe_filing(db, filing, market, witness, horizon)
        (audited,) = (
            r for r in report["raw"] if r.get("observation_id") == candidate["observation_id"]
        )
        (timing,) = (r for r in report["pit"] if r["observation_id"] == candidate["observation_id"])
        (result,) = (
            r for r in report["market"] if r.get("observation_id") == candidate["observation_id"]
        )
        require(
            audited["original_sha256"] == candidate["original_sha256"]
            and audited["shard_sha256"] == candidate["shard_sha256"]
            and audited["instant_or_period_end"] == candidate["measurement"]
            and timing["first_xnys_close_session"] == candidate["valuation"],
            "PILOT_ORIGINAL_OBSERVATION_OR_SESSION_CHANGED",
        )
        if (
            result["blockers"] == [ADMISSION_BLOCKER]
            and timing["pit_status"] == "DIAGNOSTIC_FIRST_ORIGINAL_ONLY"
        ):
            # Task 10.0.4 checks cross-filing conflicts on its already-admitted path.
            meta, inputs = json.loads(filing["metadata"]), json.loads(filing["binding"])
            raw, _, _ = shares.share_rows(db, meta, inputs, True)
            (observation,) = (row for row in raw if row["id"] == candidate["observation_id"])
            if shares.competing_value(db, meta, observation, candidate["valuation"]):
                result["blockers"].append("COMPETING_HISTORICALLY_VISIBLE_SHARE_VERSION")
            else:
                result["proposal_ready"] = True
        return result, report["class"], market


def provider_sections(candidate, local):
    days = trading_sessions_between(candidate["warmup_start"], candidate["execution_end"])
    sections = []
    for symbol in ("SPY", candidate["symbol"]):
        missing = [d for d in days if d not in local.get(symbol, ())]
        while missing:
            start = missing[0]
            end = start
            for day in missing[1:]:
                if day > start + timedelta(days=363) or day != days[days.index(end) + 1]:
                    break
                end = day
            spec = market_audit.provider_plan([symbol], start, end)
            sections.append(
                {
                    "symbol": symbol,
                    "start": start,
                    "end": end,
                    "sessions": len(trading_sessions_between(start, end)),
                    "asof": candidate["execution_end"],
                    "request_variant": {
                        key: spec[key] for key in ("provider", "feed", "adjustment", "timeframe")
                    },
                }
            )
            missing = [d for d in missing if d > end]
    return sections
