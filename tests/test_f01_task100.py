"""Small offline SEC-only source, market and frozen engine regressions."""

import csv
import json
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task100 as runner  # noqa: E402

from trading_system.config import load_strategy_config
from trading_system.data.database import Database
from trading_system.data.market_sessions import daily_warmup_start, trading_sessions_between
from trading_system.data.security_identity import LIFECYCLE_EVIDENCE, SymbolIdentityEpoch
from trading_system.models.fundamentals import CompanyIdentity, FundamentalFact
from trading_system.models.market_data import DailyBar
from trading_system.research.sec_champion_inputs import (
    EXISTING,
    EXPANDED,
    RESEARCH,
    STRICT,
    SecChampionInputs,
    SecObservation,
    Security,
)

DAY = date(2024, 1, 2)
END = date(2024, 1, 19)
CIK = "0000000001"
AT = datetime(2024, 1, 2, 20, tzinfo=UTC)
research, sec = runner.backtest, runner.sec
TAGS = {
    "revenue": "Revenues",
    "operating_cash_flow": "NetCashProvidedByUsedInOperatingActivities",
    "operating_income": "OperatingIncomeLoss",
    "capital_expenditures": "PaymentsToAcquirePropertyPlantAndEquipment",
    "eps_diluted": "EarningsPerShareDiluted",
    "depreciation_amortization": "DepreciationDepletionAndAmortization",
    "cash": "CashAndCashEquivalentsAtCarryingValue",
    "shares_outstanding": "EntityCommonStockSharesOutstanding",
    "total_debt": "LongTermDebtAndFinanceLeaseObligations",
}


@pytest.fixture(scope="module")
def config():
    return load_strategy_config(runner.CONFIG)


def observation(
    metric,
    value,
    *,
    cik=CIK,
    symbol="AAA",
    accepted=AT,
    status=EXISTING,
    expires=None,
    end=date(2023, 12, 31),
    start=None,
    seq=1,
):
    tag = TAGS[metric]
    definition = {
        "capital_expenditures": "PPE_ONLY",
        "shares_outstanding": "ISSUER_AGGREGATE_SHARES",
    }.get(metric, tag)
    return SecObservation(
        FundamentalFact(
            cik=cik,
            symbol=symbol,
            metric=metric,
            tag=tag,
            value=Decimal(value),
            taxonomy="dei" if metric == "shares_outstanding" else "us-gaap",
            unit={"eps_diluted": "USD/shares", "shares_outstanding": "shares"}.get(metric, "USD"),
            filed=accepted.date(),
            period_start=start,
            period_end=end,
            form="10-Q",
            accession_number=f"{cik}-{accepted.year % 100:02d}-{seq:06d}",
        ),
        status,
        definition,
        accepted,
        accepted,
        expires,
        f"fixture:{cik}:{metric}:{seq}",
    )


def security(cik, symbol, start=date(2022, 1, 1), end=None):
    company = CompanyIdentity(cik=cik, symbol=symbol, name=symbol, sic="3571")
    return Security(
        company,
        SymbolIdentityEpoch(
            symbol,
            start,
            end,
            "fixture",
            LIFECYCLE_EVIDENCE,
            True,
            AT.isoformat(),
            "fixture-issuer-and-listing",
            cik,
            f"FIGI:{symbol}",
        ),
        "fixture-reviewed-acts",
    )


def test_quality_modes_pit_cutoffs_zero_and_restatement_boundary():
    close = datetime(2024, 1, 2, 21, tzinfo=UTC)
    row = observation("operating_cash_flow", 0, start=date(2023, 10, 1), expires=close)
    late = observation(
        "revenue",
        500,
        start=date(2023, 10, 1),
        status=RESEARCH,
        accepted=close + timedelta(microseconds=1),
        seq=2,
    )
    strict, expanded = (sec.book([row, late], quality) for quality in (STRICT, EXPANDED))
    assert strict.select(CIK, DAY).rows == ()
    assert expanded.select(CIK, DAY).rows == ()
    assert [r.fact.value for r in expanded.select(CIK, date(2024, 1, 3)).rows] == [500]
    assert strict.select(CIK, date(2024, 1, 3)).rows == ()
    early = replace(row, visible_until=None)
    assert sec.book([early], STRICT).select(CIK, DAY).rows[0].fact.value == 0
    amendment = replace(late, fact=late.fact.model_copy(update={"form": "10-Q/A"}))
    observed = sec.book([amendment], EXPANDED).select(CIK, date(2024, 1, 3))
    assert not observed.rows and observed.excluded["PIT_VERSION_UNRESOLVED"] == 1


def test_competing_expanded_value_is_excluded_and_existing_duplicate_is_preserved():
    original = observation("revenue", 100, start=date(2023, 10, 1))
    duplicate = replace(original, status=RESEARCH, reference="same")
    conflicting = replace(duplicate, fact=duplicate.fact.model_copy(update={"value": Decimal(90)}))
    assert sec.book([original, duplicate], EXPANDED).select(CIK, DAY).rows == (original,)
    assert not sec.book([original, conflicting], EXPANDED).select(CIK, DAY).rows
    assert sec.book([original, conflicting], STRICT).select(CIK, DAY).rows == (original,)


def test_no_legacy_lookup_and_exact_security_cik(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("A SEC-only research adapter called the Legacy database")

    monkeypatch.setattr(Database, "facts_available_as_of", forbidden)
    row = observation("cash", 0, symbol="OLD")
    inputs = SecChampionInputs(
        sec.book([row], STRICT),
        {"AAA": security(CIK, "AAA"), "OTHER": security("0000000005", "OTHER")},
        {},
    )
    result = inputs.facts_available_as_of("AAA", DAY)
    assert result[0].symbol == "AAA" and result[0].value == 0
    assert inputs.facts_available_as_of("OTHER", DAY) == []
    assert inputs.facts_available_as_of("OLD", DAY) == []
    with pytest.raises(ValueError, match="EXACT_SECURITY_PROOF"):
        Security(security(CIK, "AAA").company, security("0000000005", "AAA").epoch, "proof")


def test_accounting_definitions_require_scope_and_units():
    assert (
        sec.economic_definition("net_income", "PARENT_NET_INCOME", "NetIncomeLoss", "USD") is None
    )
    assert (
        sec.economic_definition(
            "capital_expenditures", "PPE_ONLY", TAGS["capital_expenditures"], "USD"
        )
        == "PPE_ONLY"
    )
    assert (
        sec.economic_definition(
            "shares_outstanding",
            "SHARES_ISSUER_OR_CLASS_REVIEW",
            TAGS["shares_outstanding"],
            "shares",
        )
        is None
    )
    assert sec.economic_definition("revenue", "Revenues", "Revenues", "EUR") is None


def put_bundle(path, securities, market):
    path.mkdir()
    identities = [
        {
            "company": s.company.model_dump(mode="json"),
            "epoch": s.epoch.record(),
            "security_type": "ETF_BENCHMARK" if s.company.symbol == "SPY" else "COMMON_STOCK",
            "listing_status": "VERIFIED_LISTING_AND_EXIT_BOUNDS",
            "actions_status": "VERIFIED_PRICE_EPS_SHARES_AND_EVENT_COVERAGE",
            "actions_reference": "fixture",
        }
        for s in securities.values()
    ]
    runner.write_json(path / "universe.json", identities)
    with (path / "daily_bars.csv").open("w", encoding="utf-8", newline="") as file:
        fields = (
            "symbol",
            "session",
            "security_id",
            "source_reference",
            "timestamp",
            "open",
            "high",
            "low",
            "close",
            "volume",
        )
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for symbol, days in market.items():
            for day, bar in days.items():
                values = bar.model_dump(mode="json") | {
                    "session": day,
                    "security_id": securities[symbol].epoch.stable_security_identity,
                    "source_reference": f"fixture:{symbol}:{day}",
                }
                writer.writerow({key: values[key] for key in fields})
    runner.write_json(
        path / "manifest.json",
        {
            **sec.GATES,
            "contract": sec.MARKET_CONTRACT,
            "purpose": "RESEARCH_ONLY",
            "provider": "alpaca",
            "feed": "sip",
            "adjustment": "all",
            "timeframe": "1d",
            "independent_review_reference": "fixture",
            "requested_start": DAY,
            "requested_end": END,
            "files": {
                name: runner.sha(path / name) for name in ("universe.json", "daily_bars.csv")
            },
        },
    )
    return sec.market_binding(path / "manifest.json")


def company_facts(symbol, cik, strong):
    dates = (
        (2022, 1, 1, 3, 31),
        (2022, 4, 1, 6, 30),
        (2022, 7, 1, 9, 30),
        (2022, 10, 1, 12, 31),
        (2023, 1, 1, 3, 31),
        (2023, 4, 1, 6, 30),
        (2023, 7, 1, 9, 30),
        (2023, 10, 1, 12, 31),
    )
    for i, (year, month, day, last_month, last_day) in enumerate(dates, 1):
        end = date(year, last_month, last_day)
        accepted = datetime.combine(end + timedelta(days=2), AT.time(), UTC)
        current = year == 2023
        values = {
            "revenue": 1_000_000_000 if current else 250_000_000,
            "operating_income": 500_000_000 if strong else 150_000_000,
            "operating_cash_flow": (400_000_000 if strong else 90_000_000)
            if current
            else 30_000_000,
            "capital_expenditures": 10_000_000,
            "eps_diluted": (15 if strong else 2) if current else 1,
            "depreciation_amortization": 10_000_000,
        }
        for metric, value in values.items():
            yield observation(
                metric,
                value,
                cik=cik,
                symbol=symbol,
                accepted=accepted,
                end=end,
                start=date(year, month, day),
                seq=i,
            )
    for metric, value in (
        ("shares_outstanding", 40_000_000),
        ("cash", 100_000_000),
        ("total_debt", 0),
    ):
        yield observation(metric, value, cik=cik, symbol=symbol, seq=8)


@pytest.fixture
def ready_market(tmp_path, config):
    securities, rows, market = {}, [], {}
    start = daily_warmup_start(DAY, config.universe.market_data_days)
    dates = trading_sessions_between(start, END)
    for i, symbol in enumerate(("AAA", "BBB", "C", "D", "E", "F", "G", "H", "I", "SPY"), 1):
        cik = f"{i:010d}"
        securities[symbol] = security(cik, symbol, start)
        if symbol != "SPY":
            rows.extend(company_facts(symbol, cik, i <= 2))
        market[symbol] = {}
        for j, day in enumerate(dates):
            price = Decimal(80) + Decimal(j) / 10
            market[symbol][day] = DailyBar(
                symbol=symbol,
                timestamp=datetime.combine(day, datetime.min.time(), UTC),
                open=price,
                high=price + 1,
                low=price - 1,
                close=price,
                volume=1_000_000,
            )
    issuers = {s.company.cik: s.company.name for name, s in securities.items() if name != "SPY"}
    bundle = put_bundle(tmp_path / "market", securities, market)
    return sec.book(rows, STRICT), bundle, issuers


def test_end_to_end_new_fundamentals_frozen_scoring_and_c1_execution(ready_market, config):
    book, bundle, issuers = ready_market
    start, stop, securities, market, invalid = sec.market_inputs(bundle, issuers, END)
    assert not invalid
    schedule, _ = research.market_sessions(start, stop, securities, market, config)
    sessions, features, peers = research.session_coverage(
        book, securities, market, schedule, config
    )
    window = research.choose_windows(sessions)["development"]
    assert window["start"] == DAY and window["end"] == END and len(window["symbols"]) == 9
    for _ in range(2):
        rows = []
        result = research.simulate(book, securities, market, window, config, rows.append)
        assert any(p["metric"] == "relative_pe" for p in peers)
        assert any(row["f_eligible"] and row["roic"] is None for row in features)
        assert result.positions and result.positions[0].symbol == "AAA"
        position = result.positions[0]
        assert position.signal_date == DAY and position.entry_date == date(2024, 1, 3)
        assert position.entry_price == pytest.approx(position.entry_reference_price * 1.0005)
        assert position.transaction_cost == 0
        assert max(p.active_positions for p in result.equity_curve) == 1
        assert result.benchmark.available
        output = [
            runner.digest([p.model_dump(mode="json") for p in seq])
            for seq in (
                result.positions,
                result.trades,
                result.equity_curve,
            )
        ] + [runner.digest(rows)]
        if _ == 0:
            baseline = output
        else:
            assert output == baseline


def test_missing_market_sessions_and_holdout_boundaries(ready_market, config):
    book, bundle, issuers = ready_market
    start, stop, securities, market, _ = sec.market_inputs(bundle, issuers, END)
    for bars in market.values():
        del bars[date(2024, 1, 3)]
    scheduled, readiness = research.market_sessions(start, stop, securities, market, config)
    assert readiness["sessions_with_qualified_market_universe"] == 1
    sessions, _, _ = research.session_coverage(book, securities, market, scheduled, config)
    assert research.choose_windows(sessions) == {"development": None, "holdout": None}
    split = [(date(2026, 8, day), ("AAA",), True) for day in (11, 12, 13, 14)]
    result = research.choose_windows(split)
    assert result["development"]["end"] == sec.DEVELOPMENT_CUTOFF
    assert result["holdout"]["start"] == date(2026, 8, 13)


def test_runner_preflight_and_explicit_backtest_publish_separately(
    ready_market,
    tmp_path,
    monkeypatch,
):
    book, bundle, issuers = ready_market

    class FixtureExports:
        binding = {"fixture": True}
        end = END

        def facts(self, qualities):
            assert tuple(qualities) == (STRICT,)
            return {STRICT: book}, {}, issuers

    monkeypatch.setattr(sec, "Published", lambda *_: FixtureExports())
    monkeypatch.setattr(runner, "strategy_binding", lambda *_: {"identity": "F/configured/C1"})
    args = SimpleNamespace(
        run=False,
        quality=STRICT,
        period="development",
        market_manifest=Path(bundle["manifest"]),
    )
    root = tmp_path / "baseline"
    initial = runner.run(args, root=root)
    path = Path(initial["preflight"])
    assert initial["status"] == "COMPLETE_PREFLIGHT_READY"
    assert initial["backtest"] == "NOT_EXECUTED"
    assert not (path / "performance_summary.json").exists()
    before = runner.sha(path / "baseline_manifest.json")
    args.run = True
    result = runner.run(args, root=root)
    assert result["backtest"] == "COMPLETE_BACKTEST_BASELINE"
    assert Path(result["directory"]) != path
    assert runner.run(args, root=root) == result | {"reused": True}
    out = Path(result["directory"])
    manifest = json.loads((out / "baseline_manifest.json").read_bytes())
    assert all(manifest[key] is False for key in sec.GATES)
    assert manifest["binding"]["preflight_manifest_sha256"] == before
    assert runner.sha(path / "baseline_manifest.json") == before
    assert manifest["artifacts"]["equity_curve.csv"] == runner.sha(out / "equity_curve.csv")
    with (out / "candidate_decisions.csv").open(encoding="utf-8", newline="") as file:
        assert any(
            row["symbol"] == "AAA" and row["entry_eligible"] == "True"
            for row in csv.DictReader(file)
        )
