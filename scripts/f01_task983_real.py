"""Bound and deliberately small historical checks on existing read-only evidence."""

import gzip
import hashlib
import io
import json
import sqlite3
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal

from f01_readiness_inventory import read_database
from f01_task971_coverage import concept_alias
from f01_task983_pit import AVAILABLE, METRICS, Availability, ReaderOverlay, Witness, fact_key
from f01_task983_probes import outcome

from trading_system.data.database import Database, _fact_from_row
from trading_system.data.market_sessions import regular_session_bounds
from trading_system.fundamentals.metrics import build_ttm
from trading_system.strategy.screener import Screener

SYMBOLS = ("AAPL", "ACN", "CAT", "COST", "LLY", "MSFT", "NVDA")
PEER_LIMIT_PER_GROUP = 16
CASES = (
    "AFTER_CLOSE_OCF",
    "AFTER_CLOSE_OTHER",
    "REGULAR_SESSION",
    "PRE_MARKET",
    "NON_SESSION",
    "AMENDMENT",
    "ACCEPTANCE_UNVERIFIED",
)


def stamp(value):
    if not value:
        return None
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        return None
    return result


class Archive(Database):
    """Run standard Screener reads on the already-pinned archived connection."""

    def __init__(self, path, connection):
        super().__init__(path)
        self.connection = connection

    @contextmanager
    def connect(self):
        yield self.connection

    read_only = connect

    def unresolved_sec_identity_conflict_symbols(self):
        # The archived U0 universe already fixes membership. This is not a forward gate.
        return set()


def original_witnesses(db, companies, latest, approval_sha):
    ciks = tuple(company.cik for company in companies)
    marks = ",".join("?" for _ in ciks)
    filings = {}
    for row in db.execute(
        f"""
        SELECT filing,cik,filed,acceptance,form,original_status,receipt
        FROM filing WHERE cik IN ({marks}) AND filed<=? ORDER BY filed,filing
    """,
        (*ciks, latest),
    ):
        if row["original_status"] == "ORIGINAL_VERIFIED" and row["receipt"]:
            filings[row["cik"], row["filing"].split("/", 1)[1]] = dict(row)
    witnesses, ambiguous = {}, set()
    # Apply the published Task-9.8 interval projection on only the scoped version
    # rows. CROSS JOIN keeps the lookup keyed on observation(filing, observation_id).
    for row in db.execute(
        f"""
        WITH first_versions AS MATERIALIZED (
            SELECT cik,filing,form,filed,visible_until
            FROM filing_versions
            WHERE cik IN ({marks}) AND filed<=? AND version_number=1
              AND form IN ('10-K','10-Q','20-F','40-F')
        )
        SELECT v.cik,v.filing,o.metric,o.concept,o.unit_class,o.value,o.period_start,o.period_end,
               v.filed,v.form,o.authority,o.observation_id,o.visible_from,
               v.visible_until AS version_until,
               (SELECT min(revision.visible_from)
                FROM observation revision
                WHERE revision.comparison_aspect=o.comparison_aspect
                  AND revision.visible_from>o.visible_from AND revision.filing<>o.filing
                  AND revision.value_key<>o.value_key
                  AND revision.technical='TECHNICALLY_VERIFIED') AS revision_until
        FROM first_versions v CROSS JOIN observation o ON o.filing=v.filing
        WHERE o.in_range=1 AND o.accounting='ACCOUNTING_QUALIFIED' AND o.conflict=0
          AND o.pit='PIT_EVIDENCE_VERIFIED' AND o.current_period=1
          AND o.visible_from IS NOT NULL
          AND (v.visible_until IS NULL OR v.visible_until > o.visible_from)
          AND o.authority LIKE '%"E11_RESEARCH_ONLY"%'
    """,
        (*ciks, latest),
    ):
        authority = json.loads(row["authority"])
        if (
            authority.get("authority") != "E11_RESEARCH_ONLY"
            or authority.get("approval_sha256") != approval_sha
        ):
            continue
        metric, unit = row["metric"], row["unit_class"]
        if metric not in METRICS or unit not in {"USD", "shares"}:
            continue
        accession = row["filing"].split("/", 1)[1]
        filing = filings.get((row["cik"], accession))
        if filing is None:
            continue
        acceptance = stamp(filing["acceptance"])
        visible = stamp(row["visible_from"])
        if acceptance is None or visible is None or visible < acceptance:
            continue
        taxonomy, tag = concept_alias(row["concept"])
        start = date.fromisoformat(row["period_start"]) if row["period_start"] else None
        key = (
            row["cik"],
            metric,
            unit,
            start,
            date.fromisoformat(row["period_end"]),
            taxonomy,
            tag,
            Decimal(row["value"]),
            date.fromisoformat(row["filed"]),
            row["form"],
            accession,
        )
        ends = tuple(x for field in ("version_until", "revision_until") if (x := stamp(row[field])))
        witness = Witness(
            f"{row['filing']}/{row['observation_id']}:{authority['reference']}",
            visible,
            min(ends) if ends else None,
            "BOUND_FIRST_ORIGINAL_INTERVAL",
        )
        if key in witnesses and witnesses[key] != witness:
            ambiguous.add(key)
        witnesses[key] = witness
    return filings, {k: v for k, v in witnesses.items() if k not in ambiguous}


def classify(filed, session, accepted, opening, close, metrics, form):
    labels = []
    if form.endswith("/A"):
        labels.append("AMENDMENT")
    if filed != session:
        labels.append("NON_SESSION")
    if accepted is None:
        labels.append("ACCEPTANCE_UNVERIFIED")
    elif accepted > close:
        labels.append(
            "AFTER_CLOSE_OCF" if "operating_cash_flow" in metrics else "AFTER_CLOSE_OTHER"
        )
    elif opening <= accepted <= close:
        labels.append("REGULAR_SESSION")
    else:
        labels.append("PRE_MARKET")
    return labels


def incidence(filings, snapshots, calendar, witness_keys, start, end):
    dates = sorted(calendar)
    results = []
    for (cik, accession), row in filings.items():
        filed = row["filed"]
        if not start <= filed <= end:
            continue
        i = bisect_left(dates, filed)
        if i >= len(dates):
            continue
        session = dates[i]
        opening, close = calendar[session]
        records = [f for f in snapshots[cik, accession] if f.filed.isoformat() == filed]
        metrics = sorted({f.metric for f in records})
        accepted = stamp(row["acceptance"])
        results.append(
            {
                "cik": cik,
                "accession": accession,
                "form": row["form"],
                "filed": filed,
                "first_filed_day_session": session,
                "close": close,
                "acceptance": accepted,
                "legacy_rows": len(records),
                "metrics": metrics,
                "matched_E11_original_rows": sum(fact_key(f) in witness_keys for f in records),
                "categories": classify(
                    filed, session, accepted, opening, close, metrics, row["form"]
                ),
            }
        )
    return results


def peer_support(path, sha, sessions):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("TASK983_ARCHIVED_PEER_PROVENANCE_CHANGED")
    peers = defaultdict(set)
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as file:
        for line in file:
            row = json.loads(line)
            session = row["session"]
            if session in sessions and set(SYMBOLS).intersection(row["members"]):
                peers[session].update(sorted(row["members"])[:PEER_LIMIT_PER_GROUP])
    return peers


def real_screen(source, config, companies, ledger, session, cutoff):
    outcomes = {}
    for mode in ("legacy", "strict", "timing_sensitivity"):
        reader = ReaderOverlay(source, ledger, mode, companies=companies)
        raw = Screener(reader, config).run(session, now=cutoff, use_market_snapshots=False)
        result = outcome(raw, config)
        for item, stock in zip(
            result["candidates"], sorted(raw.records, key=lambda x: x.symbol), strict=True
        ):
            facts = reader.used.get(stock.symbol, ())
            end = stock.technical.market_session or session
            item["ttm_ocf"] = build_ttm(list(facts), end).operating_cash_flow
            item["features"] = stock.fundamentals.model_dump(mode="json")
            item["fact_counts"] = dict(Counter(reader.observed.get(stock.symbol, {}).values()))
        outcomes[mode] = [row for row in result["candidates"] if row["symbol"] in SYMBOLS]
        if mode == "strict":
            # A missing auxiliary peer can affect the rank and score of a focal issuer.
            unresolved_peers = any(
                status not in {AVAILABLE, "NOT_YET_PUBLISHED"}
                for symbol, facts in reader.observed.items()
                if symbol not in SYMBOLS
                for status in facts.values()
            )
            for row in outcomes[mode]:
                row["unresolved_peer_evidence"] = unresolved_peers
    return outcomes


def evaluate(snapshot, snapshot_sha, quality, quality_sha, approval_sha, config, *, peers):
    file_bindings = {}
    with read_database(snapshot, file_bindings, snapshot_sha) as db:
        db.row_factory = sqlite3.Row
        archive = Archive(snapshot, db)
        universe = {c.symbol: c for c in archive.list_tradable_companies()}
        companies = [universe[symbol] for symbol in SYMBOLS if symbol in universe]
        if {c.symbol for c in companies} != set(SYMBOLS):
            raise ValueError("TASK983_ARCHIVED_ISSUER_SCOPE_CHANGED")
        calendar = {
            session: (stamp(opening), stamp(close))
            for session, opening, close in db.execute(
                "SELECT session,open_utc,close_utc FROM snapshot_calendar WHERE historical=1"
            )
        }
        start, end = min(calendar), max(calendar)
        with read_database(quality, file_bindings, quality_sha) as evidence:
            evidence.row_factory = sqlite3.Row
            filings, witnesses = original_witnesses(evidence, companies, end, approval_sha)
        ledger = Availability(
            witnesses, {key: stamp(row["acceptance"]) for key, row in filings.items()}
        )
        snapshots = defaultdict(list)
        for company in companies:
            for row in db.execute(
                "SELECT * FROM fundamental_facts WHERE symbol=? AND filed BETWEEN ? AND ?",
                (company.symbol, start, end),
            ):
                fact = _fact_from_row(row)
                if fact.cik == company.cik and fact.metric in METRICS:
                    snapshots[fact.cik, fact.accession_number].append(fact)
        rows = incidence(filings, snapshots, calendar, witnesses, start, end)
        first = {
            category: next(
                (row for row in rows if row["legacy_rows"] and category in row["categories"]), None
            )
            for category in CASES
        }
        sessions = {row["first_filed_day_session"] for row in first.values() if row is not None}
        archived_peers = peer_support(*peers, sessions)
        comparison_universes = {}
        comparisons = {}
        for label in sorted(sessions):
            day = date.fromisoformat(label)
            if calendar[label] != regular_session_bounds(day):
                raise ValueError(f"TASK983_ARCHIVED_SESSION_BOUNDARY_MISMATCH: {label}")
            membership = sorted((set(SYMBOLS) | archived_peers[label]) & universe.keys())
            comparison_universes[label] = membership
            comparisons[label] = real_screen(
                archive, config, [universe[s] for s in membership], ledger, day, calendar[label][1]
            )
        diagnostics = {
            "scope": "ARCHIVED_FIXED_SEVEN_ISSUER_RESEARCH_SLICE",
            "period": [start, end],
            "official_sessions": len(calendar),
            "issuers": {c.symbol: c.cik for c in companies},
            "date_aligned_verified_filings": len(rows),
            "filings_matching_archived_legacy_rows": sum(bool(r["legacy_rows"]) for r in rows),
            "verified_original_witness_keys": len(witnesses),
            "category_examples": first,
            "comparison_universes": comparison_universes,
            "archived_peer_cap_per_group": PEER_LIMIT_PER_GROUP,
            "source_files": file_bindings,
            "legacy_filings_without_verified_original": sum(
                key not in filings for key in snapshots if snapshots[key]
            ),
        }
    return rows, comparisons, diagnostics
