"""Reproduce Champion F behavior with local, synthetic observations."""

import warnings
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from pydantic import ValidationError

from trading_system.champion import champion_ranking, run_champion_backtest
from trading_system.data.database import Database
from trading_system.data.market_sessions import trading_sessions_between
from trading_system.fundamentals.canonical_research import CanonicalResearchReader, values
from trading_system.fundamentals.metrics import (
    balance_sheet_as_of,
    build_ttm,
    calculate_fundamental_metrics,
    shares_outstanding_as_of,
)
from trading_system.fundamentals.semantic import TOTAL_DEBT, Amendment, Evidence
from trading_system.models.fundamentals import (
    BalanceSheetSnapshot,
    CompanyIdentity,
    FundamentalFact,
    FundamentalMetrics,
    TTMFundamentals,
)
from trading_system.models.market_data import DailyBar
from trading_system.models.scores import ScoreBreakdown, StockScores
from trading_system.models.screening import ScreenRecord, ScreenReport
from trading_system.models.signals import TechnicalSnapshot
from trading_system.shadow.inputs import LocalInputs
from trading_system.shadow.qualification import qualified_forward_screen
from trading_system.strategy.scoring import PeerPercentiles, score_quality, score_valuation
from trading_system.strategy.screener import Screener

SESSION = date(2024, 1, 2)
PERIOD = date(2023, 9, 30)
CIK = "0000000123"
ORIGINAL = "0000000123-24-000001"
AMENDMENT = "0000000123-24-000002"
MEDIANS = {"pe": 25, "ev_to_ebitda": 25, "ev_to_ebit": 25}


def fact(metric, tag, value, **overrides):
    return FundamentalFact(
        **(
            {
                "cik": CIK,
                "symbol": "AAA",
                "metric": metric,
                "tag": tag,
                "value": Decimal(value),
                "unit": "USD",
                "period_end": PERIOD,
                "filed": SESSION,
                "form": "10-Q",
                "accession_number": ORIGINAL,
            }
            | overrides
        )
    )


def exact(value):
    return str(value) if value is not None else None


def record(config, symbol, **overrides):
    metrics = FundamentalMetrics(
        **(
            {
                "revenue_growth": 0.30,
                "eps_growth": 0.50,
                "operating_cash_flow_growth": 0.50,
                "operating_cash_flow_positive": True,
                "operating_margin": 0.35,
                "roic": -0.10,
                "debt_to_ebitda": 0,
                "pe": 10,
                "ev_to_ebitda": 10,
                "ev_to_ebit": 10,
                "fcf_yield": 0.15,
                "market_cap": Decimal("2000000000"),
            }
            | overrides
        )
    )
    scores = StockScores(
        quality=score_quality(metrics, {}, config.scores),
        valuation=score_valuation(metrics, MEDIANS, {}, config.scores),
        opportunity=ScoreBreakdown(
            name="opportunity", score=5, factors=(), available_factor_count=0
        ),
        timing=ScoreBreakdown(name="timing", score=5, factors=(), available_factor_count=0),
        total=40,
    )
    return ScreenRecord(
        symbol=symbol,
        name=symbol,
        as_of=SESSION,
        average_dollar_volume_20d=20_000_000,
        estimated_market_cap=2_000_000_000,
        market_history_count=320,
        current_market_observation="OBSERVATION_PRESENT",
        fundamentals=metrics,
        scores=scores,
        exclusion_reasons=tuple(Screener(None, config)._hard_filter_exclusions(metrics, scores)),
        technical=TechnicalSnapshot(
            market_session=SESSION,
            price=100,
            sma20=95,
            sma50=90,
            sma200=80,
            sma20_rising=True,
            momentum126=0.2,
            drawdown_52w=-0.01,
            atr14=2,
        ),
    )


def screen(*rows):
    return ScreenReport(
        as_of=SESSION,
        generated_at="2024-01-02T21:00:00+00:00",
        analyzed_count=len(rows),
        eligible_count=0,
        records=rows,
    )


def score_probe(config):
    full = record(config, "AAA")
    competitor = record(config, "BBB", roic=0.09)
    missing = record(config, "AAA", roic=None)
    several = record(
        config,
        "AAA",
        roic=None,
        debt_to_ebitda=None,
        operating_margin=None,
        pe=None,
        ev_to_ebitda=None,
        ev_to_ebit=None,
    )

    def outcome(row):
        source = screen(row, competitor)
        ranked = champion_ranking(source, config)
        forward, qualification = qualified_forward_screen(source, SESSION, config)
        return {
            "quality": row.scores.quality.score,
            "valuation": row.scores.valuation.score,
            "effective_quality_weights": {
                f.name: f.effective_weight for f in row.scores.quality.factors
            },
            "legacy_rank": [r.symbol for r in ranked.records if r.eligible],
            "forward_rank": [r.symbol for r in forward.records if r.eligible],
            "qualification": qualification,
        }

    ocf = {}
    for label, inputs in (
        ("MISSING", {}),
        ("NULL", {"operating_cash_flow": None}),
        ("ZERO", {"operating_cash_flow": 0}),
        ("POSITIVE", {"operating_cash_flow": 1}),
    ):
        metrics = calculate_fundamental_metrics(
            TTMFundamentals(**inputs),
            TTMFundamentals(),
            BalanceSheetSnapshot(),
            BalanceSheetSnapshot(),
            None,
        )
        row = record(
            config,
            "AAA",
            operating_cash_flow_positive=metrics.operating_cash_flow_positive,
            operating_cash_flow_growth=None,
        )
        ocf[label] = {
            "ocf_positive": metrics.operating_cash_flow_positive,
            "factor": next(
                f.score for f in row.scores.quality.factors if f.name == "operating_cash_flow"
            ),
            **outcome(row),
        }
    fallback = record(config, "AAA", ev_to_ebitda=None).scores.valuation
    return {
        "complete": outcome(full),
        "optional_roic_missing": outcome(missing),
        "multiple_missing": outcome(several),
        "ocf": ocf,
        "valuation_fallback": next(
            f.model_dump() for f in fallback.factors if f.name == "relative_ev_ebitda"
        ),
    }


def execution_probe(config, directory):
    """Measure which synthetic order the missing factor promotes at one-slot capacity."""
    sessions = trading_sessions_between(SESSION, date(2024, 1, 23))
    db = Database(directory / "trades.sqlite3")
    db.initialize()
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
        for symbol in ("AAA", "BBB", "SPY")
    )
    competitor = record(config, "BBB", roic=0.09)

    class FixtureScreen:
        def __init__(self, candidate):
            self.candidate = candidate

        def screen(self, day):
            if day == SESSION:
                return screen(self.candidate, competitor)
            return screen().model_copy(update={"as_of": day})

    results = {}
    for label, assumptions in (("complete", {}), ("missing_roic", {"roic": None})):
        result = run_champion_backtest(
            db,
            config,
            sessions[0],
            sessions[-1],
            screen_source=FixtureScreen(record(config, "AAA", **assumptions)),
        )
        results[label] = [
            {
                "symbol": p.symbol,
                "entry_date": p.entry_date.isoformat(),
                "exit_date": p.exit_date.isoformat(),
                "quantity": p.initial_quantity,
                "entry_price": p.entry_price,
                "exit_price": p.exit_price,
                "exit_reason": p.exit_reason,
            }
            for p in result.positions
        ]
    return results


def value_probe(config):
    stale = date(2020, 9, 30)
    shares = fact("shares_outstanding", "EntityCommonStockSharesOutstanding", "100", unit="shares")
    cash = fact(
        "cash",
        "CashAndCashEquivalentsAtCarryingValue",
        "12",
        unit="EUR",
        period_start=date(2023, 7, 1),
    )
    debt = fact("debt_current", "LongTermDebtCurrent", "15")
    ends = (date(2020, 3, 31), date(2020, 6, 30), stale, date(2020, 12, 31))
    starts = (date(2020, 1, 1), date(2020, 4, 1), date(2020, 7, 1), date(2020, 10, 1))
    old_flows = [
        fact(
            "operating_cash_flow",
            "NetCashProvidedByUsedInOperatingActivities",
            "10",
            period_start=start,
            period_end=end,
            filed=end + timedelta(days=30),
            unit="EUR",
        )
        for start, end in zip(starts, ends, strict=True)
    ]
    invalid_facts = {}
    invalid_metrics = {}
    for value in ("NaN", "Infinity", "-Infinity"):
        try:
            fact("cash", "CashAndCashEquivalentsAtCarryingValue", value)
        except ValidationError:
            invalid_facts[value] = "REJECTED"
        else:
            invalid_facts[value] = "ACCEPTED"
        row = record(config, "AAA", roic=float(value), ev_to_ebitda=float(value))
        invalid_metrics[value] = {
            "roic_score": next(f.score for f in row.scores.quality.factors if f.name == "roic"),
            "ev_score": next(
                f.score for f in row.scores.valuation.factors if f.name == "relative_ev_ebitda"
            ),
        }
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # quantile of nonfinite peer input
        clean = PeerPercentiles.prepare([1.0, 2.0, 3.0], config.scores)
        polluted = PeerPercentiles.prepare([1.0, 2.0, 3.0, float("inf")], config.scores)
    return {
        "recent_shares": str(shares_outstanding_as_of([shares], SESSION).value),
        "stale_shares": shares_outstanding_as_of(
            [shares.model_copy(update={"period_end": stale})], SESSION
        )
        is None,
        "invalid_share_unit": shares_outstanding_as_of(
            [shares.model_copy(update={"unit": "USD"})], SESSION
        )
        is None,
        "legacy_cash_with_eur_duration": exact(balance_sheet_as_of([cash], SESSION).cash),
        "legacy_cash_with_future_period": exact(
            balance_sheet_as_of(
                [cash.model_copy(update={"period_end": SESSION + timedelta(days=1)})], SESSION
            ).cash
        ),
        "stale_eur_ocf_ttm": exact(build_ttm(old_flows, SESSION).operating_cash_flow),
        "stale_usd_ocf_ttm": exact(
            build_ttm(
                [f.model_copy(update={"unit": "USD"}) for f in old_flows], SESSION
            ).operating_cash_flow
        ),
        "partial_debt": balance_sheet_as_of([debt], SESSION).total_debt,
        "nonfinite_source_values": invalid_facts,
        "nonfinite_derived_values": invalid_metrics,
        "clean_peer_percentile": clean.score(2.0),
        "peer_percentile_with_infinity": polluted.score(2.0),
    }


def ocf_visibility(config, db, close, accepted):
    quarters = [
        (date(2023, 1, 1), date(2023, 3, 31)),
        (date(2023, 4, 1), date(2023, 6, 30)),
        (date(2023, 7, 1), date(2023, 9, 30)),
        (date(2023, 10, 1), date(2023, 12, 31)),
    ]
    flows = [
        fact(
            "operating_cash_flow",
            "NetCashProvidedByUsedInOperatingActivities",
            "10",
            period_start=start,
            period_end=end,
            filed=end + timedelta(days=2),
            accession_number=f"0000000123-23-{i + 1:06d}",
        )
        for i, (start, end) in enumerate(quarters)
    ]
    db.upsert_facts(flows)
    acceptance = {
        f.accession_number: datetime.combine(f.filed, accepted.time(), UTC) for f in flows
    }
    research = CanonicalResearchReader(
        flows,
        cik=CIK,
        evidence=Evidence(acceptance=acceptance),
        originals=dict.fromkeys(flows, {}),
        flows={},
        debts={},
        amendments={},
        reviewed_rules=frozenset(),
    )
    at_close = build_ttm(db.facts_available_as_of("AAA", SESSION), SESSION).operating_cash_flow

    def gate(ocf):
        candidate = record(
            config,
            "AAA",
            operating_cash_flow_positive=None if ocf is None else ocf > 0,
            operating_cash_flow_growth=None,
        )
        row = champion_ranking(screen(candidate), config).records[0]
        return {"ttm_ocf": exact(ocf), "eligible": row.eligible, "reasons": row.exclusion_reasons}

    return {
        "filed_date_close": gate(at_close),
        "acceptance_bound_close": gate(
            values(research.read(close).accounting)["operating_cash_flow"]
        ),
        "acceptance_bound_after_release": gate(
            values(research.read(accepted).accounting)["operating_cash_flow"]
        ),
    }


def pit_probe(directory, config):
    original = fact("total_debt", TOTAL_DEBT, "18")
    amended = fact(
        "total_debt",
        TOTAL_DEBT,
        "25",
        accession_number=AMENDMENT,
        form="10-Q/A",
        filed=SESSION + timedelta(days=1),
    )
    db = Database(directory / "pit.sqlite3")
    db.initialize()
    db.upsert_company(CompanyIdentity(cik=CIK, symbol="AAA", name="Synthetic AAA"))
    db.upsert_facts([original, amended])
    next_day = amended.filed
    local = LocalInputs(db.path)
    with local.snapshot():
        legacy = {
            name: {
                "before_filing_day": exact(
                    balance_sheet_as_of(
                        reader.facts_available_as_of("AAA", SESSION - timedelta(days=1)), SESSION
                    ).total_debt
                ),
                "at_close_before_acceptance": exact(
                    balance_sheet_as_of(
                        reader.facts_available_as_of("AAA", SESSION), SESSION
                    ).total_debt
                ),
                "on_amendment_day": exact(
                    balance_sheet_as_of(
                        reader.facts_available_as_of("AAA", next_day), next_day
                    ).total_debt
                ),
            }
            for name, reader in (("legacy_database", db), ("forward_local_inputs", local))
        }
    close = datetime(2024, 1, 2, 21, tzinfo=UTC)
    accepted = close + timedelta(hours=1)
    revised = accepted + timedelta(days=1)

    def strict(acceptances, links, witnesses):
        reader = CanonicalResearchReader(
            [original, amended],
            cik=CIK,
            evidence=Evidence(acceptance=acceptances, amendments=links),
            originals=dict.fromkeys(witnesses, {}),
            flows={},
            debts={},
            amendments={},
            reviewed_rules=frozenset(),
        )
        return [
            exact(values(reader.read(at).accounting)["total_debt"])
            for at in (close, accepted, revised - timedelta(microseconds=1), revised)
        ]

    acceptance = {ORIGINAL: accepted, AMENDMENT: revised}
    both = (original, amended)
    return {
        "utc_cutoffs": [
            at.isoformat() for at in (close, accepted, revised - timedelta(microseconds=1), revised)
        ],
        "legacy": legacy,
        "E13_original_versions_with_link": strict(
            acceptance, {AMENDMENT: Amendment(ORIGINAL, "synthetic-reviewed-link")}, both
        ),
        "E13_amendment_without_link": strict(acceptance, {}, both),
        "E13_missing_acceptance": strict({}, {}, both),
        "E13_missing_original_witness": strict(acceptance, {}, ()),
        "champion_ocf_gate": ocf_visibility(config, db, close, accepted),
    }
