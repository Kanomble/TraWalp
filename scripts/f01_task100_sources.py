"""Published SEC exports and optional qualified, market-only research evidence."""

import csv
import io
import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path

from f01_readiness_inventory import read_database
from f01_task971_coverage import concept_alias
from f01_task983_pit import Availability, Witness, fact_key
from run_f01_task982 import pinned_json, sha

from trading_system.data.market_sessions import daily_warmup_start, trading_sessions_between
from trading_system.data.observations import current_session_observation
from trading_system.data.security_identity import SymbolIdentityEpoch
from trading_system.fundamentals.metrics import FLOW_METRICS
from trading_system.fundamentals.semantic import BALANCE_TAGS, FLOW_SERIES, TOTAL_DEBT
from trading_system.models.fundamentals import CompanyIdentity, FundamentalFact
from trading_system.models.market_data import DailyBar, validate_market_bar
from trading_system.research.sec_champion_inputs import (
    EXISTING,
    EXPANDED,
    METRICS,
    RESEARCH,
    SecBook,
    SecObservation,
    Security,
)

START = date(2010, 1, 1)
DEVELOPMENT_CUTOFF = date(2026, 8, 12)
QUALITY = "f01-task98-fundamental-quality-v1/e549746276de34a3"
QUALITY_SHA = "d870f6f881348142e2417134c4544522b2ca45ceda42f7781b31eb2f23868c87"
OVERLAY = "f01-task981-accounting-qualification-v1/287f0851ceb6ca6f"
OVERLAY_SHA = "bfee798ce1b55bfa3fa0578ca56baff6d9ea62ee5b538370b00806c7cfa73af6"
PIT = "f01-task983-champion-pit-hardening-v1/280578d69f241f75"
PIT_SHA = "dd268b9d14b7db8b87aed3ec61ebc578f6dee593b79b8e1ca3256fbef89593b6"
READINESS = "f01-task95-historical-data-readiness-v2"
READINESS_SHA = "e535318f554e780554ef204c52eedc323362ce8c299224bb8e7f667043a2a7c2"
MARKET_CONTRACT = "F01_CHAMPION_SEC_DAILY_MARKET_REVIEW_V1"
GATES = dict.fromkeys(
    (
        "canonical_import_authorized",
        "pit_trading_authorized",
        "strategy_or_trading_authorized",
        "historical_universe_survivorship_verified",
    ),
    False,
)
HEX = re.compile(r"[a-f0-9]{64}")
ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
CAPEX = {tag for group in FLOW_SERIES["capital_expenditures"] for tag in group}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def file_state(path):
    stat = path.stat()
    require(path.resolve() == path.absolute() and stat.st_nlink == 1, "TASK100_LINKED_INPUT")
    return [stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns]


def stamp(raw):
    result = datetime.fromisoformat(raw)
    if result.utcoffset() is None:
        raise ValueError("TASK100_UNZONED_EVIDENCE")
    return result


class Published:
    def __init__(self, artifacts, qualities):
        names = {
            "task98": (QUALITY, QUALITY_SHA),
            "task983": (PIT, PIT_SHA),
            "task95": (READINESS, READINESS_SHA),
        }
        if EXPANDED in qualities:
            names["task981"] = OVERLAY, OVERLAY_SHA
        self.manifests, self.roots = {}, {}
        self.binding = {}
        for label, (relative, expected) in names.items():
            path = artifacts / relative / "manifest.json"
            actual, manifest = pinned_json(path, expected)
            self.manifests[label], self.roots[label] = manifest, path.parent
            self.binding[label] = {"manifest": str(path), "sha256": actual}
        self.inventory = self.record("task98", "source_inventory.json")
        self.end = date.fromisoformat(self.inventory["end"])
        require(
            self.inventory["start"] == START.isoformat()
            and len(self.inventory["issuers"]) == 50
            and all(self.manifests["task98"][gate] is False for gate in GATES),
            "TASK100_TASK98_SCOPE_CHANGED",
        )
        self.bind_database("task98", "fundamental_quality.sqlite3")
        if EXPANDED in qualities:
            extra = self.manifests["task981"]
            require(
                extra["binding"]["source_manifest_sha256"] == QUALITY_SHA
                and extra["binding"]["source_database_sha256"]
                == self.binding["task98"]["db_sha256"]
                and all(
                    extra[gate] is False
                    for gate in GATES
                    if gate != "historical_universe_survivorship_verified"
                ),
                "TASK100_TASK981_LINEAGE_CHANGED",
            )
            self.bind_database("task981", "qualification.sqlite3")
            self.record("task981", "accounting_rule_catalog.json")

    def bind_database(self, label, name):
        path = self.roots[label] / name
        self.binding[label].update(
            {
                "database": str(path),
                "db_sha256": self.manifests[label]["files"][name],
                "file_state": file_state(path),
            }
        )

    def record(self, label, name):
        bucket = "outputs" if label == "task95" else "files"
        return pinned_json(self.roots[label] / name, self.manifests[label][bucket][name])[1]

    def facts(self, qualities):
        inventory = {}
        rows, diagnostics = [], {}
        for label, expanded in (("task98", False), ("task981", True)):
            if label not in self.binding:
                continue
            item = self.binding[label]
            with read_database(Path(item["database"]), {}, item["db_sha256"]) as database:
                database.row_factory = sqlite3.Row
                part, counts, ciks = observations(database, expanded=expanded)
                rows.extend(part)
                diagnostics[label] = counts
                if not expanded:
                    inventory = ciks
        return {quality: book(rows, quality) for quality in qualities}, diagnostics, inventory

    def market_diagnostics(self):
        root = self.roots["task95"]
        counts = Counter(
            dict.fromkeys(
                (
                    "inventoried_symbol_sessions",
                    "technically_usable_symbol_sessions",
                    "historically_qualified_symbol_sessions",
                ),
                0,
            )
        )
        old_status, samples = Counter(), Counter()
        for name in ("security_coverage.csv", "market_coverage.csv"):
            path = root / name
            require(
                sha(path) == self.manifests["task95"]["outputs"][name],
                "TASK100_READINESS_REPORT_HASH_MISMATCH",
            )
            with path.open(encoding="utf-8", newline="") as file:
                for row in csv.DictReader(file):
                    if name == "security_coverage.csv":
                        old_status[row["status"]] += 1
                    elif row["source"] == "forward" and row["window"] == "HISTORY":
                        counts["inventoried_symbol_sessions"] += 1
                        if row["research_usable"] == "True":
                            counts["technically_usable_symbol_sessions"] += 1
                            samples[row["symbol"]] += 1
                        if row["historical_pit_qualified"] == "True":
                            counts["historically_qualified_symbol_sessions"] += 1
        return {
            "source": "BOUND_TASK95_FORWARD_INVENTORY_DIAGNOSTIC_ONLY",
            "security_statuses": dict(old_status),
            "forward_daily_counts": dict(counts),
            "forward_observations_by_symbol": dict(sorted(samples.items())),
            "published_joint_qualified_market_bundle": False,
        }


def economic_definition(metric, definition, tag, unit):
    if metric == "shares_outstanding":
        # Published 9.8/9.8.1 have no such approved rows. Class shares cannot enter here.
        return (
            "ISSUER_AGGREGATE_SHARES"
            if (
                unit == "shares"
                and definition == "ISSUER_AGGREGATE_SHARES"
                and tag in {"EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"}
            )
            else None
        )
    if unit != ("USD/shares" if metric == "eps_diluted" else "USD"):
        return None
    if metric == "capital_expenditures":
        return definition if definition == "PPE_ONLY" and tag in CAPEX else None
    if metric == "net_income":
        return definition if definition == "TOTAL_NET_INCOME" and tag == "ProfitLoss" else None
    if metric == "total_debt":
        return definition if definition == tag == TOTAL_DEBT else None
    if metric in BALANCE_TAGS:
        return definition if definition == tag == BALANCE_TAGS[metric] else None
    for group in FLOW_SERIES.get(metric, ()):
        if tag in group and definition == tag:
            return group[0]
    return None


def interval_candidates(db, expanded):
    if expanded:
        decisions = """
            JOIN research_decision d ON o.filing=d.filing
              AND o.observation_id=d.observation_id AND o.metric=d.metric
        """
        quality = """d.quality_status='RESEARCH_RULE_VERIFIED' AND d.proof IS NOT NULL
                    AND d.rule_id IS NOT NULL AND d.classification_sha256 IS NOT NULL"""
        proof = "d.classification_sha256 AS approval_ref, d.rule_id AS rule_id"
        forms = "('10-K','10-Q')"
    else:
        decisions = ""
        quality = "o.accounting='ACCOUNTING_QUALIFIED' AND o.authority IS NOT NULL"
        proof = "o.authority AS approval_ref, NULL AS rule_id"
        forms = "('10-K','10-Q','20-F','40-F')"
    # Bounded form of Task 9.8/9.8.1's published version views. Drive the lookup
    # by filing PK, as in the tuned Task-9.8.3 reader.
    return db.execute(f"""
        WITH first_versions AS MATERIALIZED (
            SELECT * FROM filing_versions
            WHERE version_number=1 AND form IN {forms} AND original_status='ORIGINAL_VERIFIED'
        )
        SELECT v.cik,v.filing,v.issuer,v.form,v.filed,v.acceptance,v.report_end,v.fiscal_period,
               v.receipt,v.shard_sha256,o.*,v.visible_until AS version_until,{proof},
               (SELECT min(revision.visible_from)
                FROM observation revision
                WHERE revision.comparison_aspect=o.comparison_aspect
                  AND revision.visible_from>o.visible_from AND revision.filing<>o.filing
                  AND revision.value_key<>o.value_key
                  AND revision.technical='TECHNICALLY_VERIFIED') AS revision_until
        FROM first_versions v CROSS JOIN observation o ON o.filing=v.filing {decisions}
        WHERE {quality} AND o.in_range=1 AND o.conflict=0 AND o.current_period=1
          AND o.pit='PIT_EVIDENCE_VERIFIED' AND o.visible_from IS NOT NULL
          AND (v.visible_until IS NULL OR v.visible_until > o.visible_from)
    """)


def observation(row, expanded):
    metric = row["metric"]
    if metric not in METRICS:
        return None, "OUTSIDE_CHAMPION_INPUT_METRICS"
    taxonomy, tag = concept_alias(row["concept"])
    unit = row["unit_class"]
    definition = economic_definition(metric, row["definition"], tag, unit)
    if definition is None:
        return None, "INCOMPATIBLE_ACCOUNTING_DEFINITION_OR_UNIT"
    require(
        row["approval_ref"]
        and row["receipt"]
        and row["document"]
        and HEX.fullmatch(row["document_sha256"] or "")
        and HEX.fullmatch(row["shard_sha256"] or "")
        and row["technical"] == "TECHNICALLY_VERIFIED",
        "MISSING_ORIGINAL_SOURCE_BINDING",
    )
    date_end = date.fromisoformat(row["period_end"])
    date_start = date.fromisoformat(row["period_start"]) if row["period_start"] else None
    filed = date.fromisoformat(row["filed"])
    require(
        (metric in FLOW_METRICS) == (date_start is not None)
        and (date_start is None or 60 <= (date_end - date_start).days <= 400)
        and (date_start is not None or row["period_type"] == "INSTANT")
        and START <= date_end <= filed
        and row["period_end"] == row["report_end"],
        "PERIOD_MISMATCH",
    )
    acceptance, visible = stamp(row["acceptance"]), stamp(row["visible_from"])
    visible_until = tuple(
        stamp(row[key]) for key in ("version_until", "revision_until") if row[key]
    )
    require(
        visible >= acceptance and (not visible_until or min(visible_until) > visible),
        "PIT_VERSION_INTERVAL_UNRESOLVED",
    )
    cik, _, accession = row["filing"].partition("/")
    require(cik == row["cik"] and ACCESSION.fullmatch(accession), "FILING_ISSUER_MISMATCH")
    fact = FundamentalFact(
        cik=cik,
        symbol=row["issuer"],
        metric=metric,
        taxonomy=taxonomy,
        tag=tag,
        value=Decimal(row["value"]),
        unit=unit,
        period_start=date_start,
        period_end=date_end,
        filed=filed,
        form=row["form"],
        accession_number=accession,
        fiscal_period=row["fiscal_period"],
    )
    reference = {
        "filing": row["filing"],
        "observation_id": row["observation_id"],
        "document": row["document"],
        "document_sha256": row["document_sha256"],
        "shard_sha256": row["shard_sha256"],
        "approval": row["approval_ref"],
        "rule": row["rule_id"],
        "receipt": json.loads(row["receipt"]),
    }
    return SecObservation(
        fact,
        RESEARCH if expanded else EXISTING,
        definition,
        acceptance,
        visible,
        min(visible_until) if visible_until else None,
        json.dumps(reference, sort_keys=True),
    ), None


def observations(db, *, expanded):
    seen, rejects, allowed = set(), Counter(), []
    counts = Counter()
    for row in interval_candidates(db, expanded):
        key = row["filing"], row["observation_id"]
        require(key not in seen, "TASK100_DUPLICATE_ORIGINAL_WITNESS")
        seen.add(key)
        counts[row["metric"]] += 1
        try:
            item, reason = observation(row, expanded)
        except (ValueError, TypeError, InvalidOperation) as exc:
            item, reason = None, str(exc).split("\n", 1)[0]
        if item is None:
            rejects[f"{row['metric']}:{reason}"] += 1
        else:
            allowed.append(item)
    issuers = dict(db.execute("SELECT cik,min(issuer) FROM filing GROUP BY cik").fetchall())
    filings = dict(
        db.execute(
            "SELECT CASE WHEN acceptance IS NULL OR acceptance='' THEN 'ACCEPTANCE_UNVERIFIED' "
            "ELSE 'ACCEPTANCE_RECORDED' END, count(*) FROM filing GROUP BY 1"
        ).fetchall()
    )
    return (
        allowed,
        {
            "input_by_metric": dict(counts),
            "excluded": dict(rejects),
            "filing_acceptance": filings,
        },
        issuers,
    )


def book(rows, mode):
    allowed = [r for r in rows if r.status == EXISTING or mode == EXPANDED]
    ambiguous, witnesses, filings = set(), {}, {}
    for row in allowed:
        fact = row.fact
        k = fact_key(fact)
        stamp_key = fact.cik, fact.accession_number
        require(
            filings.get(stamp_key, row.acceptance) == row.acceptance,
            "TASK100_CONFLICTING_FILING_ACCEPTANCE",
        )
        filings[stamp_key] = row.acceptance
        if k in witnesses and witnesses[k] != (row.visible_from, row.visible_until):
            ambiguous.add(k)
        witnesses[k] = row.visible_from, row.visible_until
    ledger = Availability(
        {
            k: Witness("published-SEC-research", start, end, "FIRST_ORIGINAL")
            for k, (start, end) in witnesses.items()
            if k not in ambiguous
        },
        filings,
    )
    return SecBook(allowed, mode, ledger.assess)


def market_binding(path):
    if path is None:
        return None
    path = path.absolute()
    file_state(path)
    digest, manifest = pinned_json(path)
    require(
        manifest["contract"] == MARKET_CONTRACT
        and manifest["purpose"] == "RESEARCH_ONLY"
        and all(manifest[key] is False for key in GATES)
        and manifest["provider"] == "alpaca"
        and manifest["feed"] == "sip"
        and manifest["adjustment"] == "all"
        and manifest["timeframe"] == "1d"
        and isinstance(manifest["independent_review_reference"], str)
        and manifest["independent_review_reference"].strip()
        and set(manifest["files"]) == {"universe.json", "daily_bars.csv"},
        "TASK100_QUALIFIED_MARKET_REVIEW_REQUIRED",
    )
    roles = {
        name: {
            "path": str(path.with_name(name)),
            "sha256": value,
            "file_state": file_state(path.with_name(name)),
        }
        for name, value in manifest["files"].items()
    }
    return {"manifest": str(path), "sha256": digest, "contract": manifest, "files": roles}


def market_inputs(binding, issuers, end, *, warmup=320):
    contract = binding["contract"]
    start, stop = (
        date.fromisoformat(contract[field]) for field in ("requested_start", "requested_end")
    )
    require(START <= start <= stop <= end, "TASK100_MARKET_SCOPE_OUTSIDE_SEC_HISTORY")
    files = binding["files"]
    _, identities = pinned_json(
        Path(files["universe.json"]["path"]), files["universe.json"]["sha256"]
    )
    securities, used_ciks = {}, set()
    for item in identities:
        company = CompanyIdentity.model_validate(item["company"])
        epoch = SymbolIdentityEpoch.from_record(item["epoch"])
        scope = item["security_type"]
        require(
            company.symbol not in securities
            and company.cik not in used_ciks
            and (
                scope == "COMMON_STOCK"
                and company.cik in issuers
                or scope == "ETF_BENCHMARK"
                and company.symbol == "SPY"
            )
            and item["actions_status"] == "VERIFIED_PRICE_EPS_SHARES_AND_EVENT_COVERAGE"
            and item["listing_status"] == "VERIFIED_LISTING_AND_EXIT_BOUNDS",
            "TASK100_MARKET_SCOPE_IDENTITY_OR_ACTION_MISMATCH",
        )
        securities[company.symbol] = Security(company, epoch, item["actions_reference"])
        used_ciks.add(company.cik)
    prices = files["daily_bars.csv"]
    raw = Path(prices["path"]).read_bytes()
    require(sha256(raw).hexdigest() == prices["sha256"], "TASK100_MARKET_HASH_MISMATCH")
    market, invalid = defaultdict(dict), Counter()
    earliest = daily_warmup_start(start, warmup)
    days = set(trading_sessions_between(earliest, stop))
    visited = set()
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")):
        symbol = row["symbol"]
        security = securities.get(symbol)
        day = date.fromisoformat(row["session"])
        if not earliest <= day <= stop:
            continue
        key = symbol, day
        require(
            security is not None
            and row["security_id"] == security.epoch.stable_security_identity
            and security.epoch.contains(day)
            and row["source_reference"].strip()
            and key not in visited,
            "TASK100_BAR_SECURITY_OR_SOURCE_CONFLICT",
        )
        visited.add(key)
        try:
            typed = DailyBar.model_validate(
                {
                    key: row[key]
                    for key in (
                        "symbol",
                        "timestamp",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                    )
                }
            )
            validate_market_bar(typed)
            require(
                day in days and current_session_observation(typed, day) == "OBSERVATION_PRESENT",
                "INVALID_SESSION_BAR",
            )
        except (ValueError, InvalidOperation):
            invalid[symbol] += 1
        else:
            market[symbol][day] = typed
    return start, stop, securities, dict(market), dict(invalid)
