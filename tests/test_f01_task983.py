"""Focused offline checks for the isolated PIT overlay and report binding."""

import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task983 as runner  # noqa: E402
from f01_task983_pit import (  # noqa: E402
    AVAILABLE,
    UNRESOLVED,
    Availability,
    ReaderOverlay,
    Witness,
    fact_key,
)
from f01_task983_probes import (  # noqa: E402
    availability,
    boundary_probes,
    ocf_facts,
    version_probes,
)

from trading_system.config import load_strategy_config
from trading_system.fundamentals.canonical_research import CanonicalResearchReader
from trading_system.fundamentals.semantic import Evidence


@pytest.fixture(scope="module")
def config():
    return load_strategy_config(runner.audit.CONFIG)


def test_official_dst_early_close_holiday_and_weekend_boundaries():
    cases = {item["case"]: item for item in boundary_probes()}
    for row in cases.values():
        assert row["boundary"] == ["NOT_YET_PUBLISHED", AVAILABLE, AVAILABLE]
    for key in ("PRE_MARKET", "INTRADAY", "EXACT_CLOSE", "BEFORE_DST"):
        assert cases[key]["strict_at_close"] == AVAILABLE
    for key in ("AFTER_CLOSE", "AFTER_DST", "EARLY_CLOSE", "HOLIDAY", "WEEKEND"):
        assert cases[key]["strict_at_close"] == "NOT_YET_PUBLISHED"
    assert cases["BEFORE_DST"]["session_close"].hour == 21
    assert cases["AFTER_DST"]["session_close"].hour == 20
    assert cases["EARLY_CLOSE"]["session_close"].hour == 17
    assert cases["HOLIDAY"]["first_eligible_close"] == date(2024, 7, 5)
    assert cases["WEEKEND"]["first_eligible_close"] == date(2024, 7, 8)


def test_exact_zoned_cutoff_matches_existing_e13_predicate():
    item = ocf_facts()[-1]
    accepted = datetime(2024, 1, 2, 17, tzinfo=ZoneInfo("America/New_York"))
    stamps = {item.accession_number: accepted}
    permit = availability([item], stamps)
    e13 = CanonicalResearchReader(
        [item],
        cik=item.cik,
        evidence=Evidence(acceptance=stamps),
        originals={item: {}},
        flows={},
        debts={},
        amendments={},
        reviewed_rules=frozenset(),
    )
    for cutoff, expected in (
        (accepted - timedelta(microseconds=1), False),
        (accepted.astimezone(UTC), True),
    ):
        assert (permit.assess([item], cutoff)[item] == AVAILABLE) is expected
        assert (item in e13.read(cutoff).base.eligible_facts) is expected
    with pytest.raises(ValueError, match="TIMEZONE_AWARE"):
        permit.assess([item], accepted.replace(tzinfo=None))


def test_original_version_windows_and_conservative_restatement_resolution():
    results = version_probes()
    for rows in results.values():
        assert [x["value"] for x in rows[0]] == ["10", None]
    assert [x["status"] for x in results["LINKED_AMENDMENT"][1]] == ["PIT_SUPERSEDED", AVAILABLE]
    assert results["LINKED_AMENDMENT"][1][1]["revision_reference"] == "test-review"
    for label in ("UNLINKED_AMENDMENT", "LATER_REGULAR_RESTATEMENT"):
        assert [x["status"] for x in results[label][1]] == [UNRESOLVED, UNRESOLVED]
    assert [x["value"] for x in results["SAME_VALUE_COMPARISON"][1]] == ["10", "10"]


def test_missing_acceptance_accounting_source_and_expired_intervals():
    item = ocf_facts()[-1]
    accepted = datetime(2024, 1, 2, 18, tzinfo=UTC)
    filing = (item.cik, item.accession_number)
    key = fact_key(item)
    invalid_unit = item.model_copy(update={"unit": "EUR"})
    assert Availability({}, {}).assess([item], accepted)[item] == "SOURCE_EVIDENCE_MISSING"
    assert (
        Availability({}, {filing: None}).assess([item], accepted)[item] == "ACCEPTANCE_UNVERIFIED"
    )
    witness = Witness("proof", accepted, accepted + timedelta(minutes=1), "v1")
    ledger = Availability({key: witness}, {filing: accepted})
    assert ledger.assess([invalid_unit], accepted)[invalid_unit] == "ACCOUNTING_UNQUALIFIED"
    assert ledger.assess([item], accepted)[item] == AVAILABLE
    assert ledger.describe(item, accepted, AVAILABLE)["source"] == "proof"
    assert ledger.assess([item], witness.visible_until)[item] == UNRESOLVED
    future = item.model_copy(update={"period_end": date(2024, 4, 1)})
    assert ledger.assess([future], accepted)[future] == "PERIOD_MISMATCH"


def test_unqualified_published_restatement_blocks_earlier_version():
    original = ocf_facts()[-1]
    changed = original.model_copy(
        update={
            "value": original.value * 2,
            "accession_number": "0000000123-24-000005",
        }
    )
    time = datetime(2024, 1, 2, 18, tzinfo=UTC)
    revised_at = time + timedelta(hours=1)
    scope = availability(
        [original, changed],
        {original.accession_number: time, changed.accession_number: revised_at},
        omitted=[changed],
    )
    assert scope.assess([original, changed], time)[original] == AVAILABLE
    assert scope.assess([original, changed], revised_at) == {
        original: UNRESOLVED,
        changed: "ACCOUNTING_UNQUALIFIED",
    }


def test_strict_reader_never_combines_reporting_entities():
    original = ocf_facts()[-1]
    other = original.model_copy(update={"cik": "0000000987"})
    after = datetime(2024, 1, 2, 18, tzinfo=UTC)
    scope = availability([original, other], {original.accession_number: after})
    reader = ReaderOverlay(None, scope, "strict")
    assert reader.at([original, other], original.symbol, after) == []
    assert set(reader.observed[original.symbol].values()) == {"REPORTING_CIK_UNVERIFIED"}


@pytest.fixture(scope="module")
def simulation(config, tmp_path_factory):
    return runner.probes.synthetic(config, tmp_path_factory.mktemp("pit"))


def test_both_readers_reject_premature_ocf_and_preserve_zero(simulation):
    rows, _ = simulation
    for reader in ("Database", "LocalInputs"):
        cases = {(x["case"], x["mode"]): x for x in rows if x["reader"] == reader}
        assert cases["close", "legacy"]["ocf"] == 40
        strict = cases["close", "strict"]
        assert strict["ocf"] is None
        assert strict["candidates"][0]["ocf_positive"] is None
        assert not strict["candidates"][0]["eligible"]
        if reader == "LocalInputs":
            assert strict["forward_qualification"]["unresolved_rank_relevant_count"] == 1
        assert cases["release_minus_one_us", "strict"]["ocf"] is None
        assert cases["release", "strict"]["ocf"] == cases["release_plus_one_us", "strict"]["ocf"]
        assert cases["release", "strict"]["ocf"] == 40
        assert cases["missing_acceptance", "strict"]["ocf"] is None
        assert cases["missing_accounting", "strict"]["ocf"] is None
        zero = cases["attested_zero", "strict"]
        assert zero["ocf"] == 0
        assert zero["candidates"][0]["ocf_positive"] is False
        assert not zero["candidates"][0]["eligible"]


def test_same_configuration_position_changes_only_for_timing_probe(simulation):
    rows, trades = simulation
    close = trades["close"]
    assert [p["symbol"] for p in close["legacy"]["positions"]] == ["AAA"]
    assert [p["symbol"] for p in close["strict"]["positions"]] == ["BBB"]
    for side in close.values():
        position = side["positions"][0]
        assert position["signal_date"] == "2024-01-02"
        assert position["entry_date"] == "2024-01-03"
    control = trades["published_at_close"]
    assert control["legacy"] == control["strict"]
    for reader in ("Database", "LocalInputs"):
        matched = [
            r["candidates"]
            for r in rows
            if r["case"] == "published_at_close" and r["reader"] == reader
        ]
        assert matched[0] == matched[1]


def test_report_publication_reuses_unchanged_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        runner,
        "bound_inputs",
        lambda artifacts: (
            {
                "frozen_paths": {},
                "E13_archived_boundary_probes": [],
            },
            tmp_path / "input.sqlite3",
        ),
    )
    calls = []

    def report(binding, directory, quality, config, **kwargs):
        calls.append(directory)
        return "COMPLETE_WITH_PIT_DIFFERENCES", dict.fromkeys(runner.NAMES, b"bound")

    monkeypatch.setattr(runner, "reports", report)
    root = tmp_path / "results"
    target, result, reused = runner.publish(root)
    assert not reused
    assert not any(result[key] for key in runner.audit.GATES)
    assert runner.publish(root) == (target, result, True)
    assert len(calls) == 1
    assert json.loads((target / "manifest.json").read_bytes()) == result
    (target / "pit_contract.json").write_text("changed")
    with pytest.raises(ValueError, match="EXISTING_OUTPUT_CHANGED"):
        runner.publish(root)
