#!/usr/bin/env python3
"""Seal, preflight and resume the prospective Advanced holdout."""

import argparse
import json
import platform
import re
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

import exchange_calendars as xcals
import f01_advanced_holdout_market as market
import f01_research_ready_features as features
import requests
import run_f01_advanced_label_pilot as labels
import run_f01_advanced_walk_forward as development
from f01_task1001_export import Published

from trading_system.data.market_sessions import trading_sessions_between
from trading_system.data.sec_sync_persistence import stage_lock

OUT = labels.scope_runner.ARTIFACTS / "f01-advanced-holdout-v1"
DEV = labels.scope_runner.OUT / (
    "walk-forward/155148e9972be4a1b11dd77afde091cd8f4b728ce8b7dd3da52c14917b9c3e25"
)
DEV_PANEL_SHA = "6e9b98805d8be5824eaa44ca4b54034cb8dd8de0527d64bd5b58d6840be42e88"
DEV_RESULT_SHA = "74fc3ae41d3d065cfee2b4b91a267ed2c72e323369d7e1b6f4a924de9d5bba9c"
CUTOFF = features.runner.sec.DEVELOPMENT_CUTOFF
RULES = development.CONFIG | {
    "contract": "F01_ADVANCED_PROSPECTIVE_HOLDOUT_V1",
    "universe": "SEC_RESEARCH_50_POINT_IN_TIME_COMMON_EQUITY",
    "window": "FIRST_12_FULL_MONTH_ENDS_AFTER_SEAL_AND_DEVELOPMENT",
    "liquidity_sessions_strictly_before_signal": 20,
    "portfolio_notional_usd": 10_000,
    "order_max_fraction_median_dollar_volume": 0.01,
    "stress_each_side_bps": 15,
    "external_cost_eur": 0,
}
for key in ("window_min_date", "warmup_anchors"):
    RULES.pop(key)


def schedule(now):
    today = max(now.date(), CUTOFF)
    right = today + timedelta(days=440)
    xnys = xcals.get_calendar(
        "XNYS", start=today - timedelta(days=3), end=right + timedelta(days=3)
    )
    calendar = [d.date() for d in xnys.sessions_in_range(today, right)]

    def close(day):
        return xnys.session_close(day).to_pydatetime().astimezone(UTC)

    anchors = [
        d
        for d, next_day in zip(calendar[:-1], calendar[1:], strict=True)
        if d.month != next_day.month and d > CUTOFF and close(d) > now
    ][:12]
    market.check(len(anchors) == 12, "CALENDAR_HOLDOUT_INCOMPLETE")
    points = []
    for anchor in anchors:
        index = calendar.index(anchor)
        entry = calendar[index + 1]
        exit_ = calendar[index + RULES["horizon"]]
        points.append(
            {
                "anchor": anchor.isoformat(),
                "entry": entry.isoformat(),
                "exit": exit_.isoformat(),
                "decision_utc": close(anchor).isoformat(),
                "label_mature_utc": close(exit_).isoformat(),
            }
        )
    return points


def inputs():
    panel, panel_sha = labels.member(DEV / "panel.json")
    result, result_sha = labels.member(DEV / "result.json")
    market.check(
        panel_sha == DEV_PANEL_SHA
        and result_sha == DEV_RESULT_SHA
        and development.stable_hash(panel) == result["inputs"]["panel_sha256"],
        "DEVELOPMENT_TRAINING_BINDING_MISMATCH",
    )
    preflight, preflight_sha = labels.member(
        labels.scope_runner.RESEARCH / "features/research_preflight.json"
    )
    market.check(
        preflight_sha == result["inputs"]["pilot"]["research_preflight_sha256"]
        and len(preflight["issuer_catalog"]) == 50,
        "SEC_COHORT_BINDING_MISMATCH",
    )
    return (
        panel,
        preflight["issuer_catalog"],
        {
            "dev_panel_sha256": panel_sha,
            "dev_result_sha256": result_sha,
            "sec_preflight_sha256": preflight_sha,
            "initial_sec_snapshot_sha256": preflight["binding"]["snapshot_sha256"],
        },
    )


def seal(root, now, sources, universe):
    path = root / "holdout_seal.json"
    code = {
        Path(file).name: labels.sha(Path(file).read_bytes())
        for file in (
            __file__,
            market.__file__,
            development.__file__,
            features.__file__,
            labels.__file__,
            labels.bars_runner.__file__,
        )
    }
    constants = {
        "rules": RULES,
        "sources": sources,
        "code_sha256": code,
        "universe": universe,
        "development_cutoff": CUTOFF.isoformat(),
        "runtime": {
            "python": platform.python_version(),
            "numpy": development.np.__version__,
            "exchange_calendars": version("exchange-calendars"),
        },
    }
    if path.exists():
        published, _ = labels.member(path)
        payload = published["payload"]
        market.check(
            published["seal_sha256"] == development.stable_hash(payload)
            and all(payload[k] == v for k, v in constants.items())
            and schedule(datetime.fromisoformat(payload["sealed_at_utc"])) == payload["schedule"],
            "HOLDOUT_SEAL_BINDING_MISMATCH",
        )
        return published
    payload = constants | {"sealed_at_utc": now.isoformat(), "schedule": schedule(now)}
    published = {"payload": payload, "seal_sha256": development.stable_hash(payload)}
    labels.save(path, published)
    return published


def checkpoint(path, binding):
    if not path.exists():
        return None
    data, _ = labels.member(path)
    market.check(
        data["seal"] == binding and data["sha256"] == development.stable_hash(data["value"]),
        "HOLDOUT_CHECKPOINT_BINDING_MISMATCH",
    )
    return data["value"]


def publish(path, binding, value):
    market.check(not path.exists(), "HOLDOUT_CHECKPOINT_ALREADY_EXISTS")
    labels.save(path, {"seal": binding, "value": value, "sha256": development.stable_hash(value)})


def missing_universe(universe, reasons):
    return {cik: {"catalog": name, "status": reasons} for cik, name in universe.items()}


def plan_decision(root, point, universe, evidence, evidence_sha, training, fetch):
    anchor = point["anchor"]
    if not evidence:
        return None, missing_universe(universe, "MISSING_FRESH_SEC_AND_LISTING_EVIDENCE")
    sec_manifest = Path(evidence["sec_snapshot"]["path"])
    snapshot, digest = labels.member(sec_manifest)
    market.check(digest == evidence["sec_snapshot"]["sha256"], "SEC_SNAPSHOT_BINDING_MISMATCH")
    if snapshot["binding"]["end"] < anchor:
        return None, missing_universe(universe, "SEC_SNAPSHOT_BEHIND_SIGNAL")
    source = Published(labels.scope_runner.ARTIFACTS, sec_manifest)
    books, _, issuers = source.facts([RULES["quality"]])
    book = books[RULES["quality"]]
    reviews = evidence["securities"]
    market.check(not set(reviews) - set(universe), "EVIDENCE_OUTSIDE_FROZEN_COHORT")
    # The signal bar can still be unpublished at the regular close.
    day = date.fromisoformat(anchor)
    days = trading_sessions_between(day - timedelta(days=60), day)[:-1][-20:]
    candidates, gaps = {}, {}
    for cik, display in universe.items():
        f = features.row_for(book, cik, issuers.get(cik, display), date.fromisoformat(anchor))
        if f["advanced_missing"]:
            gaps[cik] = {"status": "MISSING_SEC_FEATURES", "metrics": f["advanced_missing"]}
            continue
        if cik not in reviews:
            gaps[cik] = {"status": "MISSING_POINT_IN_TIME_IDENTITY"}
            continue
        subject = reviews[cik]
        state = market.identity(subject, anchor)
        if state != "ELIGIBLE":
            gaps[cik] = {"status": state}
            continue
        if date.fromisoformat(subject["effective_start"]) > days[0]:
            gaps[cik] = {"status": "INSUFFICIENT_LISTING_HISTORY"}
            continue
        v = f["values"]
        assets = float(v["total_assets"])
        if assets <= 0:
            gaps[cik] = {"status": "INVALID_ASSETS"}
            continue
        symbol = subject["symbol"]
        market.check(symbol not in candidates, "OVERLAPPING_SECURITY_MAPPING")
        candidates[symbol] = {
            "cik": cik,
            "subject": subject,
            "features": [float(v["operating_cash_flow"]) / assets, float(v["cash"]) / assets],
        }
    if len(candidates) < RULES["long_count"]:
        return None, gaps
    if any(v["status"] == "MISSING_POINT_IN_TIME_IDENTITY" for v in gaps.values()):
        return None, gaps
    quotes, bindings = market.get_bars(root, candidates, days[0], days[-1], "raw", fetch)
    tradable = {}
    for symbol, row in candidates.items():
        state, amount = market.liquidity(
            quotes[symbol], days, RULES["portfolio_notional_usd"] // RULES["long_count"]
        )
        if state == "ELIGIBLE":
            tradable[symbol] = row | {"median_dollar_volume": str(amount)}
        else:
            gaps[row["cik"]] = {"status": state, "median_dollar_volume": str(amount)}
    if any(v["status"] == "MISSING_LIQUIDITY_BARS" for v in gaps.values()):
        return None, gaps
    rankings = development.fold(
        anchor,
        training
        | {
            anchor: {
                symbol: {"features": row["features"], "gross": None, "issues": ["OUTCOME_PENDING"]}
                for symbol, row in tradable.items()
            }
        },
    )
    if rankings["status"] == "INSUFFICIENT_DATA":
        return None, gaps
    return {
        "anchor": anchor,
        "decision_utc": point["decision_utc"],
        "evidence_sha256": evidence_sha,
        "sec_snapshot": source.binding,
        "liquidity_archive": bindings,
        "universe_gaps": gaps,
        "tradable": tradable,
        "picks": {kind: rankings[kind]["symbols"] for kind in ("model", "baseline")},
        "training_anchors": rankings["training_anchors"],
        "training_rows": rankings["training_rows"],
        "training_latest_close": rankings["latest_training_label_available_utc"],
    }, gaps


def net_return(portfolio, rows, bps):
    values = [rows[symbol]["gross"] for symbol in portfolio]
    if any(value is None for value in values):
        return None
    gross = sum(values) / len(values)
    cost = bps / 10_000
    return (1 + gross) * (1 - cost) / (1 + cost) - 1


def settle(root, point, decision, evidence, evidence_sha, fetch):
    entry, exit_ = date.fromisoformat(point["entry"]), date.fromisoformat(point["exit"])
    rows, pages = {}, []
    reviewed = evidence["securities"]
    for symbol, selected in decision["tradable"].items():
        cik, subject = selected["cik"], selected["subject"]
        gross, reason = None, "MISSING_OUTCOME_EVIDENCE"
        if cik in reviewed:
            review = reviewed[cik]
            market.reviewed_sources(review["sources"])
            if review["type"] == "MERGER_CONSIDERATION":
                raw, bound = market.get_bars(root, [symbol], entry, entry, "raw", fetch)
                pages.extend(bound)
                successor = {}
                if review["successor_ratio"]:
                    ticker = review["successor_symbol"]
                    market.check(
                        market.bars.SYMBOL.fullmatch(ticker)
                        and re.fullmatch(r"[A-Z0-9]{9}", review["successor_cusip"]),
                        "INVALID_SUCCESSOR_SECURITY",
                    )
                    basis, bound = market.get_bars(root, [ticker], exit_, exit_, "raw", fetch)
                    pages.extend(bound)
                    successor = basis[ticker]
                gross, reason = market.security_outcome(
                    review, subject, entry, exit_, raw[symbol], {}, successor
                )
            else:
                raw, bound = market.get_bars(root, [symbol], entry, exit_, "raw", fetch)
                adjusted, adj_bound = market.get_bars(root, [symbol], entry, exit_, "all", fetch)
                pages.extend(bound + adj_bound)
                gross, reason = market.security_outcome(
                    review, subject, entry, exit_, raw[symbol], adjusted[symbol], {}
                )
        rows[symbol] = {
            "features": selected["features"],
            "gross": gross,
            "label_available_utc": point["label_mature_utc"],
            "price_evidence": reason,
        }
    portfolio = {}
    for kind, selection in decision["picks"].items():
        portfolio[kind] = {
            "symbols": selection,
            "net": net_return(selection, rows, RULES["cost_each_side_bps"]),
            "stress_net": net_return(selection, rows, RULES["stress_each_side_bps"]),
            "round_trip_position_turnover": 2.0,
            "missing": {
                s: rows[s]["price_evidence"] for s in selection if rows[s]["gross"] is None
            },
        }
    return {
        "anchor": point["anchor"],
        "decision_sha256": development.stable_hash(decision),
        "label_mature_utc": point["label_mature_utc"],
        "rows": rows,
        "portfolios": portfolio,
        "outcome_evidence_sha256": evidence_sha,
        "quote_archive": pages,
    }


def summary(schedule_, folds, now):
    paired = [f for f in folds if all(row["net"] is not None for row in f["portfolios"].values())]
    mature = sum(datetime.fromisoformat(p["label_mature_utc"]) <= now for p in schedule_)
    differences = [
        f["portfolios"]["model"]["net"] - f["portfolios"]["baseline"]["net"] for f in paired
    ]
    stress = [
        f["portfolios"]["model"]["stress_net"] - f["portfolios"]["baseline"]["stress_net"]
        for f in paired
    ]
    overlap = sum(
        f["exit"] >= g["entry"] for f, g in zip(schedule_[:-1], schedule_[1:], strict=True)
    )
    return {
        "status": "HOLDOUT_ACCUMULATING"
        if mature < len(schedule_)
        else "HOLDOUT_COMPLETE"
        if len(paired) == len(schedule_)
        else "HOLDOUT_INCOMPLETE",
        "mature_folds": mature,
        "paired_folds": len(paired),
        "planned_folds": len(schedule_),
        "open_folds": len(schedule_) - len(paired),
        "model_wins": sum(d > 0 for d in differences),
        "mean_paired_net": {
            kind: sum(f["portfolios"][kind]["net"] for f in paired) / len(paired)
            if paired
            else None
            for kind in ("model", "baseline")
        },
        "mean_paired_difference": sum(differences) / len(differences) if differences else None,
        "mean_stress_difference": sum(stress) / len(stress) if stress else None,
        "mean_difference_without_best_period": (sum(differences) - max(differences))
        / (len(differences) - 1)
        if len(differences) > 1
        else None,
        "adjacent_overlapping_hold_periods": overlap,
    }


def run(root, now, fetch_enabled):
    panel, universe, sources = inputs()
    binding = seal(root, now, sources, universe)
    digest, schedule_ = binding["seal_sha256"], binding["payload"]["schedule"]
    folders = {name: root / name for name in ("inbox", "decisions", "folds", "market")}
    for path in folders.values():
        path.mkdir(exist_ok=True)
    base, base_sha = labels.member(features.SNAPSHOT)
    market.check(base_sha == sources["initial_sec_snapshot_sha256"], "INITIAL_SEC_SOURCE_CHANGED")
    published_end = base["binding"]["end"]
    observed, gaps, progress = [], {}, []
    with requests.Session() as session:
        fetch = labels.fetcher(session, fetch_enabled)
        for point in schedule_:
            anchor = point["anchor"]
            if now < datetime.fromisoformat(point["decision_utc"]):
                progress.append({"anchor": anchor, "status": "SIGNAL_IN_FUTURE"})
                continue
            decision_path = folders["decisions"] / f"{anchor}.json"
            fold_path = folders["folds"] / f"{anchor}.json"
            decision = checkpoint(decision_path, digest)
            if decision is None:
                evidence, evidence_sha = market.packet(
                    folders["inbox"] / f"{anchor}-decision.json", anchor, "DECISION"
                )
                decision, gaps[anchor] = plan_decision(
                    folders["market"], point, universe, evidence, evidence_sha, panel, fetch
                )
                if decision is None:
                    progress.append({"anchor": anchor, "status": "DECISION_EVIDENCE_INCOMPLETE"})
                    continue
                publish(decision_path, digest, decision)
            if now < datetime.fromisoformat(point["label_mature_utc"]):
                progress.append({"anchor": anchor, "status": "LABEL_IN_FUTURE"})
                continue
            exit_date = date.fromisoformat(point["exit"])
            if now.astimezone(labels.bars_runner.transport.NY).date() <= exit_date:
                progress.append({"anchor": anchor, "status": "HISTORICAL_SIP_BUFFER"})
                continue
            cached = checkpoint(fold_path, digest)
            if cached is None:
                evidence, evidence_sha = market.packet(
                    folders["inbox"] / f"{anchor}-outcome.json", anchor, "OUTCOME"
                )
                if not evidence:
                    progress.append({"anchor": anchor, "status": "OUTCOME_EVIDENCE_INCOMPLETE"})
                    continue
                cached = settle(folders["market"], point, decision, evidence, evidence_sha, fetch)
                if all(row["gross"] is not None for row in cached["rows"].values()):
                    publish(fold_path, digest, cached)
            market.check(
                cached["decision_sha256"] == development.stable_hash(decision),
                "FOLD_DECISION_BINDING_MISMATCH",
            )
            panel[anchor] = cached["rows"]
            observed.append(cached)
            progress.append({"anchor": anchor, "status": "ASSESSED"})
    future = next((p for p in schedule_ if datetime.fromisoformat(p["decision_utc"]) > now), None)
    if future:
        gaps["next_signal"] = missing_universe(
            universe, "FUTURE_SIGNAL_LISTING_AND_LIQUIDITY_REQUIRED"
        )
        for row in gaps["next_signal"].values():
            row["anchor"] = future["anchor"]
            if published_end < future["anchor"]:
                row["sec_snapshot"] = "INITIAL_PUBLICATION_BEHIND_SIGNAL"
    report = summary(schedule_, observed, now)
    labels.save(
        root / "preflight.json",
        report
        | {
            "seal_sha256": digest,
            "initial_sec_through": published_end,
            "planned_signals": schedule_,
            "progress": progress,
            "gaps": gaps,
            "folds": observed,
        },
    )
    print(json.dumps(report | {"report": str(root / "preflight.json"), "seal_sha256": digest}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="reuse archived bars only")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    with stage_lock(OUT / ".holdout.lock"):
        run(OUT, datetime.now(UTC), not args.offline)


if __name__ == "__main__":
    main()
