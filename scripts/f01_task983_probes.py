"""Small synthetic boundary, ranking and execution regressions for Task 9.8.3."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import f01_task982_probes as fixtures
from f01_task983_pit import AVAILABLE, NY, Availability, ReaderOverlay, Witness, fact_key

from trading_system.champion import champion_ranking, run_champion_backtest
from trading_system.data.database import Database
from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.fundamentals.metrics import build_ttm, calculate_fundamental_metrics
from trading_system.fundamentals.semantic import Amendment
from trading_system.models.fundamentals import (
    BalanceSheetSnapshot,
    CompanyIdentity,
    TTMFundamentals,
)
from trading_system.models.market_data import DailyBar
from trading_system.shadow.inputs import LocalInputs
from trading_system.shadow.qualification import qualified_forward_screen

SESSION = fixtures.SESSION
SYMBOL = "AAA"
CIK = fixtures.CIK
TAG = "NetCashProvidedByUsedInOperatingActivities"
MICROSECOND = timedelta(microseconds=1)


def ocf_facts():
    periods = (
        (date(2023, 1, 1), date(2023, 3, 31)),
        (date(2023, 4, 1), date(2023, 6, 30)),
        (date(2023, 7, 1), date(2023, 9, 30)),
        (date(2023, 10, 1), date(2023, 12, 31)),
    )
    return [
        fixtures.fact(
            "operating_cash_flow",
            TAG,
            "10",
            accession_number=f"0000000123-24-{i:06d}",
            period_start=start,
            period_end=end,
            filed=end + timedelta(days=2),
        )
        for i, (start, end) in enumerate(periods, 1)
    ]


def availability(facts, stamps, *, omitted=(), links=None):
    filings = {(f.cik, f.accession_number): stamps[f.accession_number] for f in facts}
    witnesses = {
        fact_key(f): Witness(
            f"synthetic-original/{f.accession_number}/{f.tag}",
            filings[f.cik, f.accession_number],
            original_version=f.accession_number,
        )
        for f in facts
        if f not in omitted
    }
    return Availability(witnesses, filings, links=links)


def boundary_probes():
    scenarios = (
        ("PRE_MARKET", date(2024, 1, 2), datetime(2024, 1, 2, 13, tzinfo=UTC)),
        ("INTRADAY", date(2024, 1, 2), datetime(2024, 1, 2, 18, tzinfo=UTC)),
        ("EXACT_CLOSE", date(2024, 1, 2), datetime(2024, 1, 2, 21, tzinfo=UTC)),
        ("AFTER_CLOSE", date(2024, 1, 2), datetime(2024, 1, 2, 21, tzinfo=UTC) + MICROSECOND),
        ("BEFORE_DST", date(2024, 3, 8), datetime(2024, 3, 8, 20, 30, tzinfo=UTC)),
        ("AFTER_DST", date(2024, 3, 11), datetime(2024, 3, 11, 20, 30, tzinfo=UTC)),
        ("EARLY_CLOSE", date(2024, 7, 3), datetime(2024, 7, 3, 17, 30, tzinfo=UTC)),
        ("HOLIDAY", date(2024, 7, 3), datetime(2024, 7, 4, 17, tzinfo=UTC)),
        ("WEEKEND", date(2024, 7, 5), datetime(2024, 7, 6, 17, tzinfo=UTC)),
    )
    records = []
    for label, session, accepted in scenarios:
        opening, close = regular_session_bounds(session)
        filing_day = accepted.astimezone(NY).date()
        item = ocf_facts()[-1].model_copy(update={"filed": filing_day})
        ledger = availability([item], {item.accession_number: accepted})
        days = trading_sessions_between(session, session + timedelta(days=7))
        first = next(
            day
            for day in days
            if ledger.assess([item], regular_session_bounds(day)[1])[item] == AVAILABLE
        )
        records.append(
            {
                "case": label,
                "session": session,
                "session_open": opening,
                "session_close": close,
                "acceptance": accepted,
                "strict_at_close": ledger.assess([item], close)[item],
                "boundary": [
                    ledger.assess([item], instant)[item]
                    for instant in (accepted - MICROSECOND, accepted, accepted + MICROSECOND)
                ],
                "first_eligible_close": first,
            }
        )
    return records


def version_probes():
    original = ocf_facts()[-1]
    later_day = SESSION + timedelta(days=1)
    first_time, later_time = (
        datetime(2024, 1, 2, 19, tzinfo=UTC),
        datetime(2024, 1, 3, 19, tzinfo=UTC),
    )
    revision = original.model_copy(
        update={
            "value": Decimal(20),
            "filed": later_day,
            "form": "10-Q/A",
            "accession_number": fixtures.AMENDMENT,
        }
    )
    cases = (
        (
            "LINKED_AMENDMENT",
            revision,
            {(CIK, revision.accession_number): Amendment(original.accession_number, "test-review")},
        ),
        ("UNLINKED_AMENDMENT", revision, {}),
        ("LATER_REGULAR_RESTATEMENT", revision.model_copy(update={"form": "10-Q"}), {}),
        (
            "SAME_VALUE_COMPARISON",
            revision.model_copy(
                update={
                    "form": "10-Q",
                    "value": original.value,
                }
            ),
            {},
        ),
    )
    results = {}
    for label, newer, links in cases:
        stamps = {original.accession_number: first_time, newer.accession_number: later_time}
        ledger = availability([original, newer], stamps, links=links)
        results[label] = []
        for cutoff in (later_time - MICROSECOND, later_time):
            decisions = ledger.assess([original, newer], cutoff)
            results[label].append(
                [ledger.describe(f, cutoff, decisions[f]) for f in (original, newer)]
            )
    return results


def score_from_ocf(config, ocf, session):
    metrics = calculate_fundamental_metrics(
        TTMFundamentals(operating_cash_flow=ocf),
        TTMFundamentals(),
        BalanceSheetSnapshot(),
        BalanceSheetSnapshot(),
        None,
    )
    candidate = fixtures.record(
        config,
        SYMBOL,
        roic=0.30,
        operating_cash_flow_positive=metrics.operating_cash_flow_positive,
        operating_cash_flow_growth=None,
    )
    other = fixtures.record(config, "BBB", roic=0.08)
    rows = tuple(
        r.model_copy(
            update={
                "as_of": session,
                "technical": r.technical.model_copy(update={"market_session": session}),
            }
        )
        for r in (candidate, other)
    )
    return fixtures.screen(*rows).model_copy(update={"as_of": session})


def outcome(report, config, *, forward=False):
    ranked = champion_ranking(report, config)
    readiness = None
    if forward:
        ranked, readiness = qualified_forward_screen(report, report.as_of, config)
    candidates = [
        {
            "symbol": row.symbol,
            "eligible": row.eligible,
            "rank": row.rank,
            "quality": row.scores.quality.score,
            "valuation": row.scores.valuation.score,
            "f_score": row.scores.total,
            "reasons": list(row.exclusion_reasons),
            "ocf_positive": row.fundamentals.operating_cash_flow_positive,
        }
        for row in sorted(ranked.records, key=lambda row: row.symbol)
    ]
    return {"candidates": candidates, "forward_qualification": readiness}


def synthetic(config, directory):
    path = directory / "pit.sqlite3"
    db = Database(path)
    db.initialize()
    db.upsert_company(CompanyIdentity(cik=CIK, symbol=SYMBOL, name="Synthetic AAA"))
    facts = ocf_facts()
    db.upsert_facts(facts)
    sessions = trading_sessions_between(SESSION, date(2024, 1, 23))
    db.upsert_bars(
        DailyBar(
            symbol=symbol,
            timestamp=datetime.combine(day, datetime.min.time(), UTC),
            open=100,
            high=101,
            low=99,
            close=100,
            volume=10_000,
        )
        for day in sessions
        for symbol in (SYMBOL, "BBB", "SPY")
    )
    _, close = regular_session_bounds(SESSION)
    release = close + timedelta(hours=1)
    stamps = {f.accession_number: datetime.combine(f.filed, release.time(), UTC) for f in facts}
    bound = availability(facts, stamps)
    pre_close = availability(facts, stamps | {facts[-1].accession_number: close - MICROSECOND})
    results, rows, scenarios = {}, [], {}
    # Compare the actual legacy queries on the same facts, without forward I/O.
    with LocalInputs(path).snapshot() as local:
        for name, reader in (("Database", db), ("LocalInputs", local)):
            legacy = reader.facts_available_as_of(SYMBOL, SESSION)
            for label, cutoff, evidence, raw in (
                ("close", close, bound, legacy),
                ("release_minus_one_us", release - MICROSECOND, bound, legacy),
                ("release", release, bound, legacy),
                ("release_plus_one_us", release + MICROSECOND, bound, legacy),
                ("published_at_close", close, pre_close, legacy),
                (
                    "missing_acceptance",
                    close,
                    availability(facts, stamps | {facts[-1].accession_number: None}),
                    legacy,
                ),
                (
                    "missing_accounting",
                    release,
                    availability(facts, stamps, omitted=[facts[-1]]),
                    legacy,
                ),
                (
                    "attested_zero",
                    release,
                    availability(
                        zero := [f.model_copy(update={"value": Decimal(0)}) for f in facts], stamps
                    ),
                    zero,
                ),
            ):
                strict = ReaderOverlay(reader, evidence, "strict").at(raw, SYMBOL, cutoff)
                for mode, available in (("legacy", raw), ("strict", strict)):
                    ocf = build_ttm(available, SESSION).operating_cash_flow
                    report = score_from_ocf(config, ocf, SESSION)
                    result = outcome(report, config, forward=name == "LocalInputs")
                    scenarios[name, label, mode] = report
                    rows.append(
                        {
                            "scope": "SYNTHETIC",
                            "reader": name,
                            "case": label,
                            "mode": mode,
                            "cutoff": cutoff,
                            "ocf": ocf,
                            **result,
                        }
                    )

    class OneSignal:
        def __init__(self, report):
            self.report = report

        def screen(self, session):
            return (
                self.report
                if session == SESSION
                else fixtures.screen().model_copy(update={"as_of": session})
            )

    for label in ("close", "published_at_close"):
        results[label] = {}
        for mode in ("legacy", "strict"):
            result = run_champion_backtest(
                db,
                config,
                sessions[0],
                sessions[-1],
                screen_source=OneSignal(scenarios["Database", label, mode]),
            )
            results[label][mode] = {
                "positions": [p.model_dump(mode="json") for p in result.positions],
                "trades": [t.model_dump(mode="json") for t in result.trades],
                "equity": [e.model_dump(mode="json") for e in result.equity_curve],
            }
    return rows, results
