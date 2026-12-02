"""Classify original occurrences without deriving or admitting new accounting values."""

import json
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, time
from decimal import InvalidOperation
from pathlib import Path

from f01_task98_evidence import START, decimal_key, occurrence, require, task9
from f01_task971_coverage import ALIASES, METRICS, concept_alias

from trading_system.data.canonical_facts import fingerprint
from trading_system.data.xbrl_parser import TAG_ALIASES
from trading_system.fundamentals.canonical_research import NY
from trading_system.fundamentals.semantic import (
    BALANCE_TAGS,
    FLOW_SERIES,
    PARENT_INCOME,
    TOTAL_DEBT,
)

METRICS = (*METRICS, "ebitda", "roic")
INSTANT = {"total_assets", "cash", "total_debt", "shares_outstanding"}
OTHER_CONCEPTS = {
    ("us-gaap", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"): (
        "operating_cash_flow",
        "CONTINUING_OPERATIONS_OCF",
    ),
    ("us-gaap", "IncomeLossFromContinuingOperations"): (
        "net_income",
        "CONTINUING_OPERATIONS_INCOME",
    ),
    ("us-gaap", "PaymentsToAcquireProductiveAssets"): (
        "capital_expenditures",
        "PRODUCTIVE_ASSET_CASH_OUTFLOW",
    ),
    ("us-gaap", "PaymentsToAcquireOtherPropertyPlantAndEquipment"): (
        "capital_expenditures",
        "PPE_ONLY",
    ),
    **{
        alias: ("total_debt", "DEBT_COMPONENT")
        for metric in ("debt_current", "debt_noncurrent")
        for alias in TAG_ALIASES[metric]
    },
}
AGGREGATE_TAGS = {
    **{metric: {tag} for metric, tag in BALANCE_TAGS.items() if metric in METRICS},
    **{
        metric: {tag for group in groups for tag in group}
        for metric, groups in FLOW_SERIES.items()
        if metric in METRICS
    },
    "total_debt": {TOTAL_DEBT},
}
ORIGINAL_FORMS = {"10-K", "10-Q", "20-F", "40-F"}
BALANCES = ("total_assets", "cash")
CORE = (
    "revenue",
    "net_income",
    "total_assets",
    "cash",
    "operating_cash_flow",
    "capital_expenditures",
)


def json_text(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True)


def definition(concept):
    alias = concept_alias(concept)
    if alias in OTHER_CONCEPTS:
        return OTHER_CONCEPTS[alias]
    metric, tag = ALIASES.get(alias), alias[1]
    if metric not in METRICS:
        return None, None
    if metric == "net_income":
        scope = "PARENT_NET_INCOME" if (tag,) in FLOW_SERIES[PARENT_INCOME] else "TOTAL_NET_INCOME"
    elif metric == "cash" and tag != BALANCE_TAGS["cash"]:
        scope = "RESTRICTED_CASH_INCLUSIVE"
    elif metric == "capital_expenditures":
        scope = "PPE_ONLY"
    elif metric == "total_debt" and tag != TOTAL_DEBT:
        scope = "REPORTED_DEBT_LEASE_SCOPE_REVIEW"
    elif metric == "shares_outstanding":
        scope = "SHARES_ISSUER_OR_CLASS_REVIEW"
    else:
        scope = tag
    return metric, scope


def period_kind(context, row):
    start, stop, instant = (context.get(k) for k in ("startDate", "endDate", "instant"))
    if instant and not (start or stop):
        date.fromisoformat(instant)
        return None, instant, "INSTANT"
    if instant or not start or not stop:
        return start, stop or instant, "UNRESOLVED_PERIOD"
    days = (date.fromisoformat(stop) - date.fromisoformat(start)).days
    if stop == row["reporting_period_end"]:
        if 350 <= days <= 380 and row["form"].removesuffix("/A") in {"10-K", "20-F", "40-F"}:
            return start, stop, "ANNUAL"
        focus = row.get("fiscal_period")
        if focus == "Q2" and 140 <= days <= 220 or focus == "Q3" and 220 <= days <= 310:
            return start, stop, "YTD"
    if 60 <= days <= 120:
        kind = (
            "QUARTER_AND_Q1_YTD"
            if row.get("fiscal_period") == "Q1" and stop == row["reporting_period_end"]
            else "QUARTER_LENGTH"
        )
        return start, stop, kind
    return start, stop, "OTHER_DURATION" if days >= 0 else "UNRESOLVED_PERIOD"


def publication(row, source=None):
    """Apply the Reader's zoned Acceptance and New York date cutoffs to exact sources."""
    try:
        filed = date.fromisoformat(row["filed"])
        accepted = task9.review.instant(row["acceptance_utc"])
        if abs((accepted.date() - filed).days) > 1:
            return None
        if source is not None and (
            not source.get("acceptance")
            or source.get("filed") != row["filed"]
            or task9.review.instant(source["acceptance"]) != accepted
        ):
            return None
        return (
            max(accepted, datetime.combine(filed, time.min, NY))
            .astimezone(UTC)
            .isoformat(timespec="microseconds")
        )
    except (ValueError, KeyError, TypeError):
        return None


def numeric(raw):
    value = raw.get("value")
    if raw.get("is_nil"):
        return None, None, "NIL"
    if not isinstance(value, str):
        return None, None, "NONNUMERIC_OR_UNVERIFIED"
    try:
        return value, decimal_key(value), "NUMERIC"
    except (InvalidOperation, ValueError):
        return None, None, "NONNUMERIC_OR_UNVERIFIED"


def dimensions_for(context):
    return sorted(context.get("dimensions") or (), key=json_text)


def bound_documents(ident, receipt, shard):
    records = shard.get("source_documents") or shard.get("cached_sources") or []
    documents = {(item["url"], item["sha256"]): item for item in records}
    if "path" in receipt:
        _, proof = task9.checked(Path(receipt["path"]), receipt["sha256"])
        require(
            proof["filing"] in (ident, ident.split("/"))
            and proof["original"]["documents"] == records,
            "TASK98_RECEIPT_SHARD_BINDING_CHANGED",
        )
    return documents


def classify(row, raw, documents, admissions, e11, end):
    concept = raw.get("concept") or ""
    metric, semantic = definition(concept)
    if not metric:
        return None
    context = raw.get("context") or {}
    dimensions = dimensions_for(context)
    original = raw.get("source") or {}
    oid = task9.review.observation_id(raw)
    start, stop, period = period_kind(context, row)
    value, value_key, number = numeric(raw)
    unit_definition = raw.get("unit")
    unit = json_text(unit_definition)
    is_usd = task9.filing.unit_matches(unit_definition, "USD")
    is_shares = task9.filing.unit_matches(unit_definition, "shares")
    unit_ok = is_shares if metric == "shares_outstanding" else is_usd
    original_bound = bool(
        documents.get((original.get("url"), original.get("sha256"))) == original
        and original.get("cik") == row["cik"]
        and original.get("accession") == row["filing"].split("/")[1]
        and raw.get("source_document") == original.get("url")
        and type(raw.get("source_line")) is int
        and raw["source_line"] > 0
        and not raw.get("evidence_issue")
    )
    issuer = (
        context.get("scheme") in {"http://www.sec.gov/CIK", "https://www.sec.gov/CIK"}
        and task9.bulk.matches_cik(context.get("entity"), row["cik"])
        and not context.get("opaque_context")
    )
    expected_period = (
        period == "INSTANT" if metric in INSTANT else period not in {"INSTANT", "UNRESOLVED_PERIOD"}
    )
    reviewed_duration = period == "INSTANT" or (
        expected_period
        and start
        and stop
        and 60 <= (date.fromisoformat(stop) - date.fromisoformat(start)).days <= 400
    )
    report_end = row["reporting_period_end"]
    own_period = bool(stop and stop == report_end)
    in_range = bool(stop and START <= stop <= min(end, row["filed"]))
    amendment = row["form"].endswith("/A")
    stamp = publication(row, original) if original_bound and issuer else None
    pit = (
        "PIT_EVIDENCE_VERIFIED"
        if stamp
        and stop
        and ((own_period and stop <= row["filed"]) or (report_end and stop < report_end))
        and not amendment
        and row["form"] in ORIGINAL_FORMS
        else "REVIEW_REQUIRED"
        if amendment
        else "MISSING_EVIDENCE"
    )
    pit_reason = (
        "BOUND_OWN_PERIOD_ACCEPTANCE"
        if pit == "PIT_EVIDENCE_VERIFIED" and own_period
        else "BOUND_LATER_COMPARATIVE_ACCEPTANCE"
        if pit == "PIT_EVIDENCE_VERIFIED"
        else "AMENDMENT_LINEAGE_UNRESOLVED"
        if amendment
        else "ORIGINAL_OR_ENTITY_UNVERIFIED"
        if not (original_bound and issuer)
        else "ACCEPTANCE_OR_FILED_BINDING_UNVERIFIED"
        if not stamp
        else "REPORTING_PERIOD_OR_FORM_UNVERIFIED"
    )
    technical = "TECHNICALLY_VERIFIED" if original_bound else "RAW_OBSERVATION"
    proof = admissions.get(oid)
    if not proof and original_bound and number == "NUMERIC":
        witness = e11.get(occurrence(raw))
        if witness and witness["filing_shard_sha256"] == row["shard_sha256"]:
            proof = witness
    _, tag = concept_alias(concept)
    namespace = concept.lstrip("{").partition("}")[0]
    scope = "DIMENSIONED" if dimensions else "ISSUER_CONTEXT_UNREVIEWED" if issuer else "UNKNOWN"
    status = "RESEARCH_CANDIDATE"
    reason = "SCOPED_CANDIDATE_REQUIRES_BOUND_ACCOUNTING"
    if number != "NUMERIC":
        status, reason = "MISSING_EVIDENCE", number
    elif not original_bound:
        status, reason = "MISSING_EVIDENCE", "ORIGINAL_REFERENCE_UNBOUND"
    elif not (issuer and not dimensions and unit_ok and expected_period):
        status, reason = "REVIEW_REQUIRED", "ENTITY_DIMENSIONS_UNIT_OR_PERIOD_REVIEW"
    elif amendment:
        status, reason = "REVIEW_REQUIRED", "AMENDMENT_LINEAGE_UNRESOLVED"
    elif (
        proof
        and proof["metric"] == metric
        and reviewed_duration
        and tag in AGGREGATE_TAGS.get(metric, ())
    ):
        status, reason = "ACCOUNTING_QUALIFIED", proof["authority"]
        scope = "ISSUER_AGGREGATE" if reason == "E11_RESEARCH_ONLY" else "CONSOLIDATED"
    return {
        "filing": row["filing"],
        "observation_id": oid,
        "metric": metric,
        "concept": concept,
        "taxonomy_namespace": namespace,
        "taxonomy_edition": namespace.rsplit("/", 1)[-1],
        "definition": semantic,
        "value": value,
        "value_key": value_key,
        "raw_text": raw.get("raw_text"),
        "numeric_status": number,
        "unit": unit,
        "unit_class": "USD" if is_usd else "shares" if is_shares else "OTHER_OR_UNKNOWN",
        "period_start": start,
        "period_end": stop,
        "period_type": period,
        "current_period": int(own_period),
        "in_range": int(in_range),
        "context": json_text(context),
        "context_id": raw.get("context_id"),
        "dimensions": json_text(dimensions),
        "scope": scope,
        "technical": technical,
        "accounting": status,
        "reason": reason,
        "pit": pit,
        "pit_reason": pit_reason,
        "visible_from": stamp if pit == "PIT_EVIDENCE_VERIFIED" else None,
        "document": original.get("url"),
        "document_sha256": original.get("sha256"),
        "source_line": raw.get("source_line"),
        "document_ordinal": raw.get("document_ordinal"),
        "source_fact_id": raw.get("fact_id"),
        "decimals": raw.get("decimals"),
        "scale": raw.get("scale"),
        "sign": raw.get("sign"),
        "authority": json_text(proof) if proof else None,
        "aspect": fingerprint(
            [
                concept,
                context.get("scheme"),
                row["cik"] if issuer else context.get("entity"),
                dimensions,
                context.get("opaque_context"),
                start,
                stop,
                unit,
            ]
        ),
        "comparison_aspect": fingerprint(
            [
                concept_alias(concept),
                context.get("scheme"),
                row["cik"] if issuer else context.get("entity"),
                dimensions,
                context.get("opaque_context"),
                start,
                stop,
                unit,
            ]
        ),
        "conflict": 0,
        "duplicate": 0,
    }


def observations(row, shard, receipt, admissions, e11, end):
    documents = bound_documents(row["filing"], receipt, shard)
    selected, aspects, seen = [], defaultdict(list), Counter()
    for raw in shard["observations"]:
        item = classify(row, raw, documents, admissions, e11, end)
        if not item:
            continue
        oid = item["observation_id"]
        seen[oid] += 1
        if seen[oid] > 1:
            continue
        selected.append(item)
        if item["value_key"] is not None:
            aspects[item["aspect"]].append(item)
    for group in aspects.values():
        counts = Counter(item["value_key"] for item in group)
        for item in group:
            item["duplicate"] = seen[item["observation_id"]] - 1 + counts[item["value_key"]] - 1
            if len(counts) > 1:
                item.update(
                    conflict=1,
                    accounting="REVIEW_REQUIRED",
                    reason="CONTRADICTORY_EQUAL_XBRL_ASPECT",
                )
    return selected


def original_registrant(shard, filing):
    names = {
        str(item.get("text_value") or item.get("raw_text") or "").strip()
        for item in shard["observations"]
        if concept_alias(item.get("concept")) == ("dei", "EntityRegistrantName")
        and not item.get("is_nil")
        and not item.get("evidence_issue")
        and not (item.get("context") or {}).get("dimensions")
        and (item.get("source") or {}).get("cik") == filing["cik"]
        and (item.get("source") or {}).get("accession") == filing["filing"].split("/")[1]
    } - {""}
    return next(iter(names)) if len(names) == 1 else None
