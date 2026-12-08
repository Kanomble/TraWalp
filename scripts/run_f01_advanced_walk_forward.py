#!/usr/bin/env python3
"""Fit and evaluate the fixed Advanced development pilot by monthly fold."""

import argparse
import json
import math
import platform
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import f01_advanced_walk_forward_market as market
import numpy as np
import run_f01_advanced_label_pilot as labels

from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.data.sec_sync_persistence import stage_lock

OUT = labels.scope_runner.OUT / "walk-forward"
MONTHS, WARMUP, HORIZON, PICKS = 24, 12, 21, 5
SIDE_COST = 0.0005
RIDGE = 1.0
CONFIG = {
    "contract": "F01_ADVANCED_WALK_FORWARD_DEVELOPMENT_V1",
    "window": "24_CONSECUTIVE_COMPLETE_MONTH_ENDS_MAXIMIZE_MIN_THEN_TOTAL_FEATURE_COVERAGE",
    "window_min_date": "2024-01-01",
    "minimum_feature_issuers": 5,
    "warmup_anchors": WARMUP,
    "horizon": HORIZON,
    "features": ["ttm_operating_cash_flow/total_assets", "cash/total_assets"],
    "model": "RIDGE_EXPANDING_POPULATION_STANDARDIZATION_TRAINING_ONLY",
    "ridge_penalty": RIDGE,
    "baseline": "RANK_TTM_OPERATING_CASH_FLOW_OVER_TOTAL_ASSETS",
    "long_count": PICKS,
    "weights": "EQUAL_WEIGHT",
    "cost_each_side_bps": 5,
    "return_basis": "NEXT_XNYS_OPEN_TO_21ST_XNYS_CLOSE_INDEPENDENT_HOLDING_PERIODS",
    "quality": "expanded-research",
    "universe": "RETROSPECTIVE_2024_RESEARCH_COHORT_WITH_HISTORICAL_EXIT",
}


def stable_hash(value):
    return labels.sha(json.dumps(value, sort_keys=True, allow_nan=False).encode())


def feature_window(cases):
    root = labels.scope_runner.RESEARCH / "features"
    preflight, preflight_sha = labels.member(root / "research_preflight.json")
    manifest_path = Path(preflight["binding"]["snapshot"])
    labels.verify(
        labels.sha(manifest_path.read_bytes()) == preflight["binding"]["snapshot_sha256"],
        "PUBLISHED_SEC_MANIFEST_CHANGED",
    )
    portfolio = {c["cik"]: symbol for symbol, c in cases.items()}
    monthlies = {
        row["date"]
        for row in preflight["coverage"]
        if row["mode"] == CONFIG["quality"] and row["date"] >= CONFIG["window_min_date"]
    }
    calendar = trading_sessions_between(date.fromisoformat(min(monthlies)), date(2026, 9, 15))
    month_end = {
        d.isoformat()
        for d, following in zip(calendar[:-1], calendar[1:], strict=True)
        if d.month != following.month
    }
    monthlies &= month_end
    points, bindings = defaultdict(dict), {}
    for year in sorted({d[:4] for d in monthlies}):
        source = root / f"features-{year}.json"
        chunk, digest = labels.member(source)
        labels.verify(
            chunk["binding"] == preflight["binding"]
            and stable_hash(chunk["rows"]) == chunk["rows_sha256"],
            f"FEATURE_CHUNK_HASH_MISMATCH: {year}",
        )
        bindings[year] = digest
        for row in chunk["rows"]:
            anchor, cik = row["date"], row["cik"]
            if (
                anchor not in monthlies
                or cik not in portfolio
                or row["mode"] != CONFIG["quality"]
                or row["advanced_missing"]
            ):
                continue
            symbol = portfolio[cik]
            v = row["values"]
            assets = float(v["total_assets"])
            if assets <= 0 or date.fromisoformat(anchor) >= market.through(symbol, date.max):
                continue
            features = [float(v["operating_cash_flow"]) / assets, float(v["cash"]) / assets]
            labels.verify(all(map(math.isfinite, features)), "NONFINITE_FEATURE")
            labels.verify(symbol not in points[anchor], "DUPLICATE_FEATURE")
            points[anchor][symbol] = features
    ordered = sorted(monthlies)
    alternatives = []
    for i in range(len(ordered) - MONTHS + 1):
        anchors = ordered[i : i + MONTHS]
        start, end = date.fromisoformat(anchors[0]), date.fromisoformat(anchors[-1])
        if (end.year - start.year) * 12 + end.month - start.month != MONTHS - 1:
            continue
        counts = [len(points[d]) for d in anchors]
        alternatives.append((min(counts), sum(counts), anchors))
    best = max(alternatives, key=lambda x: (x[0], x[1], x[2][0]))
    labels.verify(best[0] >= CONFIG["minimum_feature_issuers"], "NO_CONTIGUOUS_FEATURE_WINDOW")
    min_count, total, anchors = best
    start = calendar.index(date.fromisoformat(anchors[0]))
    end = calendar.index(date.fromisoformat(anchors[-1])) + HORIZON
    return (
        {a: points[a] for a in anchors},
        calendar[start : end + 1],
        {
            "feature_preflight_sha256": preflight_sha,
            "feature_chunks_sha256": bindings,
            "snapshot_sha256": preflight["binding"]["snapshot_sha256"],
            "feature_minimum": min_count,
            "feature_rows": total,
            "alternative_windows": len(alternatives),
        },
    )


def observations(features, calendar, cases, admitted, raw, adjusted, actions, successor):
    output = defaultdict(dict)
    for symbol in sorted(admitted):
        prices = adjusted[symbol]
        events, undated, review, _ = labels.reconcile(
            prices, raw[symbol], actions, cases[symbol], calendar, reviewed=market.REVIEWED
        )
        active_through = market.through(symbol, calendar[-1])
        for anchor, candidates in features.items():
            if symbol not in candidates:
                continue
            decision = date.fromisoformat(anchor)
            index = calendar.index(decision)
            entry, exit_ = calendar[index + 1], calendar[index + HORIZON]
            if entry > active_through:
                continue
            issues = [code for day, code in review if entry <= day <= exit_]
            issues.extend(
                "UNVERIFIED_LIFECYCLE_ACTION"
                for event in events
                if event["type"] != "cash_dividends"
                and event["sec_review"] is None
                and event["effective"] <= exit_
            )
            if undated:
                issues.append("UNDATED_ACTION")
            terminal_value = None
            treatment = "ADJUSTED_OPEN_TO_CLOSE"
            if exit_ > active_through:
                supported = (
                    symbol == "ANSS"
                    and exit_ in successor
                    and any(
                        e["sec_review"]
                        and e["sec_review"]["conclusion"] == "ANSS_CASH_AND_SNPS_CONSIDERATION"
                        for e in events
                    )
                    and not any(
                        e["type"] == "cash_dividends" and entry < e["effective"] <= exit_
                        for e in events
                    )
                )
                if supported and entry in raw[symbol]:
                    terms = market.ANSS_TERMS
                    payoff = Decimal(str(terms["cash_rate"])) + (
                        Decimal(str(terms["acquirer_rate"])) * successor[exit_]["c"]
                    )
                    terminal_value = payoff / raw[symbol][entry]["o"]
                    treatment = "ANSS_CONSIDERATION_CASH_AND_SNPS_CLOSE"
                else:
                    issues.append("UNRESOLVED_EXIT_DURING_HOLDING_PERIOD")
            elif any(d not in prices or d not in raw[symbol] for d in (entry, exit_)):
                issues.append("MISSING_ENTRY_OR_EXIT")
            else:
                terminal_value = prices[exit_]["c"] / prices[entry]["o"]
            output[anchor][symbol] = {
                "features": candidates[symbol],
                "label_available_utc": regular_session_bounds(exit_)[1].isoformat(),
                "entry_utc": regular_session_bounds(entry)[0].isoformat(),
                "gross": None if issues else float(terminal_value - 1),
                "treatment": treatment,
                "issues": sorted(set(issues)),
            }
    return dict(output)


def rank(scores):
    return sorted(scores, key=lambda name: (-scores[name], name))[:PICKS]


def portfolio_result(picks, available):
    absent = {s: available[s]["issues"] for s in picks if available[s]["gross"] is None}
    gross = None if absent else sum(available[s]["gross"] for s in picks) / len(picks)
    return {
        "symbols": picks,
        "missing_outcomes": absent,
        "gross": gross,
        "net": None if gross is None else (1 + gross) * (1 - SIDE_COST) / (1 + SIDE_COST) - 1,
    }


def fold(anchor, panel):
    available = panel.get(anchor, {})
    cutoff = regular_session_bounds(date.fromisoformat(anchor))[1].isoformat()
    training = [
        (day, row)
        for day, rows in sorted(panel.items())
        if day < anchor
        for row in rows.values()
        if row["gross"] is not None and row["label_available_utc"] < cutoff
    ]
    result = {
        "anchor": anchor,
        "decision_utc": cutoff,
        "training_rows": len(training),
        "training_anchors": sorted({day for day, _ in training}),
        "candidate_count": len(available),
    }
    if len(available) < PICKS or len(training) < PICKS:
        return result | {"status": "INSUFFICIENT_DATA"}
    x = np.asarray([row["features"] for _, row in training], dtype=float)
    y = np.asarray([row["gross"] for _, row in training], dtype=float)
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1
    x = (x - center) / scale
    coefficient = np.linalg.solve(
        x.T @ x / len(x) + RIDGE * np.eye(x.shape[1]), x.T @ (y - y.mean()) / len(x)
    )
    baseline = rank({symbol: row["features"][0] for symbol, row in available.items()})
    model = rank(
        {
            symbol: float(y.mean() + ((row["features"] - center) / scale) @ coefficient)
            for symbol, row in available.items()
        }
    )
    base_result = portfolio_result(baseline, available)
    model_result = portfolio_result(model, available)
    paired = base_result["net"] is not None and model_result["net"] is not None
    return result | {
        "status": "PAIRED" if paired else "SELECTED_OUTCOME_MISSING",
        "latest_training_label_available_utc": max(
            row["label_available_utc"] for _, row in training
        ),
        "baseline": base_result,
        "model": model_result,
    }


def run(fetch):
    cases, _, _, _, _, coverage, pilot_bindings = labels.pilot_inputs()
    features, calendar, feature_bindings = feature_window(cases)
    anchors = list(features)
    raw, adjusted, actions, market_bindings = market.market_data(
        OUT, cases, calendar, coverage, fetch_enabled=fetch
    )
    last_anss_anchor = max(date.fromisoformat(d) for d, rows in features.items() if "ANSS" in rows)
    successor, successor_evidence = market.merger_proceeds_quotes(
        OUT,
        calendar[calendar.index(last_anss_anchor) + HORIZON],
        fetch_enabled=fetch,
    )
    admitted, security = market.sec_evidence(
        OUT, cases, calendar[0], calendar[-1], fetch_enabled=fetch
    )
    panel = observations(features, calendar, cases, admitted, raw, adjusted, actions, successor)
    inputs = {
        "contract": CONFIG,
        "pilot": pilot_bindings,
        "features": feature_bindings,
        "market": market_bindings,
        "anss_exit": successor_evidence,
        "reviewed_actions": list(market.REVIEWED.values()),
        "security_sha256": stable_hash(security),
        "panel_sha256": stable_hash(panel),
        "runtime": {"python": platform.python_version(), "numpy": np.__version__},
        "code_sha256": {
            path.name: labels.sha(path.read_bytes())
            for path in map(
                Path,
                (
                    __file__,
                    market.__file__,
                    labels.__file__,
                    labels.scope_runner.__file__,
                    labels.bars_runner.__file__,
                ),
            )
        },
    }
    binding = stable_hash(inputs)
    destination = OUT / binding
    destination.mkdir(exist_ok=True)
    labels.save(destination / "panel.json", panel)
    rows, reused = [], 0
    for anchor in anchors[WARMUP:]:
        path = destination / f"fold-{anchor}.json"
        if path.exists():
            saved, _ = labels.member(path)
            labels.verify(
                saved["binding"] == binding
                and saved["fold"]["anchor"] == anchor
                and saved["fold_sha256"] == stable_hash(saved["fold"]),
                "FOLD_CHECKPOINT_MISMATCH",
            )
            rows.append(saved["fold"])
            reused += 1
        else:
            value = fold(anchor, panel)
            labels.save(
                path, {"binding": binding, "fold": value, "fold_sha256": stable_hash(value)}
            )
            rows.append(value)
    paired = [r for r in rows if r["status"] == "PAIRED"]
    result = {
        "status": "DEVELOPMENT_PAIRED" if len(paired) == len(rows) else "DEVELOPMENT_WITH_GAPS",
        "input_binding": binding,
        "inputs": inputs,
        "security_admitted": sorted(admitted),
        "training_and_evaluation_anchors": anchors,
        "feature_counts": {d: len(v) for d, v in features.items()},
        "eligible_counts": {d: len(panel.get(d, {})) for d in anchors},
        "number_evaluation_folds": len(rows),
        "paired_folds": len(paired),
        "mean_paired_net": {
            kind: sum(r[kind]["net"] for r in paired) / len(paired) if paired else None
            for kind in ("baseline", "model")
        },
        "folds": rows,
        "reused_fold_checkpoints": reused,
    }
    path = destination / "result.json"
    labels.save(path, result)
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "status",
                    "number_evaluation_folds",
                    "paired_folds",
                    "mean_paired_net",
                    "reused_fold_checkpoints",
                )
            }
            | {"result": str(path)}
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="reuse acquired archives")
    options = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    with stage_lock(OUT / ".walk-forward.lock"):
        run(not options.offline)


if __name__ == "__main__":
    main()
