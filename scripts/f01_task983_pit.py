"""Read-only availability overlay for the existing Champion F screener inputs."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from trading_system.data.market_sessions import regular_session_bounds
from trading_system.fundamentals.metrics import FLOW_METRICS, INSTANT_METRICS
from trading_system.fundamentals.semantic import Evidence, _ResearchFacts

NY = ZoneInfo("America/New_York")
METRICS = frozenset((*FLOW_METRICS, *INSTANT_METRICS, "shares_outstanding"))
AVAILABLE = "PIT_AVAILABLE"
UNRESOLVED = "PIT_VERSION_UNRESOLVED"


def version_slot(fact):
    return fact.cik, fact.metric, fact.unit, fact.period_start, fact.period_end


def fact_key(fact):
    # Accession binds the filing. Ticker labels and provider frame are not accounting identity.
    return (
        *version_slot(fact),
        fact.taxonomy,
        fact.tag,
        fact.value,
        fact.filed,
        fact.form,
        fact.accession_number,
    )


@dataclass(frozen=True)
class Witness:
    reference: str
    available_from: datetime | None
    visible_until: datetime | None = None
    original_version: str | None = None


class Availability:
    """Intersect the active feed with existing qualified original witnesses.

    The E.13 time/context predicate is shared. The output is a subset of the
    existing rows, so the Champion keeps its TTM, peer and scoring arithmetic.
    """

    def __init__(self, witnesses, filings, *, links=None):
        self.witnesses = witnesses
        # Key accession by reporting CIK. A filing record by itself cannot admit a fact.
        self.filings = filings
        self.links = links or {}

    def assess(self, facts, cutoff):
        if cutoff.utcoffset() is None:
            raise ValueError("TIMEZONE_AWARE_DECISION_REQUIRED")
        # Bind explicit E.13 rules for acceptance and NY filing/period dates.
        # Per-CIK evaluation also protects the legacy ticker-bound reader.
        scopes = defaultdict(list)
        for fact in facts:
            scopes[fact.cik].append(fact)
        decisions = {}
        for cik, group in scopes.items():
            stamps = {
                f.accession_number: stamp
                for f in group
                if (stamp := self.filings.get((cik, f.accession_number))) is not None
            }
            links = {a: self.links[cik, a] for a in stamps if (cik, a) in self.links}
            e13 = _ResearchFacts(
                group,
                cik,
                cutoff.astimezone(NY).date(),
                cutoff,
                Evidence(acceptance=stamps, amendments=links, strict_amendments=True),
            )
            reasons = {fact: reason for reason, fact in e13.excluded}
            for fact in group:
                decisions[fact] = self._status(fact, cutoff, reasons.get(fact))
            self._versions(e13, decisions, group)
        return decisions

    def _status(self, fact, cutoff, e13_reason):
        witness = self.witnesses.get(fact_key(fact))
        filing = (fact.cik, fact.accession_number)
        if e13_reason == "AFTER_DATE_CUTOFF":
            return (
                "PERIOD_MISMATCH"
                if fact.period_end > cutoff.astimezone(NY).date()
                else ("NOT_YET_PUBLISHED")
            )
        if filing not in self.filings or not fact.accession_number:
            return "SOURCE_EVIDENCE_MISSING"
        if e13_reason == "ACCEPTANCE_UNAVAILABLE":
            return "ACCEPTANCE_UNVERIFIED"
        if e13_reason == "AFTER_ACCEPTANCE_CUTOFF":
            return "NOT_YET_PUBLISHED"
        if e13_reason is not None or witness is None:
            return "ACCOUNTING_UNQUALIFIED"
        if witness.available_from is None:
            return UNRESOLVED
        if witness.available_from.utcoffset() is None:
            return "ACCEPTANCE_UNVERIFIED"
        if cutoff < witness.available_from:
            return "NOT_YET_PUBLISHED"
        if witness.visible_until is not None and (
            witness.visible_until.utcoffset() is None or cutoff >= witness.visible_until
        ):
            return UNRESOLVED
        return AVAILABLE

    def _versions(self, e13, decisions, group):
        slots = defaultdict(list)
        published = set(e13.facts)
        for fact in group:
            if fact in published and decisions[fact] in {
                AVAILABLE,
                UNRESOLVED,
                "ACCOUNTING_UNQUALIFIED",
            }:
                slots[version_slot(fact)].append(fact)
        for choices in slots.values():
            live = {f for f in choices if decisions[f] == AVAILABLE}
            if not live:
                continue
            links = {}
            for fact in live:
                if fact.form.endswith("/A"):
                    link = e13.evidence.amendments.get(fact.accession_number)
                    matches = [
                        previous
                        for previous in choices
                        if link and link.reference.strip() and e13._supersedes(fact, previous, link)
                    ]
                    if not matches:
                        for item in live:
                            decisions[item] = UNRESOLVED
                        break
                    links[fact] = matches
            else:
                predecessors = {item for items in links.values() for item in items}
                survivors = live - predecessors
                # An acknowledged but unqualified overlapping version can block
                # lineage. Its value never enters the scorer.
                rivals = set(choices) - live - predecessors
                if len({f.value for f in survivors | rivals}) > 1:
                    for item in live:
                        decisions[item] = UNRESOLVED
                else:
                    for item in live & predecessors:
                        decisions[item] = "PIT_SUPERSEDED"

    def describe(self, fact, cutoff, status):
        witness = self.witnesses.get(fact_key(fact))
        filing = (fact.cik, fact.accession_number)
        link = self.links.get(filing)
        return {
            "cik": fact.cik,
            "metric": fact.metric,
            "tag": fact.tag,
            "value": str(fact.value) if status == AVAILABLE else None,
            "unit": fact.unit,
            "accession": fact.accession_number,
            "form": fact.form,
            "period_start": fact.period_start,
            "period_end": fact.period_end,
            "filed": fact.filed,
            "acceptance": self.filings.get(filing),
            "cutoff": cutoff,
            "version": witness.original_version if witness else None,
            "visible_until": witness.visible_until if witness else None,
            "supersedes": link.supersedes if link else None,
            "revision_reference": link.reference if link else None,
            "accounting": "BOUND_EXISTING_RESEARCH_ACCOUNTING"
            if witness
            else "ACCOUNTING_UNQUALIFIED",
            "status": status,
            "exclusion": None if status == AVAILABLE else status,
            "source": witness.reference if witness else None,
        }

    def after_close(self, fact, cutoff):
        accepted = self.filings.get((fact.cik, fact.accession_number))
        return accepted is not None and accepted.utcoffset() is not None and accepted > cutoff


class ReaderOverlay:
    """Wrap either existing reader, preserving input order and all non-fact behavior."""

    def __init__(self, source, availability, mode, *, companies=None):
        if mode not in {"legacy", "strict", "timing_sensitivity"}:
            raise ValueError("UNKNOWN_PIT_COMPARISON_MODE")
        self.source, self.availability, self.mode = source, availability, mode
        self.companies = companies
        self.ciks = {} if companies is None else {c.symbol: c.cik for c in companies}
        self.observed = {}
        self.used = {}

    def __getattr__(self, name):
        return getattr(self.source, name)

    def list_tradable_companies(self):
        return self.source.list_tradable_companies() if self.companies is None else self.companies

    def facts_available_as_of(self, symbol, as_of, metric=None, **kwargs):
        facts = self.source.facts_available_as_of(symbol, as_of, metric, **kwargs)
        if self.mode != "legacy":
            _, close = regular_session_bounds(as_of)
            facts = self.at(facts, symbol, close)
        self.used[symbol] = tuple(facts)
        return facts

    def at(self, facts, symbol, cutoff):
        if self.mode == "legacy":
            return facts
        if self.mode == "timing_sensitivity":
            return [f for f in facts if not self.availability.after_close(f, cutoff)]
        candidate_ciks = {fact.cik for fact in facts}
        cik = self.ciks.get(symbol)
        if cik is None and len(candidate_ciks) == 1:
            cik = next(iter(candidate_ciks))
        scoped = [f for f in facts if f.cik == cik]
        decisions = dict.fromkeys(facts, "REPORTING_CIK_UNVERIFIED")
        decisions.update(self.availability.assess(scoped, cutoff))
        self.observed[symbol] = decisions
        return [f for f in facts if decisions[f] == AVAILABLE]
