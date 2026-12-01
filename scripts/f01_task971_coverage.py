"""Offline coverage over bound filing, shard and accounting evidence."""

import csv
import io
import os
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from f01_readiness_inventory import digest
from f01_task96_contract import ARTIFACTS, publish, require, task9
from f01_task97_reporting import ALIASES, extraction_path
from f01_task971_sources import original_from_receipt, space

from trading_system.data.canonical_facts import fingerprint

METRICS = (
    "revenue",
    "net_income",
    "total_assets",
    "cash",
    "operating_cash_flow",
    "capital_expenditures",
    "free_cash_flow",
    "total_debt",
    "operating_income",
    "shares_outstanding",
)
CONTROLS = {"NKE", "COST", "ORCL"}
VALID = {"EXTRACTION_COMPLETE", "EXTRACTION_REUSED_ARCHIVED"}
COMPLETE_DTS = {"DTS_COMPLETE", "DTS_ARCHIVED_BOUND"}
ACCEPTED = {
    "DEFERRED_LOW_VALUE",
    "DEFERRED_COMPLEX_REPAIR",
    "DEFERRED_SOURCE_UNAVAILABLE",
    "DEFERRED_MANUAL_REVIEW",
}


def concept_alias(concept):
    namespace, _, tag = (concept or "").lstrip("{").partition("}")
    legacy = {
        "http://xbrl.us/us-gaap/2009-01-31": "us-gaap",
        "http://xbrl.us/dei/2009-01-31": "dei",
        "http://taxonomies.xbrl.us/us-gaap/2009-01-31": "us-gaap",
        "http://xbrl.sec.gov/dei/2009-01-31": "dei",
        "http://taxonomies.xbrl.us/dei/2009-01-31": "dei",
        "http://fasb.org/us-gaap-sup/2022q3": "us-gaap",
    }
    return (legacy[namespace], tag) if namespace in legacy else task9.filing.taxonomy(concept)


def summarize(shard, row, decision, archived):
    """Keep distinct periods and as-filed accounting evidence; comparisons stay retrospective."""
    raw_counts, period_counts, valid_counts = Counter(), Counter(), Counter()
    contexts = defaultdict(set)
    fiscal_years, fiscal_periods = set(), set()
    for fact in shard["observations"]:
        alias = concept_alias(fact.get("concept"))
        context = fact.get("context") or {}
        end = context.get("instant") or context.get("endDate")
        same_period = end == row["report_period"]
        issuer = str(context.get("entity") or "").zfill(10) == row["cik"]
        if issuer and not context.get("dimensions"):
            value = str(fact.get("text_value") or fact.get("raw_text") or "").strip()
            if (
                alias == ("dei", "DocumentFiscalYearFocus")
                and value.isdecimal()
                and len(value) == 4
            ):
                fiscal_years.add(value)
            if alias == ("dei", "DocumentFiscalPeriodFocus") and value in {
                "FY",
                "Q1",
                "Q2",
                "Q3",
                "Q4",
            }:
                fiscal_periods.add(value)
        metric = ALIASES.get(alias)
        if metric not in METRICS:
            continue
        raw_counts[metric] += 1
        if same_period and issuer:
            period_counts[metric] += 1
            if (
                fact.get("value") is not None
                and fact.get("unit")
                and fact.get("source")
                and not fact.get("evidence_issue")
                and not fact.get("is_nil")
            ):
                valid_counts[metric] += 1
                contexts[metric].add((context.get("startDate") or "", end))
    admitted, unbound_admissions = Counter(), Counter()
    for metric, item in decision.items():
        if item.get("admitted") and item["admitted"]["fact"]["period_end"] == row["report_period"]:
            admitted[metric] += 1
    for fact in archived:
        if not fact.get("period_end"):
            unbound_admissions[fact["metric"]] += 1
        elif fact["period_end"] == row["report_period"]:
            admitted[fact["metric"]] += 1
    return {
        "fiscal_year": next(iter(fiscal_years)) if len(fiscal_years) == 1 else "",
        "fiscal_period": next(iter(fiscal_periods)) if len(fiscal_periods) == 1 else "",
        "metrics": {
            metric: {
                "raw_alias_observations_all_periods": raw_counts[metric],
                "raw_alias_observations_reporting_period": period_counts[metric],
                "numeric_context_unit_source_observations_reporting_period": valid_counts[metric],
                "qualified_facts_reporting_period": admitted[metric],
                "archived_admissions_without_period_binding": unbound_admissions[metric],
                "period_intervals": [list(interval) for interval in sorted(contexts[metric])],
                "accounting_decision": decision.get(metric, {}).get("reason")
                or (
                    "BOUND_ARCHIVED_ADMISSION"
                    if admitted[metric]
                    else "ARCHIVED_ADMISSION_PERIOD_UNVERIFIED"
                    if unbound_admissions[metric]
                    else "NO_BOUND_QUALIFICATION"
                ),
            }
            for metric in METRICS
        },
    }


def archived_periods(shard, ident, path, sha, witnesses):
    """Revalidate period identity when the archived review remains accessible."""
    for witness in witnesses:
        binding = witness["binding"]
        _, extraction = task9.checked(
            path.parent / "extraction-manifest.json", binding["extraction_sha256"]
        )
        require(
            binding["filing"] == ident
            and extraction["filings"][ident] == sha
            and extraction["source_sha256"] == binding["source_sha256"],
            "RECOVERY_ARCHIVED_ADMISSION_BINDING_CHANGED",
        )
        metric = witness["metric"]
        if auto_sha := binding.get("auto_admission_sha256"):
            _, policy = task9.checked(path.parent / f"auto-admission-{auto_sha}.json", auto_sha)
            require(
                policy["binding"]["extraction_sha256"] == binding["extraction_sha256"],
                "RECOVERY_ARCHIVED_POLICY_BINDING_CHANGED",
            )
            fact = policy["filings"][ident]["accounting"][metric]["admitted"]["fact"]
            require(Decimal(fact["value"]) == Decimal(witness["value"]), "ARCHIVED_VALUE_MISMATCH")
            yield witness | {"period_end": fact["period_end"]}
            continue
        name = "nke-01-accounting-approved-task91.json"
        manual = next(
            (
                path
                for path in (
                    ARTIFACTS / name,
                    ARTIFACTS / "f01-task9-ingestion-preparation-v1" / name,
                )
                if path.is_file()
            ),
            None,
        )
        if manual is None:
            yield witness
            continue
        _, policy = task9.checked(manual, binding["accounting_review_sha256"])
        require(policy["decision"] == "APPROVED", "RECOVERY_ARCHIVED_REVIEW_CHANGED")
        observations = {task9.review.observation_id(fact): fact for fact in shard["observations"]}
        periods = set()
        for observation, decision in policy["filings"][ident]["facts"].items():
            if (
                decision["decision"] == "APPROVED"
                and decision["metric"] == metric
                and Decimal(decision["expected_value"]) == Decimal(witness["value"])
            ):
                context = observations[observation]["context"]
                periods.add(context.get("instant") or context.get("endDate"))
        yield witness | {"period_end": next(iter(periods)) if len(periods) == 1 else None}


def filing_metrics(cache, ident, row, item):
    reused = item["extraction_status"] == "EXTRACTION_REUSED_ARCHIVED"
    if reused:
        path, sha = (item["reused_shard"][k] for k in ("path", "sha256"))
        path = Path(path)
    else:
        path, sha = extraction_path(item), item["shard_sha256"]
    inputs = {
        "filing": ident,
        "period_end": row["report_period"],
        "shard_sha256": sha,
        "accounting_sha256": item.get("accounting_sha256"),
        "archived_accounting": item.get("archived_accounting", []),
    }
    target = cache / f"{fingerprint(inputs)}.json"
    if target.exists():
        _, summary = task9.checked(target)
        require(summary["inputs"] == inputs, "RECOVERY_COVERAGE_CHECKPOINT_CHANGED")
        return summary
    _, shard = task9.checked(path, sha, limit=task9.filing.SHARD_LIMIT)
    shard_id = shard.get("filing") or f"{shard.get('cik')}/{shard.get('accession')}"
    require(shard_id == ident, "RECOVERY_FILING_SHARD_IDENTITY_CHANGED")
    decision = {}
    if inputs["accounting_sha256"]:
        _, policy = task9.checked(Path(item["accounting_path"]), inputs["accounting_sha256"])
        decision = policy["filings"][ident]["accounting"]
    archived = archived_periods(shard, ident, path, sha, inputs["archived_accounting"])
    summary = summarize(shard, row, decision, archived) | {"inputs": inputs}
    space(cache)
    publish(target, summary)
    return summary


def write(path, raw):
    if path.exists() and digest(path) == task9.sha(raw):
        return task9.sha(raw)
    if path.exists():
        task9.bulk.plain(path)
    with TemporaryDirectory(prefix=".report-", dir=path.parent) as temp:
        stage = Path(temp) / path.name
        task9.bulk.write_new(stage, raw)
        os.replace(stage, path)
    return task9.sha(raw)


def csv_output(path, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=tuple(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return write(path, buffer.getvalue().encode("utf-8"))


def technical_rows(rows, meta, results):
    for ident, base in rows.items():
        result = results.get(ident, {})
        original = (
            "ORIGINAL_VERIFIED"
            if result.get("original_verified")
            else result.get("original_status", base["original_status"])
        )
        extraction = (
            "EXTRACTION_COMPLETE"
            if result.get("status") == "RECOVERED"
            else base["extraction_status"]
        )
        dts = "DTS_COMPLETE" if result.get("dts_complete") else base["dts_status"]
        yield (
            ident,
            base
            | {
                "report_period": meta.get(ident, {}).get("report_date") or base["report_period"],
                "original_status": original,
                "dts_status": dts,
                "extraction_status": extraction,
                "evidence_status": result.get("status", "ALREADY_VALID"),
            },
        )


def audit(recovery, rows, meta, scope, results, evidence, receipts):
    filing_rows, metrics = [], []
    gaps = []
    periods = defaultdict(list)
    by_year = defaultdict(Counter)
    metric_year = defaultdict(Counter)
    adjusted = dict(technical_rows(rows, meta, results))
    for ident, row in adjusted.items():
        if row["report_period"] and not row["form"].endswith("/A"):
            periods[row["cik"], row["report_period"], row["form"]].append(ident)
    for index, (ident, row) in enumerate(sorted(adjusted.items()), 1):
        if index % 250 == 0:
            print(f"Task 9.7.1 | Coverage {index}/{len(adjusted)}", flush=True)
        result = results.get(ident, {})
        repaired = result.get("status") == "RECOVERED"
        verified = row["original_status"] == "ORIGINAL_VERIFIED"
        valid = row["extraction_status"] in VALID
        original_verified_for_audit = False
        if (
            row["issuer"] in CONTROLS
            and verified
            and (row["filed"].startswith("2010") or row["report_period"].startswith("2010"))
        ):
            if result.get("original_receipt"):
                require(
                    digest(Path(result["original_receipt"]["path"]))
                    == result["original_receipt"]["sha256"],
                    "RECOVERY_ORIGINAL_RECEIPT_CHANGED",
                )
                original_verified_for_audit = True
            elif receipts[ident].get("path"):
                original_from_receipt(
                    recovery.baseline.parent,
                    meta[ident],
                    receipts[ident],
                    recovery.baseline.manifest["scope_fingerprint"],
                )
                original_verified_for_audit = True
        summary = (
            filing_metrics(
                recovery.dirs["audit"],
                ident,
                row,
                result["processing"] if repaired else evidence[ident],
            )
            if valid
            else {"metrics": {}}
        )
        alternatives = periods[row["cik"], row["report_period"], row["form"].removesuffix("/A")]
        same_period_originals = [
            other
            for other in alternatives
            if other != ident and adjusted[other]["extraction_status"] in VALID
        ]
        gap = bool(result and not repaired)
        accepted = gap and row["evidence_status"] in ACCEPTED
        material = gap and not same_period_originals
        if gap:
            gaps.append(
                result
                | {
                    "cik": row["cik"],
                    "issuer": row["issuer"],
                    "form": row["form"],
                    "report_period": row["report_period"],
                    "filed": row["filed"],
                    "acceptance_utc": row["acceptance_utc"],
                    "accepted_for_coverage_audit": accepted,
                    "material_for_period_analysis": material,
                    "same_period_originals_with_extraction": same_period_originals,
                    "metadata_problems": scope[ident].get("problems", []),
                    "original_status": row["original_status"],
                }
            )
        year = row["report_period"][:4]
        filed_year = row["filed"][:4]
        filing_row = {
            "filing": ident,
            "cik": row["cik"],
            "issuer": row["issuer"],
            "form": row["form"],
            "filed": row["filed"],
            "filing_year": filed_year,
            "acceptance_utc": row["acceptance_utc"],
            "reporting_period_end": row["report_period"],
            "reporting_period_year": year,
            "fiscal_year": summary.get("fiscal_year") or row["fiscal_year"],
            "fiscal_period": summary.get("fiscal_period", ""),
            "original_status": row["original_status"],
            "original_reverified_for_control": original_verified_for_audit,
            "dts_status": row["dts_status"],
            "extraction_status": row["extraction_status"],
            "evidence_status": row["evidence_status"],
            "accepted_gap": accepted,
            "material_period_gap": material,
            "pit_status": "NO_NEW_PIT_RELEASE",
            "security_status": "HISTORICAL_SECURITY_EVIDENCE_REQUIRED",
        }
        filing_rows.append(filing_row)
        by_year[row["cik"], filed_year]["expected_by_filing_year"] += 1
        by_year[row["cik"], filed_year]["unbound_report_period"] += int(not year)
        bucket = by_year[row["cik"], year]
        bucket["expected_by_report_period"] += 1
        bucket["expected_periodic_originals"] += int(not row["form"].endswith("/A"))
        bucket["original_sets_verified"] += int(verified)
        bucket["dts_complete_or_archived_bound"] += int(row["dts_status"] in COMPLETE_DTS)
        bucket["extractions_successful"] += int(valid)
        bucket["archived_extractions_reused"] += int(
            row["extraction_status"] == "EXTRACTION_REUSED_ARCHIVED"
        )
        bucket["missing_filing_or_extraction"] += int(not valid)
        bucket["accepted_gaps"] += int(accepted)
        bucket["material_period_gaps"] += int(material)
        bucket["pit_security_evidence_required"] += 1
        for metric, counts in summary["metrics"].items():
            qualified = counts["qualified_facts_reporting_period"]
            numeric = counts["numeric_context_unit_source_observations_reporting_period"]
            metrics.append(filing_row | {"metric": metric} | counts)
            metric_year[row["cik"], year, metric].update(
                {k: v for k, v in counts.items() if isinstance(v, int)}
            )
            metric_year[row["cik"], year, metric]["filings_with_qualified_facts"] += int(
                bool(qualified)
            )
            metric_year[row["cik"], year, metric]["filings_with_unqualified_numeric_evidence"] += (
                int(bool(numeric and not qualified))
            )
            bucket["qualified_metric_filing_pairs"] += int(bool(qualified))
            bucket["unqualified_numeric_metric_filing_pairs"] += int(
                bool(numeric and not qualified)
            )
    return filing_rows, metrics, gaps, by_year, metric_year


def report(recovery, rows, meta, scope, results, evidence, receipts, families, gates):
    filing_rows, metrics, gaps, by_year, metric_year = audit(
        recovery, rows, meta, scope, results, evidence, receipts
    )
    issuers = {row["cik"]: row["issuer"] for row in filing_rows}
    fields = (
        "expected_by_filing_year",
        "unbound_report_period",
        "expected_by_report_period",
        "expected_periodic_originals",
        "original_sets_verified",
        "dts_complete_or_archived_bound",
        "extractions_successful",
        "archived_extractions_reused",
        "missing_filing_or_extraction",
        "accepted_gaps",
        "material_period_gaps",
        "pit_security_evidence_required",
        "qualified_metric_filing_pairs",
        "unqualified_numeric_metric_filing_pairs",
    )
    year_rows, metric_rows = [], []
    gaps_by_year = defaultdict(set)
    for gap in gaps:
        day = gap["report_period"]
        if day:
            gaps_by_year[gap["cik"], day[:4]].add(f"{day} ({gap['form']})")
    for cik, issuer in sorted(issuers.items(), key=lambda item: (item[1], item[0])):
        for year in map(str, range(2010, 2027)):
            base = {"cik": cik, "issuer": issuer, "reporting_year": year}
            totals = by_year[cik, year]
            year_rows.append(
                base
                | {field: totals[field] for field in fields}
                | {
                    "period_scope": "BOUND_FILINGS"
                    if totals["expected_by_report_period"]
                    else "NO_BOUND_FILINGS",
                    "periods_with_filing_gaps": ", ".join(sorted(gaps_by_year[cik, year])),
                }
            )
            for metric in METRICS:
                counts = metric_year[cik, year, metric]
                metric_rows.append(
                    base
                    | {
                        "metric": metric,
                        "expected_filings": totals["expected_by_report_period"],
                        "extracted_filings": totals["extractions_successful"],
                        **{
                            field: counts[field]
                            for field in (
                                "raw_alias_observations_all_periods",
                                "raw_alias_observations_reporting_period",
                                "numeric_context_unit_source_observations_reporting_period",
                                "qualified_facts_reporting_period",
                                "archived_admissions_without_period_binding",
                                "filings_with_qualified_facts",
                                "filings_with_unqualified_numeric_evidence",
                            )
                        },
                        "filings_without_qualified_facts": (
                            totals["expected_by_report_period"]
                            - counts["filings_with_qualified_facts"]
                        ),
                        "new_pit_qualified_facts": 0,
                    }
                )
    root = recovery.root
    requests = []
    for path in sorted((root / "requests").glob("*.json")):
        _, journal = task9.checked(path)
        requests.extend(journal["attempts"])
    recovered = [row for row in filing_rows if row["evidence_status"] == "RECOVERED"]
    totals = {
        "technical_recoveries": len(recovered),
        "original_sets_verified": sum(
            row["original_status"] == "ORIGINAL_VERIFIED" for row in filing_rows
        ),
        "archived_extractions_reused": sum(
            row["extraction_status"] == "EXTRACTION_REUSED_ARCHIVED" for row in filing_rows
        ),
        "technical_extractions_including_reuse": sum(
            row["extraction_status"] in VALID for row in filing_rows
        ),
        "remaining_gaps": len(gaps),
        "accepted_gaps": sum(row["accepted_for_coverage_audit"] for row in gaps),
        "material_period_gaps": sum(row["material_for_period_analysis"] for row in gaps),
        "http_attempts": len(requests),
        "http_outcomes": dict(Counter(str(row["status"]) for row in requests)),
        "http_response_body_bytes_read": sum(row["received_bytes"] for row in requests),
    }
    storage = root / "storage_before_reports.json"
    if not storage.exists():
        publish(
            storage,
            {
                "additional_working_file_bytes_before_reports": sum(
                    path.stat().st_size for path in root.rglob("*") if path.is_file()
                ),
            },
        )
    totals.update(task9.checked(storage)[1])
    controls = [
        row
        for row in filing_rows
        if row["issuer"] in CONTROLS
        and (row["filing_year"] == "2010" or row["reporting_period_year"] == "2010")
    ]
    status = "COMPLETE_WITH_ACCEPTED_GAPS" if gaps else "COMPLETE"
    material = [row for row in gaps if row["material_for_period_analysis"]]
    documents = {
        "recovery_results.json": {
            "status": status,
            "binding": recovery.binding,
            "totals": totals,
            "filings": {
                row["filing"]: results.get(row["filing"], {})
                | {
                    "status": row["evidence_status"],
                }
                for row in filing_rows
            },
            **gates,
        },
        "remaining_gaps.json": gaps,
        "taxonomy_recovery_summary.json": families,
    }
    files = {name: publish(root / name, value) for name, value in documents.items()}
    tables = {
        "coverage_by_company_year.csv": year_rows,
        "metric_quality_coverage.csv": metric_rows,
        "coverage_by_filing.csv": filing_rows,
    }
    if metrics:
        tables["metric_quality_by_filing.csv"] = metrics
    files.update({name: csv_output(root / name, table) for name, table in tables.items()})
    counts = Counter(gap["status"] for gap in gaps)
    group_counts = Counter(results[row["filing"]]["group"] for row in recovered)
    issuer_count = len({row["issuer"] for row in recovered})
    extraction_count = totals["technical_extractions_including_reuse"]
    stored_bytes = totals["additional_working_file_bytes_before_reports"]
    report_lines = [
        "# Historische SEC-Recovery und Coverage",
        f"**{status}**",
        "",
        f"{len(recovered)} technische Reparaturen in {issuer_count} Unternehmen. "
        f"{extraction_count} von {len(filing_rows)} gebundenen Filings "
        f"haben Extraktionsevidenz. Darin enthalten sind {totals['archived_extractions_reused']} "
        "archivierte Extraktionen.",
        "",
        f"{len(gaps)} offene Fälle, davon {totals['accepted_gaps']} für diesen Coverage-Audit "
        f"zurückgestellt und {len(material)} mit potenzieller Auswirkung auf Periodenanalysen.",
        "",
        "## Reparaturen und Aufwand",
        "",
        *[
            f"- {group}: {len(summary['direct_uris_bound'])} von "
            f"{len(summary['requested_uris'])} ursprünglich fehlenden URIs sind gebunden."
            for group, summary in sorted(families.items())
            if "requested_uris" in summary
        ],
        *[
            f"- {group}: {count}. Firmen und Periodenjahre: "
            + ", ".join(
                sorted(
                    {
                        f"{row['issuer']} {row['reporting_period_year'] or 'unbelegt'}"
                        for row in recovered
                        if results[row["filing"]]["group"] == group
                    }
                )
            )
            for group, count in sorted(group_counts.items())
        ],
        f"- {totals['http_attempts']} protokollierte HTTP-Versuche, "
        f"{totals['http_response_body_bytes_read']} gelesene Payload-Bytes und "
        f"{stored_bytes} logische Dateibytes im Arbeitsbestand vor Publikation der Berichte. "
        "Unterbrochene Antworten können zusätzliche unbekannte Bytes enthalten.",
        "",
        "## Restlücken und Research-Grenzen",
        "",
        *[f"- {label}: {count}" for label, count in sorted(counts.items())],
        "",
        "Die Restlückenliste enthält die Ursachen je Filing, die betroffenen Perioden "
        "und vorhandene Extraktionen anderer Originale aus derselben Periode.",
        "",
        "Die Auswertung kann die nächste Phase der datenbezogenen Research-Planung unterstützen. "
        "Perioden mit materiellen Lücken und Kennzahlen ohne gebundene Accounting-Entscheidung "
        "erfordern Einzelprüfung. Für historisches Screening fehlen je nach Scope weiterhin "
        "PIT-, Security- und Marktnachweise. Es gibt keine neuen Canonical- "
        "oder Trading-Freigaben.",
        "",
        "Einreichungsjahr, Kalenderjahr des Periodenendes, DEI-Geschäftsjahr und SEC-Acceptance "
        "werden separat ausgewiesen. Bei null erwarteten Filings belegt das gebundene Inventar "
        "für das Jahr keine Einreichung. Alias- und numerische Beobachtungen sind "
        "technische Evidenz. Historische Vergleiche bleiben beim Filing, das sie offenlegt. "
        "FCF und Debt werden hier nicht aus Komponenten synthetisiert.",
        "",
        "## NKE, COST und ORCL",
        "",
        "| Unternehmen | Filing | Periodenende | Original | Extraktion | Numerische Alias-Evidenz "
        "| Accounting-qualifiziert |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    control_metrics = defaultdict(list)
    for row in metrics:
        if row["issuer"] in CONTROLS:
            control_metrics[row["filing"]].append(row)
    for row in controls:
        available = control_metrics[row["filing"]]
        aliases = (
            ", ".join(
                m["metric"]
                for m in available
                if m["numeric_context_unit_source_observations_reporting_period"]
            )
            or "–"
        )
        qualified = (
            ", ".join(m["metric"] for m in available if m["qualified_facts_reporting_period"])
            or "–"
        )
        original = (
            "erneut hashgeprüft"
            if row["original_reverified_for_control"]
            else row["original_status"]
        )
        report_lines.append(
            f"| {row['issuer']} | {row['filed']} {row['form']} | {row['reporting_period_end']} | "
            f"{original} | {row['extraction_status']} | {aliases} | {qualified} |"
        )
    report_lines.extend(
        [
            "",
            "Verbleibende Fälle 2010–2026 in den drei Kontrollen",
            "",
            *[
                f"- {gap['issuer']} {gap['report_period'] or 'Periode unbelegt'} "
                f"({gap['filed']}, {gap['form']}): {gap['status']}"
                for gap in gaps
                if gap["issuer"] in CONTROLS
            ],
            "",
        ]
    )
    files["final_report.md"] = write(root / "final_report.md", "\n".join(report_lines).encode())
    files["recovery_plan.json"] = digest(root / "recovery_plan.json")
    manifest = {
        "status": status,
        "binding": recovery.binding,
        "directory": str(root),
        "files": files,
        "totals": totals,
        **gates,
    }
    publish(root / "manifest.json", manifest)
    return manifest
