"""Use the existing Screener and Champion backtest on the SEC-only adapter."""

import math
import statistics
from collections import Counter, defaultdict
from datetime import date
from itertools import groupby

from f01_task100_sources import DEVELOPMENT_CUTOFF, START

from trading_system.backtest.data_integrity import DataIntegrityMode
from trading_system.champion import champion_ranking, run_champion_backtest
from trading_system.data.market_sessions import (
    daily_warmup_start,
    regular_session_bounds,
    required_daily_warmup_sessions,
    trading_sessions_between,
)
from trading_system.fundamentals.quality import accounting_state_as_of, attach_market_price
from trading_system.research.sec_champion_inputs import METRICS, SecChampionInputs
from trading_system.strategy.screener import Screener

PERIODS = ("development", "holdout")


def annual_fundamental_features(book, issuers, end):
    """Fixed year-end XNYS anchors characterize the history without market inputs."""
    for year in range(START.year, end.year + 1):
        sessions = trading_sessions_between(date(year, 1, 1), min(date(year, 12, 31), end))
        if not sessions:
            continue
        session = sessions[-1]
        for cik in sorted(issuers):
            selection = book.select(cik, session)
            facts = [row.fact for row in selection.rows]
            state = accounting_state_as_of(facts, session)
            metrics = attach_market_price(state, None)
            yield {
                "scope": "FIXED_YEAR_END_FUNDAMENTAL_ONLY",
                "quality": book.quality,
                "session": session,
                "cik": cik,
                "label": issuers[cik],
                "historically_available_facts": len(facts),
                "live_input_metrics": sorted({f.metric for f in facts}),
                "ocf_ttm": state.current.operating_cash_flow,
                "ocf_positive": metrics.operating_cash_flow_positive,
                "issuer_shares": state.balance.shares_outstanding,
                "roic": metrics.roic,
                "excluded": selection.excluded,
                "market_dependent_scores": "NOT_EVALUATED_NO_JOIN",
            }


def fundamental_coverage(book, issuers):
    for cik in sorted(issuers):
        counts = defaultdict(list)
        for row in book.by_cik.get(cik, ()):
            counts[row.fact.metric].append(row)
        for metric in sorted(METRICS):
            values = counts[metric]
            yield {
                "quality": book.quality,
                "cik": cik,
                "label": issuers[cik],
                "metric": metric,
                "original_interval_observations": len(values),
                "existing_accounting_observations": sum(
                    row.status == "EXISTING_ACCOUNTING_QUALIFIED" for row in values
                ),
                "research_rule_observations": sum(
                    row.status == "RESEARCH_RULE_VERIFIED" for row in values
                ),
                "first_period_end": min((r.fact.period_end for r in values), default=None),
                "last_period_end": max((r.fact.period_end for r in values), default=None),
                "first_visible": min((r.visible_from for r in values), default=None),
                "last_visible": max((r.visible_from for r in values), default=None),
            }


def market_sessions(start, end, securities, market, config):
    warmup = max(required_daily_warmup_sessions(config), config.universe.market_data_days) - 1
    requested = trading_sessions_between(start, end)
    if not requested:
        return [], {"warmup_prior_sessions": warmup, "requested_sessions": 0}
    # exchange_calendars' negative window includes the anchor session.
    previous = daily_warmup_start(requested[0], warmup + 1)
    ordered = sorted(s for s in securities if s != "SPY")
    consecutive, reasons = Counter(), Counter()
    result = []
    for session in trading_sessions_between(previous, end):
        good = []
        for symbol in ordered:
            active = securities[symbol].epoch.contains(session)
            observed = session in market.get(symbol, {})
            consecutive[symbol] = consecutive[symbol] + 1 if active and observed else 0
            if consecutive[symbol] > warmup:
                good.append(symbol)
            elif session >= start:
                reasons[
                    symbol,
                    "SECURITY_INTERVAL"
                    if not active
                    else "MISSING_DAILY_BAR"
                    if not observed
                    else "OFFICIAL_WARMUP_GAP",
                ] += 1
        if session >= start:
            result.append((session, tuple(good)))
    return result, {
        "warmup_prior_sessions": warmup,
        "requested_sessions": len(requested),
        "sessions_with_qualified_market_universe": sum(bool(symbols) for _, symbols in result),
        "symbol_session_exclusions": [
            {"symbol": symbol, "reason": reason, "sessions": count}
            for (symbol, reason), count in sorted(reasons.items())
        ],
    }


def inputs_for(book, securities, market, symbols, start, end):
    chosen = set(symbols)
    if "SPY" in securities and all(
        day in market.get("SPY", {}) and securities["SPY"].epoch.contains(day)
        for day in trading_sessions_between(start, end)
    ):
        chosen.add("SPY")
    return SecChampionInputs(
        book,
        {s: securities[s] for s in chosen},
        {s: market[s] for s in chosen},
    )


def screen(screener, date):
    _, cutoff = regular_session_bounds(date)
    screener.database.selection.clear()
    return screener.run(date, now=cutoff, use_market_snapshots=False)


def input_ready(row):
    # Preflight concerns data availability. Winning a gate or having positive
    # OCF is deliberately irrelevant to the window selection.
    return (
        row.estimated_market_cap is not None
        and row.fundamentals.operating_cash_flow_positive is not None
        and row.scores.quality.score is not None
        and row.scores.valuation.score is not None
        and row.technical.atr14 is not None
    )


def session_coverage(book, securities, market, scheduled, config):
    sessions, features, peers = [], [], Counter()
    for members, block in groupby(scheduled, key=lambda pair: pair[1]):
        days = [session for session, _ in block]
        if not members:
            sessions.extend((day, members, False) for day in days)
            continue
        inputs = inputs_for(book, securities, market, members, days[0], days[-1])
        screener = Screener(inputs, config)
        for session in days:
            raw = screen(screener, session)
            if any("analysis_error" in row.exclusion_reasons for row in raw.records):
                raise ValueError(f"TASK100_SCREEN_ANALYSIS_ERROR: {session}")
            ranked = champion_ranking(raw, config)
            by_symbol = {row.symbol: row for row in ranked.records}
            data_ready = False
            for row in sorted(raw.records, key=lambda r: r.symbol):
                result = by_symbol[row.symbol]
                ready = input_ready(row)
                data_ready |= ready
                if row.peer_group is not None:
                    peers[row.peer_group, "rows"] += 1
                    for factor in row.scores.valuation.factors:
                        if (
                            factor.name in {"relative_pe", "relative_ev_ebitda"}
                            and factor.score is not None
                        ):
                            peers[row.peer_group, factor.name] += 1
                features.append(
                    {
                        "quality": book.quality,
                        "session": session,
                        "cik": securities[row.symbol].company.cik,
                        "symbol": row.symbol,
                        "required_inputs_available": ready,
                        "f_eligible": result.eligible,
                        "failure": result.exclusion_reasons,
                        "ocf_positive": row.fundamentals.operating_cash_flow_positive,
                        "roic": row.fundamentals.roic,
                        "peer_group": row.peer_group,
                        "quality_count": row.scores.quality.available_factor_count,
                        "valuation_count": row.scores.valuation.available_factor_count,
                    }
                )
            sessions.append((session, members, data_ready))
    return (
        sessions,
        features,
        [
            {"peer_group": group, "metric": metric, "observed_rows": count}
            for (group, metric), count in sorted(peers.items())
        ],
    )


def choose_windows(sessions):
    options = defaultdict(list)

    def key(row):
        day, symbols, adequate = row
        return ("development" if day <= DEVELOPMENT_CUTOFF else "holdout", symbols, adequate)

    for (period, symbols, adequate), block in groupby(sessions, key=key):
        days = [day for day, _, _ in block]
        if adequate and symbols and len(days) >= 2:
            options[period].append(
                {
                    "start": days[0],
                    "end": days[-1],
                    "sessions": len(days),
                    "symbols": list(symbols),
                }
            )
    return {
        period: min(
            options[period], key=lambda row: (-row["sessions"], row["start"], row["symbols"])
        )
        if options[period]
        else None
        for period in PERIODS
    }


class DecisionSource:
    """Record the exact screen the frozen entry evaluator consumes."""

    def __init__(self, inputs, config, emit):
        self.inputs, self.screener, self.config, self.emit = (
            inputs,
            Screener(inputs, config),
            config,
            emit,
        )

    def screen(self, session):
        raw = screen(self.screener, session)
        rank = {r.symbol: r for r in champion_ranking(raw, self.config).records}
        _, cutoff = regular_session_bounds(session)
        for item in sorted(raw.records, key=lambda row: row.symbol):
            decision = rank[item.symbol]
            evidence = self.inputs.selection[item.symbol]
            security = self.inputs.securities[item.symbol]
            self.emit(
                {
                    "signal_date": session,
                    "cutoff_utc": cutoff,
                    "symbol": item.symbol,
                    "cik": security.company.cik,
                    "security_id": security.epoch.stable_security_identity,
                    "quality_mode": self.inputs.book.quality,
                    "quality": item.scores.quality.score,
                    "valuation": item.scores.valuation.score,
                    "opportunity": item.scores.opportunity.score,
                    "timing": item.scores.timing.score,
                    "generic_total": item.scores.total,
                    "champion_f_score": decision.scores.total,
                    "rank": decision.rank,
                    "entry_eligible": decision.eligible,
                    "first_failure": decision.exclusion_reasons,
                    "peer_group": item.peer_group,
                    "reduced_quality_factors": item.scores.quality.available_factor_count
                    < len(item.scores.quality.factors),
                    "reduced_valuation_factors": (
                        item.scores.valuation.available_factor_count
                        < len(item.scores.valuation.factors)
                    ),
                    "ocf_positive": item.fundamentals.operating_cash_flow_positive,
                    "roic": item.fundamentals.roic,
                    "quality_factors": item.scores.quality.model_dump(mode="json"),
                    "valuation_factors": item.scores.valuation.model_dump(mode="json"),
                    "sources": [
                        {
                            "metric": row.fact.metric,
                            "reference": row.reference,
                            "acceptance": row.acceptance,
                            "visible_from": row.visible_from,
                            "visible_until": row.visible_until,
                            "quality": row.status,
                        }
                        for row in evidence.rows
                    ],
                    "excluded_sources": evidence.excluded,
                }
            )
        return raw


def simulate(book, securities, market, window, config, emit):
    start, end = window["start"], window["end"]
    inputs = inputs_for(book, securities, market, window["symbols"], start, end)
    expected = trading_sessions_between(start, end)
    if any(day not in inputs.market[s] for s in window["symbols"] for day in expected):
        raise ValueError("TASK100_EXECUTION_BAR_GAP")
    return run_champion_backtest(
        inputs,
        config,
        start,
        end,
        screen_source=DecisionSource(inputs, config, emit),
        data_integrity_mode=DataIntegrityMode.STRICT,
    )


def performance(result, unavailable_sessions):
    curve = result.equity_curve
    prices = [point.portfolio_equity for point in curve]
    returns = [curr / prev - 1 for prev, curr in zip(prices, prices[1:], strict=False) if prev > 0]
    data = result.metrics.model_dump(mode="json")
    if not result.annualized_metrics_reliable:
        data.update(cagr=None, sharpe_ratio=None, sortino_ratio=None)
    data.update(
        annualized_volatility=statistics.stdev(returns) * math.sqrt(252)
        if result.annualized_metrics_reliable and len(returns) > 1
        else None,
        annualized_metrics_reliable=result.annualized_metrics_reliable,
        benchmark=result.benchmark.model_dump(mode="json"),
        actual_start=result.actual_start,
        actual_end=result.actual_end,
        sessions_without_supported_inputs=unavailable_sessions,
        execution_metrics=result.execution_metrics.model_dump(mode="json"),
        position_metrics=result.position_metrics.model_dump(mode="json"),
    )
    monthly = []
    previous = result.initial_capital
    for month, rows in groupby(curve, key=lambda row: row.date.isoformat()[:7]):
        last = list(rows)[-1]
        monthly.append(
            {
                "month": month,
                "ending_session": last.date,
                "ending_equity": last.portfolio_equity,
                "return": last.portfolio_equity / previous - 1 if previous else None,
            }
        )
        previous = last.portfolio_equity
    return data, monthly
