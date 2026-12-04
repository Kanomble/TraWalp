#!/usr/bin/env python3
"""Publish the offline Champion F compatibility audit without running real sessions."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

import f01_task982_audit as audit  # noqa: E402
import f01_task982_probes as probes  # noqa: E402

from trading_system.backtest.research_registry import validate_champion_config  # noqa: E402
from trading_system.config import load_strategy_config  # noqa: E402
from trading_system.shadow.contracts import local_git_identity  # noqa: E402

ARTIFACTS = Path("G:/TraWalpResearch/import-artifacts")
OUTPUT = ARTIFACTS / "f01-task982-champion-missingness-v1"
CONFIG = REPO / "config/strategy.yaml"
CONTRACT = "F01_CHAMPION_F_MISSINGNESS_AUDIT_V1"
GATES = ("canonical_import_authorized", "pit_trading_authorized", "strategy_or_trading_authorized")
OVERLAY = "f01-task981-accounting-qualification-v1/287f0851ceb6ca6f"
OVERLAY_SHA = "bfee798ce1b55bfa3fa0578ca56baff6d9ea62ee5b538370b00806c7cfa73af6"
E13 = "f01-e13-reader-validation-20261122-211700.json"
E13_SHA = "0dac82fea25004b98a732735b45342f0919243bb8e80039218166c9c29d9195b"
REPLAY_ID = "f_u0_reconstructed_2022-01-03_2026-08-12_68f7ecfc1e78a582"
REPLAY_SHA = "6c389f6399b0a4043d11a8e09c70e818205464e875f34a91070e011b90daf5c9"
REPLAY_SOURCE_SHA = "be3e241732183235797a3498335d200928386926921773bea64358cae605a8a3"
SUITES = {
    "test_champion_consolidation.py": (
        "test_frozen_champion_daily_economics_and_research_hooks",
        "test_configured_gap_stop_target_precedence",
        "test_execution_session_future_close_does_not_change_entry",
        "test_missing_daily_bar_strict_mode_fails_closed",
        "test_champion_ranking_screen_and_ai_share_f_gates_and_order",
        "test_screen_champion_disables_current_snapshots",
    ),
    "test_shadow_qualification.py": (),
    "test_shadow_observation.py": (
        "test_observation_init_and_blocked_session",
        "test_economic_incomplete_commits_management_with_blocked_signals",
        "test_complete_economic_events_identical_to_pre_mode_runner",
        "test_verifier_rejects_injected_economic_screen",
    ),
    "test_shadow_journal.py": (
        "test_chain_validates_and_reconstructs_portfolio",
        "test_tampering_detected_before_run",
        "test_removed_guard_is_not_auto_repaired",
    ),
    "test_shadow_execution.py": (
        "test_critical_stale_and_invalid_bars_use_cc01_errors",
        "test_official_early_close_and_holiday_sequence",
    ),
    "test_canonical_research_reader.py": (),
    "test_accounting_fallback.py": (),
    "test_semantic_fundamental_selection.py": (),
    "test_f01_accounting_handoff.py": (),
    "test_f01_task982.py": (),
}


def json_bytes(data):
    return (
        json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    ).encode()


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def pinned_json(path, expected=None):
    content = path.read_bytes()
    actual = hashlib.sha256(content).hexdigest()
    if expected is not None and actual != expected:
        raise ValueError(f"EVIDENCE_HASH_MISMATCH {path}")
    return actual, json.loads(content)


def read_research_evidence(root):
    result = {}
    manifest_path = root / OVERLAY / "manifest.json"
    try:
        manifest_sha, overlay = pinned_json(manifest_path, OVERLAY_SHA)
        if overlay["status"] != "COMPLETE_WITH_ACCOUNTING_GAPS" or not all(
            overlay[key] is False for key in GATES
        ):
            raise ValueError("TASK981_RESEARCH_SCOPE_MISMATCH")
        coverage = manifest_path.with_name("coverage_before_after.csv")
        coverage_sha = sha(coverage)
        if coverage_sha != overlay["files"][coverage.name]:
            raise ValueError("TASK981_COVERAGE_HASH_MISMATCH")
        result["task981"] = {
            "status": "BOUND_RESEARCH_ONLY",
            "manifest_sha256": manifest_sha,
            "coverage_sha256": coverage_sha,
            "path": str(manifest_path),
            "gates": {key: overlay[key] for key in GATES},
        }
    except (OSError, ValueError, KeyError) as exc:
        result["task981"] = {"status": "EVIDENCE_UNAVAILABLE", "reason": str(exc)}
    try:
        reader_sha, _ = pinned_json(root / E13, E13_SHA)
        result["E13"] = {
            "status": "BOUND_HISTORICAL_READER_EVIDENCE",
            "sha256": reader_sha,
            "path": str(root / E13),
        }
    except (OSError, ValueError) as exc:
        result["E13"] = {"status": "EVIDENCE_UNAVAILABLE", "reason": str(exc)}
    return result


def historical_baseline():
    root = REPO / "reports/baselines" / REPLAY_ID
    try:
        contract_sha, contract = pinned_json(root / "double_replay_contract.json")
        summary_sha, summary = pinned_json(
            REPO / "reports/f_reconstructed_u0_double_replay_summary.json"
        )
        snapshot_size = (root / "snapshot.sqlite3").stat().st_size
        replay_sha = sha(root / "replay_source.zip")
        if (
            contract["baseline_id"] != REPLAY_ID
            or summary["baseline_id"] != REPLAY_ID
            or contract["snapshot_size"] != snapshot_size
            or contract["snapshot_sha256"] != REPLAY_SHA
            or summary["snapshot_sha256"] != REPLAY_SHA
            or replay_sha != REPLAY_SOURCE_SHA
            or any(
                contract["pins"][k] != summary[k]
                for k in (
                    "git_head",
                    "runtime_fingerprint",
                    "engine_fingerprint",
                    "harness_sources",
                )
            )
            or summary["canonical_replays_completed"] != 2
            or not all(
                summary[k] is True
                for k in (
                    "candidate_hash_match",
                    "trade_path_hash_match",
                    "economic_output_hash_match",
                )
            )
        ):
            raise ValueError("INCONSISTENT_HISTORICAL_REPLAY_BINDING")
    except (OSError, ValueError, KeyError) as exc:
        return {"status": "BASELINE_NOT_AVAILABLE", "reason": str(exc)}
    return {
        "status": "ARCHIVED_PARITY_ONLY",
        "historical_checkout": summary["git_head"],
        "universe": summary["universe_policy"],
        "period": [summary["historical_start"], summary["historical_end"]],
        "recorded_snapshot_sha256": REPLAY_SHA,
        "snapshot_size_verified": snapshot_size,
        "archive_sha256": replay_sha,
        "contract_sha256": contract_sha,
        "summary_sha256": summary_sha,
        "recorded_candidates": summary["run_a_candidate_count"],
        "recorded_trades": summary["run_a_trade_count"],
        "fresh_historical_replay": False,
        "snapshot_rehashed": False,
    }


def offline_guard(event, arguments):
    if event.startswith("socket.") or event == "urllib.Request":
        raise RuntimeError(f"TASK982_OFFLINE: {event}")


def run_regressions(temp):
    report = temp / "junit.xml"
    command = [
        sys.executable,
        "-B",
        str(Path(__file__)),
        "--fixture-worker",
        str(temp),
    ]
    env = os.environ | {
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_ADDOPTS": "",
        "PYTHON_DOTENV_DISABLED": "1",
        "ENABLE_ORDER_SUBMISSION": "false",
        "TRADING_MODE": "paper",
    }
    completed = subprocess.run(
        command,
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
        encoding="utf-8",
        errors="replace",
    )
    cases = []
    if report.is_file():
        for item in ET.parse(report).iter("testcase"):
            result = next(
                (
                    name.upper()
                    for name in ("error", "failure", "skipped")
                    if item.find(name) is not None
                ),
                "PASSED",
            )
            cases.append(
                {"test": f"{item.attrib['classname']}::{item.attrib['name']}", "result": result}
            )
    passed = sum(case["result"] == "PASSED" for case in cases)
    if completed.returncode != 0:
        print(completed.stdout, completed.stderr, file=sys.stderr)
    return {
        "status": "PASSED"
        if completed.returncode == 0 and passed == len(cases) and passed
        else "FAILED",
        "exit_code": completed.returncode,
        "passed": passed,
        "test_cases": cases,
        "scope": "Frozen synthetic Champion, forward, Shadow, journal and E.11/E.12/E.13 fixtures.",
    }


def fixture_worker(temp):
    import pytest

    git_commands = [
        ["git", "-c", f"safe.directory={REPO.as_posix()}", *args]
        for args in (
            ("rev-parse", "HEAD"),
            ("branch", "--show-current"),
            ("show", "HEAD:src/trading_system/shadow/runner.py"),
            ("show", "HEAD:src/trading_system/shadow/journal.py"),
        )
    ]

    def local_process_only(event, arguments):
        if event == "subprocess.Popen":
            _, command, cwd, _ = arguments
            permitted = [subprocess.list2cmdline(args) for args in git_commands]
            if Path(cwd or Path.cwd()) != REPO or command not in (*git_commands, *permitted):
                raise RuntimeError("TASK982_FIXTURES_ALLOW_ONLY_BOUND_LOCAL_GIT_READS")

    sys.addaudithook(local_process_only)
    return pytest.main(
        [
            "-o",
            "addopts=",
            "-p",
            "no:cacheprovider",
            "--basetemp",
            str(temp / "fixtures"),
            "--junitxml",
            str(temp / "junit.xml"),
            *[
                "tests/" + file + ("::" + item if item else "")
                for file, items in SUITES.items()
                for item in (items or ("",))
            ],
        ]
    )


def report_files(status, score, numeric, pit, execution, regression, research):
    findings = [
        {"state": state, "severity": severity, "case": case, "behavior": explanation}
        for state, severity, case, explanation in audit.CASES
    ]
    changes = [
        {
            "id": change,
            "severity": severity,
            "cases": cases,
            "proposal": proposal,
            "applied": False,
            "validation": "SEPARATE_OFFLINE_STRATEGY_AND_SHADOW_VALIDATION",
        }
        for change, severity, cases, proposal in audit.CHANGES
    ]
    report, final = audit.markdown(status, score, numeric, pit, execution, regression, research)
    records = (
        audit.DEPENDENCY,
        audit.feature_requirements(),
        {
            "cases": findings,
            "scores": score,
            "numeric_and_period_guards": numeric,
            "simulated_one_slot_outcomes": execution,
            "synthetic": True,
        },
        {
            "severity": "PIT_RISK",
            "comparisons": pit,
            "bound_evidence": research,
            "production_occurrence_measured": False,
            "E13_wired_to_champion": False,
        },
        regression,
        {
            "classification": "DIAGNOSTIC_ONLY",
            "production_fixes": [],
            "audit_changes": ["Offline guarded probes", "Bound reproducible evidence publication"],
        },
        changes,
        report,
        final,
    )
    return dict(
        zip(
            OUTPUT_NAMES,
            (x.encode() if isinstance(x, str) else json_bytes(x) for x in records),
            strict=True,
        )
    )


def binding_for(research, historical):
    paths = {
        CONFIG,
        REPO / "pyproject.toml",
        REPO / "tests/test_shadow_execution.py",
        REPO / "tests/shadow_fixtures.py",
        REPO / "scripts/read_f01_canonical_research.py",
        *Path(__file__).parent.glob("*task982*.py"),
        *(REPO / "src/trading_system").rglob("*.py"),
        *(REPO / "tests" / file for file in SUITES),
    }
    conftest = REPO / "tests/conftest.py"
    if conftest.exists():
        paths.add(conftest)
    return {
        "contract": CONTRACT,
        "checkout": local_git_identity(),
        "files": {p.relative_to(REPO).as_posix(): sha(p) for p in sorted(paths)},
        "runtime": {
            "python": platform.python_version(),
            "system": platform.system(),
            "packages": {
                p: version(p)
                for p in ("numpy", "pandas", "pydantic", "pytest", "exchange-calendars", "PyYAML")
            },
        },
        "research_evidence": research,
        "historical_baseline": historical,
    }


def verified_existing(target, binding):
    manifest_path = target / "manifest.json"
    if target.is_symlink() or target.resolve() != target.absolute():
        raise ValueError("AUDIT_OUTPUT_REDIRECTED")
    _, manifest = pinned_json(manifest_path)
    expected_names = set(OUTPUT_NAMES)
    if (
        manifest["binding"] != binding
        or set(manifest["artifacts"]) != expected_names
        or any(manifest[key] is not False for key in GATES)
        or any(
            (target / name).resolve() != (target / name).absolute()
            or sha(target / name) != checksum
            for name, checksum in manifest["artifacts"].items()
        )
    ):
        raise ValueError("AUDIT_OUTPUT_BINDING_MISMATCH")
    return manifest


OUTPUT_NAMES = (
    "champion_dependency_inventory.json",
    "feature_requirements.json",
    "missing_data_cases.json",
    "pit_compatibility.json",
    "regression_results.json",
    "safe_fixes.json",
    "proposed_behavior_changes.json",
    "champion_f_missing_data_audit.md",
    "final_report.md",
)


def publish(root, research_root=ARTIFACTS, *, regressions=run_regressions):
    validate_champion_config(config := load_strategy_config(CONFIG))
    research = read_research_evidence(research_root)
    historical = historical_baseline()
    binding = binding_for(research, historical)
    run_id = hashlib.sha256(json_bytes(binding)).hexdigest()[:16]
    root = root.absolute()
    if root.resolve() != root:
        raise ValueError("AUDIT_OUTPUT_REDIRECTED")
    root.mkdir(parents=True, exist_ok=True)
    target = root / run_id
    if target.exists():
        return target, verified_existing(target, binding), True
    with TemporaryDirectory(prefix=".t-", dir=root) as work:
        directory = Path(work)
        score = probes.score_probe(config)
        values = probes.value_probe(config)
        pit = probes.pit_probe(directory, config)
        execution = probes.execution_probe(config, directory)
        results = regressions(directory) | {"historical_baseline": historical}
        status = "COMPLETE_WITH_MATERIAL_FINDINGS"
        if results["status"] != "PASSED":
            status = "FAILED"
        elif historical["status"] == "BASELINE_NOT_AVAILABLE" or any(
            x["status"] == "EVIDENCE_UNAVAILABLE" for x in research.values()
        ):
            status = "PARTIAL_BLOCKED"
        if binding_for(read_research_evidence(research_root), historical_baseline()) != binding:
            raise ValueError("AUDIT_INPUTS_CHANGED_DURING_RUN")
        artifacts = report_files(status, score, values, pit, execution, results, research)
        stage = directory / "result"
        stage.mkdir()
        hashes = {}
        for name, content in artifacts.items():
            path = stage / name
            path.write_bytes(content)
            hashes[name] = sha(path)
        manifest = {
            "status": status,
            "binding": binding,
            "artifacts": hashes,
            **dict.fromkeys(GATES, False),
        }
        (stage / "manifest.json").write_bytes(json_bytes(manifest))
        if status == "FAILED":
            # Preserve a failed attempt while allowing the same binding to be retried.
            target = (
                root / f"{run_id}-failed-{hashlib.sha256(json_bytes(manifest)).hexdigest()[:12]}"
            )
        # A concurrent publisher can only win with a complete, matching directory.
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            return target, verified_existing(target, binding), True
    return target, manifest, False


def main():
    sys.addaudithook(offline_guard)
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-worker":
        temp = Path(sys.argv[2]).resolve(strict=True)
        if temp.parent == OUTPUT.resolve() and temp.name.startswith(".t-"):
            return fixture_worker(temp)
        return 2
    if len(sys.argv) > 1:
        print("Usage: python -B scripts/run_f01_task982.py", file=sys.stderr)
        return 2
    try:
        target, manifest, reused = publish(OUTPUT)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(json_bytes({"status": "FAILED", "reason": str(exc)}).decode(), end="")
        return 1
    status = manifest["status"]
    print(
        json_bytes({"status": status, "directory": str(target), "reused": reused}).decode(), end=""
    )
    return 0 if status.startswith("COMPLETE") else 1


if __name__ == "__main__":
    raise SystemExit(main())
