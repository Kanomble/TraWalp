"""Audit existing denominators, distinct Research gains, and date-specific readiness."""

import json
from collections import Counter, defaultdict

import f01_task981_rules as rules
from f01_readiness_inventory import digest
from f01_task96_contract import publish, require
from f01_task98_reports import availability, csv_file, homogeneous_series

KEY_FIELDS = ("cik", "period_end", "base_form", "metric")
METRICS = (
    "revenue",
    "net_income",
    "operating_cash_flow",
    "capital_expenditures",
    "operating_income",
    "total_debt",
    "shares_outstanding",
    "total_assets",
    "cash",
    "free_cash_flow",
    "ebitda",
    "roic",
)


def key(row):
    return tuple(row[name] for name in KEY_FIELDS)


def slot_counts(db, source):
    slots = {key(row): row for row in source.slots}
    require(len(slots) == len(source.slots), "TASK981_DUPLICATE_BASELINE_SLOT")
    current = defaultdict(set)
    review = set()
    before_causes, after_causes = defaultdict(set), defaultdict(set)
    for row in db.execute(
        """SELECT f.cik,f.report_end AS period_end,f.base_form,d.metric,d.base_causes,d.causes,
                  d.quality_status,o.value_key,o.pit
           FROM research_decision d JOIN filing f USING(filing)
           JOIN observation o USING(filing,observation_id,metric)"""
    ):
        ident = key(row)
        if ident not in slots:
            continue
        if row["quality_status"] == "RESEARCH_RULE_VERIFIED":
            current[ident].add("new")
            if row["pit"] == "PIT_EVIDENCE_VERIFIED":
                current[ident].add("time")
        elif row["quality_status"] == "REVIEW_REQUIRED":
            review.add(ident)
        if (
            int(slots[ident]["numeric_periods"])
            and not int(slots[ident]["accounting_qualified_periods"])
            and row["value_key"] is not None
        ):
            before_causes[ident].update(json.loads(row["base_causes"]))
            after_causes[ident].update(json.loads(row["causes"]))
    for row in db.execute(
        """SELECT DISTINCT r.cik,r.period_end,f.base_form,r.metric FROM research_pit_as_filed r
           JOIN filing f USING(filing)"""
    ):
        current[key(row)].add("pit")
    diagnoses = defaultdict(Counter)
    organizations = defaultdict(set)
    diagnostic_slots = Counter()
    aggregate = defaultdict(Counter)
    per_company = defaultdict(Counter)
    for ident, row in slots.items():
        cik, _, _, metric = ident
        prior = int(row["accounting_qualified_periods"])
        baseline_pit = int(row["strict_pit_periods"])
        evidence = int(row["numeric_periods"])
        new = "new" in current.get(ident, ())
        strict = "pit" in current.get(ident, ())
        if evidence and not prior:
            diagnostic_slots[metric] += 1
            for cause in before_causes.get(ident) or {"INSUFFICIENT_EVIDENCE"}:
                diagnoses[metric][cause] += 1
                organizations[metric, cause].add(cik)
        counts = {
            "expected_report_slots": 1,
            "numerical_slots": evidence,
            "existing_accounting_slots": prior,
            "existing_strict_pit_slots": baseline_pit,
            "baseline_observed_time_evidence_slots": int(row["pit_evidence_periods"]),
            "additional_rule_slots": int(new),
            "rule_time_evidence_slots": int("time" in current.get(ident, ())),
            "rule_pit_slots": int(strict),
            "newly_covered_slots": int(new and not prior),
            "newly_strict_pit_slots": int(strict and not baseline_pit),
            "covered_by_existing_or_research": int(prior or new),
            "uncovered_slots": int(not (prior or new)),
            "conflict_or_review_slots": int(ident in review or int(row["conflict_periods"])),
            "accepted_gap_slots": int(row["accepted_gap_periods"]),
        }
        aggregate[metric].update(counts)
        per_company[cik, row["issuer"], metric].update(counts)
    result = [{"metric": metric, **aggregate[metric]} for metric in METRICS]
    comparison = {row["metric"]: row for row in source.coverage}
    for row in result:
        expected = comparison[row["metric"]]
        require(
            all(
                row[dst] == int(expected[src])
                for dst, src in (
                    ("expected_report_slots", "expected_periods"),
                    ("numerical_slots", "numeric_periods"),
                    ("existing_accounting_slots", "accounting_qualified_periods"),
                    ("existing_strict_pit_slots", "strict_pit_periods"),
                    ("baseline_observed_time_evidence_slots", "pit_evidence_periods"),
                )
            ),
            "TASK981_BASELINE_COVERAGE_CHANGED",
        )
    unaddressed = defaultdict(Counter)
    for ident, causes in after_causes.items():
        if "new" not in current.get(ident, ()):
            unaddressed[ident[-1]].update(causes)
    diagnosis = {
        "denominator": "Task-9.8 numeric reporting slots without existing Accounting coverage.",
        "counting": "One slot per CIK, end, base form and metric. Multiple causes can be present.",
        "metrics": {
            metric: {
                "numerical_unqualified_slots": diagnostic_slots[metric],
                "causes_before_slots": dict(diagnoses[metric]),
                "affected_issuers_by_cause": {
                    cause: len(organizations[metric, cause]) for cause in diagnoses[metric]
                },
                "unaddressed_causes_after_slots": dict(unaddressed[metric]),
            }
            for metric in METRICS
        },
    }
    per_company_rows = [
        {"cik": cik, "issuer": issuer, "metric": metric, **counts}
        for (cik, issuer, metric), counts in sorted(per_company.items())
    ]
    return result, per_company_rows, diagnosis


def features(db, source):
    """Run the same alignment and event evaluator on an explicitly Research-only union."""
    columns = (
        "filing,metric,period_start,period_type,definition,visible_from,visible_until,"
        "unit_class,cik,issuer,form,scope,period_end"
    )
    db.execute(
        f"""CREATE TEMP VIEW pit_as_filed AS
        SELECT {columns} FROM main.pit_as_filed
        UNION ALL SELECT {columns} FROM main.research_pit_as_filed
        WHERE definition<>'PARENT_NET_INCOME'"""
    )
    try:
        output = list(availability(db, source.manifest["counts"]["issuers"]))
        series = homogeneous_series(db)
    finally:
        db.execute("DROP VIEW temp.pit_as_filed")
    benchmark = {row["decision_at_utc"]: row for row in source.benchmark}
    require(len(output) == len(benchmark), "TASK981_BENCHMARK_EVENTS_CHANGED")
    rows = []
    for row in output:
        former = benchmark[row["decision_at_utc"]]
        rows.append(
            {
                "decision_at_utc": row["decision_at_utc"],
                "cohort_denominator": row["cohort_denominator"],
                "existing_core_issuers": int(former["companies_with_aligned_pit_core"]),
                "research_core_issuers": row["companies_with_aligned_pit_core"],
                "existing_comparable_core_signatures": former["comparable_core_signatures"],
                "research_comparable_core_signatures": row["comparable_core_signatures"],
                "existing_balance_issuers": int(
                    former["companies_with_pit_assets_and_cash_same_filing"]
                ),
                "research_balance_issuers": row["companies_with_pit_assets_and_cash_same_filing"],
            }
        )
    return rows, series


def controls(db):
    lines = ["# NKE, COST und ORCL · Research-Accounting für 2010", ""]
    for issuer in ("NKE", "COST", "ORCL"):
        lines += [
            f"## {issuer}",
            "",
            "| Periode | Filing und Acceptance | Kennzahl | Accounting vorher | "
            "Research verifiziert / strikte Version | Belege und Ausschlüsse |",
            "| --- | --- | --- | ---: | --- | --- |",
        ]
        for filing in db.execute(
            """SELECT * FROM filing WHERE issuer=? AND report_end LIKE '2010-%'
               ORDER BY report_end,filing""",
            (issuer,),
        ):
            rows = defaultdict(list)
            for row in db.execute(
                """SELECT o.metric,o.concept,o.definition,o.period_type,o.accounting,
                          d.quality_status,d.causes,d.proof,
                          p.observation_id IS NOT NULL AS strict
                   FROM observation o LEFT JOIN research_decision d USING(filing,observation_id)
                   LEFT JOIN research_pit_as_filed p USING(filing,observation_id)
                   WHERE o.filing=? AND o.current_period=1 AND o.value_key IS NOT NULL""",
                (filing["filing"],),
            ):
                rows[row["metric"]].append(row)
            for metric in METRICS:
                observations = rows[metric]
                before = sum(r["accounting"] == "ACCOUNTING_QUALIFIED" for r in observations)
                qualified = [
                    r for r in observations if r["quality_status"] == "RESEARCH_RULE_VERIFIED"
                ]
                proof = ", ".join(
                    sorted({f"{r['definition']} ({r['period_type']})" for r in qualified})
                )
                causes = Counter(
                    cause for row in observations for cause in json.loads(row["causes"] or "[]")
                )
                summary = ", ".join(f"{cause} ({n})" for cause, n in causes.most_common())
                evidence = ". ".join(filter(None, (proof, summary))) or (
                    "DEFERRED_GAP"
                    if filing["gap"]
                    else "MISSING_EVIDENCE"
                    if not observations
                    else "EXISTING_ACCOUNTING_EVIDENCE"
                )
                lines.append(
                    f"| {filing['report_end']} | {filing['filing'].split('/')[1]} "
                    f"{filing['form']} / {filing['acceptance'] or 'unbelegt'} | {metric} | "
                    f"{before} | {len(qualified)} / {sum(r['strict'] for r in qualified)} "
                    f"| {evidence} |"
                )
        lines.append("")
    return "\n".join(lines)


def write(db, stage, source, binding, tokens):
    coverage, companies, diagnosis = slot_counts(db, source)
    history, series = features(db, source)
    stats = {
        "previous_max_core": max(row["existing_core_issuers"] for row in history),
        "research_max_core": max(row["research_core_issuers"] for row in history),
        "research_max_same_signature": max(
            (
                max(json.loads(r["research_comparable_core_signatures"]).values(), default=0)
                for r in history
            ),
            default=0,
        ),
        "research_verified_observations": db.execute(
            "SELECT count(*) FROM research_verified"
        ).fetchone()[0],
        "research_strict_observations": db.execute(
            "SELECT count(*) FROM research_pit_as_filed"
        ).fetchone()[0],
        "additional_issuer_periods_with_rule": db.execute(
            """SELECT count(*) FROM (
               SELECT cik,period_end FROM research_verified
               EXCEPT SELECT cik,period_end FROM accounting_qualified WHERE current_period=1)"""
        ).fetchone()[0],
        "additional_issuer_periods_with_strict_evidence": db.execute(
            """SELECT count(*) FROM (
               SELECT cik,period_end FROM research_pit_as_filed
               EXCEPT SELECT cik,period_end FROM pit_as_filed)"""
        ).fetchone()[0],
    }
    core_slots = dict(
        db.execute(
            """SELECT metric,count(*) FROM (
           SELECT cik,period_end,form,metric FROM pit_as_filed
           UNION SELECT cik,period_end,form,metric FROM research_pit_as_filed
                 WHERE definition<>'PARENT_NET_INCOME')
           GROUP BY metric"""
        )
    )
    validation = [
        dict(row)
        for row in db.execute(
            """SELECT d.metric,d.rule_id,d.quality_status,count(*) AS observations,
                      count(DISTINCT f.cik) AS issuers,count(d.proof) AS original_proofs
               FROM research_decision d JOIN filing f USING(filing)
               GROUP BY d.metric,d.rule_id,d.quality_status"""
        )
    ]
    status = (
        "COMPLETE_WITH_ACCOUNTING_GAPS"
        if (source.readiness.get("accepted_gaps") or any(r["uncovered_slots"] for r in coverage))
        else "COMPLETE"
    )
    docs = {
        "baseline_binding.json": binding
        | {
            "source": str(source.root),
            "counts": source.manifest["counts"],
            "source_reports": source.manifest["files"],
            "start": source.inventory["start"],
            "end": source.inventory["end"],
        },
        "qualification_gap_analysis.json": diagnosis,
        "accounting_rule_catalog.json": {
            "policy": rules.POLICY,
            "rules": {
                metric: rules.catalog(metric) | {"fingerprint": tokens[metric]}
                for metric in rules.RULES
            },
        },
        "rule_validation_results.json": {
            "runtime_decisions": validation,
            "scope": "Runtime evidence counts. Offline regression fixtures live in the repository.",
        },
        "deferred_accounting_issues.json": {
            "status": "INSUFFICIENT_ACCOUNTING_EVIDENCE",
            "metrics": rules.DEFERRED,
            "accepted_recovery_gaps": source.readiness.get("accepted_gaps", {}),
            "material_gap_assessments": source.readiness.get("material_gap_assessments", []),
        },
        "research_readiness.json": {
            "summary": stats,
            "bound_series": series,
            "feature_scope": "Original Research and existing evidence aligned within one filing.",
            "excluded_from_core": ["PARENT_NET_INCOME"],
            "core_metric_slot_limits": [
                {
                    "metric": row["metric"],
                    "expected_slots": row["expected_report_slots"],
                    "uncovered_strict_slots": row["expected_report_slots"]
                    - core_slots.get(row["metric"], 0),
                }
                for row in coverage
                if row["metric"]
                in {
                    "revenue",
                    "net_income",
                    "total_assets",
                    "cash",
                    "operating_cash_flow",
                    "capital_expenditures",
                }
            ],
            "period_and_valuation_limits": (
                "Compare like concept definitions and annual, YTD or quarter intervals. "
                "CapEx in the core is PPE-only. Neither historical security scope nor "
                "survivorship-free universe membership is established."
            ),
            "timestamp_predicate": (
                "Use UTC with six fractional digits, inside the bound horizon and with "
                "visible_from <= decision_at and visible_until NULL or decision_at < visible_until."
            ),
        },
    }
    files = {name: publish(stage / name, body) for name, body in docs.items()}
    for name, rows in (
        ("coverage_before_after.csv", coverage),
        ("qualification_by_company_metric.csv", companies),
        ("historical_feature_availability.csv", history),
    ):
        files[name] = csv_file(stage / name, rows)
    leading = Counter()
    for metric in diagnosis["metrics"].values():
        leading.update(metric["causes_before_slots"])
    combined = sum(row["newly_covered_slots"] for row in coverage)
    historical = sum(row["newly_strict_pit_slots"] for row in coverage)
    lines = [
        "# Konservative historische Accounting-Qualifikation",
        "",
        f"**{status}**",
        "",
        "Die häufigsten Ursachen in bisher unqualifizierten numerischen Kennzahl-Slots sind "
        + ", ".join(f"{cause} ({count})" for cause, count in leading.most_common(5))
        + ".",
        "",
        "| Kennzahl | Bestehende Accounting-Slots | Research-Slots | Zusätzlich | "
        "Zusätzlich mit strikter Originalversion |",
        "| --- | ---: | ---: | ---: | ---: |",
        *[
            f"| {r['metric']} | {r['existing_accounting_slots']} | {r['additional_rule_slots']} | "
            f"{r['newly_covered_slots']} | {r['newly_strict_pit_slots']} |"
            for r in coverage
        ],
        "",
        f"Der Research-Lauf ergänzt {combined} Kennzahl-Slots, davon {historical} "
        "zusätzliche mit strikter Originalversion.",
        f"{stats['additional_issuer_periods_with_rule']} Unternehmensperioden erhalten erstmals "
        "eine gebundene Research-Beobachtung. Gegenüber dem strikten Benchmark kommen "
        f"{stats['additional_issuer_periods_with_strict_evidence']} Unternehmensperioden hinzu.",
        f"Die gemeinsame Sechs-Metriken-Abdeckung erreicht im bisherigen Benchmark "
        f"{stats['previous_max_core']} und in der Research-Sicht {stats['research_max_core']} "
        f"Unternehmen. Bei exakt gleicher Merkmalsdefinition sind es maximal "
        f"{stats['research_max_same_signature']}.",
        "",
        "Die Firmen- und Stichtagsmatrizen zeigen Teilreihen mit gleicher Definition, "
        "Einheit und Periodenart. Der PPE-Cashflow bleibt eine eng abgegrenzte CapEx-Sicht. "
        "Parent-Gewinn bleibt als eigene Definition verfügbar und ist für den Kernumfang gesperrt.",
        "Total Debt, Shares Outstanding, FCF, EBITDA und ROIC benötigen zusätzliche "
        "Fachbelege oder vollständig ausgerichtete Eingangsgrößen.",
        "Weitere Prüfung kann sich auf häufig fehlende Konzernabschluss-Belege und "
        "vergleichbare Zeitfenster konzentrieren. Security- und Handelsfreigaben folgen "
        "eigenen Nachweisen.",
        "",
    ]
    for name, body in (
        ("final_report.md", "\n".join(lines)),
        ("nke_cost_orcl_accounting_validation.md", controls(db)),
    ):
        (stage / name).write_text(body, encoding="utf-8", newline="\n")
        files[name] = digest(stage / name)
    return {"status": status, "counts": stats, "files": files}
