"""Bounded offline regressions for the reusable SEC input expansion."""

import json
import sqlite3
import sys
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / directory) for directory in ("scripts", "reports")]

import f01_task1001_export as export  # noqa: E402
import f01_task1001_pipeline as pipeline  # noqa: E402
import f01_task1001_reports as reports  # noqa: E402
import f01_task1001_rules as rules  # noqa: E402
from test_f01_task98 import GAAP, filing, observation  # noqa: E402
from test_f01_task981 import relationship  # noqa: E402

from trading_system.fundamentals.quality import (  # noqa: E402
    accounting_state_as_of,
    attach_market_price,
)

END = "2021-12-31"
SHARES = "{http://www.xbrl.org/2003/instance}shares"
USD = "{http://www.xbrl.org/2003/iso4217}USD"
DEI = "http://xbrl.sec.gov/dei/2020"
DOCUMENT = {"url": "https://issuer.example/primary_pre.xml", "sha256": "1" * 64}


def raw(meta, tag, role="balance", *, value="10", start=None, units=None, misc=None):
    item = observation(meta, tag, value)
    if start:
        item["context"].update(
            instant=None,
            startDate=start,
            endDate=meta["reporting_period_end"],
        )
    if units:
        item["unit"] = units
    item["relationships"] = [relationship(item["concept"], role)]
    return item | (misc or {})


def shard(rows, docs=None):
    documents = [DOCUMENT, *(item["source"] for item in rows)] if docs is None else docs
    return {"observations": rows, "source_documents": documents}


def classify(meta, items, *, approvals=None):
    return rules.classify(
        meta | {"shard_sha256": "a" * 64}, shard(items), {}, approvals or {}, {}, END
    )[0]


def cover(meta, tag, value):
    item = raw(meta, tag, units={"numerator": [SHARES], "denominator": []})
    item["concept"] = f"{{{DEI}}}{tag}"
    if tag == "Security12bTitle":
        item.update(value=None, text_value=value)
    else:
        item["value"] = value
    return item


def test_catalog_is_complete_and_deferred_concepts_stay_separate():
    assert len(set(rules.METRICS)) == 20
    assert set(rules.catalog()["metrics"]) == set(rules.METRICS)
    assert set(rules.ALIASES.values()) == set(rules.METRICS)
    assert all(
        rules.catalog()["metrics"][metric]["eligible_definitions"] for metric in rules.METRICS
    )
    assert rules.definition("net_income", "NetIncomeLoss") is None
    assert rules.definition("net_income", "ProfitLoss") == "TOTAL_NET_INCOME"
    assert (
        rules.definition("cash", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")
        is None
    )
    assert rules.definition("total_debt", "LongTermDebtAndFinanceLeaseObligations") is None
    assert (
        rules.definition(
            "depreciation_amortization",
            "DepreciationDepletionAndAmortizationPropertyPlantAndEquipment",
        )
        is None
    )


@pytest.mark.parametrize(
    ("tag", "role", "duration"),
    [
        ("AssetsCurrent", "balance", None),
        ("LiabilitiesCurrent", "balance", None),
        ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "balance", None),
        ("IncomeTaxExpenseBenefit", "income", "2020-01-01"),
        ("InterestExpenseNonoperating", "income", "2020-01-01"),
        ("DepreciationDepletionAndAmortization", "cashflow", "2020-01-01"),
    ],
)
def test_new_standard_rules_require_primary_statement_context_and_exact_unit(tag, role, duration):
    meta = filing()
    item = raw(meta, tag, role, start=duration, value="0")
    assert classify(meta, [item])[0]["status"] == rules.RESEARCH
    item["unit"]["numerator"] = [USD.replace("USD", "EUR")]
    assert classify(meta, [item])[0]["reason"] == "VALUE_UNIT_OR_PERIOD_REVIEW"
    item["unit"]["numerator"] = [USD]
    item["context"]["dimensions"] = [{"dimension": "OperatingSegment"}]
    assert classify(meta, [item])[0]["reason"] == "ACCOUNTING_SCOPE_OR_CONCEPT_REVIEW"
    item["context"]["dimensions"] = []
    item["relationships"][0]["linkrole"] += "ParentOnly"
    assert classify(meta, [item])[0]["status"] != rules.RESEARCH


def test_diluted_eps_preserves_sign_and_does_not_difference_cumulative_eps():
    meta = filing(form="10-Q", fiscal_period="Q2", reporting_period_end="2020-06-30")
    unit = {"numerator": [USD], "denominator": [SHARES]}
    item = raw(
        meta,
        "EarningsPerShareDiluted",
        "income",
        start="2020-04-01",
        value="-1.230000000000000001",
        units=unit,
    )
    result = classify(meta, [item])[0]
    assert result["status"] == rules.RESEARCH
    assert result["value"] == "-1.230000000000000001"
    item["context"]["startDate"] = "2020-01-01"
    assert classify(meta, [item])[0]["reason"] == "EPS_NONADDITIVE_DURATION"
    item["value"] = None
    assert not classify(meta, [item])[0]["numeric"]


def test_shares_require_dated_single_class_and_independent_corroboration():
    meta = filing()
    stock = raw(
        meta, "CommonStockSharesOutstanding", units={"numerator": [SHARES], "denominator": []}
    )
    dei = cover(meta, "EntityCommonStockSharesOutstanding", stock["value"])
    title = cover(meta, "Security12bTitle", "Common Stock, $1 Par Value")
    assert classify(meta, [stock, dei, title])[0]["status"] == rules.RESEARCH
    dei["context"]["instant"] = "2021-01-15"
    assert classify(meta, [stock, dei, title])[0]["status"] != rules.RESEARCH
    dei["context"]["instant"] = meta["reporting_period_end"]
    other = title | {"text_value": "Class B Common Stock"}
    assert classify(meta, [stock, dei, title, other])[0]["status"] != rules.RESEARCH
    dei["context"]["dimensions"] = [{"class": "ClassA"}]
    assert classify(meta, [stock, dei, title])[0]["status"] != rules.RESEARCH


def test_components_need_exact_and_closed_calculation():
    meta = filing()
    total = rules.TOTAL_DEBT
    left = raw(meta, rules.COMPONENTS["debt_current"], value="2")
    right = raw(meta, rules.COMPONENTS["debt_noncurrent"], value="8")
    parent = raw(meta, total, value="10")
    parent["relationships"].extend(
        [
            relationship(row["concept"], "balance", total, calc=True, weight="1")
            for row in (left, right)
        ]
    )
    assert [r["status"] for r in classify(meta, [left, right, parent])] == [rules.RESEARCH] * 3
    unknown = relationship(
        f"{{{GAAP}}}ShortTermBorrowings", "balance", total, calc=True, weight="1"
    )
    parent["relationships"].append(unknown)
    assert all(
        r["reason"] == "COMPONENT_PERIMETER_UNPROVEN"
        for r in classify(meta, [left, right, parent])[:2]
    )
    assert classify(meta, [left, right])[0]["status"] != rules.RESEARCH


def test_comparative_missing_acceptance_and_conflicts_do_not_qualify():
    meta = filing()
    item = raw(meta, "AssetsCurrent")
    assert classify(meta | {"acceptance_utc": ""}, [item])[0]["reason"] == "PIT_EVIDENCE_MISSING"
    assert classify(meta | {"form": "10-K/A"}, [item])[0]["reason"] == (
        "AMENDMENT_OR_COMPARATIVE_REVIEW"
    )
    prior = item | {"context": item["context"] | {"instant": "2019-12-31"}}
    assert classify(meta, [prior])[0]["status"] != rules.RESEARCH
    assert all(
        r["reason"] == "CONFLICTING_ORIGINALS"
        for r in classify(meta, [item, item | {"value": "0"}])
    )


def test_timing_and_version_bounds_exclude_future_comparatives_and_same_time_originals():
    meta = filing()
    value = {"accepted": "2021-02-01T22:00:00.000000+00:00"}
    amendment = filing(2, filed="2021-02-18", form="10-K/A", acceptance_utc="")
    original, stop, Ver = export.version_bounds(value, meta, [meta, amendment], [])
    assert original == value["accepted"]
    assert stop == "2021-02-18T05:00:00.000000+00:00"
    assert Ver == "FIRST_ORIGINAL"
    assert export.version_bounds(value, meta, [meta, filing(2)], [])[0] is None
    revised = {"accepted": "2021-02-11T22:00:00.000000+00:00", "filed": "2021-02-11"}
    assert (
        export.version_bounds(value, meta, [meta, amendment], [revised])[1] == revised["accepted"]
    )


def fixture_jobs():
    jobs = []
    for i, meta in enumerate(
        (
            filing(),
            filing(
                2,
                filed="2021-05-01",
                acceptance_utc="2021-05-01T19:00:00+00:00",
                reporting_period_end="2021-03-31",
                form="10-Q",
            ),
        )
    ):
        binding = {
            "sha256": str(i + 1) * 64,
            "receipt": {"documents": []},
            "original_sha256": str(i + 1) * 64,
        }
        jobs.append(pipeline.Job(meta, binding, original=meta))
    return jobs


def test_checkpoint_resume_rules_and_export_are_independent_of_extraction(tmp_path):
    jobs = fixture_jobs()
    writes, reads = [], []

    def extraction(db, job):
        key = job.filing["filing"]
        if not db.execute("SELECT id FROM extraction WHERE id=?", (key,)).fetchone():
            with db:
                db.execute("INSERT INTO extraction VALUES (?,?,?)", (key, "dts", "{}"))
            writes.append(key)
        return job.binding

    def load(_, job):
        reads.append(job.filing["filing"])
        return shard([raw(job.filing, "AssetsCurrent", value="10")])

    worker = SimpleNamespace(extract=extraction, load=load)
    with closing(pipeline.open_work(tmp_path / "work.sqlite3")) as work:

        def process(policy, **kwargs):
            return pipeline.process(
                work,
                tmp_path,
                "BATCH",
                {"manifest": "fixture"},
                jobs,
                policy,
                extractor=worker,
                **kwargs,
            )

        assert process("v1", max_filings=1) == (1, 0)
        assert reports.publish(tmp_path, work, "v1", {})["status"] == "PARTIAL_BLOCKED"
        assert process("v1") == (1, 1)
        assert process("v1") == (0, 2)
        assert len(writes) == len(reads) == 2
        assert process("v2") == (2, 0)
        assert len(writes) == 2 and len(reads) == 4
        result = reports.publish(tmp_path, work, "v2", {})
        assert result["status"] == "COMPLETE_WITH_ACCOUNTING_GAPS"
        again = reports.publish(tmp_path, work, "v2", {})
        assert again["reused_publication"]
        assert again["directory"] == result["directory"]
    output = Path(result["directory"])
    manifest = json.loads((output / "manifest.json").read_bytes())
    assert all(manifest[key] is False for key in export.sec.GATES)
    with closing(sqlite3.connect(output / pipeline.DATABASE)) as db:
        db.row_factory = sqlite3.Row
        rows, _ = export.observations(db)
        cik = jobs[0].filing["cik"]
        strict, expanded = (export.PairedBook(rows, mode) for mode in export.MODES)
        assert not strict.select(cik, date(2021, 2, 2)).rows
        assert not expanded.select(cik, date(2021, 2, 1)).rows  # 22:00 UTC, after XNYS close.
        eligible = expanded.select(cik, date(2021, 2, 2)).rows
        assert len(eligible) == 1 and eligible[0].fact.value == Decimal("10")
        assert db.execute("SELECT count(*) FROM verified_research").fetchone()[0] == 2


def test_task99_published_original_receipts_are_bound_without_registry_writes(tmp_path):
    task99 = pipeline.acquisition
    acquired = fixture_jobs()[0].filing
    accession = acquired["filing"].split("/")[1]
    original = {
        "cik": acquired["cik"],
        "accession": accession,
        "report_date": "2020-12-31",
        "filed": acquired["filed"],
        "form": "10-K",
        "acceptance": acquired["acceptance_utc"],
    }
    plan = {
        "contract": task99.planning.CONTRACT,
        "source": {"sha256": "a" * 64},
        "issuers": [
            {
                "cik": acquired["cik"],
                "label": "NEW",
                "filings": [original],
                "metadata_review": [
                    original | {"accession": accession[:-1] + "2", "form": "10-K/A"}
                ],
            }
        ],
    }
    batch = task99.task9.sha(task99.plan_bytes(plan))
    registry = tmp_path / task99.REGISTRY
    with closing(task99.registry(registry, {}, "baseline", write=True)) as db, db:
        db.execute(
            "INSERT INTO batch(id,plan,status) VALUES (?,?,'COMPLETE_WITH_GAPS')",
            (batch, task99.plan_bytes(plan).decode()),
        )
    target = tmp_path / "batches" / batch[:16]
    target.mkdir(parents=True)
    task99.task9.publish(target / "plan.json", plan)
    receipt = {"directory": str(tmp_path / "source"), "documents": [DOCUMENT]}
    results = [
        {
            "cik": acquired["cik"],
            "accession": accession,
            "status": "ORIGINAL_VERIFIED",
            "evidence": receipt,
        }
    ]
    sha = task99.task9.publish(target / "filing_results.json", results)
    task99.task9.publish(
        target / "manifest.json",
        {
            "contract": task99.planning.CONTRACT,
            "source": plan["source"],
            **task99.GATES,
            "status": "COMPLETE_WITH_GAPS",
            "plan_sha256": batch,
            "directory": str(target),
            "files": {"plan.json": batch, "filing_results.json": sha},
        },
    )
    before = registry.read_bytes()
    binding, jobs = pipeline.batch_jobs(tmp_path, "latest")
    assert binding["plan_sha256"] == batch
    assert pipeline.batch_jobs(tmp_path, batch) == (binding, jobs)
    assert jobs[0].binding["receipt"] == receipt
    assert jobs[1].binding["gap"]["reason"] == "TASK99_METADATA_REVIEW"
    assert before == registry.read_bytes()
    (target / "filing_results.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="HASH"):
        pipeline.batch_jobs(tmp_path, batch)


def test_offline_extraction_resumes_only_after_dts_change(tmp_path, monkeypatch):
    worker = object.__new__(pipeline.LocalExtraction)
    worker.root = tmp_path / "extractions"
    worker.code = {"runtime_cache_installed": True, "fixture": True}
    worker.taxonomy_key = "missing"
    worker.resolver = SimpleNamespace(arelle=tmp_path, materialize=lambda *_: None)
    task9 = pipeline.task9
    meta = filing()
    cik, accession = meta["filing"].split("/")
    source = {"directory": str(tmp_path), "documents": [DOCUMENT]}
    job = pipeline.Job(
        meta,
        {"original_sha256": pipeline.fingerprint(source), "receipt": source},
        original={"cik": cik, "accession": accession},
    )
    checked, extracted = [], []
    uri = "https://issuer.example/base.xsd"

    def checked_original(*_):
        checked.append(1)
        return source

    def closure(*_):
        return {uri: {"status": "BOUND" if worker.taxonomy_key == "new-local-cache" else "MISSING"}}

    def existing_worker(path, row, source, closure, code, offline):
        extracted.append((row["accession"], closure, code, offline.directory))
        task9.publish(
            path / f"{accession}-extraction.json",
            {
                "filing": meta["filing"],
                "status": "EXTRACTION_COMPLETE",
                "source_documents": source["documents"],
                "observations": [],
            },
        )

    monkeypatch.setattr(pipeline, "checked_original", checked_original)
    monkeypatch.setattr(pipeline, "closure_for", closure)
    monkeypatch.setattr(task9.filing, "verified_sec_plugin", lambda _: True)
    monkeypatch.setattr(
        task9.filing,
        "ArelleProcessor",
        lambda _: SimpleNamespace(
            release={"version": task9.filing.ARELLE_VERSION},
            run=lambda **kwargs: None,
        ),
    )
    monkeypatch.setattr(task9, "extract_filing", existing_worker)
    with closing(pipeline.open_work(tmp_path / "work.sqlite3")) as db:
        missing = worker.extract(db, job)
        assert missing["gaps"] == [uri]
        assert worker.extract(db, job) == missing
        assert len(checked) == 1 and not extracted
        worker.taxonomy_key = "new-local-cache"
        result = worker.extract(db, job)
        assert worker.load(result, job)["filing"] == meta["filing"]
        assert worker.extract(db, job) == result
        assert len(checked) == 2 and len(extracted) == 1
        assert extracted[0][3].is_relative_to(worker.root)
        Path(result["path"]).write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="HASH"):
            worker.load(result, job)


def test_explicit_manifest_rejects_audit_and_reads_no_default_fundamentals(tmp_path, monkeypatch):
    from f01_task100_backtest import fundamental_coverage

    inputs = tmp_path / "input"
    inputs.mkdir()
    data = {"end": "2021-02-02"}
    publication = pipeline.fingerprint(data)[:24]
    root = tmp_path / publication
    root.mkdir()
    database = root / pipeline.DATABASE
    with closing(pipeline.open_work(tmp_path / "work.sqlite3")) as db:
        export.snapshot(db, database)
    for label, field in (("pit", "PIT"), ("market", "READINESS")):
        folder = inputs / label
        folder.mkdir()
        manifest = folder / "manifest.json"
        manifest.write_text("{}", encoding="utf-8")
        monkeypatch.setattr(export.sec, field, label)
        monkeypatch.setattr(export.sec, f"{field}_SHA", pipeline.digest(manifest))
    selected = root / "manifest.json"
    base = {
        "contract": pipeline.CONTRACT,
        "purpose": "RESEARCH_ONLY",
        "publication_id": publication,
        "binding": data,
        "files": {pipeline.DATABASE: pipeline.digest(database)},
        **export.sec.GATES,
    }
    selected.write_text(
        json.dumps(base | {"adapter_eligible": False, "audit_only": True}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="COMPLETED_RESEARCH_MANIFEST"):
        export.Published(inputs, selected)
    selected.write_text(
        json.dumps(base | {"adapter_eligible": True, "audit_only": False}), encoding="utf-8"
    )
    bound = export.Published(inputs, selected)
    assert set(bound.binding) == {"task1001", "task95", "task983"}
    books = bound.facts(export.MODES)[0]
    assert set(books) == set(export.MODES)
    for mode, book in books.items():
        coverage = list(fundamental_coverage(book, {"0000000001": "Test"}))
        assert coverage and {row["quality"] for row in coverage} == {mode}
    with database.open("ab") as file:
        file.write(b"altered")
    with pytest.raises(ValueError, match="DATABASE_HASH_MISMATCH"):
        bound.facts(export.MODES)


def test_current_and_prior_ttm_keep_frozen_accounting_formula():
    from trading_system.models.fundamentals import FundamentalFact

    facts = []
    quarters = [(1, 1, 3, 31), (4, 1, 6, 30), (7, 1, 9, 30), (10, 1, 12, 31)]
    for year in (2019, 2020):
        for m1, d1, m2, d2 in quarters:
            day = date(year, m2, d2)
            for metric, value in {
                "revenue": "100",
                "operating_income": "12",
                "operating_cash_flow": "10",
                "capital_expenditures": "3",
                "depreciation_amortization": "2",
            }.items():
                facts.append(
                    FundamentalFact(
                        cik=filing()["cik"],
                        symbol="TEST",
                        metric=metric,
                        tag=metric,
                        form="10-Q",
                        value=value,
                        unit="USD",
                        filed=day,
                        period_start=date(year, m1, d1),
                        period_end=day,
                    )
                )
    state = accounting_state_as_of(facts, date(2021, 2, 2))
    assert state.current.ebitda == Decimal("56")
    assert state.current.free_cash_flow == Decimal("28")
    assert attach_market_price(state, Decimal("10")).revenue_growth == 0
    assert attach_market_price(state, Decimal("10")).roic is None
