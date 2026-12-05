"""Audit market evidence using the established XNYS, security and DailyBar models."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations

import f01_task100_sources as task100
from f01_task1003_evidence import SIP

from trading_system.backtest.research_registry import FROZEN_CHAMPION_F
from trading_system.data.market_sessions import (
    daily_warmup_start,
    regular_session_bounds,
    required_daily_warmup_sessions,
    trading_sessions_between,
)
from trading_system.data.observations import current_session_observation
from trading_system.data.security_identity import SymbolIdentityEpoch
from trading_system.models.fundamentals import CompanyIdentity
from trading_system.models.market_data import DailyBar
from trading_system.research.sec_champion_inputs import NY

BAR_COLUMNS = (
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
ACTIONS = {
    "SPLIT",
    "REVERSE_SPLIT",
    "DIVIDEND",
    "SPIN_OFF",
    "MERGER",
    "SYMBOL_CHANGE",
    "SECURITY_CHANGE",
    "DELISTING",
}


def requirements(config):
    loader = max(required_daily_warmup_sessions(config), config.universe.market_data_days)
    return {
        "bundle_prior_sessions": loader,  # market_inputs() loads this many strictly before start.
        "decision_bars_including_current": loader,  # task100_backtest.schedule() uses loader - 1.
        "next_open_sessions": 1,
        "post_signal_execution_sessions": 1 + FROZEN_CHAMPION_F.hard_max_hold_sessions,
        "development_cutoff": task100.DEVELOPMENT_CUTOFF,
    }


def conflicts(epochs):
    issues = []
    for (a, *_), (b, *_) in combinations(epochs, 2):
        equal_symbol = a.symbol == b.symbol
        same_security = (
            a.stable_security_identity and a.stable_security_identity == b.stable_security_identity
        )
        if not (equal_symbol or same_security):
            continue
        overlap = (a.effective_end is None or b.effective_start < a.effective_end) and (
            b.effective_end is None or a.effective_start < b.effective_end
        )
        code = (
            "OVERLAPPING_SECURITY_EPOCHS"
            if overlap
            else "SECURITY_CIK_CONFLICT"
            if same_security and a.cik != b.cik
            else "TICKER_REUSE"
            if equal_symbol and not same_security
            else "SYMBOL_CHANGE"
            if not equal_symbol and same_security
            else "SEPARATE_EPOCHS"
        )
        issues.append(
            {
                "symbol": a.symbol,
                "other_symbol": b.symbol,
                "cik": a.cik,
                "other_cik": b.cik,
                "security_id": a.stable_security_identity,
                "other_security_id": b.stable_security_identity,
                "start": a.effective_start,
                "other_start": b.effective_start,
                "status": code,
            }
        )
    return issues


def identities(pack, roster, begin, end):
    parsed, rows = [], []
    unresolved_symbols = set()
    for item in pack.json("security.json"):
        row = item["epoch"]
        missing = []
        try:
            epoch = SymbolIdentityEpoch.from_record(row)
            company = CompanyIdentity.model_validate(item["company"])
        except (KeyError, TypeError, ValueError):
            unresolved_symbols.add(row.get("symbol"))
            rows.append(
                row | {"status": "UNRESOLVED_EPOCH", "reasons": ["INVALID_IDENTITY_RECORD"]}
            )
            continue
        if (
            not epoch.verified
            or company.symbol != epoch.symbol
            or company.cik != epoch.cik
            or not epoch.stable_security_identity
            or not item.get("share_class", "").strip()
            or not item.get("exchange", "").strip()
            or not pack.covers(item.get("identity_references"), "IDENTITY")
            or (
                pack.reviewed_at is not None and task100.stamp(epoch.observed_at) > pack.reviewed_at
            )
        ):
            missing.append("EXACT_HISTORICAL_CLASS_CIK_IDENTITY_REQUIRED")
        if item["security_type"] != ("ETF_BENCHMARK" if epoch.symbol == "SPY" else "COMMON_STOCK"):
            missing.append("SECURITY_TYPE_MISMATCH")
        if epoch.symbol != "SPY" and epoch.cik not in set(roster.values()):
            missing.append("CIK_OUTSIDE_BOUND_RESEARCH_UNIVERSE")
        if not pack.covers(item.get("listing_references"), "LISTING"):
            missing.append("LISTING_SOURCE_UNBOUND")
        try:
            through = date.fromisoformat(item["verified_through"])
        except (KeyError, TypeError, ValueError):
            through = date.min
            missing.append("LISTING_COVERAGE_END_UNBOUND")
        if epoch.effective_end is not None:
            last = item.get("last_trading_session")
            if not last or not pack.covers(item.get("exit_references"), "EXIT"):
                missing.append("LAST_TRADE_OR_EXIT_UNVERIFIED")
            else:
                last = date.fromisoformat(last)
                try:
                    regular_session_bounds(last)
                    if not epoch.contains(last):
                        raise ValueError("OUTSIDE_EPOCH")
                except ValueError:
                    missing.append("LAST_TRADE_OR_EXIT_UNVERIFIED")
                through = min(through, last)
        elif not pack.covers(item.get("continuity_references"), "LISTING"):
            missing.append("OPEN_EPOCH_CONTINUITY_UNVERIFIED")
        if not epoch.contains(begin) or not epoch.contains(end) or through < end:
            missing.append("EPOCH_DOES_NOT_COVER_FULL_PILOT")
        parsed.append((epoch, company, item, missing))
    issues = conflicts(parsed)
    selected = {}
    for epoch, company, item, missing in parsed:
        if epoch.symbol in unresolved_symbols or any(
            issue["status"] in {"OVERLAPPING_SECURITY_EPOCHS", "SECURITY_CIK_CONFLICT"}
            and epoch.symbol in {issue["symbol"], issue["other_symbol"]}
            for issue in issues
        ):
            missing.append("CONFLICTING_HISTORICAL_EPOCH")
        rows.append(
            epoch.record()
            | {
                "status": (
                    "UNRESOLVED_EPOCH"
                    if missing
                    else "QUALIFIED_INTERVAL"
                    if pack.review_reference
                    else "SOURCE_BOUND_INTERVAL_REVIEW_PENDING"
                ),
                "reasons": missing,
                "exchange": item["exchange"],
                "share_class": item["share_class"],
            }
        )
        if not missing:
            selected[epoch.symbol] = epoch, company, item
    return selected, rows, issues


def actions(pack, selected, begin, end):
    documents = pack.json("corporate_actions.json")
    all_reviews, all_basis, passing = [], [], {}
    for symbol, (epoch, _, _) in sorted(selected.items()):
        record = documents.get(epoch.stable_security_identity) or {}
        failures = []
        try:
            coverage_through = date.fromisoformat(record["covered_through"])
            interval_covered = (
                date.fromisoformat(record["covered_from"]) <= begin and coverage_through >= end
            )
        except (KeyError, TypeError, ValueError):
            coverage_through = date.min
            interval_covered = False
        if (
            not interval_covered
            or set(record.get("categories_reviewed", ())) != ACTIONS
            or not pack.covers(record.get("coverage_references"), "ACTIONS_COVERAGE")
        ):
            failures.append("CORPORATE_ACTION_COVERAGE_UNVERIFIED")
        event_ids, split_ids = set(), set()
        for event in record.get("events", ()):
            issue = []
            if not pack.covers(event.get("references"), "CORPORATE_ACTION"):
                issue.append("EVENT_SOURCE_UNBOUND")
            try:
                effective = date.fromisoformat(event["effective_date"])
                ex_date = date.fromisoformat(event["ex_date"]) if event.get("ex_date") else None
                if event.get("process_date"):
                    date.fromisoformat(event["process_date"])
                announced = task100.stamp(event["announced_at"])
                available = task100.stamp(event["available_at"])
                onset = min(effective, ex_date) if ex_date else effective
                first = trading_sessions_between(onset, onset + timedelta(days=10))[0]
                if announced > available or available > regular_session_bounds(first)[0]:
                    issue.append("EVENT_HISTORICAL_AVAILABILITY_UNVERIFIED")
                if event["type"] not in ACTIONS or event["id"] in event_ids:
                    issue.append("EVENT_TYPE_OR_ID_UNRESOLVED")
                if begin <= effective <= end and event["type"] in {
                    "MERGER",
                    "SYMBOL_CHANGE",
                    "SECURITY_CHANGE",
                    "DELISTING",
                }:
                    issue.append("EXIT_OR_IDENTITY_TRANSITION_IN_WINDOW")
                event_ids.add(event["id"])
                if event["type"] in {"SPLIT", "REVERSE_SPLIT"}:
                    ratio = Decimal(event["ratio"])
                    reverse = event["type"] == "REVERSE_SPLIT"
                    if not ratio.is_finite() or not (0 < ratio < 1 if reverse else ratio > 1):
                        issue.append("SPLIT_RATIO_UNVERIFIED")
                    split_ids.add(event["id"])
                if event["type"] == "DIVIDEND" and ex_date is None:
                    issue.append("DIVIDEND_EX_DATE_UNVERIFIED")
            except (ArithmeticError, IndexError, KeyError, TypeError, ValueError):
                issue.append("EVENT_DATES_OR_TERMS_UNVERIFIED")
            all_reviews.append({"symbol": symbol, **event, "reasons": issue})
            failures.extend(issue)
        basis = record.get("basis") or {}
        basis_dates = [basis.get(key) for key in ("price_basis", "eps_basis", "shares_basis")]
        try:
            basis_date = date.fromisoformat(basis_dates[0])
        except (TypeError, ValueError):
            basis_date = date.min
        if (
            not end <= basis_date <= coverage_through
            or len(set(basis_dates)) != 1
            or not pack.covers(basis.get("references"), "PRICE_EPS_SHARES_BASIS")
            or set(basis.get("split_events_reconciled", ())) != split_ids
            or basis.get("contract") != "COMPATIBLE_WITH_EXISTING_SEC_INPUTS_WITHOUT_TRANSFORM"
        ):
            failures.append("PRICE_EPS_SHARES_BASIS_UNVERIFIED")
        all_reviews.append(
            {
                "symbol": symbol,
                "security_id": epoch.stable_security_identity,
                "review_kind": "COVERAGE",
                "references": record.get("coverage_references", []),
                "reasons": sorted(set(failures)),
            }
        )
        all_basis.append(
            {
                "symbol": symbol,
                "security_id": epoch.stable_security_identity,
                **basis,
                "status": "BLOCKED" if failures else "VERIFIED_COMMON_BASIS",
                "reasons": sorted(set(failures)),
            }
        )
        if not failures:
            sha = pack.files["corporate_actions.json"]
            path = pack.root / "corporate_actions.json"
            passing[symbol] = f"{path}#sha256={sha}:{epoch.stable_security_identity}"
    return passing, all_reviews, all_basis


def bars(pack, selected, basis, begin, end):
    raw = pack.raw_pages()
    original_values = defaultdict(set)
    for (_, symbol, stamp), (values, identity, _, scale) in raw.items():
        original_values[symbol, stamp, identity, scale].add(values)
    seen, verified, technical, stats = set(), {}, defaultdict(set), defaultdict(Counter)
    for row in pack.evidence.records(pack.root / "daily_bars.csv", pack.files["daily_bars.csv"]):
        symbol = row["symbol"]
        count = stats[symbol]
        count["observed_rows"] += 1
        try:
            day = date.fromisoformat(row["session"])
            key = symbol, day
            if key in seen:
                count["duplicate_bars"] += 1
                technical[symbol].discard(day)
                verified.pop(key, None)
                continue
            seen.add(key)
            bar = DailyBar.model_validate(
                {
                    k: row[k]
                    for k in ("symbol", "timestamp", "open", "high", "low", "close", "volume")
                }
            )
            status = current_session_observation(bar, day)
            if not begin <= day <= end or status != "OBSERVATION_PRESENT":
                raise ValueError("INVALID_DAILY_OHLCV")
            if bar.timestamp.astimezone(NY).date() != day:
                raise ValueError("INVALID_PROVIDER_SESSION")
        except (ArithmeticError, KeyError, TypeError, ValueError):
            count["invalid_bars"] += 1
            continue
        technical[symbol].add(day)
        original = raw.get((row["source_reference"], symbol, bar.timestamp))
        values = (bar.open, bar.high, bar.low, bar.close, Decimal(bar.volume))
        epoch = selected[symbol][0] if symbol in selected else None
        if original is None:
            count["missing_source_reference"] += 1
        elif (
            values != original[0]
            or len(original_values[symbol, bar.timestamp, original[1], original[3]]) > 1
        ):
            count["original_value_conflicts"] += 1
        elif symbol in basis and original[3] != basis[symbol]:
            count["price_basis_page_conflicts"] += 1
        elif (
            (
                not epoch
                or not epoch.contains(day)
                or row["security_id"] != epoch.stable_security_identity
            )
            or original[1] != epoch.stable_security_identity
            or not epoch.contains(original[2])
        ):
            count["bar_identity_conflicts"] += 1
        else:
            verified[key] = row
    return verified, technical, stats


def windows(sessions, by_symbol, req, *, decision_start=task100.START):
    """Report contiguous signal windows with an explicit execution tail."""
    width = req["decision_bars_including_current"]
    tail = req["post_signal_execution_sessions"]
    runs = []
    for symbol, available in sorted(by_symbol.items()):
        consecutive = 0
        for i, day in enumerate(sessions):
            if day in available:
                consecutive += 1
            else:
                consecutive = 0
            if consecutive < width or day < decision_start:
                continue
            period = "development" if day <= task100.DEVELOPMENT_CUTOFF else "holdout"
            block = sessions[i + 1 : i + 1 + tail]
            if (
                len(block) != tail
                or not all(next_day in available for next_day in block)
                or (period == "development" and block[-1] > task100.DEVELOPMENT_CUTOFF)
            ):
                continue
            if (
                runs
                and runs[-1]["symbol"] == symbol
                and runs[-1]["period"] == period
                and (runs[-1]["last_signal"] == sessions[i - 1])
            ):
                runs[-1].update(last_signal=day, execution_end=block[-1])
                runs[-1]["signal_sessions"] += 1
            else:
                runs.append(
                    {
                        "symbol": symbol,
                        "period": period,
                        "first_signal": day,
                        "last_signal": day,
                        "execution_end": block[-1],
                        "signal_sessions": 1,
                    }
                )
    return runs


def pilot(pack, roster, req):
    manifest = pack.manifest
    start, end = (date.fromisoformat(manifest[k]) for k in ("requested_start", "requested_end"))
    regular_session_bounds(start)
    regular_session_bounds(end)
    task100.require(
        task100.START <= start <= end
        and (start <= task100.DEVELOPMENT_CUTOFF) == (end <= task100.DEVELOPMENT_CUTOFF),
        "TASK1003_PILOT_MUST_USE_ONE_FROZEN_PERIOD",
    )
    begin = daily_warmup_start(start, req["bundle_prior_sessions"])
    sessions = trading_sessions_between(begin, end)
    symbols = manifest["symbols"]
    task100.require(
        2 <= len(symbols) <= 6 and len(set(symbols)) == len(symbols) and "SPY" in symbols,
        "TASK1003_PILOT_REQUIRES_SPY_AND_ONE_TO_FIVE_SECURITIES",
    )
    selected, epochs, identity_conflicts = identities(pack, roster, begin, end)
    action_proof, reviews, basis = actions(pack, selected, begin, end)
    verified, technical, stats = bars(
        pack, selected, {row["symbol"]: row.get("price_basis") for row in basis}, begin, end
    )
    blockers = []
    if not pack.review_reference:
        blockers.append("INDEPENDENT_REVIEW_MISSING")
    if tuple(manifest.get(k) for k in ("provider", "feed", "adjustment", "timeframe")) != SIP:
        blockers.append("REQUIRED_ALPACA_SIP_ALL_DAILY_CONTRACT_MISSING")
    if any(s not in selected for s in symbols):
        blockers.append("HISTORICAL_SECURITY_INTERVAL_MISSING")
    if any(s not in action_proof for s in symbols):
        blockers.append("CORPORATE_ACTION_OR_BASIS_EVIDENCE_INCOMPLETE")
    if len({selected[s][0].cik for s in symbols if s in selected}) != len(symbols):
        blockers.append("ONE_VERIFIED_SECURITY_PER_CIK_REQUIRED")
    gaps = {}
    for symbol in symbols:
        absent = [day for day in sessions if (symbol, day) not in verified]
        gaps[symbol] = {
            "symbol": symbol,
            "warmup_missing": sum(day < start for day in absent),
            "missing_sessions": absent,
            "expected_sessions": len(sessions),
            "qualified_bars": len(sessions) - len(absent),
            **stats[symbol],
        }
    if any(row["missing_sessions"] for row in gaps.values()):
        blockers.append("MISSING_VERIFIED_DAILY_OR_WARMUP_SESSIONS")
    if gaps["SPY"]["missing_sessions"]:
        blockers.append("SPY_SESSION_OR_WARMUP_GAP")
    if any(
        metric in counts
        for counts in stats.values()
        for metric in (
            "invalid_bars",
            "duplicate_bars",
            "original_value_conflicts",
            "bar_identity_conflicts",
            "price_basis_page_conflicts",
        )
    ) or not set(stats) <= set(symbols):
        blockers.append("BAR_INVENTORY_CONFLICTS")
    common = set.intersection(*(technical[s] for s in symbols))
    candidates = [
        row | {"classification": "TECHNICAL_BARS_ONLY"}
        for row in windows(sessions, {"PILOT": common}, req, decision_start=start)
    ]
    if not candidates:
        blockers.append("NO_CONTIGUOUS_T_PLUS_ONE_AND_EXIT_WINDOW")
    contract = None
    if not blockers:
        universe = [
            {
                "company": selected[s][1].model_dump(mode="json"),
                "epoch": selected[s][0].record(),
                "security_type": selected[s][2]["security_type"],
                "listing_status": "VERIFIED_LISTING_AND_EXIT_BOUNDS",
                "actions_status": "VERIFIED_PRICE_EPS_SHARES_AND_EVENT_COVERAGE",
                "actions_reference": action_proof[s],
                "identity_references": [
                    pack.reference_uri(ref) for ref in selected[s][2]["identity_references"]
                ],
                "listing_references": [
                    pack.reference_uri(ref) for ref in selected[s][2]["listing_references"]
                ],
            }
            for s in sorted(symbols)
        ]
        contract = universe, [verified[s, d] for s in sorted(symbols) for d in sessions]
        for row in candidates:
            row["classification"] = "QUALIFIED_MARKET_SECURITY"
    return {
        "symbols": symbols,
        "start": start,
        "end": end,
        "warmup_start": begin,
        "blockers": blockers,
        "epochs": epochs,
        "identity_conflicts": identity_conflicts,
        "actions": reviews,
        "basis": basis,
        "coverage": list(gaps.values()),
        "candidate_windows": candidates,
        "contract": contract,
    }
