"""Read-only, hash-bound sources for the historical market and security audit."""

import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

import f01_task100_sources as task100

from trading_system.data.canonical_paths import pinned_files
from trading_system.data.market_sessions import regular_session_bounds
from trading_system.research.sec_champion_inputs import NY

SIP = ("alpaca", "sip", "all", "1d")
SEC_PREFLIGHT = "f01-task100-champion-sec-rebaseline-v1/09519799d8eb01c3a062"
SEC_PREFLIGHT_SHA = "fa098609b87f186c07d368d519a24502921d0bad778281f2bc26355b0d2b297c"
SIP_AUDIT = "f01-alpaca-sip-coverage-2016-2026-v1"
SECURITY_SHA = "233b411772f05d039bb91eb197a3a248cacfe3970ff4136647c593d20cf93c38"
COVERAGE_SHA = "fabacd55629b72e552dc5778c45a788a771d4376b282c8270469e7244973a445"
FORBIDDEN = {"f01-task99-sec-expansion-v1", "f01-task1001-fundamental-expansion-v1"}
PACK = "F01_TASK1003_MARKET_EVIDENCE_V1"
REVIEW = "F01_TASK1003_INDEPENDENT_REVIEW_V1"


def safe_input(path):
    path = path.absolute()
    task100.require(
        not path.anchor.startswith("\\\\")
        and not FORBIDDEN.intersection(part.lower() for part in path.parts)
        and not FORBIDDEN.intersection(part.lower() for part in path.resolve().parts),
        "TASK1003_ACTIVE_INGESTION_PATH_EXCLUDED",
    )
    task100.file_state(path)
    return path


class Evidence:
    def __init__(self):
        self.files = {}

    def json(self, path, sha):
        task100.require(bool(sha and task100.HEX.fullmatch(sha)), "TASK1003_PIN_REQUIRED")
        path = safe_input(path)
        actual, record = task100.pinned_json(path, sha)
        self.files[str(path)] = actual
        return record

    def records(self, path, sha):
        path = safe_input(path)
        with pinned_files({"csv": path}) as streams:
            stream = streams["csv"]
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
            task100.require(sha == actual, f"TASK1003_INPUT_HASH_MISMATCH: {path.name}")
            self.files[str(path)] = actual
            stream.seek(0)
            wrapper = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
            try:
                yield from csv.DictReader(wrapper)
            finally:
                wrapper.detach()

    def check_files(self, root, files):
        for name, sha in files.items():
            task100.require(
                Path(name).name == name and task100.HEX.fullmatch(sha),
                "TASK1003_UNSAFE_EVIDENCE_MEMBER",
            )
            path = safe_input(root / name)
            task100.require(task100.sha(path) == sha, f"TASK1003_INPUT_HASH_MISMATCH: {name}")
            self.files[str(path)] = sha


def historical(evidence, artifacts):
    """Reuse the completed audit census, without opening either a market or SEC work database."""
    root = artifacts / task100.READINESS
    ready = evidence.json(root / "manifest.json", task100.READINESS_SHA)
    bound = ready["outputs"]
    summary = evidence.json(root / "inventory_summary.json", bound["inventory_summary.json"])
    points = list(evidence.records(root / "security_coverage.csv", bound["security_coverage.csv"]))
    names, series, metrics = {}, defaultdict(set), defaultdict(Counter)
    for row in evidence.records(root / "market_coverage.csv", bound["market_coverage.csv"]):
        symbol = row["symbol"]
        if row["cik"]:
            names[symbol] = row["cik"]
        key = (
            symbol,
            row["source"],
            *(row[k] for k in ("provider", "feed", "adjustment", "granularity")),
        )
        stats = metrics[key]
        stats["reference_sessions"] += 1
        stats["observed_sessions"] += row["raw_available"] == "True"
        stats["invalid_or_duplicate_rows"] += int(row["invalid_or_duplicate_rows"] or 0)
        if row["research_usable"] == "True":
            series[key].add(date.fromisoformat(row["session"]))
        stats["previously_pit_qualified_sessions"] += row["historical_pit_qualified"] == "True"
    sip_path = artifacts / SIP_AUDIT / f"{SIP_AUDIT}_security_blockers.json"
    events = evidence.json(sip_path, SECURITY_SHA)
    samples = list(evidence.records(sip_path.with_name(f"{SIP_AUDIT}_coverage.csv"), COVERAGE_SHA))
    return names, series, metrics, points, events, summary, samples


def fundamental_summary(evidence, artifacts, path=None, sha=None):
    path = path or artifacts / SEC_PREFLIGHT / "baseline_manifest.json"
    bound = evidence.json(path, sha or SEC_PREFLIGHT_SHA)
    task100.require(
        bound["binding"]["contract"] == "F_CHAMPION_SEC_REBASELINE_V1"
        and bound["binding"]["phase"] == "PREFLIGHT",
        "TASK1003_INDEPENDENT_FUNDAMENTAL_PREFLIGHT_REQUIRED",
    )
    modes = defaultdict(Counter)
    by_issuer = defaultdict(Counter)
    companies = {}
    for row in evidence.records(
        path.with_name("fundamental_coverage.csv"), bound["artifacts"]["fundamental_coverage.csv"]
    ):
        companies[row["cik"]] = row.get("label") or row["cik"]
        if row["metric"] == "shares_outstanding":
            by_issuer[row["quality"], row["cik"]]["shares_original_intervals"] = int(
                row["original_interval_observations"]
            )
    for row in evidence.records(
        path.with_name("feature_availability.csv"), bound["artifacts"]["feature_availability.csv"]
    ):
        if row["cik"] not in companies:
            continue
        counts = modes[row["quality"]]
        counts["sampled_decision_rows"] += 1
        if row.get("scope") == "FIXED_YEAR_END_FUNDAMENTAL_ONLY":
            counts["dated_shares_available"] += bool(row.get("issuer_shares"))
            counts["ocf_ttm_available"] += bool(row.get("ocf_ttm"))
        elif row.get("required_inputs_available"):
            counts["preflight_joint_ready_rows"] += row["required_inputs_available"] == "True"
    return {
        "scope": "BOUND_TASK100_PREFLIGHT_ONLY",
        "issuer_roster": companies,
        "modes": {mode: dict(values) for mode, values in sorted(modes.items())},
        "issuer_shares": [
            {"mode": mode, "cik": cik, **counts}
            for (mode, cik), counts in sorted(by_issuer.items())
        ],
        "blockers": (
            ["NO_APPROVED_ISSUER_SHARES_FOR_MARKET_CAP"]
            if by_issuer and not any(c["shares_original_intervals"] for c in by_issuer.values())
            else ["ISSUER_SHARES_COVERAGE_UNVERIFIED"]
            if not by_issuer
            else []
        )
        + ["JOINT_CHAMPION_PREFLIGHT_REQUIRED_FOR_SELECTED_MARKET_WINDOW"],
        "quality_valuation": "USE_TASK100_JOINT_PREFLIGHT_FOR_EXACT_DECISION_SESSIONS",
    }


class Pack:
    """An input-only collection of bars, source receipts and a separate review."""

    def __init__(self, evidence, path, sha, review_path=None, review_sha=None):
        self.root = safe_input(path).parent
        manifest = evidence.json(path, sha)
        self.manifest = manifest
        task100.require(manifest["contract"] == PACK, "TASK1003_EVIDENCE_CONTRACT")
        self.files = manifest["files"]
        evidence.check_files(self.root, self.files)
        self.evidence = evidence
        self.references = manifest["references"]
        task100.require(
            all(item["file"] in self.files for item in self.references.values()),
            "TASK1003_REFERENCE_FILE_UNBOUND",
        )
        self.review_reference = self.reviewed_at = None
        if review_path:
            record = evidence.json(review_path, review_sha)
            self.reviewed_at = task100.stamp(record["reviewed_at"])
            task100.require(
                record["contract"] == REVIEW
                and record["evidence_sha256"] == sha
                and record["decision"] == "APPROVED_RESEARCH_ONLY"
                and record["reviewer"].strip()
                and record["reviewer"].strip().casefold()
                != manifest["prepared_by"].strip().casefold()
                and record["independent_review_reference"].strip()
                and all(
                    task100.stamp(item["published_at"]) <= self.reviewed_at
                    for item in self.references.values()
                    if item["kind"] != "BAR_PAGE"
                ),
                "TASK1003_INDEPENDENT_REVIEW_UNBOUND",
            )
            self.review_reference = (
                f"{review_path.absolute()}#sha256={review_sha} "
                f"({record['independent_review_reference']})"
            )

    def json(self, name):
        return self.evidence.json(self.root / name, self.files[name])

    def covers(self, references, kind):
        try:
            return (
                isinstance(references, list)
                and bool(references)
                and all(
                    self.references.get(ref, {}).get("kind") == kind
                    and task100.stamp(self.references[ref]["published_at"]) is not None
                    for ref in references
                )
            )
        except (KeyError, TypeError, ValueError):
            return False

    def reference_uri(self, ref):
        member = self.references[ref]["file"]
        return f"{self.root / member}#sha256={self.files[member]}"

    def raw_pages(self):
        pages = {}
        chains = defaultdict(dict)
        for ref, row in self.references.items():
            if row["kind"] != "BAR_PAGE":
                continue
            receipt = self.json(row["receipt"])
            query = receipt["query"]
            if (
                receipt["endpoint"] != "https://data.alpaca.markets/v2/stocks/bars"
                or receipt["sha256"] != self.files[row["file"]]
                or (query.get("feed"), query.get("adjustment"), query.get("timeframe"))
                != ("sip", "all", "1Day")
            ):
                continue
            at = task100.stamp(receipt["retrieved_utc"])
            if self.reviewed_at is not None and at > self.reviewed_at:
                continue
            # Decimal preserves the exact comparison between the archived response and CSV.
            raw_path = safe_input(self.root / row["file"])
            with pinned_files({"page": raw_path}) as streams:
                raw = streams["page"].read()
            task100.require(
                hashlib.sha256(raw).hexdigest() == receipt["sha256"],
                "TASK1003_ALPACA_PAGE_HASH_MISMATCH",
            )
            payload = json.loads(raw, parse_float=Decimal)
            symbols = set(query["symbols"].split(","))
            rows = payload.get("bars") or {}
            task100.require(set(rows) <= symbols, "TASK1003_ALPACA_PAGE_SYMBOL_MISMATCH")
            start, end = (task100.stamp(query[k]) for k in ("start", "end"))
            asof = date.fromisoformat(query["asof"]) if query.get("asof") else None
            basis = receipt.get("adjustment_basis_date")
            group = json.dumps(
                {k: v for k, v in query.items() if k != "page_token"}, sort_keys=True
            )
            cursor, following = query.get("page_token"), payload.get("next_page_token")
            chain = chains[group]
            task100.require(cursor not in chain, "TASK1003_DUPLICATE_PAGE_CURSOR")
            chain[cursor] = following, ref
            for symbol, values in rows.items():
                for value in values:
                    timestamp = task100.stamp(value["t"])
                    session = timestamp.astimezone(NY).date()
                    try:
                        completed = regular_session_bounds(session)[1]
                    except ValueError:
                        continue
                    if start <= timestamp <= end and at >= completed and asof and basis:
                        key = ref, symbol, timestamp
                        task100.require(key not in pages, "TASK1003_DUPLICATE_ORIGINAL_BAR")
                        pages[key] = (
                            tuple(Decimal(str(value[k])) for k in ("o", "h", "l", "c", "v")),
                            receipt.get("security_ids", {}).get(symbol),
                            asof,
                            basis,
                        )
        complete = set()
        for chain in chains.values():
            cursor, visited, refs = None, set(), set()
            while cursor in chain and cursor not in visited:
                visited.add(cursor)
                cursor, ref = chain[cursor]
                refs.add(ref)
                if cursor is None:
                    if len(visited) == len(chain):
                        complete.update(refs)
                    break
        return {key: value for key, value in pages.items() if key[0] in complete}
