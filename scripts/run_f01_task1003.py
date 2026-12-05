#!/usr/bin/env python3
"""Publish a local, offline historical market and security evidence audit."""

import argparse
import hashlib
import json
import sys
from datetime import date
from importlib.metadata import version
from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task1003_evidence as sources  # noqa: E402
import f01_task1003_market as market  # noqa: E402
from run_f01_task100 import CONFIG, csv_rows, sec, write_json  # noqa: E402
from run_f01_task982 import ARTIFACTS, offline_guard  # noqa: E402

from trading_system.backtest.research_registry import validate_champion_config  # noqa: E402
from trading_system.config import load_strategy_config  # noqa: E402
from trading_system.data.market_sessions import trading_sessions_between  # noqa: E402

CONTRACT = "F01_TASK1003_HISTORICAL_MARKET_SECURITY_V1"
OUTPUT = ARTIFACTS / "f01-task1003-historical-market-security-v1"
FINGERPRINTS = (
    "scripts/run_f01_task1003.py",
    "scripts/f01_task1003_evidence.py",
    "scripts/f01_task1003_market.py",
    "scripts/f01_task100_sources.py",
    "scripts/f01_task100_backtest.py",
    "config/strategy.yaml",
    "src/trading_system/backtest/research_registry.py",
    "src/trading_system/data/security_identity.py",
    "src/trading_system/data/observations.py",
    "src/trading_system/data/market_sessions.py",
    "src/trading_system/models/market_data.py",
)


def intervals(sessions, observed):
    return [
        {"start": days[0], "end": days[-1], "sessions": len(days)}
        for present, block in groupby(sessions, key=observed.__contains__)
        if (days := list(block)) and present
    ]


def archived_reports(evidence, artifacts, req):
    roster, series, metrics, epochs, action_cases, summary, samples = sources.historical(
        evidence, artifacts
    )
    calendar = trading_sessions_between(
        date.fromisoformat(summary["first_preroll"]), date.fromisoformat(summary["end"])
    )
    coverage, sessions, spy, candidates = [], [], [], []
    for key, counts in sorted(metrics.items()):
        symbol, source, provider, feed, adjustment, timeframe = key
        available = series[key]
        identity = dict(
            symbol=symbol,
            source=source,
            provider=provider,
            feed=feed,
            adjustment=adjustment,
            timeframe=timeframe,
        )
        coverage.append(
            identity
            | dict(counts)
            | {
                "usable_sessions": len(available),
                "missing_sessions": counts["reference_sessions"] - len(available),
                "first_usable": min(available, default=None),
                "last_usable": max(available, default=None),
                "row_source_reference": "UNAVAILABLE_IN_CENSUS",
                "separate_invalid_and_duplicate_counts": "UNAVAILABLE_IN_CENSUS",
                "known_sip_all": (provider, feed, adjustment, timeframe) == sources.SIP,
            }
        )
        blocks = intervals(calendar, available)
        sessions.extend(identity | block for block in blocks)
        if symbol == "SPY":
            spy.append(
                identity
                | {
                    "usable_sessions": len(available),
                    "longest_consecutive_bars": max((b["sessions"] for b in blocks), default=0),
                    "required_decision_bars": req["decision_bars_including_current"],
                }
            )
        else:
            benchmark = ("SPY", *key[1:])
            if benchmark in series:
                options = market.windows(calendar, {symbol: available & series[benchmark]}, req)
                candidates.extend(
                    identity | candidate | {"classification": "TECHNICAL_CENSUS_ONLY"}
                    for candidate in options
                    if candidate["first_signal"] >= sec.START
                )
    actions, basis, conflicts = [], [], []
    for symbol, record in sorted(action_cases["cases"].items()):
        actions.extend(
            {
                "symbol": symbol,
                "status": record["status"],
                "blockers": record["blockers"],
                "observation": observation,
            }
            for observation in record["observations"] or [None]
        )
        basis.append(
            {
                "symbol": symbol,
                "status": record["status"],
                "reasons": record["blockers"],
                "adjustment_comparison": record.get("adjustment_ratios"),
            }
        )
        if symbol == "JATT_ZURA":
            conflicts.append(
                {
                    "symbol": symbol,
                    "status": "TICKER_REUSE_DATED_POINTS",
                    "reasons": record["blockers"],
                }
            )
    witnesses = {row["symbol"] for row in epochs if row["status"] == "DATED_WITNESS_ONLY"}
    cohort = {row["symbol"] for row in epochs if row["status"] == "SECURITY_EPOCH_UNRESOLVED"}
    sip_bars = {
        row["symbol"]: row["usable_sessions"]
        for row in coverage
        if row["known_sip_all"] and row["source"] == "forward"
    }
    labels = sorted(
        (s for s in cohort if sip_bars.get(s, 0)),
        key=lambda s: (s not in action_cases["cases"], s not in witnesses, -sip_bars[s], s),
    )
    return roster, {
        "market_inventory.json": {
            "scope": "SEALED_TASK95_CENSUS_AND_ALPACA_MASSIVE_IDENTITY_ACTION_PROBES",
            "companies": len({roster[s] for s in cohort if s in roster}),
            "market_census_symbol_labels": len({key[0] for key in metrics}),
            "start": sec.START,
            "end": summary["end"],
            "reference_sessions": summary["sessions_from_2010"],
            "datasets": summary["local_sources"],
            "issuer_selection": "BOUND_COHORT_WITH_LOCAL_SIP_BARS_THEN_DOCUMENT_AND_BAR_COVERAGE",
            "survivorship": "NOT_VERIFIED_FIXED_RESEARCH_COHORT",
        },
        "provider_feed_coverage.csv": coverage
        + [row | {"classification": "FROZEN_PROVIDER_COVERAGE_DIAGNOSTIC"} for row in samples],
        "historical_security_epochs.csv": epochs,
        "identity_conflicts.csv": conflicts,
        "corporate_actions_review.csv": actions,
        "price_eps_shares_basis_review.csv": basis,
        "spy_warmup_coverage.csv": spy,
        "market_session_coverage.csv": sessions,
        "candidate_windows.csv": candidates,
        "champion_market_readiness.json": {
            "status": "MARKET_SECURITY_EVIDENCE_INCOMPLETE",
            "requirements": req,
            "pilot_symbols": ["SPY", *labels[:5]],
            "archived_verified_intervals": action_cases["qualified_intervals"],
            "market_blockers": [
                "HISTORICAL_SECURITY_INTERVAL_UNVERIFIED",
                "CORPORATE_ACTION_AND_PRICE_EPS_SHARES_BASIS_UNVERIFIED",
                "INDEPENDENT_REVIEW_MISSING",
            ],
        },
    }


def provider_plan(symbols, start, end):
    """Finite future request specification. The offline runner only publishes the plan."""
    try:
        anniversary = start.replace(year=start.year + 1)
    except ValueError:  # February 29
        anniversary = start.replace(year=start.year + 1, day=28)
    sec.require(start <= end < anniversary, "TASK1003_PROVIDER_SECTION_MAX_TWELVE_MONTHS")
    sec.require(
        1 <= len(symbols) <= 6 and len(set(symbols)) == len(symbols),
        "TASK1003_PROVIDER_SCOPE_LIMIT",
    )
    return {
        "status": "PLAN_ONLY",
        "provider": "alpaca",
        "feed": "sip",
        "adjustment": "all",
        "timeframe": "1Day",
        "start": start,
        "end": end,
        "sections": [symbols[i : i + 5] for i in range(0, len(symbols), 5)],
        "requires": [
            "MANUAL_SCOPE_AUTHORIZATION",
            "SIP_HISTORICAL_ENTITLEMENT_AND_ARCHIVAL_TERMS",
            "STOP_ON_ACCESS_DENIAL",
            "EXPLICIT_SYMBOL_ASOF_AND_SECURITY_ID_BINDING",
        ],
        "adapter": "f01_task96_network.alpaca_fetch",
        "transport_contract": {
            "timeout_seconds": 30,
            "max_pages_per_section": 8,
            "response_size_max_bytes": 8 * 1024**2,
            "persistent_budget_and_retry_after": True,
            "archive_original_response_and_receipt": True,
            "sensitive_values_in_receipts": False,
        },
    }


def write_bundle(stage, pack, proof, roster, req):
    folder = stage / "market-bundle"
    folder.mkdir()
    universe, bars = proof["contract"]
    write_json(folder / "universe.json", universe)
    csv_rows(
        folder / "daily_bars.csv",
        [
            {k: row[k] for k in market.BAR_COLUMNS}
            | {"source_reference": pack.reference_uri(row["source_reference"])}
            for row in bars
        ],
    )
    write_json(
        folder / "manifest.json",
        {
            "contract": sec.MARKET_CONTRACT,
            "purpose": "RESEARCH_ONLY",
            **dict(zip(("provider", "feed", "adjustment", "timeframe"), sources.SIP, strict=True)),
            "requested_start": proof["start"],
            "requested_end": proof["end"],
            "independent_review_reference": pack.review_reference,
            **sec.GATES,
            "files": {name: sec.sha(folder / name) for name in ("universe.json", "daily_bars.csv")},
        },
    )
    loaded = sec.market_binding(folder / "manifest.json")
    _, _, securities, observed, invalid = sec.market_inputs(
        loaded,
        {cik: label for label, cik in roster.items()},
        proof["end"],
        warmup=req["bundle_prior_sessions"],
    )
    expected = set(trading_sessions_between(proof["warmup_start"], proof["end"]))
    sec.require(
        not invalid
        and set(securities) == set(proof["symbols"])
        and all(set(observed[s]) == expected for s in securities),
        "TASK1003_TASK100_CONSUMER_CONFIGURATION_MISMATCH",
    )


def publish(root, binding, reports, pack, proof, roster, req):
    sec.require(
        root.resolve() == root.absolute()
        and not sources.FORBIDDEN.intersection(p.lower() for p in root.parts),
        "TASK1003_OUTPUT_REDIRECTED",
    )
    root.mkdir(exist_ok=True)
    raw = json.dumps(binding, sort_keys=True, default=str).encode()
    identity = hashlib.sha256(raw).hexdigest()[:24]
    directory = root / identity
    status = reports["champion_market_readiness.json"]["status"]
    if directory.exists():
        _, manifest = sec.pinned_json(directory / "source_evidence_manifest.json")
        sec.require(directory.resolve() == directory.absolute(), "TASK1003_OUTPUT_REDIRECTED")
        observed = {
            p.relative_to(directory).as_posix() for p in directory.rglob("*") if p.is_file()
        }
        sec.require(
            manifest["binding"] == json.loads(raw)
            and observed == set(manifest["files"]) | {"source_evidence_manifest.json"}
            and all(sec.sha(directory / p) == sha for p, sha in manifest["files"].items()),
            "TASK1003_PUBLISHED_ARTIFACT_HASH_MISMATCH",
        )
        return {
            "status": status,
            "directory": str(directory),
            "reused": True,
            "market_manifest": manifest["market_manifest"],
        }
    with TemporaryDirectory(prefix=".task1003-", dir=root) as temp:
        stage = Path(temp) / "publication"
        stage.mkdir()
        for name, result in reports.items():
            if name.endswith(".csv"):
                csv_rows(stage / name, result, empty_columns=("symbol", "status"))
            else:
                write_json(stage / name, result)
        contract = None
        if proof and proof["contract"]:
            write_bundle(stage, pack, proof, roster, req)
            contract = "market-bundle/manifest.json"
        (stage / "final_report.md").write_text(final_report(reports, contract), encoding="utf-8")
        write_json(
            stage / "source_evidence_manifest.json",
            {
                "contract": CONTRACT,
                "publication": identity,
                "binding": binding,
                "status": status,
                **sec.GATES,
                "market_manifest": contract,
                "files": {
                    p.relative_to(stage).as_posix(): sec.sha(p)
                    for p in sorted(stage.rglob("*"))
                    if p.is_file()
                },
            },
        )
        stage.rename(directory)
    return {
        "status": status,
        "directory": str(directory),
        "reused": False,
        "market_manifest": contract,
    }


def final_report(reports, contract):
    status = reports["champion_market_readiness.json"]
    feature = reports["fundamental_dependency_gaps.json"]
    windows = reports["candidate_windows.csv"]
    earliest = [
        min(
            (
                row
                for row in windows
                if row["period"] == period and row["classification"] == category
            ),
            key=lambda row: (row["first_signal"], row["symbol"]),
            default=None,
        )
        for period in ("development", "holdout")
        for category in ("QUALIFIED_MARKET_SECURITY", "TECHNICAL_CENSUS_ONLY")
    ]
    epochs = [
        row["symbol"]
        for row in reports["historical_security_epochs.csv"]
        if row["status"] == "QUALIFIED_INTERVAL"
    ]
    text = [
        "# Historische Markt- und Security-Evidenz",
        "",
        f"Marktstatus **{status['status']}**.",
        "",
        f"Pilot-Planung {', '.join(status['pilot_symbols'])}.",
        f"Qualifizierte Security-Epochen {', '.join(sorted(set(epochs))) or 'keine'}.",
        "Technisch lückenlose Reihen je Quelle und Symbol stehen in der Session-Coverage.",
        "Corporate-Action-, Listing- und Adjustierungsnachweise bleiben eigene Prüfbedingungen.",
        "",
        "## Früheste Fenster",
        "",
    ]
    for label, row in zip(
        (
            "Development qualifiziert",
            "Development technisch",
            "Holdout qualifiziert",
            "Holdout technisch",
        ),
        earliest,
        strict=True,
    ):
        description = (
            f"{row['symbol']} ab {row['first_signal']} mit Ausführungsende {row['execution_end']}"
            if row
            else "unbelegt"
        )
        if row and row.get("source"):
            description += (
                f" ({row['source']}, {row['provider']}/{row['feed']}/{row['adjustment']})"
            )
        text.append(f"- {label} · {description}")
    text += ["", "## Offene Evidenz", ""]
    text += [f"- {code}" for code in [*status["market_blockers"], *feature["blockers"]]]
    text.extend(
        [
            "",
            "Gezielte Beschaffung erst für konkret fehlende SIP/all-Sessions, geprüfte historische "
            "Listings und Aktienklassen, Ereigniszeitpunkte und einen kompatiblen "
            "Preis-/EPS-/Shares-Maßstab. Der Research-Scope kann Survivorship-Bias enthalten.",
            f"Task-10.0-Marktmanifest **{contract or 'NOT_PUBLISHED'}**.",
            "Champion-F-Backtest **NOT_EXECUTED**.",
            "",
        ]
    )
    return "\n".join(text)


def run(args, *, root=OUTPUT, artifacts=ARTIFACTS):
    evidence = sources.Evidence()
    config = load_strategy_config(CONFIG)
    validate_champion_config(config)
    req = market.requirements(config)
    roster, reports = archived_reports(evidence, artifacts, req)
    fundamental = reports["fundamental_dependency_gaps.json"] = sources.fundamental_summary(
        evidence, artifacts, args.fundamental_preflight, args.fundamental_sha
    )
    pack = proof = None
    if args.evidence:
        counts = fundamental["issuer_roster"]
        roster = {f"{symbol}/{cik}": cik for cik, symbol in counts.items()}
        pack = sources.Pack(
            evidence, args.evidence, args.evidence_sha, args.review, args.review_sha
        )
        proof = market.pilot(pack, roster, req)
        ciks = {epoch.get("cik") for epoch in proof["epochs"] if epoch["symbol"] != "SPY"}
        shares = [item for item in fundamental["issuer_shares"] if item["cik"] in ciks]
        fundamental["pilot_issuer_shares"] = shares
        if shares and not any(item["shares_original_intervals"] for item in shares):
            fundamental["blockers"] = list(
                dict.fromkeys(
                    [
                        "NO_APPROVED_ISSUER_SHARES_FOR_MARKET_CAP",
                        *fundamental["blockers"],
                    ]
                )
            )
        for report, key in (
            ("historical_security_epochs.csv", "epochs"),
            ("identity_conflicts.csv", "identity_conflicts"),
            ("corporate_actions_review.csv", "actions"),
            ("price_eps_shares_basis_review.csv", "basis"),
            ("market_session_coverage.csv", "coverage"),
            ("candidate_windows.csv", "candidate_windows"),
        ):
            reports[report].extend(proof[key])
        reports["spy_warmup_coverage.csv"].extend(
            row for row in proof["coverage"] if row["symbol"] == "SPY"
        )
        reports["champion_market_readiness.json"].update(
            status="MARKET_SECURITY_READY"
            if proof["contract"]
            else "MARKET_SECURITY_EVIDENCE_INCOMPLETE",
            pilot_symbols=proof["symbols"],
            market_blockers=proof["blockers"],
        )
    if args.provider_pilot_plan:
        reports["provider_pilot_plan.json"] = provider_plan(
            reports["champion_market_readiness.json"]["pilot_symbols"], args.start, args.end
        )
    binding = {
        "contract": CONTRACT,
        "inputs": evidence.files,
        "mode": "audit" if args.audit else "pilot-preflight",
        "requirements": req,
        "calendar_version": version("exchange-calendars"),
        "provider_plan": reports.get("provider_pilot_plan.json"),
        "code": {name: sec.sha(REPO / name) for name in FINGERPRINTS},
    }
    return publish(root, binding, reports, pack, proof, roster, req)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--pilot-preflight", action="store_true")
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--evidence-sha")
    parser.add_argument("--review", type=Path)
    parser.add_argument("--review-sha")
    parser.add_argument("--fundamental-preflight", type=Path)
    parser.add_argument("--fundamental-sha")
    parser.add_argument("--provider-pilot-plan", action="store_true")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args(argv)
    for path, digest in (
        ("evidence", "evidence_sha"),
        ("review", "review_sha"),
        ("fundamental_preflight", "fundamental_sha"),
    ):
        if bool(getattr(args, path)) != bool(getattr(args, digest)):
            parser.error(f"--{path.replace('_', '-')} and its SHA-256 are required together")
    if (args.evidence and not args.pilot_preflight) or (args.review and not args.evidence):
        parser.error("--evidence requires --pilot-preflight and --review requires --evidence")
    if args.provider_pilot_plan and not (args.start and args.end):
        parser.error("--provider-pilot-plan requires --start and --end")
    sys.addaudithook(offline_guard)
    try:
        result = run(args)
    except (OSError, KeyError, ValueError, TypeError, RuntimeError) as exc:
        result = {"status": "BLOCKED", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True, ensure_ascii=True))
    return 3 if result["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
