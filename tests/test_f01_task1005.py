"""Targeted offline fixtures for the capital structure and market pilot."""

import csv
import json
import subprocess
import sys
from contextlib import closing
from datetime import UTC, date, datetime, time
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "reports")]

import f01_task1005_provider as provider  # noqa: E402
import run_f01_task1005 as runner  # noqa: E402
import test_f01_task1003 as market_fixture  # noqa: E402
from test_f01_task1003 import END, ROSTER, START, build_pack  # noqa: E402
from test_f01_task1004 import filing, original_rows, read_facts, sealed_fixture  # noqa: E402

from trading_system.data.market_sessions import trading_sessions_between  # noqa: E402

pilot, sec = runner.pilot, runner.sec


def publish_fixture(folder, artifacts, members, **fields):
    folder.mkdir()
    for name, value in members.items():
        if name.endswith(".csv"):
            runner.csv_rows(folder / name, value)
        else:
            runner.write_json(folder / name, value)
    path = folder / artifacts
    runner.write_json(path, fields | {"files": {p.name: sec.sha(p) for p in folder.iterdir()}})
    return path


def build_audits(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    snapshot, _ = sealed_fixture(root)
    a = runner.shares_audit
    meta = filing()
    facts, documents = original_rows(meta)
    item = next(
        row
        for row in read_facts(meta, facts, documents)
        if row["category"] == "DEI_ENTITY_OUTSTANDING"
    )
    db_path = snapshot.with_name(a.inputs.expansion.DATABASE)
    with closing(a.inputs.expansion.open_work(root / "work.sqlite3")) as db:
        with db:
            db.execute(
                "INSERT INTO observation VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    meta["filing"],
                    item["id"],
                    item["metric"],
                    a.shares.rules.fingerprint(
                        [
                            item["taxonomy"],
                            item["tag"],
                            meta["cik"],
                            item["period_start"],
                            item["period_end"],
                            item["unit"],
                            item["context"].get("dimensions"),
                        ]
                    ),
                    item["accepted"],
                    item["value_key"],
                    "ACCOUNTING_REVIEW_REQUIRED",
                    1,
                    json.dumps(item | {"reason": "FIXTURE_REVIEW_REQUIRED"}),
                ),
            )
        a.shares.export.snapshot(db, db_path)
    doc = json.loads(snapshot.read_text())
    doc["files"][db_path.name] = sec.sha(db_path)
    runner.write_json(snapshot, doc)
    report = a.run(
        SimpleNamespace(
            manifest=snapshot,
            sha256=sec.sha(snapshot),
            class_evidence=None,
            class_sha256=None,
            market_audit=None,
            market_sha256=None,
            filing=[],
            snapshot_only=False,
        ),
        root=tmp_path / "shares",
    )
    shares_path = Path(report["directory"]) / "manifest.json"
    with shares_path.with_name("issuer_share_class_matrix.csv").open() as member:
        classification = next(csv.DictReader(member))
    symbol = classification["issuer"]
    census = tmp_path / "market_coverage.csv"
    runner.csv_rows(
        census,
        [
            {
                "symbol": symbol,
                "research_usable": "True",
                "source": "legacy",
                "provider": "unknown",
                "feed": "unknown",
                "adjustment": "unknown",
                "granularity": "1d",
                "session": "2021-02-02",
            }
        ],
    )
    market_path = publish_fixture(
        tmp_path / "market",
        "source_evidence_manifest.json",
        {
            "market_session_coverage.csv": [{"source": "legacy"}],
            "corporate_actions_review.csv": [{"symbol": "UNRELATED"}],
            "historical_security_epochs.csv": [{"symbol": symbol, "status": "UNRESOLVED"}],
        },
        contract=runner.market_audit.CONTRACT,
        status="MARKET_SECURITY_EVIDENCE_INCOMPLETE",
        binding={"inputs": {str(census): sec.sha(census)}},
        **sec.GATES,
    )
    return SimpleNamespace(
        shares_audit=shares_path,
        shares_sha256=sec.sha(shares_path),
        market_audit=market_path,
        market_sha256=sec.sha(market_path),
        market_pack=None,
        review=None,
        qualified_market=None,
        qualified_market_sha256=None,
        class_evidence=None,
        class_sha256=None,
        candidate=None,
        evaluate=False,
    ), snapshot


def test_plan_and_evaluate_reuse_sealed_inputs_without_qualifying_shares(tmp_path):
    args, snapshot = build_audits(tmp_path)
    source_directory = snapshot.parent
    before = {p.name: sec.sha(p) for p in source_directory.iterdir()}
    root = tmp_path / "out"
    first = runner.run(args, root=root)
    second = runner.run(args, root=root)
    assert first["directory"] == second["directory"] and second["reused"]
    plan_path = Path(first["directory"])
    choice = json.loads((plan_path / "pilot_candidate_selection.json").read_text())["selected"]
    assert choice["valuation"] == "2021-02-02"
    assert choice["expected_sessions_per_symbol"] == 331
    assert choice["technical_overlap"][choice["symbol"]] == {"legacy": 1, "sip": 0}
    request = json.loads((plan_path / "provider_request_plan.json").read_text())
    assert set(r["symbol"] for r in request["sections"]) == {"SPY", choice["symbol"]}
    assert len(request["sections"]) == 4
    assert request["status"] == "PLAN_ONLY_PENDING_EXPLICIT_AUTHORIZATION"
    args.evaluate = True
    evaluated = runner.run(args, root=root)
    output = Path(evaluated["directory"])
    assert evaluated["status"] == "COMPLETE_EVALUATION_WITH_EVIDENCE_GAPS"
    blockers = json.loads((output / "remaining_blockers.json").read_text())
    assert "NO_EXISTING_ADMITTED_PIT_SHARES_AT_DECISION" in blockers["blockers"]
    assert "ORIGINAL_PROVIDER_BARS_OR_RECEIPTS_MISSING" in blockers["blockers"]
    assert not (output / "proposed_accounting_rule.json").exists()
    assert all(blockers[k] is False for k in sec.GATES)
    assert {p.name: sec.sha(p) for p in source_directory.iterdir()} == before
    with (plan_path / "final_report.md").open("a", encoding="utf-8") as file:
        file.write("changed")
    args.evaluate = False
    with pytest.raises(ValueError, match="PUBLICATION_BINDING_CHANGED"):
        runner.run(args, root=root)


def test_input_hash_change_is_rejected(tmp_path):
    args, _ = build_audits(tmp_path)
    args.shares_sha256 = "f" * 64
    with pytest.raises(ValueError, match="HASH"):
        runner.run(args, root=tmp_path / "out")


@pytest.mark.parametrize("reviewed", [True, False])
def test_reuses_task1003_pack_and_checks_exact_scope(tmp_path, reviewed):
    request = {
        "bundle_prior_sessions": 2,
        "decision_bars_including_current": 2,
        "post_signal_execution_sessions": 3,
    }
    original = build_pack(tmp_path, request, reviewed=reviewed)
    pack = original.root / "evidence.json"
    digest = sec.sha(pack)
    review = original.root / "review.json" if reviewed else None
    review_sha = sec.sha(review) if reviewed else None
    candidate = {"symbol": "TEST", "cik": ROSTER["TEST"], "valuation": START, "execution_end": END}
    proof = pilot.reviewed_market(
        candidate, request, runner.market_sources.Evidence(), pack, digest, review, review_sha
    )
    assert bool(proof["contract"]) == reviewed
    if not reviewed:
        assert "INDEPENDENT_REVIEW_MISSING" in proof["blockers"]
    with pytest.raises(ValueError, match="EXACT_WINDOW"):
        pilot.reviewed_market(
            candidate | {"valuation": END},
            request,
            runner.market_sources.Evidence(),
            pack,
            digest,
            review,
            review_sha,
        )


def test_gap_requests_skip_locally_verified_sessions():
    candidate = {
        "symbol": "TEST",
        "warmup_start": date(2024, 1, 2),
        "execution_end": date(2024, 1, 10),
    }
    days = trading_sessions_between(candidate["warmup_start"], candidate["execution_end"])
    plan = pilot.provider_sections(candidate, {"SPY": set(days), "TEST": set(days[:2] + days[4:])})
    assert [(r["symbol"], r["start"], r["end"], r["sessions"]) for r in plan] == [
        ("TEST", days[2], days[3], 2),
    ]


def test_native_market_and_class_evidence_only_publish_an_inactive_rule(tmp_path, monkeypatch):
    args, snapshot = build_audits(tmp_path)
    req = {
        "bundle_prior_sessions": 2,
        "decision_bars_including_current": 2,
        "post_signal_execution_sessions": 3,
        "development_cutoff": sec.DEVELOPMENT_CUTOFF,
    }
    release = pilot.audit_manifest(
        args.shares_audit, args.shares_sha256, runner.shares_audit.CONTRACT
    )
    planned, _, _ = pilot.select_candidates(
        args.shares_audit,
        release,
        args.market_audit,
        pilot.audit_manifest(args.market_audit, args.market_sha256, runner.market_audit.CONTRACT),
        req,
    )
    (selected,) = planned
    monkeypatch.setattr(market_fixture, "START", selected["valuation"])
    monkeypatch.setattr(market_fixture, "END", selected["execution_end"])
    monkeypatch.setattr(runner.market_checks, "requirements", lambda _: req)

    def clear_split(identities, events, rows, doc):
        for event in events.values():
            event["events"] = []
            event["basis"]["split_events_reconciled"] = []
        for item in identities:
            item["epoch"]["effective_start"] = "2020-12-01"

    pack = build_pack(tmp_path, req, change=clear_split)
    proof = runner.market_checks.pilot(pack, ROSTER, req)
    assert not proof["blockers"]
    market_root = tmp_path / "market-approved"
    market_root.mkdir()
    runner.market_audit.write_bundle(market_root, pack, proof, ROSTER, req)
    runner.csv_rows(market_root / "corporate_actions_review.csv", [{"symbol": "TEST"}])
    args.qualified_market = market_root / "source_evidence_manifest.json"
    runner.write_json(
        args.qualified_market,
        {
            "contract": runner.market_audit.CONTRACT,
            "status": "MARKET_SECURITY_READY",
            "market_manifest": "market-bundle/manifest.json",
            "binding": {
                "inputs": {
                    str(pack.root / "corporate_actions.json"): sec.sha(
                        pack.root / "corporate_actions.json"
                    )
                }
            },
            "files": {
                p.relative_to(market_root).as_posix(): sec.sha(p)
                for p in market_root.rglob("*")
                if p.is_file()
            },
            **sec.GATES,
        },
    )
    args.qualified_market_sha256 = sec.sha(args.qualified_market)
    member = tmp_path / "independent-capital-evidence.json"
    runner.write_json(member, {"synthetic": True})
    args.class_evidence = tmp_path / "capital-review.json"
    runner.write_json(
        args.class_evidence,
        {
            "contract": runner.bindings.CLASS_CONTRACT,
            "fundamental_manifest_sha256": sec.sha(snapshot),
            "decision": "REVIEWED_RESEARCH_EVIDENCE",
            "prepared_by": "Author",
            "reviewed_by": "Reviewer",
            "reviewed_at": "2024-03-01T22:00:00Z",
            "files": {member.name: sec.sha(member)},
            "filings": [
                {
                    "filing": selected["filing"],
                    "cik": selected["cik"],
                    "observation_ids": [selected["observation_id"]],
                    "security_id": "FIGI:TEST0123",
                    "economic_common_class_count": 1,
                    "listed_and_unlisted_classes_reviewed": True,
                    "valid_from": "2020-12-01",
                    "valid_through": "2024-02-01",
                    "publicly_available_at": selected["acceptance"],
                    "capital_structure_source": member.name,
                    "price_basis_source": member.name,
                    "market_audit_sha256": args.qualified_market_sha256,
                    "shares_basis_date": "2024-02-01",
                }
            ],
        },
    )
    args.class_sha256 = sec.sha(args.class_evidence)
    args.evaluate = True
    result = runner.run(args, root=tmp_path / "out")
    output = Path(result["directory"])
    proposal = json.loads((output / "proposed_accounting_rule.json").read_text())
    assert proposal["additional_qualified_observations"] == 0
    assert proposal["requires_separate_accounting_approval"]
    assert json.loads((output / "remaining_blockers.json").read_text())["blockers"] == [
        pilot.ADMISSION_BLOCKER
    ]


def authorization(tmp_path):
    plan = tmp_path / "plan.json"
    auth = tmp_path / "auth.json"
    start, end = "2024-01-08", "2024-01-09"
    runner.write_json(
        plan,
        {
            "contract": runner.PLAN,
            "status": "PLAN_ONLY_PENDING_EXPLICIT_AUTHORIZATION",
            "symbol": "TEST",
            "benchmark": "SPY",
            "warmup_start": start,
            "execution_end": end,
            "eligibility_probe": {"symbol": "SPY", "session": start},
            **sec.GATES,
            "sections": [
                {
                    "symbol": symbol,
                    "start": start,
                    "end": end,
                    "asof": end,
                    "sessions": 2,
                    "request_variant": provider.VARIANT,
                }
                for symbol in ("SPY", "TEST")
            ],
        },
    )
    doc = tmp_path / "evidence.json"
    runner.write_json(doc, {"test": True})
    runner.write_json(
        auth,
        {
            "contract": provider.AUTHORIZATION,
            "decision": "AUTHORIZED_BOUNDED_ALPACA_PILOT",
            "plan_sha256": sec.sha(plan),
            "authorized_by": "Test",
            "authorized_at": "2024-02-01T22:00:00Z",
            "adjustment_basis_date": end,
            "security_ids": {"SPY": "FIGI:BENCHMARK", "TEST": "FIGI:COMMON"},
            "evidence": {
                key: {"file": doc.name, "sha256": sec.sha(doc)}
                for key in (
                    "historical_sip_entitlement",
                    "archival_rights",
                    "security_identity_and_price_basis",
                )
            },
        },
    )
    return SimpleNamespace(
        request_plan=plan,
        request_plan_sha256=sec.sha(plan),
        authorization=auth,
        authorization_sha256=sec.sha(auth),
    )


def fake_page(query):
    days = trading_sessions_between(
        *(sec.stamp(query[k]).astimezone(provider.transport.NY).date() for k in ("start", "end"))
    )
    return json.dumps(
        {
            "bars": {
                query["symbols"]: [
                    {
                        "t": datetime.combine(d, time.min, provider.transport.NY)
                        .astimezone(UTC)
                        .isoformat(),
                        "o": 2,
                        "h": 3,
                        "l": 1,
                        "c": 2,
                        "v": 100,
                    }
                    for d in days
                ]
            },
            "next_page_token": None,
        }
    ).encode()


def test_authorized_worker_resumes_after_interrupt(tmp_path):
    args = authorization(tmp_path)
    root = tmp_path / "out"
    symbols = []

    def interrupt(query):
        symbols.append(query["symbols"])
        if len(symbols) == 2:
            raise OSError("interrupted")
        return fake_page(query)

    with pytest.raises(OSError, match="interrupted"):
        provider.acquire(args, root, fetch=interrupt)
    assert symbols == ["SPY", "SPY"]
    symbols.clear()

    def fetch(query):
        symbols.append(query["symbols"])
        return fake_page(query)

    result = provider.acquire(args, root, fetch=fetch)
    assert symbols == ["SPY", "TEST"]
    assert result["status"] == "ACQUIRED_PENDING_INDEPENDENT_REVIEW"
    assert all(result[k] is False for k in sec.GATES)
    again = provider.acquire(args, root, fetch=lambda _: pytest.fail("repeat request"))
    assert again == result
    path = Path(result["directory"]) / "window-00-page-00" / "receipt.json"
    receipt = json.loads(path.read_text())
    assert receipt["security_ids"] == {"SPY": "FIGI:BENCHMARK"}
    assert receipt["sha256"] == sec.sha(path.with_name("raw.json"))


@pytest.mark.parametrize("access_error", [True, False])
def test_entitlement_probe_stops_before_equities(tmp_path, access_error):
    args = authorization(tmp_path)
    captured = []

    def denied(query):
        captured.append(query["symbols"])
        if access_error:
            raise ValueError("ALPACA_HTTP_403")
        return b'{"bars":{},"next_page_token":null}'

    with pytest.raises(ValueError, match="HTTP_403|ENTITLEMENT_NOT_DEMONSTRATED"):
        provider.acquire(args, tmp_path / "out", fetch=denied)
    assert captured == ["SPY"]


def test_authorization_hash_and_output_guard(tmp_path):
    args = authorization(tmp_path)
    args.authorization_sha256 = "b" * 64
    with pytest.raises(ValueError, match="HASH"):
        provider.acquire(
            args, tmp_path / "out", fetch=lambda _: pytest.fail("unauthorized transport")
        )
    with pytest.raises(ValueError, match="OUTPUT_ROOT"):
        runner.require_output(tmp_path / runner.bindings.TASK99_ROOT)
    assert not (tmp_path / "out").exists()


def test_offline_cli_guard_precedes_work():
    code = (
        "import sys, socket; from pathlib import Path; "
        "sys.path.insert(0, str(Path.cwd() / 'scripts')); import run_f01_task1005 as p; "
        "p.run = lambda args: socket.socket(); "
        "sys.exit(p.main(['--plan', '--shares-audit', 'a', '--shares-sha256', 'x', "
        "'--market-audit', 'b', '--market-sha256', 'y']))"
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", code],
        cwd=REPO,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 3 and "OFFLINE: socket.__new__" in result.stdout
