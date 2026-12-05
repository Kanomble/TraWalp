#!/usr/bin/env python3
"""Audit historical issuer shares from a completed, explicitly pinned Research snapshot."""

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task1004_shares as shares  # noqa: E402
import f01_task1004_sources as inputs  # noqa: E402
from run_f01_task100 import CONFIG, csv_rows, sec, write_json  # noqa: E402
from run_f01_task982 import ARTIFACTS, offline_guard  # noqa: E402

from trading_system.config import load_strategy_config  # noqa: E402
from trading_system.data.market_sessions import required_daily_warmup_sessions  # noqa: E402

OUTPUT = ARTIFACTS / "f01-task1004-issuer-shares-evidence-v1"
CONTRACT = "F01_TASK1004_ISSUER_SHARES_EVIDENCE_V1"
AWAITING = "AWAITING_COMPLETED_FUNDAMENTAL_SNAPSHOT"
RULES = {
    "F01_TASK1004_DEI_SINGLE_CLASS_ORIGINAL_V1": {
        "status": "HYPOTHETICAL_NOT_ACTIVATED",
        "concept": "dei:EntityCommonStockSharesOutstanding",
        "conditions": [
            "Positive whole shares in a dimensionless, non-opaque original issuer context.",
            "Keep the original measurement date between the report end and filing date.",
            "Independent contemporaneous evidence covers all listed and unlisted common classes.",
            "One economic common class names the exact stable security being valued.",
            "Exact Acceptance and first-original version interval, with no same-date conflict.",
            "Price and share basis independently compatible through the decision session.",
        ],
        "negative_examples": [
            "One Section 12(b) title with an unlisted voting class.",
            "A later cover-page count used at the earlier balance-sheet date.",
            "An Amendment with unresolved supersession or a future split in the price basis.",
        ],
    },
    "F01_TASK1004_GAAP_SINGLE_CLASS_ORIGINAL_V1": {
        "status": "HYPOTHETICAL_NOT_ACTIVATED",
        "concept": "us-gaap:CommonStockSharesOutstanding",
        "conditions": [
            "Positive whole outstanding shares at the own reporting instant.",
            "Original consolidated primary balance-sheet relationship is bound.",
            "Independent capital-structure witness proves the count covers all common equity.",
            "No competing same-date values. Acceptance, revision and valuation scope are bound.",
        ],
        "negative_examples": [
            "Issued, authorized, treasury or weighted-average shares.",
            "Class-specific disclosure or economic scope of unlisted classes unresolved.",
            "Same-period comparison from a restatement used before its own publication.",
        ],
    },
}
CODE = (
    "scripts/run_f01_task1004.py",
    "scripts/f01_task1004_sources.py",
    "scripts/f01_task1004_shares.py",
    "scripts/f01_task1001_rules.py",
    "scripts/f01_task1001_export.py",
    "scripts/f01_task100_sources.py",
    "scripts/f01_task98_quality.py",
    "scripts/f01_task983_pit.py",
    "src/trading_system/fundamentals/metrics.py",
    "src/trading_system/data/market_sessions.py",
    "src/trading_system/data/xbrl_parser.py",
    "src/trading_system/data/security_identity.py",
    "config/strategy.yaml",
)


def describe_filing(db, filing, market, witness, horizon, scan=True):
    meta = json.loads(filing["metadata"])
    binding = json.loads(filing["binding"])
    identity = {
        "filing": meta["filing"],
        "cik": meta["cik"],
        "issuer": meta["issuer"],
        "accession": meta["filing"].split("/")[1],
        "form": meta["form"],
        "filed": meta["filed"],
        "acceptance_utc": meta["acceptance_utc"],
        "report_end": meta["reporting_period_end"],
    }
    archive_error = None
    try:
        rows, raw, docs = shares.share_rows(db, meta, binding, scan)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        archive_error = str(exc)
        rows, raw, docs = shares.share_rows(db, meta, binding, False)
        for row in rows:
            row["source_status"] = "ARCHIVED_EVIDENCE_BINDING_FAILED"
    classification = shares.class_report(meta, rows, raw, docs, witness)
    pair = shares.comparison(rows)
    inventory, rejected, timing, cap, actions, scenarios = [], [], [], [], [], set()
    for row in sorted(rows, key=lambda row: row["id"]):
        prior = row["prior_observation"]
        row_id = identity | {"observation_id": row["id"], "concept": row["concept"]}
        pit = shares.pit_evidence(db, meta, row, filing["version_group"], horizon)
        start, stop, version_status, day = pit
        reasons = shares.rejection(row, pair, classification)
        if meta["form"].endswith("/A"):
            reasons.append("AMENDMENT_REQUIRES_BOUND_SUPERSESSION")
        status = prior.get("status", "NOT_EXPORTED")
        if status not in shares.ADMITTED:
            reasons.append(prior.get("item", {}).get("reason") or "NO_EXISTING_SHARES_ADMISSION")
        if version_status != "FIRST_ORIGINAL":
            reasons.append(version_status)
        source = row["source"]
        inventory.append(
            row_id
            | {
                "category": row["category"],
                "original_value": row["value"],
                "is_nil": row.get("nil"),
                "unit": row["unit"],
                "original_unit": row.get("raw_unit"),
                "period_kind": row["period_kind"],
                "instant_or_period_end": row["period_end"],
                "period_start": row["period_start"],
                "original_document": source.get("url"),
                "original_sha256": source.get("sha256"),
                "shard_sha256": binding.get("sha256"),
                "source_line": row["source_line"],
                "context_id": row.get("context_id"),
                "context": row["context"],
                "dimensions": row["context"].get("dimensions"),
                "original_status": row["source_status"],
                "prior_accounting": status,
                "prior_pit": prior.get("version"),
                "source_acceptance": source.get("acceptance"),
                "audit_pit": version_status,
                "scope_evidence": classification["status"],
                "reasons": sorted(set(reasons)),
                "origin": row["origin"],
                "occurrences": row["occurrences"],
            }
        )
        rejected.extend(
            row_id | {"reason": code, "prior_accounting": status} for code in sorted(set(reasons))
        )
        timing.append(
            row_id
            | {
                "pit_status": version_status,
                "available_from": start,
                "visible_until": stop,
                "first_xnys_close_session": day,
                "prior_pit": prior.get("version"),
            }
        )
        if row["category"] not in shares.INSTANT_CONCEPTS.values():
            continue
        result, events = shares.evaluate_market(
            meta,
            row,
            pit,
            classification,
            witness,
            market,
            db=db,
            conflicting=bool(pair["conflicting_dates"] or "NOT_POSITIVE_WHOLE_SHARES" in reasons),
        )
        cap.append(row_id | result)
        actions.extend(row_id | event for event in events)
        if not events:
            actions.append(
                row_id
                | {
                    "dependency_status": "ACTION_INVENTORY_NOT_BOUND_FOR_SECURITY"
                    if meta["cik"] not in market.proof
                    else "NO_RELEVANT_CAPITAL_EVENT_IN_BOUND_INVENTORY",
                }
            )
        if (
            day
            and row["source_status"] == "BOUND"
            and row["dimensionless"]
            and row["valid_period"]
            and row["own_period"]
            and row["unit"] == "shares"
            and row["numeric"]
            and row["id"]
            and version_status == "DIAGNOSTIC_FIRST_ORIGINAL_ONLY"
            and not pair["conflicting_dates"]
            and classification["status"]
            in {"ONE_REGISTERED_COMMON_TITLE_ONLY", "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"}
            and "NOT_POSITIVE_WHOLE_SHARES" not in reasons
            and (row["taxonomy"] == "dei" or row["statement_reference"])
        ):
            scenarios.add(
                (
                    "F01_TASK1004_DEI_SINGLE_CLASS_ORIGINAL_V1"
                    if row["taxonomy"] == "dei"
                    else "F01_TASK1004_GAAP_SINGLE_CLASS_ORIGINAL_V1",
                    meta["cik"],
                    row["period_end"],
                    meta["filing"],
                )
            )
    actions.extend(identity | row for row in market.diagnostics.get(meta["issuer"], ()))
    outstanding = [row for row in rows if row["category"] in shares.INSTANT_CONCEPTS.values()]
    if not outstanding:
        code = (
            "NO_MAPPED_OR_UNMAPPED_OUTSTANDING_CONCEPT_IN_BOUND_SHARD"
            if raw is not None
            and not any(r["category"] == "UNMAPPED_EXTENSION_REQUIRES_DEFINITION" for r in rows)
            else "ONLY_UNMAPPED_SHARE_EXTENSION_REQUIRES_DEFINITION"
            if raw is not None
            else "ARCHIVED_SHARES_EVIDENCE_UNAVAILABLE"
        )
        inventory.append(identity | {"origin": code, "archive_error": archive_error})
        rejected.append(identity | {"reason": code})
        if not cap:
            cap.append(
                identity
                | {
                    "market_status": "BLOCKED",
                    "market_evidence_status": market.status,
                    "blockers": [code, "NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION"],
                }
            )
    return {
        "raw": inventory,
        "reasons": rejected,
        "class": classification
        | {
            "shard_rechecked": raw is not None,
            "archive_error": archive_error,
        },
        "pairs": identity | pair,
        "pit": timing,
        "market": cap,
        "actions": actions,
        "scenarios": scenarios,
    }


def audit(db, snapshot, market, witnesses, selected, scan):
    reports = defaultdict(list)
    simulated = set()
    horizon = date.fromisoformat(snapshot.manifest["binding"]["end"])
    filings = db.execute(
        "SELECT id,metadata,binding,version_group FROM filing "
        + (f"WHERE id IN ({','.join('?' for _ in selected)}) " if selected else "")
        + "ORDER BY id",
        tuple(selected),
    ).fetchall()
    sec.require(
        not selected or {f["id"] for f in filings} == set(selected),
        "TASK1004_SELECTED_FILING_NOT_IN_PUBLICATION",
    )
    for filing in filings:
        result = describe_filing(db, filing, market, witnesses.get(filing["id"]), horizon, scan)
        for report in ("raw", "reasons", "pit", "market", "actions"):
            reports[report].extend(result[report])
        reports["class"].append(result["class"])
        reports["pairs"].append(result["pairs"])
        simulated.update(result["scenarios"])
    stats = {
        "filings_audited": len(filings),
        "archived_shards_rechecked": sum(r["shard_rechecked"] for r in reports["class"]),
        "archived_observations": dict(
            Counter(
                r["category"]
                for r in reports["raw"]
                if r.get("category") and r["origin"] == "BOUND_ARCHIVED_SHARD"
            )
        ),
        "prior_admitted": sum(r.get("prior_accounting") in shares.ADMITTED for r in reports["raw"]),
        "diagnostic_first_original": sum(
            row["pit_status"] == "DIAGNOSTIC_FIRST_ORIGINAL_ONLY" for row in reports["pit"]
        ),
        "same_date_value_conflicts": sum(
            row["status"] == "SAME_DATE_VALUE_CONFLICT" for row in reports["pairs"]
        ),
        "different_measurement_dates": sum(
            row["status"] == "DIFFERENT_MEASUREMENT_DATES" for row in reports["pairs"]
        ),
        "one_registered_title_issuers": len(
            {
                r["cik"]
                for r in reports["class"]
                if r["status"] == "ONE_REGISTERED_COMMON_TITLE_ONLY"
            }
        ),
        "independent_single_class_issuers": len(
            {
                r["cik"]
                for r in reports["class"]
                if r["status"] == "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"
            }
        ),
        "market_cap_ready_occurrences": sum(
            r["market_status"] == "RESEARCH_ONLY_INPUT_READY" for r in reports["market"]
        ),
        "market_cap_ready_issuer_sessions": len(
            {
                (r["cik"], r["decision_session"])
                for r in reports["market"]
                if r["market_status"] == "RESEARCH_ONLY_INPUT_READY"
            }
        ),
    }
    scenario_counts = {
        rule: {
            "status": "HYPOTHETICAL_NOT_ACTIVATED",
            "filings_with_structural_prerequisites": len(
                {f for r, _, _, f in simulated if r == rule}
            ),
            "candidate_issuer_instants": len({(c, d) for r, c, d, _ in simulated if r == rule}),
            "candidate_issuers": sorted({c for r, c, _, _ in simulated if r == rule}),
        }
        for rule in RULES
    }
    return {
        "shares_raw_inventory.csv": reports["raw"],
        "shares_rejection_reasons.csv": reports["reasons"],
        "issuer_share_class_matrix.csv": reports["class"],
        "dei_gaap_date_comparison.csv": reports["pairs"],
        "single_class_evidence.csv": [
            r
            for r in reports["class"]
            if r["status"]
            in {"ONE_REGISTERED_COMMON_TITLE_ONLY", "INDEPENDENT_SINGLE_COMMON_CLASS_WITNESS_BOUND"}
        ],
        "multi_class_exclusions.csv": [
            r for r in reports["class"] if r["status"] == "MULTIPLE_COMMON_CLASSES_EVIDENCED"
        ],
        "shares_pit_coverage.csv": reports["pit"],
        "shares_corporate_action_dependencies.csv": reports["actions"],
        "market_cap_readiness.csv": reports["market"],
        "shares_rule_candidates.json": RULES,
        "coverage_improvement_scenarios.json": {
            "scope": "SELECTED_FILINGS" if selected else "BOUND_FUNDAMENTAL_PUBLICATION",
            "sealed_task1001_totals": snapshot.totals,
            "measured_audit": stats,
            "hypothetical": scenario_counts,
            "newly_admitted_shares": 0,
            "required_after_market_gate": "JOINT_TASK100_PREFLIGHT",
            "market_evidence_status": market.status,
            "snapshot_notes": "Missing XBRL tags leave untagged filing prose outside this audit.",
        },
    }


def report_text(coverage, failures):
    totals, audit_stats = coverage["sealed_task1001_totals"], coverage["measured_audit"]
    reasons = Counter(r["reason"] for r in failures)
    sample = "ausgewählten Filings" if coverage["scope"] == "SELECTED_FILINGS" else "Filings"
    audited = audit_stats["filings_audited"]
    reread = audit_stats["archived_shards_rechecked"]
    date_gaps = audit_stats["different_measurement_dates"]
    value_conflicts = audit_stats["same_date_value_conflicts"]
    one_title = audit_stats["one_registered_title_issuers"]
    return "\n".join(
        [
            "# Historische Issuer-Shares-Evidenz",
            "",
            f"Der gebundene Task-10.0.1-Bestand weist **{totals['raw']}** gemappte "
            f"Rohvorkommen und **{totals['strict_original']}** qualifizierte PIT-Originale aus.",
            f"Für diese Prüfung wurden die Shards von {reread} der {audited} {sample} gelesen.",
            "",
            f"Abweichende DEI-/GAAP-Stichtage in {date_gaps} Filings.",
            f"Gleich datierte Zahlenkonflikte in {value_conflicts} Filings.",
            f"Ein einzelner registrierter Common-Titel bei {one_title} Emittenten.",
            f"Unabhängig belegte wirtschaftliche Single-Class-Nachweise "
            f"bei {audit_stats['independent_single_class_issuers']} Emittenten.",
            "",
            "## Ausschlussgründe der geprüften Vorkommen",
            "",
            *(
                f"- {code} · {count}"
                for code, count in sorted(reasons.items(), key=lambda p: (-p[1], p[0]))
            ),
            "",
            "## Historische Marktkapitalisierung",
            "",
            f"- Markt-/Security-Evidenz {coverage['market_evidence_status']}",
            f"- Belegte Research-Bewertungen {audit_stats['market_cap_ready_occurrences']}",
            "- Zusätzliche zugelassene Shares 0",
            "",
            "Die Regelvorschläge quantifizieren hypothetische Kandidaten. Eine einzelne gelistete "
            "Aktienklasse belegt den Umfang aller wirtschaftlichen Common Shares erst mit "
            "einem unabhängigen Kapitalstrukturnachweis. Vergleichswerte behalten ihre eigenen "
            "Mess- und Veröffentlichungszeitpunkte.",
            "Der gemeinsame Champion-F-Preflight benötigt die belegte Preis-/Shares-Basis, "
            "einen lückenlosen Markt- und Security-Scope sowie die übrigen Strategieeingänge.",
            "",
        ]
    )


def publish(root, binding, reports):
    sec.require(
        root.resolve() == root.absolute()
        and not {inputs.TASK99_ROOT, inputs.EXPANSION_ROOT}.intersection(
            p.lower() for p in root.parts
        ),
        "TASK1004_INVALID_OUTPUT_ROOT",
    )
    root.mkdir(exist_ok=True)
    identity = inputs.expansion.fingerprint(binding)[:24]
    target = root / identity
    if target.exists():
        _, doc = sec.pinned_json(inputs.local_evidence(target / "manifest.json"))
        members = {path.name for path in target.iterdir()}
        sec.require(
            doc["binding"] == binding
            and doc["contract"] == CONTRACT
            and doc["purpose"] == "RESEARCH_ONLY"
            and doc["status"] == "COMPLETE_RESEARCH_AUDIT"
            and all(doc[g] is False for g in sec.GATES)
            and members == set(doc["files"]) | {"manifest.json"}
            and all(
                sec.sha(inputs.local_evidence(target / name)) == sha
                for name, sha in doc["files"].items()
            ),
            "TASK1004_PUBLISHED_REPORT_HASH_CHANGED",
        )
        return {"status": doc["status"], "directory": str(target), "reused": True}
    status = "COMPLETE_RESEARCH_AUDIT"
    with TemporaryDirectory(prefix=".task1004-", dir=root) as temp:
        stage = Path(temp) / "publication"
        stage.mkdir()
        for name, content in reports.items():
            if name.endswith(".csv"):
                csv_rows(stage / name, content, empty_columns=("filing", "cik", "status"))
            else:
                write_json(stage / name, content)
        (stage / "final_report.md").write_text(
            report_text(
                reports["coverage_improvement_scenarios.json"],
                reports["shares_rejection_reasons.csv"],
            ),
            encoding="utf-8",
        )
        write_json(
            stage / "manifest.json",
            {
                "contract": CONTRACT,
                "purpose": "RESEARCH_ONLY",
                "status": status,
                "binding": binding,
                **sec.GATES,
                "files": {p.name: sec.sha(p) for p in sorted(stage.iterdir())},
            },
        )
        stage.rename(target)
    return {"status": status, "directory": str(target), "reused": False}


def run(args, *, root=OUTPUT):
    snapshot = inputs.Snapshot(args.manifest, args.sha256)
    witnessed = inputs.class_evidence(args.class_evidence, args.class_sha256, snapshot.sha)
    config = load_strategy_config(CONFIG)
    warmup = max(required_daily_warmup_sessions(config), config.universe.market_data_days)
    with snapshot.database() as db:
        issuers = dict(db.execute("SELECT cik,min(issuer) FROM filing GROUP BY cik"))
        market = inputs.Market(
            args.market_audit,
            args.market_sha256,
            issuers,
            date.fromisoformat(snapshot.manifest["binding"]["end"]),
            warmup,
        )
        reports = audit(
            db, snapshot, market, witnessed, sorted(set(args.filing)), not args.snapshot_only
        )
    binding = {
        "snapshot": {
            "path": str(snapshot.path),
            "sha256": snapshot.sha,
            "sqlite_sha256": snapshot.files[inputs.expansion.DATABASE],
        },
        "market": {"path": str(args.market_audit), "sha256": args.market_sha256},
        "capital_review": {"path": str(args.class_evidence), "sha256": args.class_sha256},
        "filings": sorted(set(args.filing)),
        "recheck_archived_shards": not args.snapshot_only,
        "archived_evidence_check_sha256": inputs.expansion.fingerprint(
            [
                (row["filing"], row["shard_rechecked"], row["archive_error"])
                for row in reports["issuer_share_class_matrix.csv"]
            ]
        ),
        "calendar_version": version("exchange-calendars"),
        "code": {name: sec.sha(REPO / name) for name in CODE},
    }
    return publish(root, binding, reports)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="published Task 10.0.1 manifest.json")
    parser.add_argument("--sha256")
    parser.add_argument("--filing", action="append", default=[], metavar="CIK/ACCESSION")
    parser.add_argument("--snapshot-only", action="store_true", help="skip archived shard reads")
    parser.add_argument("--class-evidence", type=Path)
    parser.add_argument("--class-sha256")
    parser.add_argument("--market-audit", type=Path)
    parser.add_argument("--market-sha256")
    args = parser.parse_args(argv)
    for path, digest in (
        (args.manifest, args.sha256),
        (args.class_evidence, args.class_sha256),
        (args.market_audit, args.market_sha256),
    ):
        if bool(path) != bool(digest):
            parser.error("Each explicit input needs both its path and SHA-256.")
    sys.addaudithook(offline_guard)
    try:
        result = run(args)
    except inputs.AwaitingSnapshot as exc:
        result = {"status": AWAITING, "reason": str(exc)}
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, RuntimeError) as exc:
        result = {"status": "BLOCKED", "reason": str(exc)}
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "COMPLETE_RESEARCH_AUDIT" else 3


if __name__ == "__main__":
    raise SystemExit(main())
