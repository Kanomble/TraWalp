"""Offline tests for Task 9.9 recovery using the existing SEC transport."""

import io
import json
import sys
import urllib.error
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import f01_task1002_ingestion as ingestion  # noqa: E402
import f01_task10021_recovery as recovery  # noqa: E402
from test_f01_task99 import (  # noqa: E402
    BASELINE,
    BASELINE_SHA,
    FixtureSec,
    Response,
    company,
    filing,
    prohibit,
    runner,
    snapshot,
    task9,
)


class FixtureOpener(FixtureSec):
    def __init__(self):
        super().__init__()
        self.failures = {}
        self.secondaries = {}
        self.wire = []

    @contextmanager
    def transport(self):
        yield task9.bulk.SecHttp(
            "Fixture Operator test@example.invalid", opener=self, pause=lambda _: None
        )

    def open(self, request, *, timeout):
        self.wire.append(request.full_url)
        name = request.full_url.rsplit("/", 1)[-1]
        result = self.failures.get(name)
        if isinstance(result, list):
            result = result.pop(0) if result else None
        if isinstance(result, BaseException):
            raise result
        if result:
            raise urllib.error.HTTPError(
                request.full_url, result, "test", {"Retry-After": "0"}, io.BytesIO()
            )
        if name == "index.json":
            path = request.full_url.split("www.sec.gov", 1)[1].rsplit("/", 1)[0]
            sequence = int(path[-6:])
            if sequence in self.secondaries:
                listing = [{"name": f"report{sequence}.htm"}, {"name": self.secondaries[sequence]}]
                return Response(json.dumps({"directory": {"name": path, "item": listing}}).encode())
        return super().open_url(request.full_url, request.method)


def paused_batch(tmp_path, *, failure=502, unknown=False):
    cik = "0000000002"
    local = snapshot(
        tmp_path,
        {cik: company(cik, "AAA", [filing(n, period=f"2022-{n:02}-01") for n in range(1, 10)])},
    )
    root = tmp_path / "output"
    sec = FixtureOpener()
    sec.failures = {
        "report2.htm": 404,
        "report3.htm": 410,
        "report9.htm": 504,
        "s4.xsd": 404,
        "s5_pre.xml": 404,
        "report6.htm": failure,
        "report7.htm": 503,
        "report8.htm": 504,
    }
    if unknown:
        # A local archived 404 with no reliable resource URL.
        original_open = sec.open

        def drop_url(request, *, timeout):
            if request.full_url.endswith("/report2.htm"):
                raise ValueError("SEC_HTTP_404")
            return original_open(request, timeout=timeout)

        sec.open = drop_url
    sec.secondaries = {4: "s4.xsd", 5: "s5_pre.xml"}
    result = runner.execute(
        root, local, BASELINE, BASELINE_SHA, factory=sec.transport, cache_roots=()
    )
    assert result["pause_reason"] == "THREE_CONSECUTIVE_SEC_SERVER_FAILURES"
    assert result["filing_checkpoint_counts"] == {
        "DEFERRED_SOURCE_UNAVAILABLE": 7,
        "ORIGINAL_VERIFIED": 1,
        "PENDING": 1,
    }
    sec.wire.clear()
    return root, local, result["plan_sha256"], sec


def recover(root, batch, sec, *, now=1000):
    return recovery.recover(
        root,
        BASELINE,
        BASELINE_SHA,
        batch,
        factory=sec.transport,
        cache_roots=(),
        clock=lambda: now,
    )


def test_read_only_404_diagnosis_reuses_saved_evidence(tmp_path):
    root, _, batch, sec = paused_batch(tmp_path)
    registry = root / runner.REGISTRY
    before = registry.read_bytes()
    output = recovery.diagnosis(root, BASELINE, BASELINE_SHA, batch[:16])
    assert output["counts"] == {"FILING_DOCUMENT": 1, "XBRL_SCHEMA": 1, "TAXONOMY_LINKBASE": 1}
    assert not output["registry_written"] and not output["network_requests"]
    assert sec.wire == [] and registry.read_bytes() == before


def test_old_404_without_url_and_foreign_resource_are_not_guessed(tmp_path):
    root, _, batch, _ = paused_batch(tmp_path, unknown=True)
    result = recovery.diagnosis(root, BASELINE, BASELINE_SHA, batch)
    assert result["counts"]["UNKNOWN_RESOURCE"] == 1
    row = {"cik": "0000000002", "accession": filing(1)["accessionNumber"]}
    url = f"{task9.filing.filing_base(row)}/index.json"
    assert recovery.resource(row, f"SEC_HTTP_404: {url}") == ("INDEX_JSON", "index.json")
    assert recovery.resource(row, "SEC_HTTP_404: https://other.example/index.json") == (
        "UNKNOWN_RESOURCE",
        None,
    )


@pytest.mark.parametrize("initial", [500, 502, 503, 504])
def test_explicit_recovery_cache_reuse_and_standard_arelleevidence_handoff(tmp_path, initial):
    root, local, batch, sec = paused_batch(tmp_path, failure=initial)
    directories = root / "originals" / "0000000002"
    prior = directories / filing(1)["accessionNumber"] / "report1.htm" / "source.json"
    receipt = prior.read_bytes()
    sec.failures = {"report6.htm": [502, None]}
    result = recover(root, batch[:16], sec)
    assert result["recovery_results"] == {"ORIGINAL_VERIFIED": 3}
    assert [url.rsplit("/", 1)[1] for url in sec.wire] == [
        "report6.htm",
        "report6.htm",
        "report7.htm",
        "report8.htm",
    ]
    first = result["attempt_history"][0]
    assert first["original_evidence"]["reason"].startswith(f"SEC_HTTP_{initial}: ")
    assert [event["http_code"] for event in first["http_events"]] == [502, 200]
    assert first["finished"].endswith("+00:00")
    assert prior.read_bytes() == receipt
    assert not (root / "batches" / batch[:16] / "manifest.json").exists()
    sec.wire.clear()
    assert recover(root, batch, sec)["attempt_history"] == result["attempt_history"]
    assert not sec.wire
    final = runner.execute(
        root, local, BASELINE, BASELINE_SHA, next_batch=True, factory=sec.transport, cache_roots=()
    )
    assert final["status"] == "COMPLETE_WITH_GAPS" and final["plan_sha256"] == batch
    assert final["filing_checkpoint_counts"] == {
        "DEFERRED_SOURCE_UNAVAILABLE": 4,
        "ORIGINAL_VERIFIED": 5,
    }
    source, jobs, manifest = ingestion.bound_batch(root, batch)
    assert source["plan_sha256"] == batch and manifest["status"] == "COMPLETE_WITH_GAPS"
    assert sum(job.original is not None for job in jobs) == 5
    with pytest.raises(ValueError, match="IMMUTABLE"):
        recover(root, batch, sec)


def test_404_410_and_local_review_are_never_retried(tmp_path):
    root, _, batch, sec = paused_batch(tmp_path)
    sec.failures = {"report6.htm": 404, "report7.htm": 410}
    bad = root / "originals" / "0000000002" / filing(8)["accessionNumber"] / "unexpected.xsd"
    bad.mkdir()
    result = recover(root, batch, sec)
    assert result["recovery_results"] == {
        "DEFERRED_SOURCE_UNAVAILABLE": 2,
        "DEFERRED_LOCAL_REVIEW": 1,
    }
    assert [url.rsplit("/", 1)[1] for url in sec.wire] == ["report6.htm", "report7.htm"]
    sec.wire.clear()
    assert recover(root, batch, sec, now=1900)["attempt_history"] == result["attempt_history"]
    assert not sec.wire


def test_persistent_budget_backoff_and_error_history(tmp_path):
    root, _, batch, sec = paused_batch(tmp_path)
    first = recover(root, batch, sec)
    assert first["pause_reason"] == "THREE_CONSECUTIVE_SEC_SERVER_FAILURES"
    assert len(sec.wire) == 9
    sec.wire.clear()
    waiting = recover(root, batch, sec, now=1059)
    assert waiting["recovery_results"] == {"RETRY_BACKOFF_PENDING": 3}
    assert not sec.wire
    second = recover(root, batch, sec, now=1060)
    assert len(sec.wire) == 9 and len(second["attempt_history"]) == 6
    assert {attempt["attempt"] for attempt in second["attempt_history"]} == {1, 2}
    assert {
        event["http_code"] for e in second["attempt_history"] for event in e["http_events"]
    } == {
        502,
        503,
        504,
    }
    sec.wire.clear()
    third = recover(root, batch, sec, now=2000)
    assert third["recovery_results"] == {"RETRY_BUDGET_EXHAUSTED": 3}
    assert third["attempt_history"] == second["attempt_history"] and not sec.wire


def test_interrupted_attempt_consumes_durable_budget(tmp_path):
    root, _, batch, sec = paused_batch(tmp_path)
    sec.failures["report6.htm"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        recover(root, batch, sec)
    del sec.failures["report6.htm"]
    sec.failures.clear()
    result = recover(root, batch, sec, now=1100)
    assert result["recovery_results"]["RETRY_BACKOFF_PENDING"] == 1
    interrupted = result["attempt_history"][0]
    assert interrupted["outcome"] == "INTERRUPTED"
    assert interrupted["http_events"][0]["outcome"] == "STARTED"
    continued = recover(root, batch, sec, now=1160)
    assert continued["attempt_history"][1]["attempt"] == 2
    assert continued["attempt_history"][1]["outcome"] == "ORIGINAL_VERIFIED"


@pytest.mark.parametrize("status", [401, 403, 429])
def test_access_failure_stops_recovery_and_does_not_retry_it(tmp_path, status):
    root, _, batch, sec = paused_batch(tmp_path)
    sec.failures["report6.htm"] = status
    result = recover(root, batch, sec)
    assert result["status"] == "PARTIAL_BLOCKED"
    assert len(sec.wire) == 1
    assert result["attempt_history"][0]["http_events"][0]["http_code"] == status
    with pytest.raises(ValueError, match="EXISTING_SEC_ACCESS_OR_RATE_BLOCKER"):
        recover(root, batch, sec, now=2000)
    assert len(sec.wire) == 1


def test_429_preserves_existing_persistent_limiter_state(tmp_path):
    root, _, batch, sec = paused_batch(tmp_path)
    state = tmp_path / "existing-rate-state.json"
    original_open = sec.open

    def rate_limited(request, *, timeout):
        if request.full_url.endswith("/report6.htm"):
            raise urllib.error.HTTPError(request.full_url, 429, "test", {}, io.BytesIO())
        return original_open(request, timeout=timeout)

    sec.open = rate_limited

    @contextmanager
    def paced():
        with sec.transport() as client:
            client.opener = task9.PersistedSecOpener(
                state, client.opener, clock=lambda: 1500, pause=lambda _: None
            )
            yield client

    result = recovery.recover(
        root, BASELINE, BASELINE_SHA, batch, factory=paced, cache_roots=(), clock=lambda: 1500
    )
    assert result["pause_reason"].startswith("SEC_HTTP_429:")
    assert result["attempt_history"][0]["http_events"][0]["http_code"] == 429
    assert task9.checked(state)[1]["blocked"] == "UNVERIFIED_RETRY_AFTER"


@pytest.mark.parametrize("name", [".acquisition.lock", ".ingestion.lock"])
def test_lock_conflict_prevents_diagnosis_and_recovery(tmp_path, name):
    root, _, batch, _ = paused_batch(tmp_path)
    with runner.stage_lock(root / name):
        with pytest.raises(ValueError, match="ACTIVE_PROCESS_OR_LOCK_UNAVAILABLE"):
            recovery.recover(root, BASELINE, BASELINE_SHA, batch, factory=prohibit)
        with pytest.raises(ValueError, match="ACTIVE_PROCESS_OR_LOCK_UNAVAILABLE"):
            recovery.diagnosis(root, BASELINE, BASELINE_SHA, batch)
