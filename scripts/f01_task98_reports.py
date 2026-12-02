"""Coverage denominators, version diagnostics and research-readiness reports."""

import csv
import json
from collections import Counter, defaultdict
from datetime import UTC, datetime, time
from itertools import groupby

from f01_readiness_inventory import digest
from f01_task96_contract import publish
from f01_task98_evidence import START
from f01_task98_quality import BALANCES, CORE, METRICS, NY, publication

VALID = {"EXTRACTION_COMPLETE", "EXTRACTION_REUSED_ARCHIVED"}
CONTROLS = {"NKE", "COST", "ORCL"}
COUNT_FIELDS = (
    "expected_periods",
    "filing_periods",
    "original_periods",
    "technical_periods",
    "numeric_periods",
    "accounting_qualified_periods",
    "pit_evidence_periods",
    "strict_pit_periods",
    "missing_numeric_periods",
    "missing_qualified_periods",
    "conflict_periods",
    "review_periods",
    "accepted_gap_periods",
    "material_gap_periods",
)


def csv_file(path, rows, fields=None):
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return digest(path)


def missingness(db):
    filings = defaultdict(list)
    for row in db.execute(
        "SELECT * FROM filing WHERE current_scope=1 ORDER BY cik,report_end,base_form,filing"
    ):
        filings[row["cik"], row["report_end"], row["base_form"]].append(row)
    evidence = {}
    for row in db.execute(
        """SELECT f.cik,f.report_end,f.base_form,o.metric,
                  MAX(o.numeric_status='NUMERIC' AND o.technical='TECHNICALLY_VERIFIED') AS numeric,
                  MAX(o.accounting='ACCOUNTING_QUALIFIED') AS qualified,
                  MAX(o.pit='PIT_EVIDENCE_VERIFIED' AND o.numeric_status='NUMERIC') AS pit,
                  MAX(o.conflict=1) AS conflict,
                  MAX(o.accounting='REVIEW_REQUIRED') AS review
           FROM observation o JOIN filing f USING(filing)
           WHERE f.current_scope=1 AND o.current_period=1
           GROUP BY f.cik,f.report_end,f.base_form,o.metric"""
    ):
        evidence[tuple(row)[:4]] = tuple(row)[4:]
    strict = {
        tuple(row)
        for row in db.execute(
            """SELECT DISTINCT cik,report_end,
                      CASE WHEN form LIKE '%/A' THEN substr(form,1,length(form)-2) ELSE form END,
                      metric FROM pit_as_filed"""
        )
    }
    for key, period in filings.items():
        cik, end, form = key
        fiscal = {
            (row["fiscal_year"], row["fiscal_period"]) for row in period if row["fiscal_year"]
        }
        fiscal_year, fiscal_period = next(iter(fiscal)) if len(fiscal) == 1 else ("", "")
        base = {
            "cik": cik,
            "issuer": period[0]["issuer"],
            "calendar_year": end[:4],
            "fiscal_year": fiscal_year,
            "fiscal_period": fiscal_period,
            "period_end": end,
            "base_form": form,
            "expected_periods": 1,
            "filing_periods": 1,
            "original_periods": int(
                any(r["original_status"] == "ORIGINAL_VERIFIED" for r in period)
            ),
            "technical_periods": int(any(r["extraction"] in VALID for r in period)),
            "accepted_gap_periods": int(
                any(
                    row["gap"] and json.loads(row["gap"])["accepted_for_coverage_audit"]
                    for row in period
                )
            ),
            "material_gap_periods": int(any(row["material_gap"] for row in period)),
        }
        for metric in METRICS:
            lookup = (*key, metric)
            numeric, qualified, pit, conflict, review = evidence.get(lookup, (0, 0, 0, 0, 0))
            yield base | {
                "metric": metric,
                "numeric_periods": numeric,
                "accounting_qualified_periods": qualified,
                "pit_evidence_periods": pit,
                "strict_pit_periods": int(lookup in strict),
                "missing_numeric_periods": 1 - numeric,
                "missing_qualified_periods": 1 - qualified,
                "conflict_periods": conflict,
                "review_periods": review,
                "exclusion": (
                    "DEFERRED_GAP"
                    if not base["technical_periods"] and base["accepted_gap_periods"]
                    else "MISSING_EXTRACTION"
                    if not base["technical_periods"]
                    else "MISSING_EVIDENCE"
                    if not numeric
                    else "REVIEW_REQUIRED"
                    if review and not qualified
                    else "NO_BOUND_ACCOUNTING"
                    if not qualified
                    else "PIT_SCOPE_OR_VERSION_UNRESOLVED"
                    if lookup not in strict
                    else ""
                ),
            }


def aggregate(rows, dimensions, keys):
    counts = defaultdict(Counter)
    exclusions = defaultdict(Counter)
    for row in rows:
        key = tuple(row[field] for field in dimensions)
        counts[key].update({name: row[name] for name in COUNT_FIELDS})
        if row["exclusion"]:
            exclusions[key][row["exclusion"]] += 1
    result = []
    for key in keys:
        totals = {name: counts[key][name] for name in COUNT_FIELDS}
        denominator = totals["expected_periods"]
        result.append(
            dict(zip(dimensions, key, strict=True))
            | totals
            | {
                "qualified_ratio": (
                    f"{totals['accounting_qualified_periods'] / denominator:.6f}"
                    if denominator
                    else ""
                ),
                "strict_pit_ratio": f"{totals['strict_pit_periods'] / denominator:.6f}"
                if denominator
                else "",
                "exclusions": json.dumps(exclusions[key], sort_keys=True),
            }
        )
    return result


def conflict_groups(db):
    columns = """f.cik,o.metric,o.comparison_aspect,o.aspect,o.period_start,o.period_end,
                 o.filing,f.form,f.event_at,o.observation_id,o.concept,o.unit,
                 o.value,o.value_key,o.current_period,o.conflict,o.duplicate"""
    occurrences = db.execute(
        f"""SELECT {columns} FROM observation o JOIN filing f USING(filing)
            WHERE o.in_range=1 AND o.value_key IS NOT NULL AND o.technical='TECHNICALLY_VERIFIED'
            ORDER BY f.cik,o.metric,o.comparison_aspect,f.event_at,o.filing,o.observation_id"""
    )
    cases, identical = [], 0
    for key, rows in groupby(
        occurrences, key=lambda row: (row["cik"], row["metric"], row["comparison_aspect"])
    ):
        group = [dict(row) for row in rows]
        identical += sum(row["duplicate"] > 0 for row in group)
        if len({row["value_key"] for row in group}) < 2:
            continue
        kind = (
            "WITHIN_FILING_CONFLICT"
            if any(row["conflict"] for row in group)
            else "CHANGED_REPUBLICATION_REVIEW"
        )
        cases.append(
            {
                "cik": key[0],
                "metric": key[1],
                "comparison_aspect": key[2],
                "kind": kind,
                "period_end": group[0]["period_end"],
                "occurrences": group,
            }
        )
    alternatives = [
        dict(row)
        for row in db.execute(
            """SELECT filing,metric,period_end,count(DISTINCT definition) AS definition_count,
                      count(DISTINCT unit) AS unit_count,
                      count(DISTINCT dimensions) AS context_count
               FROM observation WHERE in_range=1 AND current_period=1 AND value_key IS NOT NULL
               GROUP BY filing,metric,period_end
               HAVING definition_count>1 OR unit_count>1 OR context_count>1"""
        )
    ]
    return {
        "conflicts": cases,
        "scope_alternatives": alternatives,
        "occurrences_with_identical_aspect_and_value": identical,
    }


def material_gaps(db, gaps):
    assessments = []
    for gap in sorted(gaps.values(), key=lambda row: row["filing"]):
        if not gap["material_for_period_analysis"]:
            continue
        alternative = [
            dict(row)
            for row in db.execute(
                """SELECT DISTINCT o.filing,f.form,f.report_end,o.metric,o.current_period,
                          o.accounting,o.visible_from
                   FROM observation o JOIN filing f USING(filing)
                   WHERE f.cik=? AND o.period_end=? AND o.filing<>?
                     AND o.numeric_status='NUMERIC' AND o.technical='TECHNICALLY_VERIFIED'
                   ORDER BY o.visible_from,o.filing,o.metric,o.accounting""",
                (gap["cik"], gap["report_period"], gap["filing"]),
            )
        ]
        gap_time = publication(gap)
        for item in alternative:
            item["known_by_gap_acceptance"] = (
                item["visible_from"] <= gap_time if item["visible_from"] and gap_time else None
            )
        assessments.append(
            {
                "gap": gap,
                "potentially_affected_metrics": list(METRICS),
                "independent_observations": alternative,
                "point_in_time_treatment": "USE_OTHER_OBSERVATIONS_AT_THEIR_ACTUAL_ACCEPTANCE",
            }
        )
    return assessments


def aligned_signature(rows, required):
    balance = {r["metric"] for r in rows if r["period_type"] == "INSTANT"}
    if not set(BALANCES) <= balance:
        return []
    if tuple(required) == BALANCES:
        return ["USD:assets+cash:instant"]
    flows = defaultdict(lambda: defaultdict(set))
    for row in rows:
        if row["metric"] not in BALANCES:
            flows[row["period_start"], row["period_type"]][row["metric"]].add(row["definition"])
    need = set(required) - set(BALANCES)
    return sorted(
        {
            kind + ":" + "|".join(f"{m}={next(iter(group[m]))}" for m in sorted(need))
            for (_, kind), group in flows.items()
            if need <= group.keys() and all(len(group[m]) == 1 for m in need)
        }
    )


def availability(db, issuer_count):
    qualified = defaultdict(list)
    for row in db.execute(
        """SELECT filing,metric,period_start,period_type,definition,visible_from,visible_until
           FROM pit_as_filed WHERE unit_class='USD'"""
    ):
        qualified[row["filing"]].append(row)
    events = defaultdict(list)
    for row in db.execute(
        "SELECT filing,cik,report_end,event_at FROM filing WHERE current_scope=1"
    ):
        events[row["event_at"]].append(row)
    start = datetime.combine(datetime.fromisoformat(START).date(), time.min, NY)
    events.setdefault(start.astimezone(UTC).isoformat(timespec="microseconds"), [])
    active = {}
    for stamp in sorted(events):
        by_issuer = defaultdict(list)
        for row in events[stamp]:
            by_issuer[row["cik"]].append(row)
        for cik, filings in by_issuer.items():
            end = max(row["report_end"] for row in filings)
            choices = [row["filing"] for row in filings if row["report_end"] == end]
            if cik not in active or end >= active[cik][0]:
                active[cik] = (end, choices[0] if len(choices) == 1 else None)
        known_balance = 0
        comparable = defaultdict(set)
        for cik, (_, filing) in active.items():
            available = [
                row
                for row in qualified[filing]
                if row["visible_from"] <= stamp
                and (row["visible_until"] is None or stamp < row["visible_until"])
            ]
            known_balance += bool(aligned_signature(available, BALANCES))
            for label in aligned_signature(available, CORE):
                comparable[label].add(cik)
        yield {
            "decision_at_utc": stamp,
            "cohort_denominator": issuer_count,
            "companies_with_observed_reporting_slot": len(active),
            "companies_with_pit_assets_and_cash_same_filing": known_balance,
            "companies_with_aligned_pit_core": len(set().union(*comparable.values())),
            "comparable_core_signatures": json.dumps(
                {key: len(ciks) for key, ciks in sorted(comparable.items())}
            ),
        }


def control_report(db):
    lines = ["# NKE, COST und ORCL · Periodenende 2010", ""]
    for issuer in sorted(CONTROLS):
        lines += [
            f"## {issuer}",
            "",
            "| Periode | Filing / SEC-Acceptance | Kennzahl | Originalkonzepte (Periodentyp) "
            "| Accounting | PIT / Befund |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        rows = db.execute(
            "SELECT * FROM filing WHERE issuer=? AND report_end LIKE '2010-%' ORDER BY report_end",
            (issuer,),
        )
        for filing in rows:
            all_facts = db.execute(
                """SELECT * FROM observation WHERE filing=? AND in_range=1
                   ORDER BY metric,current_period DESC,concept,period_type,observation_id""",
                (filing["filing"],),
            ).fetchall()
            decisions = json.loads(filing["decisions"])
            for metric in CORE:
                observations = [r for r in all_facts if r["metric"] == metric]
                current = [r for r in observations if r["current_period"]]
                numeric = [r for r in current if r["numeric_status"] == "NUMERIC"]
                qualified = [r for r in current if r["accounting"] == "ACCOUNTING_QUALIFIED"]
                concept = (
                    ", ".join(
                        sorted(
                            {
                                f"{r['concept'].rsplit('}', 1)[-1]} ({r['period_type']})"
                                for r in numeric
                            }
                        )
                    )
                    or "–"
                )
                pit = sum(r["pit"] == "PIT_EVIDENCE_VERIFIED" for r in numeric)
                comparisons = sum(not r["current_period"] for r in observations)
                reasons = sorted({r["reason"] for r in current if r["conflict"]})
                pit_reasons = ", ".join(
                    sorted(
                        {r["pit_reason"] for r in numeric if r["pit"] != "PIT_EVIDENCE_VERIFIED"}
                    )
                )
                reason = (
                    ", ".join(reasons)
                    or decisions.get(metric)
                    or (
                        "DEFERRED_GAP"
                        if filing["gap"]
                        else "MISSING_EVIDENCE"
                        if not numeric
                        else "RESEARCH_CANDIDATE"
                    )
                )
                lines.append(
                    f"| {filing['report_end']} | {filing['filing'].split('/')[1]} "
                    f"{filing['form']} / {filing['acceptance'] or 'unbelegt'} "
                    f"| {metric} | {concept} | {len(qualified)} qualifiziert "
                    f"| {pit} numerische Originalzeitbelege. {comparisons} Vergleiche. "
                    f"{reason}{'. ' + pit_reasons if pit_reasons else ''} |"
                )
            failures = ", ".join(decisions.get("source", ()))
            if failures:
                lines += ["", f"V1-Quellenprüfung für {filing['report_end']} ergab {failures}.", ""]
    return "\n".join(lines) + "\n"


def homogeneous_series(db):
    slots = defaultdict(list)
    for cik, form, end in db.execute(
        """SELECT DISTINCT cik,base_form,report_end FROM filing
           WHERE current_scope=1 ORDER BY cik,base_form,report_end"""
    ):
        slots[cik, form].append(end)
    value_periods = defaultdict(set)
    fields = ("cik", "issuer", "form", "metric", "definition", "unit_class", "period_type", "scope")
    for row in db.execute(f"SELECT DISTINCT {','.join(fields)},period_end FROM pit_as_filed"):
        value_periods[tuple(row)[:-1]].add(row["period_end"])
    series = []
    for key, observed in sorted(value_periods.items()):
        expected = slots[key[0], key[2]]
        windows = [
            list(group) for covered, group in groupby(expected, observed.__contains__) if covered
        ]
        longest = max(windows, key=len, default=[])
        series.append(
            dict(zip(fields, key, strict=True))
            | {
                "expected_bound_slots": len(expected),
                "strict_pit_slots": len(observed),
                "first_expected_period": expected[0],
                "last_expected_period": expected[-1],
                "first_observed_period": min(observed),
                "last_observed_period": max(observed),
                "missing_bound_slots": [day for day in expected if day not in observed],
                "longest_consecutive_bound_run": len(longest),
                "longest_run_from": longest[0],
                "longest_run_to": longest[-1],
                "all_bound_slots_since_2010_covered": (
                    expected[0].startswith("2010") and len(observed) == len(expected)
                ),
            }
        )
    return series


def report(db, path, source, approvals, gates):
    periods = list(missingness(db))
    by_issuer = [(cik, label) for cik, label in sorted(source.labels.items())]
    years = list(map(str, range(int(START[:4]), int(source.end[:4]) + 1)))
    company_year = aggregate(
        periods,
        ("cik", "issuer", "calendar_year", "metric"),
        [
            (cik, label, year, metric)
            for cik, label in by_issuer
            for year in years
            for metric in METRICS
        ],
    )
    by_metric = aggregate(periods, ("metric",), [(metric,) for metric in METRICS])
    by_company_metric = aggregate(
        periods,
        ("cik", "issuer", "metric"),
        [(cik, label, metric) for cik, label in by_issuer for metric in METRICS],
    )
    missing_columns = (
        "cik",
        "issuer",
        "calendar_year",
        "fiscal_year",
        "fiscal_period",
        "period_end",
        "base_form",
        *COUNT_FIELDS,
        "metric",
        "exclusion",
    )
    files = {
        "missingness_matrix.csv": csv_file(
            path / "missingness_matrix.csv", periods, missing_columns
        ),
        "coverage_by_company_year.csv": csv_file(
            path / "coverage_by_company_year.csv", company_year
        ),
        "coverage_by_metric.csv": csv_file(path / "coverage_by_metric.csv", by_metric),
        "quality_by_company_metric.csv": csv_file(
            path / "quality_by_company_metric.csv", by_company_metric
        ),
    }
    readiness_events = list(availability(db, len(source.labels)))
    fields = (
        "decision_at_utc",
        "cohort_denominator",
        "companies_with_observed_reporting_slot",
        "companies_with_pit_assets_and_cash_same_filing",
        "companies_with_aligned_pit_core",
        "comparable_core_signatures",
    )
    files["pit_issuer_availability.csv"] = csv_file(
        path / "pit_issuer_availability.csv", readiness_events, fields
    )
    accounting = dict(
        db.execute(
            "SELECT accounting,count(*) FROM observation WHERE in_range=1 GROUP BY accounting"
        )
    )
    pit = dict(db.execute("SELECT pit,count(*) FROM observation WHERE in_range=1 GROUP BY pit"))
    historical = [
        dict(row)
        for row in db.execute(
            """SELECT metric,count(*) AS observed_sessions,count(value) AS available_sessions,
                  min(CASE WHEN value IS NOT NULL THEN session END) AS first_available_session,
                  max(CASE WHEN value IS NOT NULL THEN session END) AS last_available_session
           FROM e13_session_evidence GROUP BY metric ORDER BY metric"""
        )
    ]
    periods_by_type = [
        dict(row)
        for row in db.execute(
            """SELECT o.metric,o.period_type,o.definition,o.unit_class,
                  count(DISTINCT CASE WHEN o.value_key IS NOT NULL THEN o.filing END)
                    AS numerical_filing_count,
                  count(DISTINCT CASE WHEN o.accounting='ACCOUNTING_QUALIFIED' THEN o.filing END)
                    AS accounting_filing_count
           FROM observation o WHERE o.in_range=1 AND o.current_period=1
           GROUP BY o.metric,o.period_type,o.definition,o.unit_class
           ORDER BY o.metric,o.period_type,o.definition,o.unit_class"""
        )
    ]
    comparable = [
        dict(row)
        for row in db.execute(
            """SELECT metric,definition,unit_class,period_type,scope,substr(report_end,1,4) AS year,
                  fiscal_year,count(DISTINCT cik) AS issuers,min(period_end) AS first_period,
                  max(period_end) AS last_period,count(DISTINCT filing) AS filings
           FROM pit_as_filed
           GROUP BY metric,definition,unit_class,period_type,scope,year,fiscal_year
           ORDER BY metric,year,fiscal_year,definition,unit_class,period_type,scope"""
        )
    ]
    conflicts = conflict_groups(db)
    material = material_gaps(db, source.gaps)
    counts = {
        "scope_filings": len(source.rows),
        "issuers": len(source.labels),
        "filings_with_extraction": db.execute(
            "SELECT count(*) FROM filing WHERE extraction IN (?,?)", sorted(VALID)
        ).fetchone()[0],
        "filings_with_qualified_as_filed_observations": db.execute(
            "SELECT count(DISTINCT filing) FROM accounting_qualified WHERE current_period=1"
        ).fetchone()[0],
        "filings_with_qualified_observations_including_comparisons": db.execute(
            "SELECT count(DISTINCT filing) FROM accounting_qualified"
        ).fetchone()[0],
        "original_filings_outside_period_scope": db.execute(
            "SELECT count(*) FROM filing WHERE report_end<? AND report_end<>''", (START,)
        ).fetchone()[0],
        "qualified_pit_observations_as_filed": db.execute(
            "SELECT count(*) FROM pit_as_filed"
        ).fetchone()[0],
        "unbound_report_periods": db.execute(
            "SELECT count(*) FROM filing WHERE report_end IS NULL OR report_end=''"
        ).fetchone()[0],
        "accounting": accounting,
        "pit": pit,
        "numeric_evidence": dict(
            db.execute(
                "SELECT numeric_status,count(*) FROM observation "
                "WHERE in_range=1 GROUP BY numeric_status"
            )
        ),
        "secured_period_gaps": len(source.gaps),
        "material_period_gaps": len(material),
    }
    cohorts = {
        "max_pit_assets_and_cash_issuers": max(
            (row["companies_with_pit_assets_and_cash_same_filing"] for row in readiness_events),
            default=0,
        ),
        "max_aligned_pit_core_issuers": max(
            (row["companies_with_aligned_pit_core"] for row in readiness_events), default=0
        ),
    }
    denominator = (
        "One bound CIK, report end and base SEC form represents one reporting slot. "
        "Amendments share that slot. Unbound dates and outside-period filings appear separately."
    )
    series = homogeneous_series(db)
    status = (
        "COMPLETE_WITH_QUALITY_GAPS"
        if (
            source.gaps
            or counts["unbound_report_periods"]
            or any(row["missing_qualified_periods"] for row in by_metric)
        )
        else "COMPLETE"
    )
    documents = {
        "source_inventory.json": source.inventory
        | {
            "historical_approvals": approvals.binding,
            "shards": [
                dict(row) | {"receipt": json.loads(row["receipt"])}
                for row in db.execute(
                    """SELECT filing,shard_path,shard_sha256,receipt,current_scope,extraction
                       FROM filing WHERE shard_path IS NOT NULL ORDER BY filing"""
                )
            ],
        },
        "quality_assessment.json": {
            "status": status,
            "counts": counts,
            "denominator": denominator,
            **gates,
        },
        "accounting_conflicts.json": conflicts,
        "pit_evidence_summary.json": {
            "counts": pit,
            "reasons": dict(
                db.execute(
                    "SELECT pit_reason,count(*) FROM observation "
                    "WHERE in_range=1 GROUP BY pit_reason"
                )
            ),
            "as_filed_qualified": counts["qualified_pit_observations_as_filed"],
            "acceptance_policy": (
                "Exact occurrence and original-metadata Acceptance with the V1 one-calendar-day "
                "metadata check and the Reader's New York filed-date floor. "
                "Comparison rows retain the actual later publication time. "
                "Later versions or contradictory published comparisons close the strict interval. "
                "Unresolved amendments and other later versions remain outside the strict view."
            ),
            "cutoff_predicate": "visible_from <= decision_at AND decision_at < visible_until "
            "with NULL visible_until open through the bound dataset horizon",
            "decision_timestamp_format": "ISO 8601 UTC, always six fractional digits, +00:00",
            **gates,
        },
        "research_readiness.json": {
            "denominator": denominator,
            "metric_coverage": by_metric,
            "comparable_buckets": comparable,
            "homogeneous_as_filed_series": series,
            "period_type_evidence": periods_by_type,
            "historical_e13_sessions_only": historical,
            "accepted_gaps": source.gaps,
            "material_gap_assessments": material,
            "partial_cohort_maxima": cohorts,
            "availability": "Effective at each filing event through the bound horizon. Latest "
            "observed period per issuer, without filling missing values.",
            "comparison_scope": (
                "Use one explicit unit, purpose-specific definition and period type per analysis. "
                "E.13 derived outputs are historical session probes in their approved lineage. "
                "No new FCF, EBITDA, Total Debt, or ROIC arithmetic is executed."
            ),
            "security_and_bias": "Fixed present cohort. Historical listing, price, security "
            "identity and survivorship require separate evidence.",
            **gates,
        },
    }
    for name, body in documents.items():
        files[name] = publish(path / name, body)
    qualified_filings = counts["filings_with_qualified_as_filed_observations"]
    text = [
        "# Historische Fundamentalqualität",
        "",
        f"**{status}**",
        "",
        f"Quellenzeitraum {START} bis {source.end}. Gebunden sind {len(source.labels)} Unternehmen "
        f"und {counts['scope_filings']} Filings. "
        f"{counts['filings_with_extraction']} Filings verfügen über Extraktionsevidenz. "
        f"{qualified_filings} liefern mindestens eine fachlich "
        "qualifizierte Beobachtung für ihre eigene Berichtsperiode.",
        "",
        f"{accounting.get('RESEARCH_CANDIDATE', 0)} Research-Kandidaten, "
        f"{accounting.get('ACCOUNTING_QUALIFIED', 0)} gebundene Accounting-Qualifikationen und "
        f"{pit.get('PIT_EVIDENCE_VERIFIED', 0)} Beobachtungen mit historischem Zeitbeleg. "
        f"{counts['qualified_pit_observations_as_filed']} Beobachtungen erfüllen zusätzlich "
        "die strikte Originalversionssicht.",
        "",
        "| Kennzahl | Erwartete Perioden | Numerische Evidenz | Accounting | PIT-Zeitbeleg | "
        "Strikte Originalversion |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    text += [
        f"| {row['metric']} | {row['expected_periods']} | {row['numeric_periods']} | "
        f"{row['accounting_qualified_periods']} | {row['pit_evidence_periods']} | "
        f"{row['strict_pit_periods']} |"
        for row in by_metric
    ]
    first = min((row["first_period"] for row in comparable), default="unbelegt")
    continuous = sorted(
        {row["issuer"] for row in series if row["all_bound_slots_since_2010_covered"]}
    )
    leaders = sorted(by_metric, key=lambda row: -row["accounting_qualified_periods"])[:3]
    best = (
        ", ".join(
            f"{r['metric']} ({r['accounting_qualified_periods']})"
            for r in leaders
            if r["accounting_qualified_periods"]
        )
        or "unbelegt"
    )
    scope_issues = Counter(row["metric"] for row in conflicts["scope_alternatives"])
    problem_metrics = ", ".join(f"{m} ({n})" for m, n in scope_issues.most_common(3)) or "keine"
    text += [
        "",
        "## Research-Eignung",
        "",
        f"Früheste strikte Originalperiode {first}. Am selben historischen Entscheidungszeitpunkt "
        f"lagen für höchstens {cohorts['max_pit_assets_and_cash_issuers']} Firmen Assets und Cash "
        "des jeweils jüngsten beobachteten Filings vor. "
        f"Für den ausgerichteten Sechs-Metriken-Satz waren es höchstens "
        f"{cohorts['max_aligned_pit_core_issuers']} Firmen.",
        "",
        f"Kennzahlen mit den meisten Accounting-Perioden {best}. Häufigste Definitions-, "
        f"Einheiten- oder Kontextalternativen pro Filing {problem_metrics}. "
        f"Unternehmen mit mindestens einer homogenen Reihe über alle gebundenen Slots seit 2010 "
        f"{', '.join(continuous) or 'unbelegt'}.",
        "",
        f"{len(source.gaps)} zurückgestellte Fälle bleiben als fehlende oder ungeklärte Evidenz "
        f"sichtbar. Für {len(material)} potenziell materielle Fälle listet die Readiness-Datei "
        "vorhandene andere Originalbeobachtungen mit ihrer tatsächlichen Veröffentlichung.",
        "",
        "Die erwarteten Perioden folgen den gebundenen Berichtsslots. Die Jahresmatrix nutzt "
        "Kalenderjahre. Der Export weist DEI-Geschäftsjahr und Periodentyp separat aus. "
        "Die Matrizen zeigen vergleichbare Serien, systematische Lücken und gebundene Teilreihen.",
        "",
        "Zeitreihen- und Bilanzvergleiche können die Gruppen mit gleicher Definition, "
        "Einheit und Periodenart verwenden. Die historischen E.13-Sessionproben zeigen separat, "
        "welche abgeleiteten Kennzahlen in ihrem damaligen Scope belegt waren. "
        "Wachstum, Clustering und PCoA brauchen eine explizite Merkmals- und Periodenauswahl "
        "mit dokumentierter Missingness. Historische Security-, Markt- und Trading-Eignung sind "
        "eigene Nachweise. Die feste Kohorte belegt keine survivorship-freie Grundgesamtheit.",
        "",
    ]
    for name, content in (
        ("final_report.md", "\n".join(text)),
        ("nke_cost_orcl_validation.md", control_report(db)),
    ):
        (path / name).write_text(content, encoding="utf-8", newline="\n")
        files[name] = digest(path / name)
    return status, counts, files
