#!/usr/bin/env python3
"""Publish an offline SEC Champion F preflight or run its explicitly bound window."""

import argparse
import csv
import hashlib
import json
import platform
import sqlite3
import sys
from collections import Counter
from datetime import date
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task100_backtest as backtest  # noqa: E402
import f01_task100_sources as sec  # noqa: E402
from run_f01_task982 import ARTIFACTS, offline_guard, pinned_json, sha  # noqa: E402
from run_f01_task983 import encode  # noqa: E402

from trading_system.backtest.research_registry import (  # noqa: E402
    FROZEN_CHAMPION_F,
    validate_champion_config,
)
from trading_system.config import load_strategy_config  # noqa: E402
from trading_system.data.market_sessions import (  # noqa: E402
    regular_session_bounds,
    required_daily_warmup_sessions,
    trading_sessions_between,
)
from trading_system.research.sec_champion_inputs import EXPANDED, STRICT  # noqa: E402
from trading_system.shadow.contracts import local_git_identity  # noqa: E402

OUTPUT = ARTIFACTS / "f01-task100-champion-sec-rebaseline-v1"
CONTRACT = "F_CHAMPION_SEC_REBASELINE_V1"
CONFIG = REPO / "config/strategy.yaml"
PERFORMANCE_FILES = (
    "candidate_decisions.csv",
    "positions.csv",
    "execution_legs.csv",
    "monthly_performance.csv",
    "equity_curve.csv",
    "performance_summary.json",
)


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def write_json(path, value):
    path.write_bytes(encode(value))


def cell(value):
    if isinstance(value, (list, tuple, dict)):
        return encode(value).decode().strip()
    return value


def csv_rows(path, rows, *, empty_columns=()):
    columns = sorted({key for row in rows for key in row}) or empty_columns
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: cell(value) for key, value in row.items()})


def strategy_binding(sources, config):
    validate_champion_config(config)
    _, archived = pinned_json(sources.roots["task983"] / "manifest.json", sec.PIT_SHA)
    paths = archived["binding"]["sources"]["frozen_paths"]
    sec.require(
        all(sha(REPO / item["path"]) == item["sha256"] for item in paths.values()),
        "TASK100_FROZEN_CHAMPION_CODE_OR_CONFIG_DRIFT",
    )
    return {
        "strategy": FROZEN_CHAMPION_F.production_label,
        "variant": FROZEN_CHAMPION_F.variant,
        "preset": FROZEN_CHAMPION_F.preset,
        "files": paths,
        "config_sha256": sha(CONFIG),
        "settings": config.model_dump(mode="json", exclude={"storage", "sec"}),
        "execution_integrity": "STRICT_DAILY_XNYS",
    }


def build_binding(published, qualities, market, strategy):
    paths = {
        *(REPO / "src/trading_system").rglob("*.py"),
        *(REPO / "scripts").glob("*task100*.py"),
        REPO / "scripts/f01_task983_pit.py",
        REPO / "scripts/run_f01_task983.py",
        REPO / "scripts/run_f01_task982.py",
        REPO / "scripts/f01_task971_coverage.py",
        REPO / "scripts/f01_readiness_inventory.py",
    }
    return json.loads(
        encode(
            {
                "contract": CONTRACT,
                "checkout": local_git_identity(),
                "sources": published.binding,
                "strategy": strategy,
                "qualities": list(qualities),
                "market_binding": market,
                "code": {p.relative_to(REPO).as_posix(): sha(p) for p in sorted(paths)},
                "runtime": {
                    p: version(p) for p in ("exchange-calendars", "numpy", "pandas", "pydantic")
                },
                "python": platform.python_version(),
                "pit": {
                    "decision": "REGULAR_XNYS_SESSION_CLOSE",
                    "receipt_versions": "HALF_OPEN",
                    "fundamental_fallback": False,
                    "admit_research_for_trading": False,
                },
            }
        )
    )


def existing(target, binding):
    sec.require(target.resolve() == target.absolute(), "TASK100_REDIRECTED_OUTPUT")
    _, manifest = pinned_json(target / "baseline_manifest.json")
    sec.require(
        manifest["binding"] == binding
        and all(manifest[key] is False for key in sec.GATES)
        and all(
            Path(name).name == name
            and (target / name).resolve() == (target / name).absolute()
            and sha(target / name) == expected
            for name, expected in manifest["artifacts"].items()
        ),
        "TASK100_OUTPUT_BINDING_MISMATCH",
    )
    return manifest


def publish(root, binding, operation):
    run_id = digest(binding)[:20]
    root = root.absolute()
    sec.require(root.resolve() == root, "TASK100_REDIRECTED_OUTPUT")
    root.mkdir(parents=True, exist_ok=True)
    target = root / run_id
    if target.exists():
        return target, existing(target, binding), True
    with TemporaryDirectory(prefix=".t-", dir=root) as work:
        stage = Path(work) / "result"
        stage.mkdir()
        outcome = operation(stage)
        manifest = {
            **outcome,
            **sec.GATES,
            "baseline_family": CONTRACT,
            "baseline_id": f"{CONTRACT}/{run_id}",
            "binding": binding,
            "artifacts": {p.name: sha(p) for p in sorted(stage.iterdir())},
        }
        write_json(stage / "baseline_manifest.json", manifest)
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            return target, existing(target, binding), True
    return target, manifest, False


def mode_summary(book, coverage, features, session_rows, end, market):
    unique = Counter()
    for cik in book.by_cik:
        seen = set()
        for r in book.by_cik[cik]:
            key = (
                r.fact.metric,
                r.fact.period_start,
                r.fact.period_end,
                r.fact.unit,
                r.fact.value,
                r.fact.accession_number,
            )
            if key not in seen:
                unique[r.fact.metric] += 1
                seen.add(key)
    windows = backtest.choose_windows(session_rows)
    return {
        "fundamental_data_history": [sec.START, end],
        "original_interval_observations": sum(unique.values()),
        "original_interval_observations_by_metric": {
            m: unique[m] for m in sorted({row["metric"] for row in coverage})
        },
        "issuers_with_input_observations": len(book.by_cik),
        "issuers_with_shares": len(
            {
                r["cik"]
                for r in coverage
                if r["metric"] == "shares_outstanding" and r["original_interval_observations"] > 0
            }
        ),
        "year_end_issuer_probes": len(features),
        "year_end_known_ocf": sum(row["ocf_ttm"] is not None for row in features),
        "year_end_roic_available": sum(row["roic"] is not None for row in features),
        "market_bound": market,
        "screenable_sessions": sum(ok for _, _, ok in session_rows),
        "windows": windows,
        "holdout_after": sec.DEVELOPMENT_CUTOFF,
    }


def blockers(mode):
    result = []
    if not mode["market_bound"]:
        result.append("NO_BOUND_HISTORICAL_SECURITY_AND_MARKET_BUNDLE")
    if mode["issuers_with_shares"] == 0:
        result.append("NO_APPROVED_ISSUER_SHARES_FOR_MARKET_CAP")
    if not any(mode["windows"].values()):
        result.append("NO_CONTIGUOUS_CHAMPION_SCOREABLE_WINDOW")
    return result


def preflight(stage, binding, published, market, config):
    books, source_diagnostics, issuers = published.facts(binding["qualities"])
    if market:
        start, end, securities, bars, invalid = sec.market_inputs(
            market,
            issuers,
            published.end,
            warmup=max(required_daily_warmup_sessions(config), config.universe.market_data_days),
        )
        scheduled, readiness = backtest.market_sessions(start, end, securities, bars, config)
        readiness["invalid_daily_bars"] = invalid
    else:
        securities, bars, scheduled = {}, {}, []
        readiness = published.market_diagnostics()
    all_facts, all_features, peer_coverage, modes = [], [], {}, {}
    for quality, book in books.items():
        annual = list(backtest.annual_fundamental_features(book, issuers, published.end))
        coverage = list(backtest.fundamental_coverage(book, issuers))
        sessions, screened, peers = backtest.session_coverage(
            book,
            securities,
            bars,
            scheduled,
            config,
        )
        all_facts.extend(coverage)
        all_features.extend(annual)
        all_features.extend({"scope": "BOUND_MARKET_AND_SEC_SESSION", **r} for r in screened)
        modes[quality] = mode_summary(book, coverage, annual, sessions, published.end, bool(market))
        modes[quality].update(
            {
                "blockers": blockers(modes[quality]),
                "candidate_evaluations": len(screened) if market else None,
                "candidate_gate_passes": sum(row["f_eligible"] for row in screened)
                if market
                else None,
                "sessions_without_supported_inputs": sum(not ok for _, _, ok in sessions)
                if market
                else None,
                "missing_required_features": dict(
                    Counter(
                        "OCF_UNKNOWN"
                        if row["ocf_positive"] is None
                        else "OTHER_REQUIRED_INPUT_UNAVAILABLE"
                        for row in screened
                        if not row["required_inputs_available"]
                    )
                ),
                "final_security_universe_count": max(
                    (len(w["symbols"]) for w in modes[quality]["windows"].values() if w),
                    default=0,
                ),
            }
        )
        peer_coverage[quality] = {
            "status": "EVALUATED" if scheduled else "NOT_EVALUATED_NO_JOIN",
            "groups": peers,
        }
    status = (
        "COMPLETE_PREFLIGHT_READY"
        if any(any(values["windows"].values()) for values in modes.values())
        else "COMPLETE_WITH_DATA_GAPS"
    )
    summary = {
        "status": status,
        "backtest": "NOT_EXECUTED",
        "modes": modes,
        "performance_artifacts": dict.fromkeys(PERFORMANCE_FILES, "NOT_EXECUTED"),
        "reporting_issuers": len(issuers),
        "window_selection": "Longest sufficiently scoreable contiguous window per period "
        "with a fixed verified universe. Earliest start breaks ties.",
        **sec.GATES,
    }
    write_json(stage / "source_binding.json", binding["sources"] | {"market": market})
    write_json(stage / "strategy_fingerprint.json", binding["strategy"])
    write_json(
        stage / "research_universe.json",
        {
            "research_scope": "FIXED_TASK98_CIK_COHORT_WITH_SURVIVORSHIP_LIMITATION",
            "issuer_catalog": issuers,
            "new_task99_issuers_admitted": 0,
            "exact_market_securities": {
                key: {
                    "cik": v.company.cik,
                    "epoch": v.epoch.record(),
                    "actions_reference": v.corporate_action_reference,
                }
                for key, v in sorted(securities.items())
            },
            "qualified_windows": {key: value["windows"] for key, value in modes.items()},
        },
    )
    csv_rows(stage / "fundamental_coverage.csv", all_facts)
    csv_rows(stage / "feature_availability.csv", all_features)
    write_json(
        stage / "pit_qualification.json",
        binding["pit"]
        | {
            "source_row_diagnostics": source_diagnostics,
            "strict_source": "TASK98_BOUND_ACCOUNTING_AND_STRICT_ORIGINAL",
            "expanded_source": "TASK981_BOUND_RESEARCH_RULE_VERIFIED_AND_STRICT_ORIGINAL",
            "no_later_comparison_values": True,
        },
    )
    write_json(stage / "security_market_readiness.json", readiness)
    write_json(stage / "peer_coverage.json", peer_coverage)
    write_json(stage / "preflight_summary.json", summary)
    write_json(
        stage / "data_quality_summary.json",
        {
            "classification": "RESEARCH_ONLY",
            "modes": modes,
            "source_exclusions": source_diagnostics,
        },
    )
    lines = [
        "# Champion F SEC Rebaseline · Preflight",
        "",
        f"**{status}**",
        "",
        "Die feste SEC-Kohorte ist survivorship-anfällig. Strategy-Scores brauchen einen",
        "gebundenen Markt- und Security-Join.",
        "",
        "Backtest-Status NOT_EXECUTED.",
        "",
    ]
    for quality, item in modes.items():
        lines += [
            f"## {quality}",
            "",
            f"{item['original_interval_observations']} Eingangsbeobachtungen mit Originalintervall",
            f"für {item['issuers_with_input_observations']} CIKs. "
            f"Issuer-Shares für {item['issuers_with_shares']} CIKs.",
            *(f"- {reason}" for reason in item["blockers"]),
            "",
        ]
    (stage / "final_report.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    return {"phase": "PREFLIGHT", "status": status, "backtest": "NOT_EXECUTED"}


def execute_backtest(stage, published, quality, market, window, config, preflight_mode):
    books, _, issuers = published.facts([quality])
    _, _, securities, bars, _ = sec.market_inputs(
        market,
        issuers,
        published.end,
        warmup=max(required_daily_warmup_sessions(config), config.universe.market_data_days),
    )
    decisions_file = stage / "candidate_decisions.csv"
    counts = Counter()
    candidate_writer = None
    with decisions_file.open("w", encoding="utf-8", newline="") as stream:

        def append(row):
            nonlocal candidate_writer
            if candidate_writer is None:
                candidate_writer = csv.DictWriter(stream, fieldnames=list(row), lineterminator="\n")
                candidate_writer.writeheader()
            candidate_writer.writerow({key: cell(value) for key, value in row.items()})
            counts["candidate_rows"] += 1
            counts["eligible_rows"] += row["entry_eligible"]
            counts["missing_roic"] += row["roic"] is None
            counts["reduced_quality_factors"] += row["reduced_quality_factors"]
            counts["reduced_valuation_factors"] += row["reduced_valuation_factors"]

        result = backtest.simulate(books[quality], securities, bars, window, config, append)

    def economic_rows(values):
        return [
            item.model_dump(mode="json")
            | {
                "cik": securities[item.symbol].company.cik,
                "security_id": securities[item.symbol].epoch.stable_security_identity,
            }
            for item in values
        ]

    csv_rows(
        stage / "positions.csv",
        economic_rows(result.positions),
        empty_columns=("position_id", "symbol", "entry_date", "exit_date"),
    )
    csv_rows(
        stage / "execution_legs.csv",
        economic_rows(result.trades),
        empty_columns=("execution_leg_id", "position_id", "symbol", "entry_date", "exit_date"),
    )
    csv_rows(
        stage / "equity_curve.csv", [point.model_dump(mode="json") for point in result.equity_curve]
    )
    performance, monthly = backtest.performance(result, 0)
    performance["unsupported_sessions_in_preflight_scope"] = preflight_mode[
        "sessions_without_supported_inputs"
    ]
    csv_rows(stage / "monthly_performance.csv", monthly)
    write_json(stage / "performance_summary.json", performance | {"status": "RESEARCH_ONLY"})
    write_json(
        stage / "data_quality_summary.json",
        {
            "research_only": True,
            "membership": window["symbols"],
            "quality_mode": quality,
            "scoring_diagnostics": counts,
            "coverage": preflight_mode,
        },
    )
    (stage / "final_report.md").write_text(
        "# Champion F SEC Rebaseline\n\n**COMPLETE_BACKTEST_BASELINE · RESEARCH_ONLY**\n\n"
        f"Qualitätsmodus {quality}. Geprüfter Zeitraum {window['start']} bis {window['end']}. "
        f"{len(window['symbols'])} Securities und {len(result.trades)} Ausführungslegs.\n\n"
        f"Gesamtrendite {result.metrics.total_return:.2%}. "
        f"Maximaler Drawdown {result.metrics.maximum_drawdown:.2%}.\n\n"
        "Die feste Kohorte und ihr Markt-/Security-Scope begrenzen die Aussagekraft.\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "phase": "BACKTEST",
        "status": "COMPLETE_BACKTEST_BASELINE",
        "quality": quality,
        "classification": "RESEARCH_ONLY",
    }


def run(args, *, root=OUTPUT, artifacts=ARTIFACTS):
    qualities = (args.quality,) if args.quality else ((STRICT,) if args.run else (STRICT, EXPANDED))
    manifest_path = getattr(args, "fundamentals_manifest", None)
    if manifest_path:
        from f01_task1001_export import Published

        sources = Published(artifacts, manifest_path)
    else:
        sources = sec.Published(artifacts, qualities)
    config = load_strategy_config(CONFIG)
    strategy = strategy_binding(sources, config)
    market = sec.market_binding(args.market_manifest)
    prebinding = build_binding(sources, qualities, market, strategy) | {"phase": "PREFLIGHT"}
    path, manifest, reused = publish(
        root,
        prebinding,
        lambda stage: preflight(stage, prebinding, sources, market, config),
    )
    meta = {
        "status": manifest["status"],
        "preflight": str(path),
        "reused": reused,
        "backtest": "NOT_EXECUTED",
    }
    if not args.run:
        return meta
    pre = pinned_json(
        path / "preflight_summary.json", manifest["artifacts"]["preflight_summary.json"]
    )[1]
    quality = qualities[0]
    mode = pre["modes"][quality]
    window = mode["windows"][args.period]
    if window is None:
        return meta | {
            "backtest": "PARTIAL_BLOCKED",
            "blockers": mode["blockers"] or ["NO_WINDOW_IN_REQUESTED_PERIOD"],
        }
    window = window | {key: date.fromisoformat(window[key]) for key in ("start", "end")}
    boundaries = [
        (day, *regular_session_bounds(day))
        for day in trading_sessions_between(window["start"], window["end"])
    ]
    binding = json.loads(
        encode(
            prebinding
            | {
                "phase": "BACKTEST",
                "preflight_id": manifest["baseline_id"],
                "preflight_manifest_sha256": sha(path / "baseline_manifest.json"),
                "period_kind": args.period,
                "window": window,
                "calendar_sha256": digest(boundaries),
            }
        )
    )
    target, completed, reused = publish(
        root,
        binding,
        lambda stage: execute_backtest(
            stage,
            sources,
            quality,
            market,
            window,
            config,
            mode,
        ),
    )
    return meta | {
        "backtest": completed["status"],
        "directory": str(target),
        "reused": reused,
        "baseline_id": completed["baseline_id"],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="explicit offline research backtest")
    parser.add_argument("--quality", choices=(STRICT, EXPANDED))
    parser.add_argument("--period", choices=backtest.PERIODS, default="development")
    parser.add_argument("--market-manifest", type=Path, help="local qualified market-only bundle")
    parser.add_argument(
        "--fundamentals-manifest",
        type=Path,
        help="completed local Task 10.0.1 SEC research publication",
    )
    args = parser.parse_args(argv)
    sys.addaudithook(offline_guard)
    try:
        result = run(args)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "PARTIAL_BLOCKED", "reason": str(exc), "backtest": "NOT_EXECUTED"}
    print(encode(result).decode(), end="")
    return 3 if "PARTIAL_BLOCKED" in (result["status"], result["backtest"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
