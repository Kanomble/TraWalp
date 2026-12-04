"""Explicit SEC-only inputs for the existing Champion F research entry points."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime, time
from types import MappingProxyType
from zoneinfo import ZoneInfo

from trading_system.data.market_sessions import regular_session_bounds
from trading_system.data.security_identity import SymbolIdentityEpoch
from trading_system.fundamentals.metrics import FLOW_METRICS, INSTANT_METRICS
from trading_system.models.fundamentals import CompanyIdentity, FundamentalFact
from trading_system.models.market_data import BarTimeframe, DailyBar

STRICT = "strict"
EXPANDED = "expanded-research"
METRICS = frozenset((*FLOW_METRICS, *INSTANT_METRICS, "shares_outstanding"))
EXISTING = "EXISTING_ACCOUNTING_QUALIFIED"
RESEARCH = "RESEARCH_RULE_VERIFIED"
AVAILABLE = "PIT_AVAILABLE"
NY = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class SecObservation:
    fact: FundamentalFact
    status: str
    definition: str
    acceptance: datetime
    visible_from: datetime
    visible_until: datetime | None
    reference: str


@dataclass(frozen=True)
class Selection:
    rows: tuple[SecObservation, ...]
    excluded: dict[str, int]


class SecBook:
    """Keep the original SEC observations and reuse the audited PIT predicate."""

    def __init__(self, rows, quality, assessment):
        if quality not in {STRICT, EXPANDED}:
            raise ValueError("TASK100_UNKNOWN_QUALITY")
        self.quality, self.assessment = quality, assessment
        issuers = defaultdict(list)
        for row in rows:
            if row.status == EXISTING or (quality == EXPANDED and row.status == RESEARCH):
                issuers[row.fact.cik].append(row)
        self.by_cik = MappingProxyType({cik: tuple(values) for cik, values in issuers.items()})
        self.boundaries = {
            cik: tuple(
                sorted(
                    {
                        when
                        for row in values
                        for when in (
                            row.acceptance,
                            row.visible_from,
                            row.visible_until,
                            datetime.combine(row.fact.filed, time.min, NY),
                            datetime.combine(row.fact.period_end, time.min, NY),
                        )
                        if when is not None
                    }
                )
            )
            for cik, values in self.by_cik.items()
        }
        self.last_selection = {}

    def select(self, cik, session):
        _, cutoff = regular_session_bounds(session)
        bucket = bisect_right(self.boundaries.get(cik, ()), cutoff)
        previous = self.last_selection.get(cik)
        if previous is not None and previous[0] == bucket:
            return previous[1]
        rows = self.by_cik.get(cik, ())
        states = self.assessment([row.fact for row in rows], cutoff)
        slots, excluded = defaultdict(list), defaultdict(int)
        for row in rows:
            fact = row.fact
            state = states[fact]
            if state != AVAILABLE:
                excluded[state] += 1
                continue
            if (
                cutoff < row.acceptance
                or cutoff < row.visible_from
                or (row.visible_until is not None and row.visible_until <= cutoff)
            ):
                raise ValueError("TASK100_PIT_PREDICATE_INCONSISTENT")
            slots[fact.metric, fact.unit, fact.period_start, fact.period_end].append(row)
        canonical = []
        for matches in slots.values():
            if len({(row.definition, row.fact.value) for row in matches}) != 1:
                excluded["COMPETING_QUALIFIED_FACTS"] += len(matches)
                continue
            canonical.append(
                min(
                    matches,
                    key=lambda row: (
                        row.status != EXISTING,
                        row.fact.filed,
                        row.reference,
                    ),
                )
            )
        # Keep incompatible definitions out of the same legacy TTM arithmetic.
        # Choose the latest comparable definition before scoring, never by its value.
        by_metric = defaultdict(list)
        for row in canonical:
            by_metric[row.fact.metric].append(row)
        usable = []
        for facts in by_metric.values():
            latest = max(row.fact.period_end for row in facts)
            definitions = {row.definition for row in facts if row.fact.period_end == latest}
            for row in facts:
                if len(definitions) == 1 and row.definition in definitions:
                    usable.append(row)
                else:
                    excluded["INCOMPATIBLE_SERIES_DEFINITION"] += 1
        result = Selection(
            tuple(
                sorted(
                    usable,
                    key=lambda row: (
                        row.fact.filed,
                        row.fact.period_end,
                        row.reference,
                    ),
                )
            ),
            dict(sorted(excluded.items())),
        )
        self.last_selection[cik] = bucket, result
        return result


@dataclass(frozen=True)
class Security:
    company: CompanyIdentity
    epoch: SymbolIdentityEpoch
    corporate_action_reference: str

    def __post_init__(self):
        if (
            not self.epoch.verified
            or self.epoch.cik != self.company.cik
            or self.epoch.symbol != self.company.symbol
            or not isinstance(self.corporate_action_reference, str)
            or not self.corporate_action_reference.strip()
        ):
            raise ValueError("TASK100_EXACT_SECURITY_PROOF_REQUIRED")


class SecChampionInputs:
    """Read-only Screener/Engine interface with independent, bound market inputs."""

    forward_sip_required = True

    def __init__(self, book, securities, market: dict[str, dict[date, DailyBar]]):
        self.book = book
        self.securities = MappingProxyType(dict(securities))
        self.market = MappingProxyType(
            {
                symbol: MappingProxyType(dict(sorted(days.items())))
                for symbol, days in market.items()
            }
        )
        self.days = {symbol: tuple(days) for symbol, days in self.market.items()}
        self.selection = {}

    def read_only(self):
        return nullcontext()

    def list_tradable_companies(self):
        return [s.company for symbol, s in sorted(self.securities.items()) if symbol != "SPY"]

    def unresolved_sec_identity_conflict_symbols(self):
        return set()

    def facts_available_as_of(self, symbol, as_of, metric=None, *, connection=None):
        security = self.securities.get(symbol)
        if security is None or symbol == "SPY" or not security.epoch.contains(as_of):
            return []
        selected = self.book.select(security.company.cik, as_of)
        self.selection[symbol] = selected
        return [
            row.fact.model_copy(update={"symbol": symbol})
            for row in selected.rows
            if metric is None or row.fact.metric == metric
        ]

    def bars_available_as_of(
        self,
        symbol,
        as_of,
        *,
        timeframe=BarTimeframe.DAY_1,
        limit=None,
        connection=None,
    ):
        if BarTimeframe(timeframe) is not BarTimeframe.DAY_1:
            raise ValueError("TASK100_DAILY_BARS_ONLY")
        days = self.days.get(symbol, ())
        if isinstance(as_of, datetime):
            stop = bisect_left(tuple(self.market[symbol][d].timestamp for d in days), as_of)
        else:
            stop = bisect_right(days, as_of)
        first = 0 if limit is None else max(0, stop - limit)
        return [self.market[symbol][day] for day in days[first:stop]]

    def bars_on_session(self, symbols, session):
        return {s: self.market[s][session] for s in symbols if session in self.market.get(s, {})}

    def bar_date_bounds(self):
        dates = [d for days in self.days.values() for d in days]
        return (min(dates), max(dates)) if dates else (None, None)

    def bar_sessions(self, start: date, end: date):
        return sorted({day for days in self.days.values() for day in days if start <= day <= end})
