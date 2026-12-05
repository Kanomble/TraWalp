"""Diagnose SEC share counts while preserving Task 10.0.1's qualification decisions."""

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal

import f01_task100_sources as sec
import f01_task1001_export as export
import f01_task1001_rules as rules
from f01_task98_quality import ORIGINAL_FORMS
from f01_task971_coverage import concept_alias
from f01_task1004_sources import SHA, archived_shard

from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.fundamentals.metrics import (
    calculate_fundamental_metrics,
    shares_outstanding_as_of,
)
from trading_system.models.fundamentals import (
    BalanceSheetSnapshot,
    FundamentalFact,
    TTMFundamentals,
)
from trading_system.research.sec_champion_inputs import (
    EXISTING,
    EXPANDED,
    NY,
    RESEARCH,
    SecObservation,
)

METRIC = "shares_outstanding"
ADMITTED = {rules.STRICT, rules.RESEARCH}
INSTANT_CONCEPTS = {
    ("dei", "EntityCommonStockSharesOutstanding"): "DEI_ENTITY_OUTSTANDING",
    ("us-gaap", "CommonStockSharesOutstanding"): "GAAP_COMMON_OUTSTANDING",
}
NON_EQUIVALENT = {
    "WeightedAverageNumberOfSharesOutstandingBasic": "WEIGHTED_AVERAGE_BASIC",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "WEIGHTED_AVERAGE_DILUTED",
    "WeightedAverageNumberOfSharesOutstandingBasicAndDiluted": "WEIGHTED_AVERAGE_BASIC_DILUTED",
    "WeightedAverageNumberOfOrdinarySharesOutstanding": "WEIGHTED_AVERAGE_BASIC",
    "DilutedWeightedAverageNumberOfOrdinarySharesOutstanding": "WEIGHTED_AVERAGE_DILUTED",
    "CommonStockSharesIssued": "ISSUED",
    "CommonStockSharesAuthorized": "AUTHORIZED",
    "TreasuryStockShares": "TREASURY",
    "TreasuryStockCommonShares": "TREASURY",
    "PreferredStockSharesOutstanding": "PREFERRED",
    "PreferredStockSharesIssued": "PREFERRED",
    "PreferredStockSharesAuthorized": "PREFERRED",
}
CLASS_AXES = {"StatementClassOfStockAxis", "ClassesOfShareCapitalAxis"}
COMMON_TITLE = re.compile(r"\b(common (?:stock|shares?)|ordinary shares?)\b", re.I)
CLASS_TITLE = re.compile(r"\bclass\s+([a-z0-9]+)\b", re.I)
CAPITAL_EVENTS = {
    "SPLIT",
    "REVERSE_SPLIT",
    "SPIN_OFF",
    "MERGER",
    "SYMBOL_CHANGE",
    "SECURITY_CHANGE",
    "DELISTING",
}


def kind(concept):
    family, tag = concept_alias(concept)
    if category := INSTANT_CONCEPTS.get((family, tag)):
        return category
    is_ifrs = bool(concept and concept.startswith("{https://xbrl.ifrs.org/taxonomy/"))
    if (family == "us-gaap" or is_ifrs) and tag in NON_EQUIVALENT:
        return NON_EQUIVALENT[tag]
    if (
        concept
        and not concept.startswith("{http://www.xbrl.org/")
        and tag.endswith(("SharesOutstanding", "CommonStockOutstanding"))
    ):
        return "UNMAPPED_EXTENSION_REQUIRES_DEFINITION"
    return None


def source_evidence(meta, raw, docs):
    source = raw.get("source") or {}
    hashes = {sha for url, sha in docs if url == source.get("url")}
    if (
        len(hashes) > 1
        or (hashes and source.get("sha256") not in hashes)
        or (source.get("sha256") and not SHA.fullmatch(source["sha256"]))
    ):
        return "CONFLICTING_ORIGINAL_HASH"
    if not rules.raw_bound(meta, raw, docs):
        return "ORIGINAL_SOURCE_UNBOUND"
    if not rules.issuer_context(meta, raw.get("context") or {}):
        return "REPORTING_CIK_OR_CONTEXT_UNBOUND"
    return "BOUND"


def exported_observations(db, filing):
    return {
        row["id"]: dict(row) | {"item": json.loads(row["evidence"])}
        for row in db.execute(
            "SELECT o.*, v.start, v.stop, v.status AS version "
            "FROM observation o LEFT JOIN visibility v USING(filing,id) "
            "WHERE o.filing=? AND o.metric=? ORDER BY o.id",
            (filing, METRIC),
        )
    }


def from_shard(meta, raw, docs, existing):
    category = kind(raw.get("concept"))
    family, tag = concept_alias(raw.get("concept"))
    item = rules.prepare(meta, raw, docs, METRIC, family, tag)
    prior = existing.get(item["id"], {})
    status = source_evidence(meta, raw, docs)
    if prior and any(
        prior["item"][key] != item[key]
        for key in ("concept", "value", "unit", "period_start", "period_end", "source", "context")
    ):
        status = "SNAPSHOT_ARCHIVE_OBSERVATION_CONFLICT"
    arc = rules.statement_proof(METRIC, item["concept"], rules.arcs_for(raw, docs))
    return item | {
        "category": category,
        "source_status": status,
        "prior_observation": prior,
        "statement_reference": arc,
        "origin": "BOUND_ARCHIVED_SHARD",
        "raw_unit": raw.get("unit"),
        "raw_text": raw.get("raw_text"),
        "nil": raw.get("is_nil"),
        "context_id": raw.get("context_id"),
    }


def share_rows(db, meta, binding, scan):
    persisted = exported_observations(db, meta["filing"])
    raw, docs = archived_shard(meta, binding) if scan else (None, None)
    rows = {}
    counts = Counter()
    if raw is not None:
        for fact in raw:
            if not kind(fact.get("concept")):
                continue
            row = from_shard(meta, fact, docs, persisted)
            rows[row["id"]] = row
            counts[row["id"]] += 1
    for oid, row in persisted.items():
        if oid in rows:
            continue
        evidence = row["item"]
        rows[oid] = evidence | {
            "prior_observation": row,
            "category": kind(evidence["concept"]),
            "source_status": "ARCHIVE_OBSERVATION_MISSING"
            if raw is not None
            else (
                "BOUND_BY_SEALED_CLASSIFICATION"
                if evidence["original"]
                and evidence["issuer"]
                and SHA.fullmatch(evidence["source"].get("sha256", ""))
                else "ORIGINAL_SOURCE_UNBOUND"
            ),
            "statement_reference": evidence.get("proof"),
            "origin": "SEALED_SNAPSHOT_ONLY",
            "raw_unit": evidence.get("original_unit"),
        }
    for oid, row in rows.items():
        row["occurrences"] = counts.get(oid, 1)
    return list(rows.values()), raw, docs


def class_report(meta, rows, facts, docs, witness=None):
    titles = sorted(
        {
            title.strip()
            for raw in facts or ()
            if concept_alias(raw.get("concept")) == ("dei", "Security12bTitle")
            and source_evidence(meta, raw, docs) == "BOUND"
            and (title := str(raw.get("text_value") or raw.get("raw_text") or "")).strip()
            and COMMON_TITLE.search(title)
        }
    )
    class_labels = {match[1].casefold() for title in titles if (match := CLASS_TITLE.search(title))}
    members = defaultdict(set)
    for row in rows:
        if (
            row["source_status"] != "BOUND"
            or row["category"] not in INSTANT_CONCEPTS.values()
            or not row["own_period"]
        ):
            continue
        members[row["period_end"]].update(
            dim["member"]
            for dim in row["context"].get("dimensions") or ()
            if dim.get("member")
            and dim.get("axis", "").rsplit("}", 1)[-1] in CLASS_AXES
            and not dim.get("is_default")
            and "Preferred" not in dim["member"]
        )
    multiple = len(class_labels) > 1 or any(len(m) > 1 for m in members.values())
    witness = witness or {}
    if multiple or witness.get("economic_common_class_count", 0) > 1:
        status = "MULTIPLE_COMMON_CLASSES_EVIDENCED"
    elif (
        witness.get("economic_common_class_count") == 1
        and witness.get("listed_and_unlisted_classes_reviewed") is True
        and witness.get("security_id")
        and witness.get("capital_structure_sha256")
        and witness.get("valid_from")
        and witness.get("valid_through")
    ):
        status = "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"
    elif len(titles) == 1:
        status = "ONE_REGISTERED_COMMON_TITLE_ONLY"
    else:
        status = "COMMON_SHARE_CLASS_SCOPE_UNVERIFIED"
    frozen_cover = bool(
        facts is not None
        and rules.cover_proof(
            meta, facts, docs, [r for r in rows if r["category"] in INSTANT_CONCEPTS.values()]
        )
    )
    return {
        "filing": meta["filing"],
        "cik": meta["cik"],
        "issuer": meta["issuer"],
        "report_end": meta["reporting_period_end"],
        "status": status,
        "common_titles": titles,
        "dated_class_members": {day: sorted(values) for day, values in sorted(members.items())},
        "frozen_cover_gate": frozen_cover,
        "independent_source_sha256": witness.get("capital_structure_sha256"),
        "security_id": witness.get("security_id"),
    }


def comparison(rows):
    good = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if (
            row["category"] in INSTANT_CONCEPTS.values()
            and row["valid_period"]
            and row["own_period"]
            and row["source_status"] in {"BOUND", "BOUND_BY_SEALED_CLASSIFICATION"}
            and row["numeric"]
            and row["unit"] == "shares"
            and row["dimensionless"]
        ):
            good[row["taxonomy"]][row["period_end"]].add(row["value_key"])
    dei, gaap = good["dei"], good["us-gaap"]
    dates = dei.keys() & gaap.keys()
    conflicts = sorted(
        {day for day in dates if len(dei[day] | gaap[day]) > 1}
        | {day for by_day in (dei, gaap) for day, v in by_day.items() if len(v) > 1}
    )
    return {
        "dei_measurement_dates": sorted(dei),
        "gaap_measurement_dates": sorted(gaap),
        "matching_date_and_value": sorted(dates - set(conflicts)),
        "conflicting_dates": conflicts,
        "status": (
            "SAME_DATE_VALUE_CONFLICT"
            if conflicts
            else "SAME_DATE_VALUES_CORROBORATE"
            if dates
            else "DIFFERENT_MEASUREMENT_DATES"
            if dei and gaap
            else "ONLY_ONE_SOURCE_CONCEPT"
            if dei or gaap
            else "NO_COMPARABLE_SCOPE"
        ),
    }


def rejection(row, pair, classification):
    reasons = []
    if row["source_status"] not in {"BOUND", "BOUND_BY_SEALED_CLASSIFICATION"}:
        reasons.append(row["source_status"])
    if row["category"] not in INSTANT_CONCEPTS.values():
        reasons.append(row["category"])
    if not row["numeric"] or not row["unit"]:
        reasons.append("INVALID_OR_MISSING_VALUE_OR_SHARES_UNIT")
    else:
        value = Decimal(row["value"])
        if value <= 0 or value != value.to_integral_value():
            reasons.append("NOT_POSITIVE_WHOLE_SHARES")
    if row["period_kind"] != "INSTANT" or not row["valid_period"]:
        reasons.append("NOT_VALID_INSTANT")
    elif not row["own_period"]:
        reasons.append("COMPARATIVE_PERIOD_ONLY")
    if not row["dimensionless"]:
        reasons.append("DIMENSIONED_OR_AMBIGUOUS_CONTEXT")
    if not row["accepted"]:
        reasons.append("SEC_ACCEPTANCE_UNVERIFIED")
    if row["category"] == "GAAP_COMMON_OUTSTANDING" and not row["statement_reference"]:
        reasons.append("PRIMARY_BALANCE_STATEMENT_RELATION_MISSING")
    if (
        pair["status"]
        in {"DIFFERENT_MEASUREMENT_DATES", "SAME_DATE_VALUE_CONFLICT", "ONLY_ONE_SOURCE_CONCEPT"}
        and row["category"] in INSTANT_CONCEPTS.values()
    ):
        reasons.append(pair["status"])
    if row["category"] in INSTANT_CONCEPTS.values():
        if classification["status"] == "MULTIPLE_COMMON_CLASSES_EVIDENCED":
            reasons.append("MULTIPLE_COMMON_CLASSES_EVIDENCED")
        elif not classification["frozen_cover_gate"]:
            reasons.append("FROZEN_SINGLE_CLASS_COVER_GATE_UNMET")
    return reasons


def first_cutoff(meta, stamp, horizon):
    if not stamp:
        return None
    start = max(date.fromisoformat(meta["filed"]), sec.stamp(stamp).astimezone(NY).date())
    if start <= horizon:
        for day in trading_sessions_between(start, min(horizon, start + timedelta(days=12))):
            if sec.stamp(stamp) <= regular_session_bounds(day)[1]:
                return day
    return None


def pit_evidence(db, meta, row, version_group, horizon):
    if meta["form"] not in ORIGINAL_FORMS:
        return None, None, "AMENDMENT_OR_UNSUPPORTED_FORM", None
    if row["source_status"] not in {"BOUND", "BOUND_BY_SEALED_CLASSIFICATION"}:
        return None, None, "ORIGINAL_SOURCE_EVIDENCE_BLOCKED", None
    if not row["accepted"]:
        return None, None, "SEC_ACCEPTANCE_UNVERIFIED", None
    if (
        not (row["own_period"] and row["valid_period"])
        or row["category"] not in INSTANT_CONCEPTS.values()
    ):
        return None, None, "RELEVANT_ORIGINAL_INSTANT_UNVERIFIED", None
    prior = row["prior_observation"]
    if prior.get("version"):
        start, stop, status = prior["start"], prior["stop"], prior["version"]
    elif prior and row["source_status"] in {"BOUND", "BOUND_BY_SEALED_CLASSIFICATION"}:
        relatives = [
            json.loads(data)
            for (data,) in db.execute(
                "SELECT metadata FROM filing WHERE cik=? AND (version_group=? OR version_group=?)",
                (meta["cik"], version_group, f"{meta['form']}\x1f"),
            )
        ]
        revisions = [
            {"accepted": changed["accepted"], "filed": json.loads(changed["metadata"])["filed"]}
            for changed in db.execute(
                "SELECT o.accepted,f.metadata FROM observation o JOIN filing f ON f.id=o.filing "
                "WHERE o.aspect=? AND o.revision_witness=1 AND o.filing<>? AND o.value_key<>?",
                (prior["aspect"], meta["filing"], prior["value_key"]),
            )
        ]
        start, stop, version = export.version_bounds(row, meta, relatives, revisions)
        status = "DIAGNOSTIC_FIRST_ORIGINAL_ONLY" if version == "FIRST_ORIGINAL" else version
    else:
        start, stop, status = None, None, "ORIGINAL_VERSION_WITNESS_NOT_EXPORTED"
    day = first_cutoff(meta, start, horizon)
    if day is not None and stop and sec.stamp(stop) <= regular_session_bounds(day)[1]:
        day = None
    return start, stop, status, day


def action_dependencies(events, measurement, valuation, basis):
    result = []
    for event in events:
        if event["type"] not in CAPITAL_EVENTS:
            continue
        effective = date.fromisoformat(event["effective_date"])
        if event.get("ex_date") and event["type"] in {"SPLIT", "REVERSE_SPLIT", "SPIN_OFF"}:
            effective = min(effective, date.fromisoformat(event["ex_date"]))
        if measurement < effective <= valuation:
            status = "CAPITAL_EVENT_BETWEEN_SHARE_MEASUREMENT_AND_VALUATION"
        elif valuation < effective <= basis:
            status = "FUTURE_CAPITAL_EVENT_IN_PRICE_ADJUSTMENT_BASIS"
        else:
            status = "OUTSIDE_SELECTED_MEASUREMENT_AND_PRICE_BASIS"
        result.append(event | {"dependency_status": status})
    return result


def certified_class(meta, row, classification, proof, day):
    proof = proof or {}
    return (
        classification["status"] == "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"
        and row["id"] in proof.get("observation_ids", ())
        and meta["cik"] == proof["cik"]
        and proof["valid_from"] <= row["period_end"] <= day.isoformat() <= proof["valid_through"]
        and bool(proof.get("publicly_available_at"))
        and sec.stamp(proof["publicly_available_at"]) <= regular_session_bounds(day)[1]
    )


def competing_value(db, meta, row, day):
    aspects = [
        rules.fingerprint([taxonomy, tag, meta["cik"], None, row["period_end"], "shares", []])
        for taxonomy, tag in INSTANT_CONCEPTS
    ]
    return any(
        sec.stamp(acceptance) <= regular_session_bounds(day)[1]
        for (acceptance,) in db.execute(
            "SELECT accepted FROM observation WHERE aspect IN (?,?) AND revision_witness=1 "
            "AND accepted IS NOT NULL AND value_key<>?",
            (*aspects, row["value_key"]),
        )
    )


def evaluate_market(meta, row, pit, classification, proof, market, *, db=None, conflicting=False):
    """Audit the existing metric at the first possible closing valuation for this occurrence."""
    start, stop, version, day = pit
    security = market.securities.get(meta["cik"])
    if security and day and day < market.start:
        first_market_session = min(
            (
                session
                for session in market.bars.get(security.company.symbol, {})
                if market.start <= session <= market.end
            ),
            default=None,
        )
        day = first_market_session
        if day and stop and sec.stamp(stop) <= regular_session_bounds(day)[1]:
            day = None
    actions = []
    amount = price = None
    blockers = []
    if row["source_status"] != "BOUND":
        blockers.append("ARCHIVED_ORIGINAL_RECHECK_REQUIRED")
    if (
        conflicting
        or not row["numeric"]
        or not row["dimensionless"]
        or row["unit"] != "shares"
        or not row["own_period"]
        or not row["valid_period"]
        or row["period_kind"] != "INSTANT"
        or not row["accepted"]
    ):
        blockers.append("SHARES_VALUE_CONFLICT_OR_INVALID")
    if (
        version != "FIRST_ORIGINAL"
        or row["prior_observation"].get("status") not in ADMITTED
        or not day
    ):
        blockers.append("NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION")
    if not day or not certified_class(meta, row, classification, proof, day):
        blockers.append("ECONOMIC_SINGLE_CLASS_SCOPE_UNVERIFIED")
    if not security or not day:
        blockers.append("HISTORICAL_SECURITY_OR_VALUATION_SESSION_UNBOUND")
    else:
        measurement = date.fromisoformat(row["period_end"])
        if (
            not security.epoch.contains(day)
            or not security.epoch.contains(measurement)
            or (proof or {}).get("security_id") != security.epoch.stable_security_identity
        ):
            blockers.append("SHARES_SECURITY_CLASS_OR_EPOCH_MISMATCH")
        basis = market.proof[meta["cik"]]["basis"]
        price_basis = date.fromisoformat(basis["price_basis"])
        actions = action_dependencies(
            market.proof[meta["cik"]]["events"], measurement, day, price_basis
        )
        blockers.extend(
            event["dependency_status"]
            for event in actions
            if event["dependency_status"] != "OUTSIDE_SELECTED_MEASUREMENT_AND_PRICE_BASIS"
        )
        bar = market.bars.get(security.company.symbol, {}).get(day)
        if (
            not (proof or {}).get("price_basis_sha256")
            or proof.get("market_audit_sha256") != market.sha
            or proof.get("shares_basis_date") != basis["shares_basis"]
            or not market.start <= day <= market.end
            or bar is None
        ):
            blockers.append("HISTORICAL_PRICE_AND_SHARES_BASIS_UNVERIFIED")
    if not blockers and db is not None and competing_value(db, meta, row, day):
        blockers.append("COMPETING_HISTORICALLY_VISIBLE_SHARE_VERSION")
    if not blockers:
        accession = meta["filing"].split("/")[1]
        fact = FundamentalFact(
            cik=meta["cik"],
            symbol=security.company.symbol,
            metric=METRIC,
            taxonomy=row["taxonomy"],
            tag=row["tag"],
            unit="shares",
            value=Decimal(row["value"]),
            period_end=row["period_end"],
            filed=meta["filed"],
            accession_number=accession,
            form=meta["form"],
        )
        fact_row = SecObservation(
            fact,
            EXISTING if row["prior_observation"]["status"] == rules.STRICT else RESEARCH,
            "ISSUER_AGGREGATE_SHARES",
            sec.stamp(row["accepted"]),
            sec.stamp(start),
            sec.stamp(stop) if stop else None,
            row["id"],
        )
        available = sec.book([fact_row], EXPANDED).select(meta["cik"], day)
        selected = shares_outstanding_as_of([item.fact for item in available.rows], day)
        if selected is None:
            blockers.append("EXISTING_PIT_OR_SHARE_FRESHNESS_GUARD")
        else:
            price = bar.close
            amount = calculate_fundamental_metrics(
                TTMFundamentals(),
                TTMFundamentals(),
                BalanceSheetSnapshot(shares_outstanding=selected.value),
                BalanceSheetSnapshot(),
                price,
            ).market_cap
    if not market.securities:
        blockers.append("HISTORICAL_PRICE_AND_SHARES_BASIS_UNVERIFIED")
    return {
        "market_status": "RESEARCH_ONLY_INPUT_READY" if amount is not None else "BLOCKED",
        "decision_session": day,
        "close": price,
        "market_cap": amount,
        "security_id": security.epoch.stable_security_identity if security else None,
        "blockers": sorted(set(blockers)),
        "market_evidence_status": market.status,
    }, actions
