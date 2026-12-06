"""Task 9.9 acquisition, planning, and checkpoints against local fixtures."""

import io
import json
import sys
import urllib.error
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_task99 as runner  # noqa: E402

task9 = runner.task9
planning = runner.planning
BASELINE = {"0000000001": "OLD"}
BASELINE_SHA = "1" * 64


def filing(sequence, *, form="10-K", period="2022-12-31", acceptance="2023-02-01T22:00:00Z"):
    return {
        "accessionNumber": f"0000000002-23-{sequence:06}",
        "filingDate": "2023-02-01",
        "acceptanceDateTime": acceptance,
        "form": form,
        "reportDate": period,
        "primaryDocument": f"report{sequence}.htm",
    }


def columns(rows):
    return {key: [row[key] for row in rows] for key in rows[0]} if rows else {}


def company(cik, label, rows, *, exchange="Nasdaq", refs=None):
    return {
        "cik": cik,
        "name": label + " Issuer",
        "tickers": [label, label + ".A"],
        "exchanges": [exchange, exchange],
        "filings": {"recent": columns(rows), "files": refs or []},
    }


def snapshot(path, issuers, history=None):
    folder = path / "local-generation"
    folder.mkdir()
    zip_path = folder / "submissions.zip"
    with ZipFile(zip_path, "w") as archive:
        for cik, item in issuers.items():
            archive.writestr(f"CIK{cik}.json", json.dumps(item))
        for member, item in (history or {}).items():
            archive.writestr(member, json.dumps(item))
    result = folder / task9.bulk.MANIFEST_NAME
    result.write_bytes(
        task9.d6.json_bytes(
            {
                "contract": task9.bulk.MANIFEST_CONTRACT,
                "generation": folder.name,
                "trading_universe_qualified": False,
                "archives": {
                    "submissions": {
                        "url": task9.bulk.URLS["submissions"],
                        "local_path": str(zip_path),
                        "bytes": zip_path.stat().st_size,
                        "sha256": task9.sha(zip_path.read_bytes()),
                        "retrieval_ended_at_utc": "2024-01-03T22:00:00Z",
                        "integrity": {"status": "VERIFIED", "excluded_members": []},
                    }
                },
            }
        )
    )
    return result


@pytest.fixture
def local_source(tmp_path):
    first, second = "0000000002", "0000000005"
    older = f"CIK{first}-submissions-001.json"
    records = {
        second: company(second, "LAST", [filing(6)]),
        "0000000004": company("0000000004", "CONFLICT", [filing(6), filing(7)]),
        "0000000003": company("0000000003", "OTCONLY", [filing(4)], exchange="OTC"),
        first: company(
            first,
            "AAA",
            [
                filing(2, period="2021-12-31"),
                filing(3, form="10-K/A"),
                filing(4, form="10-Q", acceptance=None),
            ],
            refs=[{"name": older}],
        ),
        "0000000001": company("0000000001", "OLD.A", [filing(1)]),
    }
    return snapshot(tmp_path, records, {older: columns([filing(1)])})


class Response(io.BytesIO):
    status = 200

    def __init__(self, content):
        super().__init__(content)
        self.headers = {"Content-Length": str(len(content))}


class FixtureSec:
    def __init__(self):
        self.calls = []
        self.fail_once = None

    @contextmanager
    def transport(self):
        yield self

    def open_url(self, url, method, **headers):
        assert method == "GET"
        self.calls.append(url)
        path, name = urlsplit(url).path.rsplit("/", 1)
        if name == self.fail_once:
            self.fail_once = None
            raise RuntimeError("INTERRUPTED_BETWEEN_ORIGINAL_FILES")
        if name == "index.json":
            sequence = int(path[-6:])
            return Response(
                json.dumps(
                    {
                        "directory": {
                            "name": path,
                            "item": [
                                {"name": f"report{sequence}.htm"},
                            ],
                        }
                    }
                ).encode()
            )
        return Response(b"<html>fixture original</html>")


def prohibit(*args, **kwargs):
    pytest.fail("No archive planning or SEC transport was expected on the resume")


def test_dry_run_uses_snapshot_bound_selection_and_no_writes(tmp_path, local_source):
    root = tmp_path / "output"
    result = runner.dry_run(root, local_source, BASELINE, BASELINE_SHA)
    repeat = runner.dry_run(root, local_source, BASELINE, BASELINE_SHA)
    assert result == repeat
    assert [i["cik"] for i in result["issuers"]] == ["0000000002", "0000000005"]
    assert result["original_filing_targets"] == 3
    assert result["metadata_review_cases"] == 2
    assert result["source"]["filed_through"] == "2024-01-03"
    assert result["network_requests"] == 0
    assert not root.exists()
    assert any(i["cik"] == "0000000004" for i in result["diagnostics"]["listed_candidates_skipped"])
    assert all(result[key] is False for key in runner.GATES)


def test_partial_originals_and_registry_fast_resume(tmp_path, local_source, monkeypatch):
    root = tmp_path / "output"
    sec = FixtureSec()
    sec.fail_once = "report2.htm"
    paused = runner.execute(
        root,
        local_source,
        BASELINE,
        BASELINE_SHA,
        factory=sec.transport,
        cache_roots=(),
    )
    assert paused["status"] == "PARTIAL_BLOCKED"
    assert paused["filing_checkpoint_counts"] == {"ORIGINAL_VERIFIED": 1, "PENDING": 2}
    assert len(sec.calls) == 4
    monkeypatch.setattr(planning, "build_plan", prohibit)
    completed = runner.execute(
        root,
        local_source.with_name("absent.json"),
        BASELINE,
        BASELINE_SHA,
        next_batch=True,
        factory=sec.transport,
        cache_roots=(),
    )
    assert completed["plan_sha256"] == paused["plan_sha256"]
    assert completed["status"] == "COMPLETE_WITH_GAPS"
    assert completed["filing_checkpoint_counts"] == {"ORIGINAL_VERIFIED": 3}
    assert {
        row["label"]: (row["status"], row["verified_filings"])
        for row in completed["company_registry"]
    } == {"AAA": ("COMPLETE_WITH_GAPS", 2), "LAST": ("COMPLETE", 1)}
    assert [url.rsplit("/", 1)[-1] for url in sec.calls[4:]] == [
        "report2.htm",
        "index.json",
        "report6.htm",
    ]
    reused = runner.execute(root, local_source, BASELINE, BASELINE_SHA, factory=prohibit)
    assert reused == completed | {"resumed_completed": True}
    dry = runner.dry_run(root, local_source, BASELINE, BASELINE_SHA)
    assert dry["action"] == "REUSE_CHECKPOINT"
    assert dry["plan_sha256"] == paused["plan_sha256"]
    export = Path(completed["directory"]) / "filing_results.json"
    receipts = task9.checked(export, completed["files"][export.name])[1]
    assert len(receipts) == 3 and all(i["evidence"]["documents"] for i in receipts)
    role_path = export.with_name("filing_document_roles.json")
    roles = task9.checked(role_path, completed["files"][role_path.name])[1]
    assert len(roles) == 3
    for row in receipts:
        documents = roles[f"{row['cik']}/{row['accession']}"]
        assert [doc["role"] for doc in documents] == ["SEC_DIRECTORY_INDEX", "SEC_PRIMARY_DOCUMENT"]
        assert [doc["sha256"] for doc in documents] == [
            doc["sha256"] for doc in row["evidence"]["documents"]
        ]


def test_completed_registry_excludes_prior_batches_from_next_cohort(
    tmp_path,
    local_source,
    monkeypatch,
):
    actual_plan = planning.build_plan
    monkeypatch.setattr(planning, "build_plan", lambda *args: actual_plan(*args, limit=1))
    root = tmp_path / "output"
    sec = FixtureSec()
    first = runner.execute(root, local_source, BASELINE, BASELINE_SHA, factory=sec.transport)
    following = runner.dry_run(root, local_source, BASELINE, BASELINE_SHA, next_batch=True)
    assert [i["cik"] for i in first["issuers"]] == ["0000000002"]
    assert [i["cik"] for i in following["issuers"]] == ["0000000005"]
    second = runner.execute(
        root,
        local_source,
        BASELINE,
        BASELINE_SHA,
        next_batch=True,
        factory=sec.transport,
    )
    assert following["plan_sha256"] == second["plan_sha256"] != first["plan_sha256"]
    remaining = runner.execute(
        root,
        local_source,
        BASELINE,
        BASELINE_SHA,
        next_batch=True,
        factory=prohibit,
    )
    assert remaining["status"] == "NO_ELIGIBLE_ISSUERS"


def test_reuses_prior_original_receipts_and_withholds_corrupt_existing_bytes(
    tmp_path, local_source
):
    plan = planning.build_plan(local_source, set(BASELINE), BASELINE_SHA)
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    new.mkdir()
    sec = FixtureSec()
    row = plan["issuers"][0]["filings"][0]
    evidence = runner.download_sec_filing(sec, old, row)
    dirs = (old / row["cik"],)
    status, original = runner.acquire(row, None, new, dirs)
    assert status == "REUSED_LOCAL_SOURCE_RECEIPTS"
    assert original == evidence
    path = Path(evidence["directory"]) / row["primary"] / "content"
    path.write_bytes(b"corrupted")
    status, _ = runner.acquire(row, None, new, dirs)
    assert status == "DEFERRED_LOCAL_REVIEW"
    assert not list(new.iterdir())
    assert path.read_bytes() == b"corrupted"


def test_checks_entire_archive_hash_before_new_selection(tmp_path, local_source):
    source = local_source.with_name("submissions.zip")
    with source.open("r+b") as output:
        output.write(b"BAD")
    with pytest.raises(ValueError, match="SUBMISSIONS_ARCHIVE_HASH_MISMATCH"):
        runner.dry_run(tmp_path / "output", local_source, BASELINE, BASELINE_SHA)


def test_production_client_uses_shared_persistent_limiter(tmp_path, monkeypatch):
    monkeypatch.setattr(task9, "ARTIFACTS", tmp_path)
    clock = [100.0]
    attempts = []
    opener = task9.PersistedSecOpener

    def pause(seconds):
        clock[0] += seconds

    class Transport:
        def open(self, request, *, timeout):
            attempts.append(clock[0])
            if len(attempts) == 1:
                raise urllib.error.HTTPError(
                    request.full_url, 503, "fixture", {"Retry-After": "3"}, io.BytesIO()
                )
            return Response(b"ready")

    transport = Transport()
    http = task9.bulk.SecHttp
    monkeypatch.setattr(
        task9.bulk,
        "SecHttp",
        lambda agent: http(
            agent,
            opener=transport,
            clock=lambda: clock[0],
            pause=pause,
        ),
    )
    monkeypatch.setattr(
        task9,
        "PersistedSecOpener",
        lambda state, wrapped: opener(
            state,
            wrapped,
            clock=lambda: clock[0],
            pause=pause,
        ),
    )
    monkeypatch.setattr(
        runner,
        "load_settings",
        lambda: type(
            "Settings",
            (),
            {
                "require_sec_user_agent": lambda self: "Fixture fixture@example.com",
            },
        )(),
    )
    url = "https://www.sec.gov/Archives/edgar/data/2/index.json"
    with runner.live_sec() as client:
        assert client.open_url(url, "GET").read() == b"ready"
    state = task9.checked(tmp_path / "task9-sec-rate-state.json")[1]
    assert state == {"until": 104.0, "blocked": None}
    with runner.live_sec() as client:
        assert client.open_url(url, "GET").read() == b"ready"
    assert attempts == [100.0, 103.0, 104.0]
