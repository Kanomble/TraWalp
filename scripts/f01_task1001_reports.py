"""Reproducible research snapshots and coverage using the frozen fundamental arithmetic."""

import json
import shutil
import sqlite3
from bisect import bisect_left
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import f01_task1001_export as export
import f01_task1001_pipeline as pipeline
import f01_task1001_rules as rules
from f01_readiness_inventory import digest
from f01_task1002_no_xbrl import STATUS as NO_XBRL
from run_f01_task100 import csv_rows, sec, write_json

from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.fundamentals.metrics import FLOW_METRICS, discrete_quarters
from trading_system.fundamentals.quality import accounting_state_as_of, attach_market_price

REVIEW_FIELDS = ("cik", "filing", "metric", "concept", "status", "reason")
ENGINE_FILES = (
    "src/trading_system/fundamentals/metrics.py",
    "src/trading_system/fundamentals/quality.py",
    "src/trading_system/strategy/scoring.py",
    "src/trading_system/strategy/screener.py",
    "src/trading_system/research/sec_champion_inputs.py",
    "config/strategy.yaml",
    "scripts/f01_task100_sources.py",
    "scripts/f01_task983_pit.py",
    "scripts/f01_task1001_export.py",
    "scripts/f01_task1001_reports.py",
    "scripts/run_f01_task1001.py",
    "scripts/run_f01_task99_process.py",
)


def classification_report(db, stage):
    filing = {row["id"]: row for row in db.execute("SELECT id,cik,outcome FROM filing ORDER BY id")}
    typed = {
        (row["filing"], row["metric"]): json.loads(row["counts"])
        for row in db.execute("SELECT * FROM inventory")
    }
    data = defaultdict(Counter)
    review = defaultdict(list)
    reasons = defaultdict(Counter)
    for row in db.execute(
        "SELECT o.*,v.status AS version FROM observation o LEFT JOIN visibility v USING(filing,id) "
        "ORDER BY o.filing,o.id"
    ):
        raw = json.loads(row["evidence"])
        key = row["filing"], row["metric"]
        counts = data[key]
        counts["existing_accounting"] += row["status"] == rules.STRICT
        counts["research_verified"] += row["status"] == rules.RESEARCH
        counts["previously_qualified"] += raw["prior"] in {rules.STRICT, rules.RESEARCH}
        counts["new_research_verified"] += row["status"] == rules.RESEARCH and not raw["prior"]
        counts["strict_original"] += row["version"] == "FIRST_ORIGINAL"
        counts["version_review"] += bool(row["version"] and row["version"] != "FIRST_ORIGINAL")
        counts["conflicting"] += raw["reason"] == "CONFLICTING_ORIGINALS"
        counts["review"] += row["status"] not in {rules.STRICT, rules.RESEARCH}
        reasons[key][raw["reason"]] += 1
        metric = row["metric"]
        if metric in {
            "shares_outstanding",
            "eps_diluted",
            "total_debt",
            *rules.COMPONENTS,
            "depreciation_amortization",
            "tax_expense",
            "interest_expense",
        }:
            family = metric if metric in {"shares_outstanding", "eps_diluted"} else "debt_ebitda"
            review[family].append(
                {
                    "cik": filing[row["filing"]]["cik"],
                    "filing": row["filing"],
                    "metric": metric,
                    "concept": raw["concept"],
                    "value": raw["value"],
                    "unit": raw["unit"],
                    "period_start": raw["period_start"],
                    "period_end": raw["period_end"],
                    "status": row["status"],
                    "reason": raw["reason"],
                    "version": row["version"],
                    "context": raw["context"],
                    "accepted": row["accepted"],
                }
            )
    filing_inventory = []
    by_company = defaultdict(Counter)
    total = defaultdict(Counter)
    for ident, meta in filing.items():
        for metric in rules.METRICS:
            key = ident, metric
            raw, qualifications = typed.get(key), data.get(key, {})
            counts = (
                dict.fromkeys(
                    (
                        "raw",
                        "numeric",
                        "unit",
                        "valid_period",
                        "original",
                        "accepted",
                        "unmapped_candidate",
                        "existing_accounting",
                        "research_verified",
                        "previously_qualified",
                        "new_research_verified",
                        "strict_original",
                        "version_review",
                        "conflicting",
                        "review",
                    ),
                    0,
                )
                | (raw or {})
                | qualifications
            )
            if raw is None:
                status = "TECHNICAL_EVIDENCE_INCOMPLETE"
            elif counts["strict_original"]:
                status = "RESEARCH_VERIFIED"
                if counts["existing_accounting"]:
                    status = "EXISTING_ACCOUNTING_QUALIFIED"
            elif counts["raw"]:
                status = (
                    "ACCOUNTING_REVIEW_REQUIRED" if counts["accepted"] else "PIT_EVIDENCE_MISSING"
                )
            elif counts["unmapped_candidate"]:
                status = "PRESENT_BUT_NOT_MAPPED"
            else:
                status = "NOT_PRESENT_IN_ARCHIVED_EXTRACTION"
            counts[f"filings_{status.lower()}"] = 1
            counts["filings_in_scope"] = 1
            counts["mapped_but_not_previously_exported"] = (
                counts["raw"] if metric not in rules.base.METRICS else 0
            )
            total[metric].update(counts)
            by_company[meta["cik"], metric].update(counts)
            filing_inventory.append(
                {
                    "cik": meta["cik"],
                    "filing": ident,
                    "metric": metric,
                    "status": status,
                    "processing_status": meta["outcome"],
                    "reasons": dict(reasons.get(key, {})),
                    **counts,
                }
            )
    csv_rows(
        stage / "raw_arelle_metric_inventory.csv",
        filing_inventory,
        empty_columns=("cik", "filing", "metric", "status"),
    )
    csv_rows(
        stage / "raw_vs_qualified_coverage.csv",
        [{"metric": metric, **total[metric]} for metric in rules.METRICS],
    )
    csv_rows(
        stage / "company_metric_coverage.csv",
        [
            {"cik": cik, "metric": metric, **counts}
            for (cik, metric), counts in sorted(by_company.items())
        ],
        empty_columns=("cik", "metric"),
    )
    for name in ("shares_outstanding", "eps_diluted", "debt_ebitda"):
        csv_rows(stage / f"{name}_review.csv", review[name], empty_columns=REVIEW_FIELDS)
    return {metric: dict(total[metric]) for metric in rules.METRICS}


def feature_coverage(stage, db, end):
    observations, diagnostics = export.observations(db)
    issuers = dict(db.execute("SELECT cik,min(issuer) FROM filing GROUP BY cik"))
    sessions = trading_sessions_between(sec.START, date.fromisoformat(end))
    cutoffs = [regular_session_bounds(day)[1] for day in sessions]
    year_end = {day.year: day for day in sessions}
    ttm, roic = [], []
    for quality in export.MODES:
        book = export.PairedBook(observations, quality)
        for cik, issuer in sorted(issuers.items()):
            decision_sessions = set(year_end.values())
            for boundary in book.base.boundaries.get(cik, ()):
                index = bisect_left(cutoffs, boundary)
                if index < len(sessions):
                    decision_sessions.add(sessions[index])
            for day in sorted(decision_sessions):
                selected = book.select(cik, day)
                facts = [row.fact for row in selected.rows]
                state = accounting_state_as_of(facts, day)
                metrics = attach_market_price(state, None)
                key = {
                    "quality": quality,
                    "cik": cik,
                    "issuer": issuer,
                    "session": day,
                    "annual_anchor": year_end.get(day.year) == day,
                }
                ttm.append(
                    key
                    | {
                        "direct_metrics_available": sorted({row.metric for row in facts}),
                        "current_ttm": sorted(
                            m for m in FLOW_METRICS if getattr(state.current, m) is not None
                        ),
                        "prior_ttm": sorted(
                            m for m in FLOW_METRICS if getattr(state.prior, m) is not None
                        ),
                        "current_four_contiguous_quarters": sorted(
                            m for m in FLOW_METRICS if m in state.current.metric_period_ends
                        ),
                        "discrete_quarter_counts": {
                            m: len(discrete_quarters(facts, m, day)) for m in FLOW_METRICS
                        },
                        "revenue_growth": metrics.revenue_growth is not None,
                        "eps_growth": metrics.eps_growth is not None,
                        "ocf_growth": metrics.operating_cash_flow_growth is not None,
                        "positive_ocf_gate": metrics.operating_cash_flow_positive,
                        "ebitda": state.current.ebitda is not None,
                        "ebitda_formula": state.current.ebitda_formula,
                        "fcf": state.current.free_cash_flow is not None,
                        "roic": metrics.roic is not None,
                        "shares_available": state.balance.shares_outstanding is not None,
                        "market_cap": "MARKET_SECURITY_BASIS_NOT_BOUND",
                        "exclusions": selected.excluded,
                    }
                )
                roic.append(
                    key
                    | {
                        "roic": metrics.roic is not None,
                        "ttm_operating_income": state.current.operating_income,
                        "ttm_net_income": state.current.net_income,
                        "ttm_tax": state.current.tax_expense,
                        **{
                            f"{prefix}{metric}": getattr(balance, metric)
                            for prefix, balance in (
                                ("", state.balance),
                                ("prior_", state.prior_balance),
                            )
                            for metric in ("period_end", "total_equity", "total_debt", "cash")
                        },
                    }
                )
    csv_rows(stage / "ttm_coverage.csv", ttm, empty_columns=("cik", "session", "quality"))
    csv_rows(stage / "roic_input_coverage.csv", roic, empty_columns=("cik", "session", "quality"))
    decisions = defaultdict(Counter)
    for row in ttm:
        if not row["annual_anchor"]:
            continue
        counts = decisions[row["quality"], row["session"]]
        counts["companies"] += 1
        for field in (
            "revenue_growth",
            "eps_growth",
            "ocf_growth",
            "positive_ocf_gate",
            "ebitda",
            "fcf",
            "roic",
            "shares_available",
        ):
            counts[field] += row[field] is True
        counts["positive_ocf_and_shares"] += bool(
            row["positive_ocf_gate"] and row["shares_available"]
        )
    return diagnostics | {
        "annual_decision_coverage": [
            {"mode": quality, "session": day, **counts}
            for (quality, day), counts in sorted(decisions.items())
        ],
        "decision_cik_rows": len(ttm),
        "decision_basis": "XNYS_CLOSE_AT_EVIDENCE_CHANGE_AND_LAST_SESSION_PER_YEAR",
    }


def publish(root, work, policy, code, *, audit=False, cohorts=None):
    filter_scope = ""
    selection = ()
    if cohorts is not None:
        selection = tuple(cohorts)
        filter_scope = f" WHERE cohort IN ({','.join('?' for _ in selection)})"
    statuses = dict(
        work.execute(
            "SELECT COALESCE(outcome,'PROCESSING_PENDING'),count(*) FROM filing"
            + filter_scope
            + " GROUP BY 1",
            selection,
        )
    )
    pending = work.execute(
        "SELECT count(*) FROM filing"
        + filter_scope
        + (" AND " if filter_scope else " WHERE ")
        + "(policy IS NULL OR policy != ?)",
        (*selection, policy),
    ).fetchone()[0]
    summary = {"pending": pending, "states": statuses, "policy": policy}
    if pending:
        checkpoint = root / ".processing-checkpoint.tmp"
        write_json(checkpoint, summary)
        checkpoint.replace(root / "processing_checkpoint_summary.json")
        return {
            "status": "PARTIAL_BLOCKED",
            "reason": "RESUME_PENDING_FILING_CHECKPOINTS",
        } | summary
    states = work.execute(
        "SELECT id,token,metadata FROM filing" + filter_scope + " ORDER BY id", selection
    ).fetchall()
    end = max((json.loads(row["metadata"])["filed"] for row in states), default="")
    pipeline.require(end >= sec.START.isoformat(), "TASK1001_NO_BOUND_DATE_HORIZON")
    binding = {
        "policy": policy,
        "code": code,
        "audit_only": audit,
        "start": sec.START.isoformat(),
        "end": end,
        "sources": {
            r["id"]: json.loads(r["source"])
            for r in work.execute("SELECT id,source FROM cohort ORDER BY id")
            if cohorts is None or r["id"] in selection
        },
        "checkpoint_sha256": pipeline.fingerprint([(r["id"], r["token"]) for r in states]),
        "report_and_engine_code": {p: digest(pipeline.REPO / p) for p in ENGINE_FILES},
        "legacy_fundamental_fallback": False,
    }
    if cohorts is not None:
        from f01_task1002_state import REVIEW_TABLE, has_reviews

        filing_ids = {state["id"] for state in states}
        binding["reviewed_dts"] = (
            [
                list(row)
                for row in work.execute(
                    f"SELECT r.filing,r.token,r.reason FROM {REVIEW_TABLE} r "
                    "JOIN filing f ON f.id=r.filing WHERE f.token=r.token ORDER BY r.filing"
                )
                if row["filing"] in filing_ids
            ]
            if has_reviews(work)
            else []
        )
        binding["report_and_engine_code"]["scripts/f01_task1002_state.py"] = digest(
            pipeline.REPO / "scripts/f01_task1002_state.py"
        )
        if statuses.get(NO_XBRL):
            path = "scripts/f01_task1002_no_xbrl.py"
            binding["report_and_engine_code"][path] = digest(pipeline.REPO / path)
    publication_id = pipeline.fingerprint(binding)[:24]
    target = root / publication_id
    if target.exists():
        _, manifest = pipeline.task9.checked(target / "manifest.json")
        pipeline.require(
            manifest["binding"] == binding
            and all(
                Path(name).name == name and digest(target / name) == sha
                for name, sha in manifest["files"].items()
            ),
            "TASK1001_PUBLISHED_OUTPUT_HASH_MISMATCH",
        )
        return {"status": manifest["status"], "directory": str(target), "reused_publication": True}
    db_path = Path(work.execute("PRAGMA database_list").fetchone()[2])
    pipeline.require(
        shutil.disk_usage(root).free >= pipeline.task9.filing.RESERVE + 2 * db_path.stat().st_size,
        "TASK1001_PUBLICATION_STORAGE_RESERVE_REQUIRED",
    )
    with TemporaryDirectory(prefix=".publish-", dir=root) as temp:
        stage = Path(temp) / "result"
        stage.mkdir()
        export.snapshot(work, stage / pipeline.DATABASE, cohorts=cohorts)
        with closing(sqlite3.connect(stage / pipeline.DATABASE)) as db:
            db.row_factory = sqlite3.Row
            counts = classification_report(db, stage)
            features = feature_coverage(stage, db, end)
        write_json(stage / "champion_dependency_matrix.json", rules.catalog())
        write_json(stage / "accounting_rule_catalog.json", rules.catalog())
        write_json(stage / "processing_checkpoint_summary.json", summary)
        write_json(
            stage / "task99_ingestion_compatibility.json",
            {
                "acquisition_unchanged": True,
                "local_processing_only": True,
                "cohorts": binding["sources"],
            },
        )
        eligible = not audit
        write_json(
            stage / "task100_adapter_compatibility.json",
            {
                "adapter_eligible": eligible,
                "qualities": list(export.MODES),
                "market_security_qualification": "SEPARATE_REQUIRED_EVIDENCE",
                "features": features,
                **sec.GATES,
            },
        )
        has_extraction_gaps = bool(
            statuses.get("TECHNICAL_EVIDENCE_INCOMPLETE")
            or statuses.get("DTS_BLOCKED")
            or statuses.get(NO_XBRL)
        )
        status = (
            "COMPLETE_WITH_EXTRACTION_GAPS"
            if has_extraction_gaps
            else (
                "COMPLETE_WITH_EXPANDED_COVERAGE"
                if all(counts[m].get("strict_original") for m in rules.METRICS)
                else "COMPLETE_WITH_ACCOUNTING_GAPS"
            )
        )
        scope_label = "Offline-Audit" if audit else "Research-Publikation"
        report = [
            "# Task 10.0.1 – SEC Fundamental Expansion",
            "",
            f"Status **{status}**. Scope **{scope_label}**.",
            f"{len(states)} gebundene Filings. Letztes gebundenes Filing {end}.",
            f"Originalsets ohne strukturiertes XBRL: {statuses.get(NO_XBRL, 0)}.",
            "",
            "| Kennzahl | Roh | Bisher qualifiziert | Neu Research-verifiziert | "
            "Original/PIT | Review |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for metric, item in counts.items():
            fields = (
                "raw",
                "previously_qualified",
                "new_research_verified",
                "strict_original",
                "review",
            )
            report.append(
                "| " + " | ".join([metric, *(str(item.get(f, 0)) for f in fields)]) + " |"
            )
        report.extend(
            [
                "",
                "Fehlende Treffer beziehen sich auf die gebundene Extraktion. Aussagen über "
                "nicht extrahierte Originalinhalte erfordern einen gesonderten Nachweis.",
                "EPS und Aktienanzahlen benötigen zusätzlich eine gebundene Security- und "
                "Kapitalmaßnahmenhistorie für die Verwendung mit historischen Preisen.",
                f"TTM- und ROIC-Abdeckung beruht auf {features['decision_cik_rows']} "
                "Unternehmensstichtagen am regulären XNYS-Schluss.",
                "Die Ausgabe ist für Research bestimmt. "
                "Canonical- und Trading-Freigaben sind deaktiviert.",
                "",
            ]
        )
        (stage / "final_report.md").write_text("\n".join(report), encoding="utf-8")
        write_json(
            stage / "manifest.json",
            {
                "contract": pipeline.CONTRACT,
                "status": status,
                "purpose": "RESEARCH_ONLY",
                "publication_id": publication_id,
                "audit_only": audit,
                "adapter_eligible": eligible,
                "binding": binding,
                **sec.GATES,
                "files": {p.name: digest(p) for p in sorted(stage.iterdir())},
            },
        )
        stage.rename(target)
    return {"status": status, "directory": str(target), "reused_publication": False}
