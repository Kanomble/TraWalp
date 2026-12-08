"""Verify the monthly ranking and outcome availability contract."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_advanced_walk_forward as runner  # noqa: E402


def row(feature, gross, timestamp="2024-02-01T21:00:00+00:00"):
    return {
        "features": [feature, -feature],
        "gross": gross,
        "label_available_utc": timestamp,
        "issues": [] if gross is not None else ["MISSING_ENTRY_OR_EXIT"],
    }


def test_training_uses_only_labels_known_before_decision_close():
    past = {f"P{i}": row(i, i / 100) for i in range(6)}
    now = {f"N{i}": row(i, i / 50) for i in range(6)}
    panel = {
        "2024-01-31": past,
        "2024-02-29": {
            "EXACT": row(999, -20, "2024-03-28T20:00:00+00:00"),
            "FUTURE": row(999, -20, "2024-04-01T20:00:00+00:00"),
        },
        "2024-03-28": now,
    }
    result = runner.fold("2024-03-28", panel)
    assert result["training_anchors"] == ["2024-01-31"]
    assert result["training_rows"] == 6
    assert result["model"]["symbols"] == ["N5", "N4", "N3", "N2", "N1"]
    assert result["status"] == "PAIRED"
    assert result["model"]["net"] == pytest.approx((1.06 * 0.9995 / 1.0005) - 1)


def test_missing_selected_stock_does_not_change_the_ranking():
    panel = {
        "2024-01-31": {f"P{i}": row(i, i / 100) for i in range(6)},
        "2024-03-28": {f"N{i}": row(i, None if i == 5 else i / 50) for i in range(6)},
    }
    result = runner.fold("2024-03-28", panel)
    assert result["status"] == "SELECTED_OUTCOME_MISSING"
    for kind in ("model", "baseline"):
        assert result[kind]["symbols"] == ["N5", "N4", "N3", "N2", "N1"]
        assert result[kind]["net"] is None
        assert result[kind]["missing_outcomes"] == {"N5": ["MISSING_ENTRY_OR_EXIT"]}
