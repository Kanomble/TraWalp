"""Conservative, separately versioned rules over bound primary-statement evidence."""

import json
import re
from collections import defaultdict
from decimal import Decimal
from urllib.parse import urlsplit

from f01_task9_admission import observation_id
from f01_task96_contract import require, task9
from f01_task98_quality import AGGREGATE_TAGS

from trading_system.fundamentals.semantic import BALANCE_TAGS, FLOW_SERIES, PARENT_INCOME

POLICY = "F01_RESEARCH_ACCOUNTING_RULES_V1"
VERSION = 1
NS = r"https?://fasb\.org/us-gaap/(?:201[0-9]|202[0-6])(?:-01-31)?"
LEGACY = "http://xbrl.us/us-gaap/2009-01-31"
XBRL = "http://www.xbrl.org/2003/arcrole/"
ROLE = {
    "income": r"(?:statement)?(?:condensed)?consolidated(?:condensed)?statements?"
    r"(?:of)?(?:income|operations|earnings|incomeloss|resultsofoperations)",
    "cashflow": r"(?:statement)?(?:condensed)?consolidated(?:condensed)?statements?"
    r"(?:of)?cashflows?(?:indirect|direct)?",
    "balance": r"(?:statement)?(?:condensed)?consolidated(?:condensed)?balancesheets?",
}
PERIOD = {
    "income": {"ANNUAL", "QUARTER_LENGTH", "QUARTER_AND_Q1_YTD"},
    "cashflow": {"ANNUAL", "QUARTER_LENGTH", "QUARTER_AND_Q1_YTD", "YTD"},
    "balance": {"INSTANT"},
}
RULES = {
    "revenue": ("REPORTED_CONSOLIDATED_REVENUE", AGGREGATE_TAGS["revenue"], "income"),
    "net_income": (
        "REPORTED_NET_INCOME",
        AGGREGATE_TAGS["net_income"]
        | {tag for group in FLOW_SERIES[PARENT_INCOME] for tag in group},
        "income",
    ),
    "operating_cash_flow": (
        "TOTAL_OPERATING_CASH_FLOW",
        AGGREGATE_TAGS["operating_cash_flow"],
        "cashflow",
    ),
    "capital_expenditures": (
        "PPE_CASH_OUTFLOW",
        {"PaymentsToAcquirePropertyPlantAndEquipment"},
        "cashflow",
    ),
    "operating_income": ("REPORTED_OPERATING_INCOME", AGGREGATE_TAGS["operating_income"], "income"),
    "total_assets": ("CONSOLIDATED_ASSETS", {BALANCE_TAGS["total_assets"]}, "balance"),
    "cash": ("CASH_EQUIVALENTS_AT_CARRYING_VALUE", {BALANCE_TAGS["cash"]}, "balance"),
}
DEFERRED = {
    "total_debt": "Complete, disjoint borrowing and finance lease scope is not proved.",
    "shares_outstanding": "Issuer aggregation, security class and split history require proof.",
    "free_cash_flow": "Compatible qualified total OCF and CapEx for the same interval are needed.",
    "ebitda": "The existing bridge requires aligned qualified earnings and adjustment inputs.",
    "roic": "The existing formula requires aligned operating income, tax and invested capital.",
}
NON_EQUIVALENT = {
    "RESTRICTED_CASH_INCLUSIVE",
    "CONTINUING_OPERATIONS_OCF",
    "CONTINUING_OPERATIONS_INCOME",
    "PRODUCTIVE_ASSET_CASH_OUTFLOW",
    "DEBT_COMPONENT",
    "REPORTED_DEBT_LEASE_SCOPE_REVIEW",
}


def catalog(metric):
    name, tags, statement = RULES[metric]
    return {
        "id": name,
        "version": VERSION,
        "metric": metric,
        "concepts": sorted(tags),
        "economic_definition": {
            "revenue": "Consolidated revenue as separately defined by the exact original concept.",
            "net_income": "Reported parent earnings or consolidated profit, in separate scopes.",
            "operating_cash_flow": "Reported total operating cash flow.",
            "capital_expenditures": "Reported cash paid to acquire PPE, in original XBRL sign.",
            "operating_income": "Reported operating income or loss for the consolidated issuer.",
            "total_assets": "Reported consolidated balance sheet assets.",
            "cash": "Reported cash and cash equivalents at carrying value.",
        }[metric],
        "namespace_pattern": NS,
        "legacy_namespace": LEGACY,
        "unit": "USD",
        "period_types": sorted(PERIOD[statement]),
        "forms": ["10-K", "10-Q"],
        "role_suffix_pattern": ROLE[statement],
        "dimensions": "EMPTY_AND_NON_OPAQUE",
        "reporting_scope": "Exact CIK and bound primary consolidated statement presentation.",
        "period_scope": "Own reporting period in the Task-9.8 source horizon.",
        "duplicate_policy": "Exact decimal per definition and interval. Conflicts withheld.",
        "exclusions": "Amendments, note-only and partial concepts, currency and period mismatches.",
        "proof": "Task-9.8 occurrence plus exact shard and a line in a bound original linkbase.",
        "tests": "tests/test_f01_task981.py",
    }


def eligibility(row, filing):
    """Return all applicable pre-rule causes; only empty results require statement evidence."""
    causes = set()
    if row["conflict"]:
        causes.add("CONFLICTING_ORIGINALS")
    if filing["form"].endswith("/A"):
        causes.add("REVISION_UNRESOLVED")
    if row["technical"] != "TECHNICALLY_VERIFIED" or not row["document_sha256"]:
        causes.add("MISSING_SOURCE_EVIDENCE")
    context = json.loads(row["context"])
    entity = str(context.get("entity") or "")
    if (
        context.get("scheme") not in {"http://www.sec.gov/CIK", "https://www.sec.gov/CIK"}
        or not entity.isascii()
        or not entity.isdigit()
        or entity.zfill(10) != filing["cik"]
        or context.get("opaque_context") is not False
    ):
        causes.add("SCOPE_MISMATCH")
    if json.loads(row["dimensions"]):
        causes.add("DIMENSION_MISMATCH")
    if row["unit_class"] != ("shares" if row["metric"] == "shares_outstanding" else "USD"):
        causes.add("UNIT_MISMATCH")
    rule = RULES.get(row["metric"])
    if row["definition"] in NON_EQUIVALENT:
        causes.add("NOT_ECONOMICALLY_EQUIVALENT")
    if row["value_key"] is None:
        causes.add("MISSING_SOURCE_EVIDENCE")
    elif row["metric"] == "capital_expenditures" and Decimal(row["value"]) < 0:
        causes.add("NOT_ECONOMICALLY_EQUIVALENT")
    if not rule:
        causes.add("RULE_NOT_COVERED")
        instant = row["metric"] in {"total_debt", "shares_outstanding"}
        if instant and row["period_type"] != "INSTANT":
            causes.add("PERIOD_MISMATCH")
        return sorted(causes)
    _, tags, statement = rule
    if row["period_type"] not in PERIOD[statement] or (
        filing["form"] == "10-K" and statement != "balance" and row["period_type"] != "ANNUAL"
    ):
        causes.add("PERIOD_MISMATCH")
    namespace = row["taxonomy_namespace"]
    tag = row["concept"].rsplit("}", 1)[-1]
    if tag not in tags or (namespace != LEGACY and not re.fullmatch(NS, namespace)):
        causes.add("RULE_NOT_COVERED")
    if filing["form"] not in {"10-K", "10-Q", "10-K/A", "10-Q/A"}:
        causes.add("SCOPE_MISMATCH")
    return sorted(causes)


def occurrence_key(row):
    return (
        row.get("document") or row.get("source_document"),
        row.get("source_line"),
        row.get("document_ordinal"),
        row.get("concept"),
        row.get("context_id"),
    )


def read_proofs(filing, wanted):
    """Read each dependent shard once. Original bytes and receipts are not reprocessed."""
    from pathlib import Path

    _, shard = task9.checked(
        Path(filing["shard_path"]), filing["shard_sha256"], limit=task9.filing.SHARD_LIMIT
    )
    ident = shard.get("filing") or f"{shard.get('cik')}/{shard.get('accession')}"
    require(ident == filing["filing"], "TASK981_SHARD_FILING_MISMATCH")
    records = shard.get("source_documents") or shard.get("cached_sources") or []
    documents = {(doc["url"], doc["sha256"]) for doc in records}
    keys = defaultdict(set)
    for row in wanted:
        keys[occurrence_key(row)].add(row["observation_id"])
    proofs = {}
    for raw in shard["observations"]:
        key = occurrence_key(raw)
        if key not in keys:
            continue
        oid = observation_id(raw)
        if oid not in keys[key]:
            continue
        proofs[oid] = [
            arc
            for arc in raw.get("relationships", [])
            if (arc["source_document"], arc.get("source_sha256")) in documents
            and type(arc.get("source_line")) is int
            and arc["source_line"] > 0
        ]
    require(set(proofs) == set().union(*keys.values()), "TASK981_BOUND_OCCURRENCE_MISSING")
    return proofs


def statement_proof(row, arcs):
    metric, concept = row["metric"], row["concept"]
    statement = RULES[metric][2]
    presented = [
        arc
        for arc in arcs
        if arc["to"] == concept
        and arc["arcrole"] == XBRL + "parent-child"
        and re.fullmatch(ROLE[statement], urlsplit(arc["linkrole"]).path.rsplit("/", 1)[-1].lower())
    ]
    for arc in presented:
        edges = [
            edge
            for edge in arcs
            if edge["linkrole"] == arc["linkrole"]
            and edge["to"] == concept
            and edge["arcrole"] == XBRL + "summation-item"
        ]
        if metric == "revenue":
            parents = {edge["from"].rsplit("}", 1)[-1] for edge in edges}
            income_totals = {
                f"{{{row['taxonomy_namespace']}}}{tag}"
                for tag in ("GrossProfit", "OperatingIncomeLoss")
            }
            right_total = any(
                edge["from"] in income_totals and edge.get("weight") in {"1", "1.0", "1.00"}
                for edge in edges
            )
            if not right_total or parents & (
                AGGREGATE_TAGS["revenue"] | {"SalesRevenueGoodsNet", "SalesRevenueServicesNet"}
            ):
                continue
        elif metric == "capital_expenditures":
            parent = f"{{{row['taxonomy_namespace']}}}NetCashProvidedByUsedInInvestingActivities"
            if not any(
                edge["from"] == parent and edge.get("weight") in {"-1", "-1.0", "-1.00"}
                for edge in edges
            ):
                continue
        return {"presentation": arc, "calculation": edges}
    return None


def interval(row):
    return row["period_start"], row["period_end"], row["period_type"]


def economic_scope(row):
    return row["definition"] if row["metric"] == "net_income" else "CONSOLIDATED"


def evaluate(filing, rows, metric, proofs):
    groups = defaultdict(list)
    output = {}
    locked = {
        (interval(row), economic_scope(row))
        for row in rows
        if row["accounting"] == "ACCOUNTING_QUALIFIED"
    }
    spec = RULES.get(metric)
    for row in rows:
        oid = row["observation_id"]
        if row["accounting"] == "ACCOUNTING_QUALIFIED":
            continue
        causes = eligibility(row, filing)
        proof = statement_proof(row, proofs.get(oid, ())) if not causes else None
        key = interval(row), economic_scope(row)
        status = "RESEARCH_RULE_CANDIDATE"
        if "NOT_ECONOMICALLY_EQUIVALENT" in causes:
            status = "NOT_EQUIVALENT"
        elif "MISSING_SOURCE_EVIDENCE" in causes:
            status = "MISSING_EVIDENCE"
        elif causes and causes != ["RULE_NOT_COVERED"]:
            status = "REVIEW_REQUIRED"
        elif not causes:
            if not proof:
                causes = ["INSUFFICIENT_EVIDENCE"]
            elif key in locked:
                causes = ["EXISTING_QUALIFICATION_PRIORITY"]
            else:
                groups[key].append(row)
        output[oid] = {
            "filing": filing["filing"],
            "observation_id": oid,
            "metric": metric,
            "rule_id": spec[0] if spec else None,
            "rule_version": VERSION if spec else None,
            "quality_status": status,
            "causes": causes,
            "proof": proof,
        }
    for members in groups.values():
        if len({(row["definition"], row["value_key"]) for row in members}) != 1:
            for row in members:
                output[row["observation_id"]].update(
                    quality_status="REVIEW_REQUIRED", causes=["AMBIGUOUS_CANDIDATES"]
                )
            continue
        # Byte-identical economic occurrences retain their provenance but contribute one result.
        ordered = sorted(members, key=lambda row: row["observation_id"])
        output[ordered[0]["observation_id"]]["quality_status"] = "RESEARCH_RULE_VERIFIED"
        for row in ordered[1:]:
            output[row["observation_id"]]["causes"] = ["DUPLICATE_EQUIVALENT_OCCURRENCE"]
    return list(output.values())
