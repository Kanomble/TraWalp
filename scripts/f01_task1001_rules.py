"""Versioned, original-evidence rules for the twenty Champion F inputs."""

import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from fractions import Fraction
from urllib.parse import urlsplit

import f01_task98_quality as base
import f01_task981_rules as previous
from f01_task96_contract import task9
from f01_task98_evidence import occurrence
from f01_task971_coverage import concept_alias

from trading_system.data.canonical_facts import fingerprint
from trading_system.data.xbrl_parser import TAG_ALIASES
from trading_system.fundamentals.metrics import FLOW_METRICS, INSTANT_METRICS
from trading_system.fundamentals.semantic import BALANCE_TAGS, FLOW_SERIES, TOTAL_DEBT

METRICS = (*FLOW_METRICS, *INSTANT_METRICS, "shares_outstanding")
POLICY = "F01_CHAMPION_SEC_INPUT_RULES_V1"
STRICT = "EXISTING_ACCOUNTING_QUALIFIED"
RESEARCH = "RESEARCH_VERIFIED"
INSTANT = frozenset((*INSTANT_METRICS, "shares_outstanding"))
ALIASES = {alias: key for key in METRICS for alias in TAG_ALIASES[key]}
# Diagnostic-only tags. Similar labels are not evidence of equivalent economics.
UNMAPPED_CANDIDATES = {
    ("us-gaap", "DepreciationAndAmortization"): "depreciation_amortization",
    ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding"): "shares_outstanding",
    ("us-gaap", "CapitalExpendituresIncurredButNotYetPaid"): "capital_expenditures",
}
STATEMENTS = {
    "eps_diluted": ("income",),
    "depreciation_amortization": ("cashflow",),
    "depreciation": ("cashflow",),
    "amortization": ("cashflow",),
    "tax_expense": ("income",),
    "interest_expense": ("income",),
    "total_equity": ("balance",),
    "current_assets": ("balance",),
    "current_liabilities": ("balance",),
    "shares_outstanding": ("balance",),
    "total_debt": ("balance",),
    "debt_current": ("balance",),
    "debt_noncurrent": ("balance",),
}
# The first extra role spelling is witnessed by MSFT's 2023-03-31 original.
# Only primary statement roles are supported. Disclosure and parent roles are rejected.
ADDITIONAL_ROLES = {
    "income": {"role_statementincomestatements", "statementofincome", "statementsofoperations"},
    "cashflow": {"statementofcashflows", "statementsofcashflows"},
    "balance": {"balancesheets", "balancesheet"},
}
FLOWS = {
    metric: {tag for group in groups for tag in group}
    for metric, groups in FLOW_SERIES.items()
    if metric in METRICS
}
COMPONENTS = {
    "debt_current": "LongTermDebtAndFinanceLeaseObligationsCurrent",
    "debt_noncurrent": "LongTermDebtAndFinanceLeaseObligationsNoncurrent",
    "depreciation": "Depreciation",
    "amortization": "AmortizationOfIntangibleAssets",
}
DEPENDENCIES = {
    "revenue": ("revenue_growth", "operating_margin", "Quality"),
    "operating_income": ("operating_margin", "ebit", "ebitda", "roic", "Quality/Valuation"),
    "net_income": ("effective_tax_rate", "ebitda", "roic", "Quality/Valuation"),
    "eps_diluted": ("eps_growth", "pe", "Quality/Valuation"),
    "operating_cash_flow": (
        "ocf_positive",
        "ocf_growth",
        "fcf",
        "Mandatory OCF / Quality/Valuation",
    ),
    "capital_expenditures": ("fcf", "fcf_yield", "Valuation"),
    "depreciation_amortization": ("ebitda", "debt_to_ebitda", "ev_to_ebitda", "Quality/Valuation"),
    "depreciation": ("combined_d_and_a", "ebitda", "Quality/Valuation"),
    "amortization": ("combined_d_and_a", "ebitda", "Quality/Valuation"),
    "tax_expense": ("effective_tax_rate", "ebitda", "roic", "Quality/Valuation"),
    "interest_expense": ("ebitda_net_income_bridge", "Quality/Valuation"),
    "cash": ("invested_capital", "enterprise_value", "roic", "Quality/Valuation"),
    "total_debt": ("invested_capital", "enterprise_value", "debt_to_ebitda", "Quality/Valuation"),
    "debt_current": ("paired_total_debt", "Quality/Valuation"),
    "debt_noncurrent": ("paired_total_debt", "Quality/Valuation"),
    "current_assets": ("balance_reference_date", "Indirect ROIC input"),
    "current_liabilities": ("balance_reference_date", "Indirect ROIC input"),
    "total_assets": ("balance_reference_date", "Indirect ROIC input"),
    "total_equity": ("invested_capital", "roic", "Quality"),
    "shares_outstanding": ("market_cap", "enterprise_value", "fcf_yield", "Mandatory market cap"),
}


def catalog():
    return {
        "version": POLICY,
        "metrics": {
            metric: {
                "candidate_aliases": TAG_ALIASES[metric],
                "declared_statements": STATEMENTS.get(
                    metric, (previous.RULES[metric][2],) if metric in previous.RULES else ()
                ),
                "expected_unit": expected_unit(metric),
                "period": "INSTANT" if metric in INSTANT else "ORIGINAL_DURATION",
                "taxonomy": {
                    "us_gaap": previous.NS,
                    "legacy": previous.LEGACY,
                    "dei": "SEC DEI for source-bound corroboration",
                },
                "eligible_definitions": {
                    tag: target
                    for _, tag in TAG_ALIASES[metric]
                    if (target := definition(metric, tag)) is not None
                },
                "dimensions": "Exact CIK, dimensionless, non-opaque",
                "version_scope": "Own first original since 2010 with bound Acceptance",
                "conflicts": "Incompatible values/definitions for an exact slot stay in review",
                "proof": (
                    "Exact original consolidated presentation; paired D&A/debt require "
                    "exact closed calculation and a reported total. Shares require one bound "
                    "common class plus exact same-date DEI and consolidated GAAP evidence."
                ),
                "published_economics": DEPENDENCIES[metric],
                "scope": "RESEARCH_ONLY",
            }
            for metric in METRICS
        },
        "derived_engine": "trading_system.fundamentals.metrics",
        "hard_gates": [
            "POSITIVE_TTM_OPERATING_CASH_FLOW",
            "MARKET_CAP_FROM_ISSUER_SHARES_AND_PRICE",
        ],
        "optional": "Other singleton inputs feed optional factors subject to frozen Q/V minima.",
    }


def expected_unit(metric):
    return {"shares_outstanding": "shares", "eps_diluted": "USD/shares"}.get(metric, "USD")


def namespace_ok(concept, tax):
    uri = concept.lstrip("{").partition("}")[0]
    return (
        tax == "dei"
        or uri == previous.LEGACY
        or (tax == "us-gaap" and re.fullmatch(previous.NS, uri) is not None)
    )


def definition(metric, tag):
    if metric == "shares_outstanding":
        return "ISSUER_AGGREGATE_SHARES" if tag == "CommonStockSharesOutstanding" else None
    if metric == "net_income":
        return "TOTAL_NET_INCOME" if tag == "ProfitLoss" else None
    if metric == "total_debt":
        return tag if tag == TOTAL_DEBT else None
    if metric in COMPONENTS:
        return tag if tag == COMPONENTS[metric] else None
    if metric in BALANCE_TAGS:
        return tag if tag == BALANCE_TAGS[metric] else None
    if metric == "capital_expenditures" and tag in FLOWS[metric]:
        return "PPE_ONLY"
    return tag if tag in FLOWS.get(metric, ()) else None


def series_definition(item):
    metric, tag = item["metric"], item["tag"]
    for group in FLOW_SERIES.get(metric, ()):
        if tag in group:
            return f"{item['definition'] if len(group) == 1 else group[0]}:{group[0]}"
    return item["definition"]


def raw_bound(filing, raw, docs):
    ref = raw.get("source") or {}
    pos = raw.get("source_line")
    return (
        bool(ref)
        and docs.get((ref.get("url"), ref.get("sha256"))) == ref
        and ref.get("cik") == filing["cik"]
        and ref.get("accession") == filing["filing"].split("/")[1]
        and raw.get("source_document") == ref.get("url")
        and type(pos) is int
        and pos > 0
        and not raw.get("evidence_issue")
    )


def issuer_context(filing, context):
    return (
        context.get("scheme") in {"http://www.sec.gov/CIK", "https://www.sec.gov/CIK"}
        and task9.bulk.matches_cik(context.get("entity"), filing["cik"])
        and context.get("opaque_context") is False
    )


def arcs_for(raw, docs):
    return [
        edge
        for edge in raw.get("relationships", ())
        if (edge.get("source_document"), edge.get("source_sha256")) in docs
        and type(edge.get("source_line")) is int
        and edge["source_line"] > 0
    ]


def statement_proof(metric, concept, arcs):
    for statement in STATEMENTS.get(metric, ()):
        for edge in arcs:
            title = urlsplit(edge.get("linkrole", "")).path.rsplit("/", 1)[-1].lower()
            if (
                edge.get("to") == concept
                and edge.get("arcrole") == previous.XBRL + "parent-child"
                and (
                    re.fullmatch(previous.ROLE[statement], title)
                    or title in ADDITIONAL_ROLES[statement]
                )
            ):
                return edge
    return None


def prepare(filing, raw, docs, metric, tax, tag):
    context = raw.get("context") or {}
    source = raw.get("source") or {}
    original = raw_bound(filing, raw, docs)
    issuer = issuer_context(filing, context)
    try:
        start, end, kind = base.period_kind(context, filing)
        duration = (date.fromisoformat(end) - date.fromisoformat(start)).days if start else None
    except (ValueError, TypeError):
        start, end, kind, duration = None, None, "UNRESOLVED_PERIOD", None
    own = end is not None and end == filing["reporting_period_end"]
    share_date = (
        metric == "shares_outstanding"
        and end
        and filing["reporting_period_end"]
        and filing["reporting_period_end"] <= end <= filing["filed"]
    )
    correct_period = (
        kind == "INSTANT"
        if metric in INSTANT
        else duration is not None and 60 <= duration <= 400 and kind != "INSTANT"
    )
    value, value_key, number = base.numeric(raw)
    unit = expected_unit(metric)
    unit_ok = task9.filing.unit_matches(raw.get("unit"), unit)
    accepted = base.publication(filing, source) if original and issuer else None
    return {
        "id": task9.review.observation_id(raw),
        "metric": metric,
        "taxonomy": tax,
        "tag": tag,
        "concept": raw["concept"],
        "definition": definition(metric, tag),
        "value": value,
        "value_key": value_key,
        "numeric": number == "NUMERIC",
        "unit": unit if unit_ok else None,
        "period_start": start,
        "period_end": end,
        "period_kind": kind,
        "valid_period": bool(correct_period and end and "2010-01-01" <= end <= filing["filed"]),
        "own_period": bool(own or share_date),
        "context": context,
        "dimensionless": context.get("dimensions") == [],
        "original": original,
        "issuer": issuer,
        "accepted": accepted,
        "source": source,
        "source_line": raw.get("source_line"),
        "status": "ACCOUNTING_REVIEW_REQUIRED",
        "reason": "SCOPED_PROOF_REQUIRED",
        "proof": None,
        "prior": None,
    }


def initial_reason(filing, item):
    if not item["original"] or not item["issuer"]:
        return "TECHNICAL_EVIDENCE_INCOMPLETE"
    if not item["numeric"] or not item["unit"] or not item["valid_period"]:
        return "VALUE_UNIT_OR_PERIOD_REVIEW"
    if not item["accepted"]:
        return "PIT_EVIDENCE_MISSING"
    if filing["form"] not in base.ORIGINAL_FORMS or not item["own_period"]:
        return "AMENDMENT_OR_COMPARATIVE_REVIEW"
    if not item["dimensionless"] or not item["definition"]:
        return "ACCOUNTING_SCOPE_OR_CONCEPT_REVIEW"
    if not namespace_ok(item["concept"], item["taxonomy"]):
        return "TAXONOMY_REVIEW"
    if item["metric"] == "capital_expenditures" and Decimal(item["value"]) < 0:
        return "CAPEX_SIGN_REVIEW"
    return None


def cover_proof(filing, raw, documents, items):
    """Keep classes disjoint; no implicit issuer sum or treasury-share adjustment."""
    titles = []
    for row in raw:
        if concept_alias(row.get("concept")) != ("dei", "Security12bTitle"):
            continue
        context = row.get("context") or {}
        if raw_bound(filing, row, documents) and issuer_context(filing, context):
            title = str(row.get("text_value") or row.get("raw_text") or "").strip().lower()
            if title:
                titles.append((title, context.get("dimensions"), row.get("source")))
    if len({(title, base.json_text(dims)) for title, dims, _ in titles}) != 1:
        return None
    title, _, title_source = titles[0]
    if not re.search(r"\bcommon (?:stock|shares?)\b", title):
        return None
    if any(not row["dimensionless"] for row in items if row["original"]):
        return None
    return title_source


def corroborate_pairs(items, arcs, calculation_edges):
    """Require both components and the closed, exact reported parent calculation."""
    for metrics in (
        ("debt_current", "debt_noncurrent", "total_debt"),
        ("depreciation", "amortization", "depreciation_amortization"),
    ):
        left, right, total = metrics
        scopes = defaultdict(list)
        for item in items:
            if item["metric"] in metrics and item["status"] in {
                STRICT,
                RESEARCH,
                "PAIR_PROVISIONAL",
            }:
                scopes[item["period_start"], item["period_end"]].append(item)
        for rows in scopes.values():
            groups = {metric: [r for r in rows if r["metric"] == metric] for metric in metrics}
            if any(len({r["value_key"] for r in group}) != 1 for group in groups.values()):
                continue
            a, b, parent = (groups[key][0] for key in metrics)
            if Fraction(Decimal(a["value"])) + Fraction(Decimal(b["value"])) != Fraction(
                Decimal(parent["value"])
            ):
                continue
            for role in sorted({edge.get("linkrole", "") for edge in arcs.get(parent["id"], ())}):
                edges = {
                    (edge.get("to"), edge.get("weight"))
                    for edge in calculation_edges
                    if edge.get("arcrole") == previous.XBRL + "summation-item"
                    and edge.get("from") == parent["concept"]
                    and edge.get("linkrole") == role
                }
                if (
                    edges
                    and all(w in {"1", "1.0", "1.00"} for _, w in edges)
                    and {name for name, _ in edges} == {a["concept"], b["concept"]}
                ):
                    for member in (*groups[left], *groups[right]):
                        member.update(
                            status=RESEARCH,
                            reason="VERIFIED_DISJOINT_COMPONENT_PAIR",
                            proof={
                                "parent": parent["id"],
                                "role": role,
                                "members": [a["id"], b["id"]],
                            },
                        )
                    break
    for item in items:
        if item["status"] == "PAIR_PROVISIONAL":
            item.update(status="ACCOUNTING_REVIEW_REQUIRED", reason="COMPONENT_PERIMETER_UNPROVEN")


def classify(filing, shard, receipt, admissions, e11, horizon):
    raw = shard["observations"]
    docs = base.bound_documents(filing["filing"], receipt, shard)
    if not filing.get("fiscal_period"):
        focus = {
            str(fact.get("text_value") or fact.get("raw_text") or "").strip()
            for fact in raw
            if concept_alias(fact.get("concept")) == ("dei", "DocumentFiscalPeriodFocus")
            and raw_bound(filing, fact, docs)
            and issuer_context(filing, fact.get("context") or {})
            and (fact.get("context") or {}).get("endDate") == filing["reporting_period_end"]
        }
        if len(focus) == 1 and focus <= {"Q1", "Q2", "Q3", "FY"}:
            filing = filing | {"fiscal_period": next(iter(focus))}
    items, arcs, old_items, seen = [], {}, defaultdict(list), set()
    calculation_edges = {}
    unmapped = Counter()
    inventory = {metric: Counter() for metric in METRICS}
    for fact in raw:
        item_arcs = arcs_for(fact, docs)
        for edge in item_arcs:
            if edge.get("arcrole") == previous.XBRL + "summation-item":
                calculation_edges[base.json_text(edge)] = edge
        tax, tag = concept_alias(fact.get("concept"))
        metric = ALIASES.get((tax, tag))
        if metric is None:
            if candidate := UNMAPPED_CANDIDATES.get((tax, tag)):
                inventory[candidate]["unmapped_candidate"] += 1
                unmapped[fact["concept"]] += 1
            continue
        item = prepare(filing, fact, docs, metric, tax, tag)
        stats = inventory[metric]
        stats["raw"] += 1
        for key in ("original", "numeric", "unit", "valid_period", "accepted"):
            stats[key] += bool(item[key])
        oid = item["id"]
        if oid in seen:
            stats["duplicate_occurrences"] += 1
            continue
        seen.add(oid)
        items.append(item)
        arcs[oid] = item_arcs
        old = base.classify(filing, fact, docs, admissions, e11, horizon)
        if old is not None:
            old_items[old["metric"]].append(old)
            if old["accounting"] == "ACCOUNTING_QUALIFIED":
                item["prior"] = STRICT
        reason = initial_reason(filing, item)
        if reason is not None:
            item["reason"] = reason
            continue
        proof = admissions.get(oid) or e11.get(occurrence(fact))
        if (
            proof
            and proof.get("metric") == metric
            and (proof.get("filing_shard_sha256", filing["shard_sha256"]) == filing["shard_sha256"])
            and metric not in {*COMPONENTS, "shares_outstanding", "eps_diluted"}
        ):
            item.update(
                status=STRICT, reason="BOUND_EXISTING_ACCOUNTING", proof=proof, prior=STRICT
            )
        elif metric == "eps_diluted" and item["period_kind"] not in {
            "QUARTER_LENGTH",
            "QUARTER_AND_Q1_YTD",
        }:
            item["reason"] = "EPS_NONADDITIVE_DURATION"
        elif edge := statement_proof(metric, fact["concept"], item_arcs):
            statement = STATEMENTS[metric][0]
            if item["period_kind"] not in previous.PERIOD[statement]:
                item["reason"] = "PRIMARY_STATEMENT_PERIOD_REVIEW"
                continue
            if metric in COMPONENTS:
                item.update(status="PAIR_PROVISIONAL", proof=edge)
            elif metric != "shares_outstanding":
                item.update(status=RESEARCH, reason="CONSOLIDATED_STATEMENT_INPUT", proof=edge)
            else:
                item["proof"] = edge
    prior = {
        decision["observation_id"]: decision
        for metric, rows in old_items.items()
        for decision in previous.evaluate(filing, rows, metric, arcs)
        if decision["quality_status"] == "RESEARCH_RULE_VERIFIED"
    }
    for item in items:
        if decision := prior.get(item["id"]):
            item["prior"] = RESEARCH
            if initial_reason(filing, item) is None:
                item.update(status=RESEARCH, reason="REUSED_TASK981_RULE", proof=decision["proof"])
    groups = defaultdict(list)
    for item in items:
        if (
            item["definition"]
            and item["unit"]
            and item["original"]
            and item["dimensionless"]
            and item["valid_period"]
            and item["numeric"]
        ):
            groups[item["metric"], item["period_start"], item["period_end"]].append(item)
    for matches in groups.values():
        if len({(m["definition"], m["value_key"]) for m in matches}) != 1:
            for item in matches:
                item.update(status="ACCOUNTING_REVIEW_REQUIRED", reason="CONFLICTING_ORIGINALS")
    corroborate_pairs(items, arcs, calculation_edges.values())
    shares = [item for item in items if item["metric"] == "shares_outstanding"]
    if cover := cover_proof(filing, raw, docs, shares):
        for item in shares:
            if (
                item["definition"] != "ISSUER_AGGREGATE_SHARES"
                or not item["proof"]
                or item["reason"] != "SCOPED_PROOF_REQUIRED"
            ):
                continue
            value = Decimal(item["value"])
            cross = {
                r["value_key"]
                for r in shares
                if (
                    r["taxonomy"] == "dei"
                    and r["period_end"] == item["period_end"]
                    and r["numeric"]
                    and r["original"]
                    and r["issuer"]
                    and r["dimensionless"]
                    and r["unit"] == "shares"
                    and r["accepted"] == item["accepted"]
                )
            }
            if value > 0 and value == value.to_integral_value() and cross == {item["value_key"]}:
                item.update(
                    status=RESEARCH,
                    reason="CORROBORATED_SINGLE_CLASS_ISSUER_OUTSTANDING",
                    proof={"balance": item["proof"], "cover": cover, "dei_values": list(cross)},
                )
    for item in items:
        if item["metric"] == "shares_outstanding" and item["reason"] in {
            "SCOPED_PROOF_REQUIRED",
            "ACCOUNTING_SCOPE_OR_CONCEPT_REVIEW",
        }:
            item["reason"] = "ISSUER_CLASS_OR_MEASUREMENT_EVIDENCE_UNRESOLVED"
        item["version_aspect"] = fingerprint(
            [
                item["taxonomy"],
                item["tag"],
                filing["cik"],
                item["period_start"],
                item["period_end"],
                item["unit"],
                item["context"].get("dimensions"),
            ]
        )
        item["fiscal_period"] = filing.get("fiscal_period")
    return items, inventory, unmapped
