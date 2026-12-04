#!/usr/bin/env python3
"""Publish the isolated, offline Champion F PIT comparison."""

import csv
import hashlib
import io
import json
import sqlite3
import sys
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "src"), str(REPO / "reports")]

import f01_task983_probes as probes  # noqa: E402
import f01_task983_real as real  # noqa: E402
import run_f01_task982 as audit  # noqa: E402
from f01_readiness_inventory import path_state  # noqa: E402

from trading_system.backtest.research_registry import validate_champion_config  # noqa: E402
from trading_system.config import load_strategy_config  # noqa: E402

OUTPUT = audit.ARTIFACTS / "f01-task983-champion-pit-hardening-v1"
CONTRACT = "F01_CHAMPION_F_PIT_COMPARISON_V1"
PRIOR = "f01-task982-champion-missingness-v1/f850ef9b33b55f7d"
PRIOR_SHA = "cc6a4525673b65cb99ce3a247ffdf884a31dc35402a6a15081cd7712c3bf5611"
QUALITY = "f01-task98-fundamental-quality-v1/e549746276de34a3"
QUALITY_SHA = "d870f6f881348142e2417134c4544522b2ca45ceda42f7781b31eb2f23868c87"
QUALITY_DB = "fundamental_quality.sqlite3"
SNAPSHOT = REPO / "reports/baselines" / audit.REPLAY_ID / "snapshot.sqlite3"
PEERS = SNAPSHOT.parent / "run_a/peer_populations.jsonl.gz"
PEER_SHA = "b636173a2a441a58e237a7aacc9d74337c3a09145ecbf3629dba0d43fdb8fef9"
PATHS = {
    "Database.facts_available_as_of": "src/trading_system/data/database.py",
    "LocalInputs.facts_available_as_of": "src/trading_system/shadow/inputs.py",
    "Screener": "src/trading_system/strategy/screener.py",
    "Champion": "src/trading_system/champion.py",
    "BacktestEngine": "src/trading_system/backtest/engine.py",
    "FeatureScoring": "src/trading_system/strategy/scoring.py",
    "ForwardQualification": "src/trading_system/shadow/qualification.py",
    "ShadowRunner": "src/trading_system/shadow/runner.py",
    "ShadowJournal": "src/trading_system/shadow/journal.py",
    "Config": "config/strategy.yaml",
}
CONTRACT_DATA = {
    "contract": CONTRACT,
    "cutoff": "Official XNYS regular close on the bar's session using America/New_York and UTC",
    "comparison": "Existing filed-date read, then existing E.13 dates and acceptance predicate",
    "exact_boundary": "Eligible at the recorded instant when all other guards are satisfied",
    "versions": "Exact approved original witnesses, their visibility intervals and reviewed "
    "supersession only. Unresolved version conflicts are withheld.",
    "arithmetic": "Original input records only. Existing Champion features, factors, peer "
    "logic, thresholds, weights, execution and configuration.",
    "E12": "Existing published rules are bound as research evidence. This comparison never "
    "injects an E.12 fallback or a Task-9.8.1 value into an active input stream.",
    "activation": "ISOLATED_OFFLINE_RESEARCH_ONLY",
    **dict.fromkeys(audit.GATES, False),
}
NAMES = {
    "baseline_binding.json",
    "reader_path_audit.json",
    "pit_contract.json",
    "acceptance_boundary_tests.json",
    "original_version_validation.json",
    "ocf_hard_filter_comparison.csv",
    "historical_pit_incidence.csv",
    "candidate_decision_diff.csv",
    "economic_impact_summary.json",
    "proposed_activation_plan.md",
    "final_report.md",
}


def encode(value):
    def scalar(item):
        if isinstance(item, (datetime, date)):
            return item.isoformat()
        if isinstance(item, Decimal):
            return str(item)
        raise TypeError(type(item).__name__)

    return (
        json.dumps(
            value, default=scalar, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2
        )
        + "\n"
    ).encode()


def csv_bytes(rows, columns):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow(
            {
                key: encode(value).decode().strip()
                if isinstance(value, (dict, list, tuple))
                else value
                for key, value in row.items()
            }
        )
    return stream.getvalue().encode()


def bound_inputs(artifacts):
    prior_sha, prior = audit.pinned_json(artifacts / PRIOR / "manifest.json", PRIOR_SHA)
    if prior["status"] != "COMPLETE_WITH_MATERIAL_FINDINGS":
        raise ValueError("TASK983_PRIOR_AUDIT_INCOMPLETE")
    for name in (
        "pit_compatibility.json",
        "champion_dependency_inventory.json",
        "regression_results.json",
    ):
        audit.pinned_json(artifacts / PRIOR / name, prior["artifacts"][name])
    pinned = {
        label: {"path": filename, "sha256": audit.sha(REPO / filename)}
        for label, filename in PATHS.items()
    }
    if any(item["sha256"] != prior["binding"]["files"][item["path"]] for item in pinned.values()):
        raise ValueError("TASK983_CHAMPION_BASELINE_CODE_DRIFT")
    e13_sha, e13 = audit.pinned_json(artifacts / audit.E13, audit.E13_SHA)
    if e13["status"] != "PARITY_VERIFIED" or e13["findings"] or e13["candidate_preview_only"]:
        raise ValueError("TASK983_E13_BASELINE_NOT_VERIFIED")
    approval = e13["bindings"]["e11_review_sha256"]
    audit.pinned_json(artifacts / "f01-accounting-e11-reviewed-20261122-195121.json", approval)
    audit.pinned_json(
        artifacts / "f01-e13-fallback-reviewed-20261122-211700.json", e13["approval_sha256"]
    )
    overlay_sha, overlay = audit.pinned_json(
        artifacts / audit.OVERLAY / "manifest.json", audit.OVERLAY_SHA
    )
    if overlay["binding"]["source_manifest_sha256"] != QUALITY_SHA or any(
        overlay[name] is not False for name in audit.GATES
    ):
        raise ValueError("TASK983_QUALITY_LINEAGE_CHANGED")
    quality_sha, quality_manifest = audit.pinned_json(
        artifacts / QUALITY / "manifest.json", QUALITY_SHA
    )
    if quality_manifest["files"][QUALITY_DB] != overlay["binding"]["source_database_sha256"]:
        raise ValueError("TASK983_QUALITY_DATABASE_BINDING_CHANGED")
    baseline = audit.historical_baseline()
    if audit.sha(PEERS) != PEER_SHA:
        raise ValueError("TASK983_ARCHIVED_PEER_PROVENANCE_CHANGED")
    quality = artifacts / QUALITY / QUALITY_DB
    return (
        {
            "task982_manifest_sha256": prior_sha,
            "frozen_paths": pinned,
            "E13_report_sha256": e13_sha,
            "E13_archived_boundary_probes": e13["acceptance_boundary_checks"],
            "E11_approval_sha256": approval,
            "E12_approval_sha256": e13["approval_sha256"],
            "task981_manifest_sha256": overlay_sha,
            "task98_manifest_sha256": quality_sha,
            "task98_database_sha256": quality_manifest["files"][QUALITY_DB],
            "historical_U0": baseline,
            "archived_peer_population_sha256": PEER_SHA,
            "database_file_states": {str(p): path_state(p) for p in (SNAPSHOT, quality)},
        },
        quality,
    )


def classify_pair(legacy, strict, timing=None, *, unresolved_scope=False):
    def economic(row):
        return tuple(
            row.get(k)
            for k in (
                "eligible",
                "rank",
                "quality",
                "valuation",
                "f_score",
                "ocf_positive",
                "reasons",
                "ttm_ocf",
            )
        )

    same = economic(legacy) == economic(strict)
    if timing is None:
        return "IDENTICAL" if same else "PIT_CORRECTION", False
    unresolved = any(
        key not in {"PIT_AVAILABLE", "NOT_YET_PUBLISHED"} for key in strict["fact_counts"]
    )
    timing_delta = economic(legacy) != economic(timing)
    if unresolved or unresolved_scope:
        return "NOT_EVALUABLE_EVIDENCE_GAP", timing_delta
    return ("IDENTICAL" if same else "PIT_CORRECTION"), timing_delta


def candidates(synthetic, historical):
    paired = {}
    for row in synthetic:
        key = row["scope"], row["reader"], row["case"], row["cutoff"]
        paired.setdefault(key, {})[row["mode"]] = row["candidates"]
    for session, value in historical.items():
        paired["HISTORICAL_SEVEN_ISSUER", "Database", "ARCHIVED_SESSION_CLOSE", session] = value
    comparisons = []
    for (scope, reader, case, cutoff), variants in paired.items():
        timing = {r["symbol"]: r for r in variants.get("timing_sensitivity", ())}
        unresolved = any(
            key not in {"PIT_AVAILABLE", "NOT_YET_PUBLISHED"}
            for r in variants["strict"]
            for key in r.get("fact_counts", {})
        ) or any(row.get("unresolved_peer_evidence") for row in variants["strict"])
        for legacy, strict in zip(variants["legacy"], variants["strict"], strict=True):
            if legacy["symbol"] != strict["symbol"]:
                raise ValueError("TASK983_COMPARISON_UNIVERSE_CHANGED")
            sensitivity = timing.get(legacy["symbol"])
            status, delta = classify_pair(legacy, strict, sensitivity, unresolved_scope=unresolved)
            comparisons.append(
                {
                    "scope": scope,
                    "reader": reader,
                    "case": case,
                    "decision": cutoff,
                    "symbol": legacy["symbol"],
                    "classification": status,
                    "timing_sensitivity_delta": delta,
                    "legacy_eligible": legacy["eligible"],
                    "strict_eligible": strict["eligible"],
                    "legacy_rank": legacy["rank"],
                    "strict_rank": strict["rank"],
                    "legacy_quality": legacy["quality"],
                    "strict_quality": strict["quality"],
                    "legacy_valuation": legacy["valuation"],
                    "strict_valuation": strict["valuation"],
                    "legacy": legacy,
                    "strict": strict,
                    "timing_sensitivity": sensitivity,
                }
            )
    return comparisons


def summarize(simulated, incidence, differences, real_scope):
    joined = [r for r in incidence if r["legacy_rows"]]
    exposure = [r for r in joined if r["acceptance"] and r["acceptance"] > r["close"]]
    rows = [r for r in differences if r["scope"] == "HISTORICAL_SEVEN_ISSUER"]
    return {
        "synthetic_backtests": simulated,
        "synthetic_identical_after_acceptance": (
            simulated["published_at_close"]["legacy"] == simulated["published_at_close"]["strict"]
        ),
        "real_scope": real_scope,
        "legacy_joined_filings": len(joined),
        "legacy_joined_filings_with_known_acceptance": sum(
            r["acceptance"] is not None for r in joined
        ),
        "filing_session_exposures": len(exposure),
        "distinct_exposed_issuer_sessions": len(
            {(r["cik"], r["first_filed_day_session"]) for r in exposure}
        ),
        "ocf_filing_session_exposures": sum(
            "operating_cash_flow" in r["metrics"] for r in exposure
        ),
        "known_exposures_with_exact_E11_rows": sum(
            bool(r["matched_E11_original_rows"]) for r in exposure
        ),
        "exposed_metric_filings": dict(
            Counter(metric for r in exposure for metric in r["metrics"])
        ),
        "historical_candidate_rows": len(rows),
        "historical_comparison_classes": dict(Counter(r["classification"] for r in rows)),
        "historical_timing_sensitivity_rows": sum(r["timing_sensitivity_delta"] for r in rows),
        "historical_timing_sensitivity_eligibility_changes": sum(
            r["timing_sensitivity"] is not None
            and r["legacy_eligible"] != r["timing_sensitivity"]["eligible"]
            for r in rows
        ),
        "historical_orders_replayed": 0,
        "new_complete_U0_replay": False,
    }


ACTIVATION = """# Separater Aktivierungsplan für Champion F

1. Für einen freizugebenden historischen Scope exakte Acceptance-, Fact-, Versions- und
   Security-Bindungen vorlegen. Unauflösbare Entscheidungstage ausweisen.
2. Einen eigenständig autorisierten Replay mit identischer Kalender-, Universums-, Preis-
   und Ausführungsbasis einfrieren. Die bisherige U0-Referenz beibehalten und Scores, Peers,
   Gates, Rang, Signale, Pending-Intents, Ausführungen und Equity paarweise vergleichen.
3. Zeitbedingte Änderungen, Evidenzlücken und unveränderte Entscheidungen wirtschaftlich
   bewerten. Die bestehende Missing-Factor-Policy gehört zu Task 9.8.4.
4. Vor einer Aktivierung die separaten STRICT-, CC-01-, Journal- und Shadow-Verträge am
   vorgesehenen Scope prüfen. Operations- und Trading-Freigaben bleiben eigenständig.
"""


def render(summary, status):
    event = summary["synthetic_backtests"]["close"]
    symbols = [
        " / ".join(p["symbol"] for p in event[mode]["positions"]) or "keine"
        for mode in ("legacy", "strict")
    ]
    return f"""# Champion F Point-in-Time Hardening · Task 9.8.3

**{status}**

Beide aktiven Reader begrenzen die Daten bisher per Filed-Tag. Die isolierte
Variante verwendet zusätzlich den tatsächlichen XNYS-Schluss, belegte SEC-Acceptance,
zugelassene Originale und gebundene Versionsintervalle. Die vorhandenen Champion-Formeln
und Handelsparameter bleiben die Vergleichsbasis. Task-9.8.1-Regeln werden nicht
als Champion-Eingang verwendet.

Im synthetischen Test erhält der Filed-Tag-Pfad den OCF vor Acceptance. Der
strikte Pfad hält ihn zurück. Mit den eingefrorenen Entry-, T+1-, Sizing- und
Exit-Regeln entstehen Positionen in {symbols[0]} bzw. {symbols[1]}.
Bei belegter Acceptance vor Handelsschluss stimmen Positionen, simulierte Trades und Equity
der Kontrollprobe exakt überein. Das ist eine synthetische Regression.

Der historische Ausschnitt verwendet sieben E.11-Emittenten aus dem gebundenen
U0-Snapshot und bestehende Originalevidenz. Pro Vergleichssession ergänzen
Archiv-Peers die feste Testgrundgesamtheit für alle Varianten.
{summary["legacy_joined_filings"]}
Filing-Zeilen haben passende Legacy-Facts, davon
{summary["legacy_joined_filings_with_known_acceptance"]} mit belegter Acceptance.
Bei {summary["filing_session_exposures"]} Filing-Zeilen lag Acceptance nach der
ersten vom Filed-Tag erreichbaren Handelssession. Bei
{summary["ocf_filing_session_exposures"]} davon waren OCF-Facts im Legacy-Bestand.
Die CSV nennt Kalender-Cutoffs, konkrete Accessions und exakte E.11-Treffer.

Der begrenzte Screener-Vergleich umfasst {summary["historical_candidate_rows"]}
Unternehmensentscheidungen. Die Timing-Sensitivität isoliert die Wirkung
des belegten Filing-Cutoffs auf die bestehenden Legacy-Facts. Sie ergab
{summary["historical_timing_sensitivity_rows"]} abweichende Entscheidungszeilen,
darunter {summary["historical_timing_sensitivity_eligibility_changes"]}
Eligibility-Wechsel. Fehlende exakte Originale bleiben im strikten Vergleich
sichtbar. Die Stichprobe enthält weder das volle U0-Peer-Universum noch
die vollständigen Portfoliozustände. Häufigkeiten aus dem Slice belegen
keine Fehlerquote für U0, historische Orders oder Renditeeffekte.

Die archivierte U0-Parität gilt für den ursprünglichen Doppelreplay.
Task 9.8.3 hat den gebundenen Datenbestand gelesen und keine vollständige
historische Simulation gestartet.
"""


def reports(binding, directory, quality, config, *, evaluate=real.evaluate):
    boundaries, versions = probes.boundary_probes(), probes.version_probes()
    synthetic, simulation = probes.synthetic(config, directory)
    if (
        simulation["close"]["legacy"] == simulation["close"]["strict"]
        or simulation["published_at_close"]["legacy"] != simulation["published_at_close"]["strict"]
    ):
        raise ValueError("TASK983_SYNTHETIC_CAUSAL_OR_PARITY_REGRESSION")
    source = binding["sources"]
    try:
        incidence, historical, scope = evaluate(
            SNAPSHOT,
            audit.REPLAY_SHA,
            quality,
            source["task98_database_sha256"],
            source["E11_approval_sha256"],
            config,
            peers=(PEERS, source["archived_peer_population_sha256"]),
        )
    except (OSError, sqlite3.Error) as exc:
        incidence, historical, scope = [], {}, {"evidence_gap": str(exc)}
    differences = candidates(synthetic, historical)
    summary = summarize(simulation, incidence, differences, scope)
    status = "COMPLETE_WITH_PIT_DIFFERENCES" if historical else "COMPLETE_WITH_EVIDENCE_GAPS"
    rows = []
    for entry in synthetic:
        selected = next(row for row in entry["candidates"] if row["symbol"] == "AAA")
        rows.append({**entry, "hard_filter_known_positive": selected["ocf_positive"]})
    for session, modes in historical.items():
        for mode, stocks in modes.items():
            rows.extend(
                {
                    "scope": "HISTORICAL_SEVEN_ISSUER",
                    "reader": "Database",
                    "case": "SESSION_CLOSE",
                    "mode": mode,
                    "cutoff": session,
                    "ocf": stock["ttm_ocf"],
                    "candidates": [stock],
                    "forward_qualification": None,
                    "hard_filter_known_positive": stock["ocf_positive"],
                }
                for stock in stocks
            )
    all_objects = {
        "baseline_binding.json": binding,
        "reader_path_audit.json": {
            "code": source["frozen_paths"],
            "historical": "HistoricalScreenSource -> Screener._prepare -> Database by ticker "
            "and filed date -> existing features and F entry",
            "forward": "LocalInputs by CIK and filed date (legacy or A-V1) -> existing "
            "Forward qualification and F entry. Probed synthetically.",
            "isolated": "ReaderOverlay gates original source rows at the input boundary only",
        },
        "pit_contract.json": CONTRACT_DATA,
        "acceptance_boundary_tests.json": {
            "synthetic": boundaries,
            "archived_E13": source["E13_archived_boundary_probes"],
        },
        "original_version_validation.json": {"synthetic": versions, "historical": scope},
        "economic_impact_summary.json": summary,
    }
    return status, {name: encode(obj) for name, obj in all_objects.items()} | {
        "ocf_hard_filter_comparison.csv": csv_bytes(rows, tuple(rows[0])),
        "historical_pit_incidence.csv": csv_bytes(
            incidence,
            tuple(incidence[0])
            if incidence
            else (
                "cik",
                "accession",
                "filed",
                "acceptance",
            ),
        ),
        "candidate_decision_diff.csv": csv_bytes(differences, tuple(differences[0])),
        "proposed_activation_plan.md": ACTIVATION.encode(),
        "final_report.md": render(summary, status).encode(),
    }


def existing(target, binding):
    if target.resolve() != target.absolute():
        raise ValueError("TASK983_REDIRECTED_OUTPUT")
    _, manifest = audit.pinned_json(target / "manifest.json")
    if (
        manifest["binding"] != binding
        or set(manifest["artifacts"]) != NAMES
        or any(manifest[key] is not False for key in audit.GATES)
        or any(
            (target / name).resolve() != (target / name).absolute()
            or audit.sha(target / name) != checksum
            for name, checksum in manifest["artifacts"].items()
        )
    ):
        raise ValueError("TASK983_EXISTING_OUTPUT_CHANGED")
    return manifest


def publish(root=OUTPUT, artifacts=audit.ARTIFACTS, *, evaluate=real.evaluate):
    sources, quality = bound_inputs(artifacts)
    config = load_strategy_config(audit.CONFIG)
    validate_champion_config(config)
    older_code = audit.binding_for({}, {})
    binding = {
        "contract": CONTRACT,
        "sources": sources,
        "runtime": older_code["runtime"],
        "checkout": older_code["checkout"],
        "input_code": older_code["files"],
        "comparison_code": {
            p.name: audit.sha(p)
            for p in (
                *Path(__file__).parent.glob("*task983*.py"),
                REPO / "tests/test_f01_task983.py",
                REPO / "scripts/f01_readiness_inventory.py",
                REPO / "scripts/f01_task971_coverage.py",
            )
        },
    }
    run_id = hashlib.sha256(encode(binding)).hexdigest()[:16]
    root = root.absolute()
    if root.resolve() != root:
        raise ValueError("TASK983_REDIRECTED_OUTPUT")
    root.mkdir(parents=True, exist_ok=True)
    target = root / run_id
    if target.exists():
        return target, existing(target, binding), True
    with TemporaryDirectory(prefix=".t-", dir=root) as work:
        temp = Path(work)
        status, files = reports(binding, temp, quality, config, evaluate=evaluate)
        stage = temp / "result"
        stage.mkdir()
        manifest = {
            "status": status,
            "binding": binding,
            "artifacts": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()},
            **dict.fromkeys(audit.GATES, False),
        }
        for name, content in files.items():
            (stage / name).write_bytes(content)
        (stage / "manifest.json").write_bytes(encode(manifest))
        try:
            stage.rename(target)
        except OSError:
            if not target.is_dir():
                raise
            return target, existing(target, binding), True
    return target, manifest, False


def main():
    if len(sys.argv) != 1:
        print("Usage: python -B scripts/run_f01_task983.py", file=sys.stderr)
        return 2
    sys.addaudithook(audit.offline_guard)
    try:
        target, manifest, reused = publish()
    except (OSError, KeyError, ValueError, sqlite3.Error, RuntimeError) as exc:
        print(encode({"status": "PARTIAL_BLOCKED", "reason": str(exc)}).decode(), end="")
        return 1
    print(
        encode({"status": manifest["status"], "directory": str(target), "reused": reused}).decode(),
        end="",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
