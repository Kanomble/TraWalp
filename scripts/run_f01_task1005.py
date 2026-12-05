#!/usr/bin/env python3
"""Plan or evaluate the isolated historical issuer-shares and market pilot."""

import argparse
import json
import sqlite3
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task1003_evidence as market_sources  # noqa: E402
import f01_task1003_market as market_checks  # noqa: E402
import f01_task1004_sources as bindings  # noqa: E402
import f01_task1005_evidence as pilot  # noqa: E402
import run_f01_task1003 as market_audit  # noqa: E402
import run_f01_task1004 as shares_audit  # noqa: E402
from run_f01_task100 import CONFIG, csv_rows, sec, write_json  # noqa: E402
from run_f01_task982 import ARTIFACTS, offline_guard  # noqa: E402

from trading_system.config import load_strategy_config  # noqa: E402
from trading_system.data.market_sessions import trading_sessions_between  # noqa: E402

OUTPUT = ARTIFACTS / "f01-task1005-targeted-capital-market-evidence-v1"
CONTRACT = "F01_TASK1005_TARGETED_CAPITAL_MARKET_EVIDENCE_V1"
PLAN = "F01_TASK1005_ALPACA_PILOT_PLAN_V1"
CAPITAL = {
    "SEC_COVER_ORIGINAL": "Bound filing cover, exact DEI measurement, issuer CIK and share count",
    "CONSOLIDATED_BALANCE_AND_EQUITY_NOTE": (
        "Original equity statements and capital-stock note covering issued, outstanding "
        "and treasury shares"
    ),
    "CHARTER_AND_AMENDMENTS": (
        "Historical charter and effective amendments covering voting and economic rights "
        "of listed and unlisted classes"
    ),
    "INDEPENDENT_LISTED_AND_UNLISTED_CLASS_REVIEW": (
        "Reviewed complete economic Common-class population, exact Security-ID and observation-ID"
    ),
    "BETWEEN_MEASUREMENT_AND_VALUATION": (
        "Dated changes in outstanding shares, treasury shares or class rights before valuation"
    ),
}


def plan_reports(candidate, inventory, market_path, market_doc, reused, result, classification):
    filing = {key: candidate[key] for key in ("filing", "cik", "symbol", "observation_id")}
    window = {"from": candidate["warmup_start"], "through": candidate["execution_end"]}
    symbols = ("SPY", candidate["symbol"])
    days = set(trading_sessions_between(window["from"], window["through"]))
    classes = classification.get("status", "INDEPENDENT_CLASS_REVIEW_MISSING")
    reviewed = classes == "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"
    capital = [
        filing
        | {
            "requirement": key,
            "expected_source": source,
            "from": candidate["measurement"],
            "through": candidate["valuation"],
            "status": "BOUND_ORIGINAL"
            if key == "SEC_COVER_ORIGINAL"
            else "INDEPENDENT_WITNESS_BOUND"
            if reviewed
            else classes,
            "evidence": candidate["original_document"]
            if key == "SEC_COVER_ORIGINAL"
            else classification.get("independent_source_sha256"),
        }
        for key, source in CAPITAL.items()
    ]
    epochs = pilot.rows(market_path, market_doc, "historical_security_epochs.csv")
    identity = [
        window
        | {
            "symbol": symbol,
            "cik": candidate["cik"] if symbol != "SPY" else None,
            "expected_source": (
                "Dated exchange listing, historical provider identifier, class and stable ID, "
                "plus continuity or last trading session and exit"
            ),
            "evidence_contract": "SymbolIdentityEpoch / IDENTITY, LISTING, EXIT",
            "known_points": [
                row
                for row in epochs
                if row["symbol"] == symbol
                and row["status"] == "DATED_WITNESS_ONLY"
                and window["from"].isoformat() <= row["from"] <= window["through"].isoformat()
            ],
            "status": "APPROVED_MARKET_EPOCH"
            if reused.get(symbol) == days
            else "HISTORICAL_SECURITY_EPOCH_NOT_ESTABLISHED_FOR_COMPLETE_WINDOW",
        }
        for symbol in symbols
    ]
    actions = [
        window
        | {
            "symbol": symbol,
            "event_type": category,
            "through_basis": "Later of execution end and documented provider adjustment basis",
            "expected_source": (
                "Original issuer/exchange notice or archived provider response establishing "
                "announcement, effective/ex date, historical availability and event terms"
            ),
            "local_diagnostics": candidate["split_probe_evidence"]
            if symbol != "SPY" and category == "SPLIT"
            else [],
            "status": "APPROVED_MARKET_ACTION_BASIS"
            if reused.get(symbol) == days
            else "ORIGINAL_ACTION_COVERAGE_OR_COMMON_BASIS_UNREVIEWED",
        }
        for symbol in symbols
        for category in sorted(market_checks.ACTIONS | {"PRICE_EPS_SHARES_BASIS"})
    ]
    sections = pilot.provider_sections(candidate, reused)
    market = [
        window
        | {
            "symbol": symbol,
            "expected_xnys_sessions": len(days),
            "warmup_sessions": sum(d < candidate["valuation"] for d in days),
            "reusable_original_sessions": len(days & reused.get(symbol, set())),
            "known_sip_all_technical_sessions": len(days & inventory[symbol]["sip"]),
            "legacy_or_u0_diagnostic_sessions": len(days & inventory[symbol]["legacy"]),
            "missing_original_sessions": len(days - reused.get(symbol, set())),
            "missing_windows": [r for r in sections if r["symbol"] == symbol],
            "expected_source": (
                "Original Alpaca SIP/all/1Day response with timestamp, historical asof, "
                "Security-ID, pagination and SHA-256 receipt"
            ),
        }
        for symbol in symbols
    ]
    return {
        "capital_structure_evidence_plan.csv": capital,
        "security_identity_evidence_plan.csv": identity,
        "historical_market_gap_plan.csv": market,
        "corporate_actions_evidence_plan.csv": actions,
        "shares_market_cap_join_readiness.csv": [filing | result],
    }, sections


def report_text(selection, gaps, remaining, provider):
    subject = selection["selected"]
    text = ["# Pilot für historische Issuer-Shares und Kursbasis", ""]
    if subject:
        text.extend(
            [
                f"Pilot **{subject['symbol']}**, CIK `{subject['cik']}`, "
                f"Filing `{subject['filing']}`.",
                f"DEI-Messstichtag {subject['measurement']}. "
                f"GAAP-Stichtage {', '.join(subject['gaap_dates'])}.",
                f"SEC-Acceptance {subject['acceptance']}. "
                f"Erster prüfbarer Schluss {subject['valuation_close_utc']}.",
                f"Warm-up ab {subject['warmup_start']}. "
                f"Ausführung am nächsten Open {subject['next_open']}, "
                f"Ausführungsfolge bis {subject['execution_end']}.",
                "",
            ]
        )
    else:
        text.extend(["Kein strukturell geeigneter Pilotfall im gebundenen Shares-Audit.", ""])
    for row in gaps:
        text.append(
            f"- {row['symbol']} · {row['reusable_original_sessions']} von "
            f"{row['expected_xnys_sessions']} wiederverwendbare Originalsessions. "
            f"{row['known_sip_all_technical_sessions']} SIP/all-Census- oder Probe-Sessions und "
            f"{row['legacy_or_u0_diagnostic_sessions']} Legacy-/U0-Sessions bleiben Diagnosebelege."
        )
    text.extend(["", "## Offene Nachweise", ""])
    text.extend(f"- `{entry}`" for entry in remaining)
    text.extend(
        [
            "",
            f"Vorgesehene Alpaca-Abschnitte für fehlende Bars · {len(provider['sections'])}.",
            "Der Offline-Lauf enthält keine Provider-Abfrage und keine neue Accounting-Zulassung.",
            "",
        ]
    )
    return "\n".join(text)


def publish(root, binding, reports, status):
    require_output(root)
    root.mkdir(exist_ok=True)
    target = root / bindings.expansion.fingerprint(binding)[:24]
    manifest = "source_evidence_manifest.json"
    if target.exists():
        _, record = sec.pinned_json(bindings.local_evidence(target / manifest))
        sec.require(
            record["binding"] == binding
            and record["status"] == status
            and record["contract"] == CONTRACT
            and all(record[k] is False for k in sec.GATES)
            and set(record["files"]) == set(reports)
            and all(
                sec.sha(bindings.local_evidence(target / name)) == digest
                for name, digest in record["files"].items()
            ),
            "PILOT_PUBLICATION_BINDING_CHANGED",
        )
        return {"status": status, "directory": str(target), "reused": True}
    with TemporaryDirectory(prefix=".task1005-", dir=root) as temp:
        stage = Path(temp) / "publication"
        stage.mkdir()
        for name, data in reports.items():
            path = stage / name
            if name.endswith(".csv"):
                csv_rows(path, data, empty_columns=("symbol", "status"))
            elif name.endswith(".md"):
                path.write_text(data, encoding="utf-8")
            else:
                write_json(path, data)
        write_json(
            stage / manifest,
            {
                "contract": CONTRACT,
                "purpose": "RESEARCH_ONLY",
                "publication": target.name,
                "binding": binding,
                "status": status,
                **sec.GATES,
                "files": {p.name: sec.sha(p) for p in sorted(stage.iterdir())},
            },
        )
        stage.rename(target)
    return {"status": status, "directory": str(target), "reused": False}


def require_output(root):
    sec.require(
        root.absolute() == root.resolve()
        and not market_sources.FORBIDDEN.intersection(p.lower() for p in root.parts),
        "PILOT_INVALID_OUTPUT_ROOT",
    )


def run(args, *, root=OUTPUT):
    shares_path, market_path = args.shares_audit, args.market_audit
    share_doc = pilot.audit_manifest(shares_path, args.shares_sha256, shares_audit.CONTRACT)
    market_doc = pilot.audit_manifest(market_path, args.market_sha256, market_audit.CONTRACT)
    req = market_checks.requirements(load_strategy_config(CONFIG))
    candidates, rejected, inventory = pilot.select_candidates(
        shares_path, share_doc, market_path, market_doc, req
    )
    selection = next(
        (c for c in candidates if not args.candidate or c["cik"] == args.candidate), None
    )
    sec.require(not args.candidate or selection, "PILOT_EXPLICIT_CANDIDATE_OUTSIDE_BOUND_AUDIT")
    evidence = market_sources.Evidence()
    extra = {}
    market_members = {}
    sections, reused = [], {}
    selected_status = "NO_STRUCTURALLY_SUITABLE_CANDIDATE"
    remaining = ["NO_SUITABLE_CANDIDATE_FROM_BOUND_AUDIT"]
    reports = dict.fromkeys(
        (
            "capital_structure_evidence_plan.csv",
            "security_identity_evidence_plan.csv",
            "historical_market_gap_plan.csv",
            "corporate_actions_evidence_plan.csv",
            "shares_market_cap_join_readiness.csv",
        ),
        [],
    )
    if selection:
        result = {"market_status": "BLOCKED", "market_cap": None}
        classification = {}
        remaining = [
            "INDEPENDENT_ALL_COMMON_CLASSES_REVIEW_MISSING",
            "HISTORICAL_SECURITY_EPOCH_NOT_ESTABLISHED_FOR_COMPLETE_WINDOW",
            "ORIGINAL_ACTION_COVERAGE_OR_COMMON_BASIS_UNREVIEWED",
            "NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION",
        ]
        if args.market_pack:
            assessment = pilot.reviewed_market(
                selection,
                req,
                evidence,
                args.market_pack,
                args.market_pack_sha256,
                args.review,
                args.review_sha256,
            )
            remaining = [
                "INDEPENDENT_ALL_COMMON_CLASSES_REVIEW_MISSING",
                "NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION",
                "NATIVE_MARKET_PUBLICATION_REQUIRED_FOR_SHARE_JOIN",
                *assessment["blockers"],
            ]
            result["task1003_prepublication_blockers"] = assessment["blockers"]
            if args.review and set(assessment["blockers"]) <= {
                "MISSING_VERIFIED_DAILY_OR_WARMUP_SESSIONS",
                "SPY_SESSION_OR_WARMUP_GAP",
                "NO_CONTIGUOUS_T_PLUS_ONE_AND_EXIT_WINDOW",
            }:
                days = set(
                    trading_sessions_between(selection["warmup_start"], selection["execution_end"])
                )
                reused = {
                    r["symbol"]: days - set(r["missing_sessions"]) for r in assessment["coverage"]
                }
                market_members = {
                    "pack_sha256": args.market_pack_sha256,
                    "review_sha256": args.review_sha256,
                }
        if args.evaluate:
            result_native, classification, market = pilot.review_shares(
                selection,
                req,
                share_doc,
                args.qualified_market,
                args.qualified_market_sha256,
                args.class_evidence,
                args.class_sha256,
            )
            result.update(result_native)
            remaining = result["blockers"] + result.get("task1003_prepublication_blockers", [])
            if market.status != "MARKET_SECURITY_READY" and not args.market_pack:
                remaining.extend(
                    [
                        "HISTORICAL_SECURITY_EPOCH_NOT_ESTABLISHED_FOR_COMPLETE_WINDOW",
                        "ORIGINAL_ACTION_COVERAGE_OR_COMMON_BASIS_UNREVIEWED",
                    ]
                )
            if classification["status"] == "MULTIPLE_COMMON_CLASSES_EVIDENCED":
                remaining.append("MULTIPLE_COMMON_CLASSES_NO_SINGLE_PRICE_ISSUER_AGGREGATE")
            if market.status == "MARKET_SECURITY_READY":
                reused = {symbol: set(bars) for symbol, bars in market.bars.items()}
                market_members = {"published_market_sha256": args.qualified_market_sha256}
            if result.get("proposal_ready"):
                extra["proposed_accounting_rule.json"] = {
                    "rule": pilot.DEI_RULE,
                    **shares_audit.RULES[pilot.DEI_RULE],
                    "status": "INDEPENDENT_EVIDENCE_VERIFIED_PROPOSAL_NOT_ACTIVATED",
                    "case": selection,
                    "additional_qualified_observations": 0,
                    "requires_separate_accounting_approval": True,
                }
        selected_status = result["market_status"]
        reports, sections = plan_reports(
            selection, inventory, market_path, market_doc, reused, result, classification
        )
        if sections:
            remaining.append("ORIGINAL_PROVIDER_BARS_OR_RECEIPTS_MISSING")
        reports["shares_market_cap_join_readiness.csv"][0]["blockers"] = sorted(set(remaining))
    acquisition_eligible = (
        bool(sections)
        and "MULTIPLE_COMMON_CLASSES_NO_SINGLE_PRICE_ISSUER_AGGREGATE" not in remaining
    )
    provider = {
        "contract": PLAN,
        "status": "PLAN_ONLY_PENDING_EXPLICIT_AUTHORIZATION"
        if acquisition_eligible
        else "NO_AUTHORIZABLE_PROVIDER_REQUEST",
        "sections": sections,
        "benchmark": "SPY",
        "symbol": selection["symbol"] if selection else None,
        "warmup_start": selection["warmup_start"] if selection else None,
        "execution_end": selection["execution_end"] if selection else None,
        "eligibility_probe": {"symbol": "SPY", "session": selection["valuation"]}
        if sections
        else None,
        "local_reuse_evidence": market_members,
        "requires": [
            "BOUND_SIP_ENTITLEMENT",
            "BOUND_ARCHIVAL_RIGHTS",
            "REVIEWED_HISTORICAL_SECURITY_IDS_AND_PRICE_BASIS",
        ],
        "transport": "f01_task96_network.alpaca_fetch / Budget",
        **sec.GATES,
    }
    selector = {
        "selection_policy": [
            "Minimize bound split-review windows",
            "Maximize known technical SIP/all overlap",
            "Prefer dated Security witnesses in the window",
            "CIK ascending",
        ],
        "candidates": candidates,
        "selected": selection,
        "excluded": rejected,
        "current_gate": selected_status,
    }
    status = (
        "COMPLETE_PILOT_PLAN_WITH_OPEN_EVIDENCE"
        if not args.evaluate
        else (
            "COMPLETE_RESEARCH_JOIN_VERIFIED"
            if selection and not remaining
            else "COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS"
        )
    )
    reports.update(extra)
    reports.update(
        {
            "pilot_candidate_selection.json": selector,
            "provider_request_plan.json": provider,
            "remaining_blockers.json": {
                "status": status,
                "blockers": sorted(set(remaining)),
                **sec.GATES,
            },
            "final_report.md": report_text(
                selector,
                reports["historical_market_gap_plan.csv"],
                sorted(set(remaining)),
                provider,
            ),
        }
    )
    inputs = evidence.files | {
        str(shares_path): args.shares_sha256,
        str(market_path): args.market_sha256,
    }
    for path, digest in (
        (args.class_evidence, args.class_sha256),
        (args.qualified_market, args.qualified_market_sha256),
    ):
        if path:
            inputs[str(path)] = digest
    binding = {
        "inputs": inputs,
        "mode": "evaluate" if args.evaluate else "plan",
        "selection": selection,
        "requirements": req,
        "calendar_version": version("exchange-calendars"),
        "code": {
            name: sec.sha(REPO / name)
            for name in sorted(
                set(shares_audit.CODE)
                | set(market_audit.FINGERPRINTS)
                | {
                    "scripts/run_f01_task1005.py",
                    "scripts/f01_task1005_evidence.py",
                    "scripts/f01_task1005_provider.py",
                    "scripts/f01_task96_network.py",
                }
            )
        },
    }
    return publish(root, json.loads(json.dumps(binding, default=str)), reports, status)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for flag in ("plan", "evaluate", "acquire"):
        mode.add_argument(f"--{flag}", action="store_true")
    inputs = (
        "shares-audit",
        "market-audit",
        "market-pack",
        "review",
        "qualified-market",
        "class-evidence",
        "request-plan",
        "authorization",
    )
    aliases = {"shares-audit": "shares", "market-audit": "market", "class-evidence": "class"}
    for flag in inputs:
        prefix = aliases.get(flag, flag)
        parser.add_argument(f"--{flag}", type=Path)
        parser.add_argument(f"--{prefix}-sha256")
    parser.add_argument("--candidate", help="explicit CIK of a bound pilot reserve")
    args = parser.parse_args(argv)
    for flag in inputs:
        prefix = aliases.get(flag, flag)
        if bool(getattr(args, flag.replace("-", "_"))) != bool(
            getattr(args, prefix.replace("-", "_") + "_sha256")
        ):
            parser.error(f"--{flag} and --{prefix}-sha256 are required together")
    if args.acquire:
        if not (args.request_plan and args.authorization):
            parser.error(
                "--acquire requires a pinned request plan and independently supplied authorization"
            )
    else:
        if not (args.shares_audit and args.market_audit):
            parser.error("Both existing audit manifests and their SHA-256 hashes are required")
        if args.review and not args.market_pack:
            parser.error("--review requires --market-pack")
        if args.market_pack and args.qualified_market:
            parser.error(
                "Use either --market-pack for review or --qualified-market for the sealed join"
            )
        if not args.evaluate and (args.qualified_market or args.class_evidence):
            parser.error("Published Market and capital-structure review inputs require --evaluate")
        sys.addaudithook(offline_guard)
    try:
        if args.acquire:
            from f01_task1005_provider import acquire

            result = acquire(args, OUTPUT)
        else:
            result = run(args)
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "BLOCKED", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True))
    return 3 if result["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
