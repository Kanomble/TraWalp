"""Offline evidence, scope, revision and resume tests for Task 9.8.1."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task981 as runner  # noqa: E402
from test_f01_task98 import END, filing, fixture_source, observation  # noqa: E402

rules = runner.rules
base = runner.base
GAAP = "http://fasb.org/us-gaap/2020"
KINDS = {
    "income": "ConsolidatedStatementsOfIncome",
    "cashflow": "ConsolidatedStatementsOfCashFlows",
    "balance": "ConsolidatedBalanceSheets",
}


def relationship(concept, kind, parent="StatementLineItems", *, calc=False, weight=None):
    return {
        "to": concept,
        "from": f"{{{GAAP}}}{parent}",
        "linkrole": "https://issuer.example/role/" + KINDS.get(kind, kind),
        "arcrole": rules.XBRL + ("summation-item" if calc else "parent-child"),
        "source_document": "https://issuer.example/primary_pre.xml",
        "source_sha256": "1" * 64,
        "source_line": 91,
        "weight": weight,
    }


def row_for(metric, tag, *, period="ANNUAL", value="10", definition=None):
    return {
        "metric": metric,
        "concept": f"{{{GAAP}}}{tag}",
        "taxonomy_namespace": GAAP,
        "period_type": period,
        "period_start": "2020-01-01" if period != "INSTANT" else None,
        "period_end": END,
        "technical": "TECHNICALLY_VERIFIED",
        "accounting": "RESEARCH_CANDIDATE",
        "context": json.dumps(
            {"scheme": "http://www.sec.gov/CIK", "entity": "1", "opaque_context": False}
        ),
        "unit_class": "USD",
        "dimensions": "[]",
        "conflict": 0,
        "document_sha256": "2" * 64,
        "definition": definition or tag,
        "observation_id": tag,
        "value_key": value,
        "value": value,
    }


def revenue_arcs(row, parent="GrossProfit"):
    concept = row["concept"]
    return [
        relationship(concept, "income"),
        relationship(concept, "income", parent, calc=True, weight="1.00"),
    ]


def test_revenue_requires_statement_total_and_keeps_concepts_separate():
    total = row_for("revenue", "Revenues")
    subtotal = row_for("revenue", "SalesRevenueNet")
    assert rules.statement_proof(total, revenue_arcs(total))
    assert rules.statement_proof(subtotal, revenue_arcs(subtotal, "Revenues")) is None
    result = rules.evaluate(
        filing(),
        [total, subtotal],
        "revenue",
        {
            total["observation_id"]: revenue_arcs(total),
            subtotal["observation_id"]: revenue_arcs(subtotal),
        },
    )
    assert all(r["causes"] == ["AMBIGUOUS_CANDIDATES"] for r in result)
    alternatives = revenue_arcs(total)
    alternatives[0]["linkrole"] += "SegmentReport"
    assert rules.statement_proof(total, alternatives) is None


@pytest.mark.parametrize(
    ("metric", "tag", "kind", "period", "negative"),
    [
        ("net_income", "ProfitLoss", "income", "ANNUAL", "income parent company"),
        ("operating_income", "OperatingIncomeLoss", "income", "ANNUAL", "Segments"),
        (
            "operating_cash_flow",
            "NetCashProvidedByUsedInOperatingActivities",
            "cashflow",
            "ANNUAL",
            "OperatingActivitiesContinuing",
        ),
        ("total_assets", "Assets", "balance", "INSTANT", "ParentBalanceSheets"),
        ("cash", "CashAndCashEquivalentsAtCarryingValue", "balance", "INSTANT", "RestrictedCash"),
    ],
)
def test_primary_consolidated_statement_gate(metric, tag, kind, period, negative):
    row = row_for(metric, tag, period=period)
    arcs = [relationship(row["concept"], kind)]
    assert rules.evaluate(filing(), [row], metric, {tag: arcs})[0]["quality_status"] == (
        "RESEARCH_RULE_VERIFIED"
    )
    assert rules.statement_proof(row, [relationship(row["concept"], negative)]) is None


def test_parent_consolidated_financing_and_ppe_remain_separate():
    parent = row_for("net_income", "NetIncomeLoss", definition="PARENT_NET_INCOME")
    consolidated = row_for("net_income", "ProfitLoss", definition="TOTAL_NET_INCOME")
    proofs = {
        r["observation_id"]: [relationship(r["concept"], "income")] for r in (parent, consolidated)
    }
    assert all(
        x["quality_status"] == "RESEARCH_RULE_VERIFIED"
        for x in rules.evaluate(filing(), [parent, consolidated], "net_income", proofs)
    )
    ppe = row_for("capital_expenditures", "PaymentsToAcquirePropertyPlantAndEquipment")
    arc = relationship(ppe["concept"], "cashflow")
    edge = relationship(
        ppe["concept"],
        "cashflow",
        "NetCashProvidedByUsedInInvestingActivities",
        calc=True,
        weight="-1.00",
    )
    assert rules.statement_proof(ppe, [arc, edge])
    assert rules.statement_proof(ppe, [arc, edge | {"weight": "1"}]) is None
    assert "NOT_ECONOMICALLY_EQUIVALENT" in rules.eligibility(ppe | {"value": "-1"}, filing())
    for metric, tag, definition in (
        ("total_debt", "LongTermDebtCurrent", "DEBT_COMPONENT"),
        ("total_debt", "LongTermDebtNoncurrent", "DEBT_COMPONENT"),
        (
            "operating_cash_flow",
            "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
            "CONTINUING_OPERATIONS_OCF",
        ),
        (
            "cash",
            "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
            "RESTRICTED_CASH_INCLUSIVE",
        ),
    ):
        row = row_for(metric, tag, definition=definition)
        assert "NOT_ECONOMICALLY_EQUIVALENT" in rules.eligibility(row, filing())
    weighted = row_for("shares_outstanding", "WeightedAverageNumberOfDilutedSharesOutstanding")
    assert {"UNIT_MISMATCH", "PERIOD_MISMATCH", "RULE_NOT_COVERED"} <= set(
        rules.eligibility(weighted, filing())
    )


def test_original_context_currency_period_conflicts_and_zero():
    revenue = row_for("revenue", "Revenues", value="0")
    assert not rules.eligibility(revenue, filing())
    assert rules.eligibility(revenue | {"value_key": None}, filing()) == ["MISSING_SOURCE_EVIDENCE"]
    for update, expected in (
        ({"unit_class": "EUR"}, "UNIT_MISMATCH"),
        ({"period_type": "INSTANT"}, "PERIOD_MISMATCH"),
        ({"period_type": "YTD"}, "PERIOD_MISMATCH"),
        ({"dimensions": '["segment"]'}, "DIMENSION_MISMATCH"),
        ({"conflict": 1}, "CONFLICTING_ORIGINALS"),
        ({"taxonomy_namespace": "https://example.org/us-gaap/2020"}, "RULE_NOT_COVERED"),
    ):
        assert expected in rules.eligibility(revenue | update, filing())
    assert "REVISION_UNRESOLVED" in rules.eligibility(revenue, filing(form="10-K/A"))
    ocf = row_for("operating_cash_flow", "NetCashProvidedByUsedInOperatingActivities", period="YTD")
    assert not rules.eligibility(ocf, filing(form="10-Q"))
    formal = revenue | {"accounting": "ACCOUNTING_QUALIFIED", "observation_id": "formal"}
    outcome = rules.evaluate(
        filing(), [formal, revenue], "revenue", {"Revenues": revenue_arcs(revenue)}
    )
    assert outcome[0]["causes"] == ["EXISTING_QUALIFICATION_PRIORITY"]


def source_fixture(tmp_path, monkeypatch):
    source, approvals = fixture_source(tmp_path)
    first, later, amendment = source.rows
    for row, value in ((first, "101.25"), (later, "102.50")):
        item = source.items[row["filing"]][0]
        path, old_sha = base.evidence.shard_ref(item)
        shard = runner.task9.checked(path, old_sha)[1]
        raw = observation(row, "Revenues", value=value, source_line=19, document_ordinal=10)
        raw["context"].update(startDate="2020-01-01", endDate=END, instant=None)
        arcs = revenue_arcs(raw)
        shard["source_documents"].append(
            {
                "url": arcs[0]["source_document"],
                "sha256": arcs[0]["source_sha256"],
            }
        )
        raw["relationships"] = arcs
        shard["observations"].append(raw)
        path.write_bytes(runner.task9.d6.json_bytes(shard))
        item["shard_sha256"] = sha = runner.digest(path)
        for witness in approvals.witnesses[row["filing"]].values():
            witness["filing_shard_sha256"] = sha
    monkeypatch.setattr(base, "storage", lambda _path: None)
    original = base.run(tmp_path / "source", source=source, approvals_factory=lambda: approvals)
    root = Path(original["directory"])
    baseline = SimpleNamespace(
        root=root,
        sha=runner.digest(root / "manifest.json"),
        database_sha=original["files"][base.DATABASE],
        manifest=original,
        inventory={"start": "2010-01-01", "end": source.end},
    )
    baseline.open = lambda: closing(
        sqlite3.connect((root / base.DATABASE).as_uri() + "?mode=ro&immutable=1", uri=True)
    )
    for attr, name in (
        ("benchmark", "pit_issuer_availability.csv"),
        ("slots", "missingness_matrix.csv"),
        ("coverage", "coverage_by_metric.csv"),
    ):
        with (root / name).open(encoding="utf-8", newline="") as file:
            import csv

            setattr(baseline, attr, list(csv.DictReader(file)))
    baseline.readiness = {"accepted_gaps": source.gaps}
    return baseline, first, later, amendment


def test_synthetic_snapshot_and_strict_lookahead_and_idempotence(tmp_path, monkeypatch):
    source, first, later, amendment = source_fixture(tmp_path, monkeypatch)
    output = tmp_path / "out"
    result = runner.run(output, source=source)
    assert result["status"] == "COMPLETE_WITH_ACCOUNTING_GAPS"
    assert not any(result[gate] for gate in base.GATES)
    directory = Path(result["directory"])
    with closing(sqlite3.connect(directory / runner.DATABASE)) as db:
        actual = db.execute(
            "SELECT filing,value,visible_from,visible_until FROM research_pit_as_filed"
        ).fetchone()
        assert actual == (
            first["filing"],
            "101.25",
            "2021-02-01T22:00:00.000000+00:00",
            "2021-05-01T16:00:00.000000+00:00",
        )
        assert db.execute("SELECT COUNT(*) FROM research_verified").fetchone()[0] == 1
        assert (
            db.execute("SELECT COUNT(*) FROM existing_accounting_qualifications").fetchone()[0] == 3
        )
        assert (
            db.execute(
                "SELECT COUNT(*) FROM research_pit_as_filed WHERE filing=?", (amendment["filing"],)
            ).fetchone()[0]
            == 0
        )
        assert actual[-1].startswith(later["filed"])
    assert runner.digest(source.root / base.DATABASE) == source.database_sha
    monkeypatch.setattr(rules, "read_proofs", lambda *_args: pytest.fail("Resume read a shard"))
    # Retain exactly the published policy fingerprint after replacing the probe.
    monkeypatch.setattr(runner, "rule_tokens", lambda: result["binding"]["metric_rules_sha256"])
    assert runner.run(output, source=source) == result


def test_failed_proof_hash_and_partial_metric_resume(tmp_path, monkeypatch):
    source, first, _, _ = source_fixture(tmp_path, monkeypatch)
    tokens = runner.rule_tokens()
    with source.open() as db, closing(sqlite3.connect(":memory:")) as work:
        db.row_factory = sqlite3.Row
        filing_row = dict(
            db.execute("SELECT * FROM filing WHERE filing=?", (first["filing"],)).fetchone()
        )
        observations = runner.load_rows(db, filing_row)["revenue"]
        with pytest.raises(ValueError, match="INPUT_HASH_MISMATCH"):
            rules.read_proofs(filing_row | {"shard_sha256": "0" * 64}, observations)
        shard = runner.task9.checked(Path(filing_row["shard_path"]), filing_row["shard_sha256"])[1]
        shard["source_documents"][-1]["sha256"] = "0" * 64
        unrelated = tmp_path / "unbound-linkbase.json"
        sha = runner.publish(unrelated, shard)
        assert rules.read_proofs(
            filing_row | {"shard_path": str(unrelated), "shard_sha256": sha}, observations
        ) == {observations[0]["observation_id"]: []}
        runner.fill(db, work, source, tokens)
        actual = runner.assess
        checked = []

        def verify(filing, grouped, selected):
            checked.append(selected)
            return actual(filing, grouped, selected)

        monkeypatch.setattr(runner, "assess", verify)
        runner.fill(db, work, source, tokens)
        assert checked == []
        runner.fill(db, work, source, tokens | {"revenue": "updated"})
        assert checked and all(m == ["revenue"] for m in checked)
