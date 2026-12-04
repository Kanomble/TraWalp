"""Focused assertions on the audit with synthetic facts, screens and SQLite."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import f01_task982_probes as probes  # noqa: E402
import run_f01_task982 as runner  # noqa: E402

from trading_system.config import load_strategy_config


@pytest.fixture(scope="module")
def config():
    return load_strategy_config(runner.CONFIG)


def test_missing_optional_factor_switches_winner_without_new_economics(config, tmp_path):
    observed = probes.score_probe(config)
    complete, missing = observed["complete"], observed["optional_roic_missing"]
    assert complete["quality"] == 75
    assert missing["quality"] == 100
    assert complete["legacy_rank"] == complete["forward_rank"] == ["BBB", "AAA"]
    assert missing["legacy_rank"] == missing["forward_rank"] == ["AAA", "BBB"]
    assert missing["effective_quality_weights"]["roic"] == 0
    both = observed["multiple_missing"]
    assert both["quality"] is both["valuation"] is None
    assert both["legacy_rank"] == ["BBB"]
    assert both["forward_rank"] == []
    assert "EV/EBIT fallback" in observed["valuation_fallback"]["explanation"]
    outcomes = probes.execution_probe(config, tmp_path)
    assert [p["symbol"] for p in outcomes["complete"]] == ["BBB"]
    assert [p["symbol"] for p in outcomes["missing_roic"]] == ["AAA"]
    assert all(r[0]["entry_date"] == "2024-01-03" for r in outcomes.values())


def test_missing_required_ocf_differs_from_attested_zero(config):
    observed = probes.score_probe(config)["ocf"]
    assert observed["MISSING"] == observed["NULL"]
    assert observed["MISSING"]["factor"] is None
    assert observed["MISSING"]["ocf_positive"] is None
    assert observed["MISSING"]["qualification"]["unresolved_rank_relevant_count"] == 1
    assert observed["ZERO"]["factor"] == 0.0
    assert observed["ZERO"]["ocf_positive"] is False
    assert observed["ZERO"]["qualification"]["rejected"] == {
        "AAA": "positive_operating_cash_flow_required"
    }
    assert observed["POSITIVE"]["factor"] == 50.0


def test_legacy_value_guards_and_nonfinite_peer_impact(config):
    result = probes.value_probe(config)
    assert result["stale_shares"] and result["invalid_share_unit"]
    assert result["partial_debt"] is None
    assert result["stale_eur_ocf_ttm"] == result["stale_usd_ocf_ttm"] == "40"
    assert (
        result["legacy_cash_with_eur_duration"] == result["legacy_cash_with_future_period"] == "12"
    )
    assert set(result["nonfinite_source_values"].values()) == {"REJECTED"}
    assert result["nonfinite_derived_values"]["Infinity"] == {"roic_score": None, "ev_score": None}
    assert result["clean_peer_percentile"] == 50
    assert result["peer_percentile_with_infinity"] == 37.5


def test_reader_date_cutoff_vs_e13_acceptance_and_reviewed_revisions(tmp_path, config):
    result = probes.pit_probe(tmp_path, config)
    historical = result["legacy"]["legacy_database"]
    assert (
        historical
        == result["legacy"]["forward_local_inputs"]
        == {"before_filing_day": None, "at_close_before_acceptance": "18", "on_amendment_day": "25"}
    )
    assert result["E13_original_versions_with_link"] == [None, "18", "18", "25"]
    assert result["E13_amendment_without_link"] == [None, "18", "18", None]
    assert result["E13_missing_acceptance"] == result["E13_missing_original_witness"] == [None] * 4
    ocf_gate = result["champion_ocf_gate"]
    assert ocf_gate["filed_date_close"] == ocf_gate["acceptance_bound_after_release"]
    assert ocf_gate["filed_date_close"]["eligible"]
    assert ocf_gate["acceptance_bound_close"]["ttm_ocf"] is None
    assert not ocf_gate["acceptance_bound_close"]["eligible"]


def test_versioned_export_reuses_verified_results_without_overwriting(tmp_path, monkeypatch):
    calls = []

    def regression(temp):
        calls.append(temp)
        return {"status": "PASSED", "passed": 1}

    monkeypatch.setattr(
        runner,
        "read_research_evidence",
        lambda root: {
            "task981": {"status": "BOUND_RESEARCH_ONLY"},
            "E13": {"status": "BOUND_HISTORICAL_READER_EVIDENCE"},
        },
    )
    monkeypatch.setattr(runner, "historical_baseline", lambda: {"status": "ARCHIVED_PARITY_ONLY"})
    output = tmp_path / "out"
    path, first, reused = runner.publish(output, regressions=regression)
    assert first["status"] == "COMPLETE_WITH_MATERIAL_FINDINGS"
    assert all(first[key] is False for key in runner.GATES)
    assert not reused
    assert runner.publish(output, regressions=regression) == (path, first, True)
    assert len(calls) == 1
    cases = path / "missing_data_cases.json"
    assert json.loads(cases.read_bytes())["synthetic"]
    cases.write_text("changed")
    with pytest.raises(ValueError, match="AUDIT_OUTPUT_BINDING_MISMATCH"):
        runner.publish(output, regressions=regression)
    assert cases.read_text() == "changed"
    assert len(calls) == 1
