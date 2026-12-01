"""Bound taxonomy and SEC source recovery for Task 9.7.1."""

import shutil
import urllib.error
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import f01_task96_taxonomy as tax
from f01_task96_contract import key, publish, require, task9
from f01_task96_evidence import checked_original
from f01_task96_network import replace_checkpoint, verify_sec_listing
from run_f01_task962 import bind_release_archive, check_namespace, content_length

from trading_system.data.canonical_facts import fingerprint

LEGACY = "taxonomies.xbrl.us"
ARCHIVE_2009 = f"https://{LEGACY}/us-gaap/2009/doc/XBRLUS-USGAAP-Taxonomies-2009-01-31.zip"
GAAP_2022Q3 = "https://xbrl.fasb.org/us-gaap/2022q3/"
ARCHIVE_2022Q3 = GAAP_2022Q3 + "us-gaap-2022q3.zip"
GAAP_SUPPLEMENT = GAAP_2022Q3 + "us-gaap-sup-2022q3.xsd"
SRT_SUPPLEMENT = "https://xbrl.fasb.org/srt/2022q3/srt-sup-2022q3.xsd"
RELEASES = {
    ARCHIVE_2009: "926b04569be094142d126c2d61d407a4f2e99b943c9729d4770effd23345be67",
    ARCHIVE_2022Q3: "865636bcc0f5f0d3b6c8ace11c6ed5e515e45c46b61936d03bac79080a348773",
    SRT_SUPPLEMENT: "cfc12f142198f8d175894b8d352ad57b4de7cd275c7ada905cbb9d0f0b8882e1",
}
FAMILIES = {
    "XBRL_US_2009": (ARCHIVE_2009,),
    "FASB_2022Q3": (ARCHIVE_2022Q3, SRT_SUPPLEMENT),
}
RESERVE = 8 * 1024**3
SEC_ATTEMPTS = 2
TAXONOMY_ATTEMPTS = 3
SEC = task9.filing


class SourceUnavailable(ValueError):
    """A bounded attempt ended without usable bytes."""


class RecoveryBlocked(ValueError):
    """A provider hold or local capacity limit requires a later resume."""


def legacy_uri(uri):
    parts = tax.TAX.parts(uri)
    return bool(parts and parts[1:4] == (LEGACY, "us-gaap", "2009"))


def family(uri):
    if legacy_uri(uri):
        return "XBRL_US_2009"
    if uri in {GAAP_SUPPLEMENT, SRT_SUPPLEMENT}:
        return "FASB_2022Q3"
    return None


class Resolver(tax.Resolver):
    """Add the recovery bindings to the verified read-only cache and runtime inputs."""

    def __init__(self, recovery_cache, baseline_cache=tax.CACHE):
        super().__init__(root=recovery_cache)
        for uri, entries in tax.Resolver(root=baseline_cache).bindings.items():
            self.bindings[uri].extend(entries)


def release_entries(url, raw, wanted):
    require(task9.sha(raw) == RELEASES[url], f"RELEASE_ARCHIVE_HASH_MISMATCH: {url}")
    if url == SRT_SUPPLEMENT:
        entry = tax.taxonomy_entry(raw, url, {"source_url": url, "release": "2022q3"})
        check_namespace(url, entry[1]["namespace"], {"http://fasb.org/srt-sup/2022q3"})
        check_namespace(url, entry[1]["namespace"], set(wanted[url]))
        return {url: entry}

    def package_family(uri):
        if (url == ARCHIVE_2009 and legacy_uri(uri)) or (
            url == ARCHIVE_2022Q3 and uri == GAAP_SUPPLEMENT
        ):
            return "us-gaap"
        return None

    release = "2009-01-31" if url == ARCHIVE_2009 else "2022q3"
    entries = bind_release_archive(raw, url, wanted, {"us-gaap"}, package_family, release)
    require(wanted.keys() <= entries.keys(), f"REQUIRED_RELEASE_MEMBERS_MISSING: {url}")
    for uri, (data, meta) in entries.items():
        if uri.endswith(".xml"):
            require(tax.xml(data).tag == tax.LINK + "linkbase", "EXPECTED_TAXONOMY_LINKBASE")
        else:
            require(meta["namespace"], f"RELEASE_NAMESPACE_MISSING: {uri}")
    if url == ARCHIVE_2022Q3:
        _, meta = entries[GAAP_SUPPLEMENT]
        require(meta["package"]["version"] == release, "SUPPLEMENT_PACKAGE_VERSION_MISMATCH")
        check_namespace(GAAP_SUPPLEMENT, meta["namespace"], {"http://fasb.org/us-gaap-sup/2022q3"})
    return entries


def space(path):
    if shutil.disk_usage(path).free < RESERVE + tax.MAX_ARCHIVE + tax.MAX_EXPANDED:
        raise RecoveryBlocked("STORAGE_RESERVE_REQUIRED")


class Response:
    def __init__(self, result, path, journal, cap):
        self.result, self.path, self.journal, self.cap = result, path, journal, cap
        self.status, self.headers = result.status, result.headers

    def read(self, size):
        event = self.journal["attempts"][-1]
        data = self.result.read(min(size, self.cap - event["received_bytes"] + 1))
        event["received_bytes"] += len(data)
        require(event["received_bytes"] <= self.cap, "RECOVERY_RESPONSE_SIZE_LIMIT")
        return data

    def close(self):
        try:
            self.result.close()
        finally:
            self.journal["attempts"][-1]["response_closed"] = True
            replace_checkpoint(self.path, self.journal)


class RequestJournal:
    """Use the SEC client's pacing and retries with a durable limit for each URL."""

    def __init__(self, root, opener, cap, attempts):
        self.root, self.opener, self.cap, self.attempts = root, opener, cap, attempts

    def open(self, request, *, timeout):
        url = request.full_url
        require(request.get_method() == "GET", "RECOVERY_EXPECTED_GET")
        space(self.root)
        path = self.root / f"{fingerprint(url)}.json"
        journal = task9.checked(path)[1] if path.exists() else {"url": url, "attempts": []}
        require(journal["url"] == url, "RECOVERY_REQUEST_BINDING_CHANGED")
        attempts = journal["attempts"]
        if len(attempts) >= self.attempts:
            raise SourceUnavailable(f"RECOVERY_ATTEMPTS_EXHAUSTED: {url}")
        event = {
            "utc": datetime.now(UTC).isoformat(),
            "status": "IN_FLIGHT",
            "received_bytes": 0,
            "response_closed": False,
        }
        attempts.append(event)
        replace_checkpoint(path, journal)
        try:
            response = self.opener.open(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            event.update(status=error.code, retry_after=error.headers.get("Retry-After"))
            replace_checkpoint(path, journal)
            if len(attempts) == self.attempts and error.code in {500, 502, 503, 504}:
                error.close()
                raise SourceUnavailable(f"SEC_HTTP_{error.code}: {url}") from error
            raise
        except (ValueError, *task9.bulk.TRANSPORT_ERRORS) as error:
            event.update(status="FAILED", reason=str(error))
            replace_checkpoint(path, journal)
            raise
        event["status"] = response.status
        return Response(response, path, journal, self.cap)


@contextmanager
def client_for(root, agent, *, sec):
    requests = SEC.safe_directory(root / "requests")
    if sec:
        with task9.network(agent) as client:
            client.opener = RequestJournal(requests, client.opener, SEC.LIMIT, SEC_ATTEMPTS)
            yield client
    else:
        client = task9.bulk.SecHttp(agent)
        limiter = task9.PersistedSecOpener(root / "taxonomy-rate-state.json", client.opener)
        client.opener = RequestJournal(requests, limiter, tax.MAX_ARCHIVE, TAXONOMY_ATTEMPTS)
        yield client


def source_error(exc):
    reason = str(exc)
    if any(
        token in reason
        for token in ("LIMITER", "RETRY_AFTER", "SEC_HTTP_429", "STORAGE", "SPACE_REQUIRED")
    ):
        raise RecoveryBlocked(reason) from exc
    if isinstance(exc, SourceUnavailable) or reason.startswith(("SEC_HTTP_", "SEC_TRANSPORT_")):
        raise SourceUnavailable(reason) from exc
    raise exc


def release_bytes(url, parent, root, open_client):
    """Prior receipts and verified content precede an official network lookup."""
    ident = fingerprint(url)[:24]
    target = root / ident
    for cached in (target, parent / "responses" / ident):
        if cached.exists():
            path = cached / "receipt.json"
            _, receipt = task9.checked(path)
            require(receipt["url"] == url, "RECOVERY_RELEASE_RECEIPT_MISMATCH")
            return tax.check_bytes(cached / "content", receipt["sha256"], receipt["bytes"]), receipt
    object_dir = tax.CACHE / "objects" / RELEASES[url]
    for path in sorted(object_dir.glob("binding-*.json")):
        raw, binding = task9.checked(path)
        if binding["source_url"] != url:
            continue
        require(
            path.name == f"binding-{fingerprint(binding)}.json"
            and binding["sha256"] == RELEASES[url]
            and binding["evidence"],
            "RECOVERY_CACHED_RELEASE_BINDING_CHANGED",
        )
        data = tax.check_bytes(object_dir / "content", RELEASES[url], binding["bytes"])
        return data, {"path": str(path), "sha256": task9.sha(raw), "evidence": binding["evidence"]}
    with open_client() as client:
        try:
            with closing(client.open_url(url, "GET")) as response:
                cap = tax.MAX_ARCHIVE
                size = content_length(response)
                require(
                    response.status == 200
                    and response.headers.get("Content-Encoding", "identity") == "identity"
                    and (size is None or 0 < size <= cap),
                    f"RECOVERY_INVALID_RELEASE_RESPONSE: {url}",
                )
                raw = response.read(cap + 1)
                require(
                    0 < len(raw) <= cap and (size is None or size == len(raw)),
                    f"RECOVERY_INVALID_RELEASE_LENGTH: {url}",
                )
        except ValueError as exc:
            source_error(exc)
    receipt = {
        "url": url,
        "sha256": task9.sha(raw),
        "bytes": len(raw),
        "retrieved_utc": datetime.now(UTC).isoformat(),
    }
    with TemporaryDirectory(prefix=".response-", dir=root) as temporary:
        stage = Path(temporary) / "response"
        stage.mkdir()
        task9.bulk.write_new(stage / "content", raw)
        publish(stage / "receipt.json", receipt)
        stage.rename(target)
    return raw, receipt


def original_from_receipt(parent, row, reference, scope_sha):
    pair = key(row)
    receipt = parent / "receipts" / ("-".join(pair) + ".json")
    require(receipt == Path(reference["path"]), "RECOVERY_ORIGINAL_RECEIPT_PATH_CHANGED")
    _, meta = task9.checked(receipt, reference["sha256"])
    folder = parent.joinpath("originals", *pair)
    require(
        meta["scope_fingerprint"] == scope_sha
        and meta["filing"] == list(pair)
        and Path(meta["original"]["directory"]) == folder,
        "RECOVERY_ORIGINAL_RECEIPT_BINDING_CHANGED",
    )
    return checked_original(folder, row, meta["original"]["documents"])


def recover_original(parent, output, row, open_client):
    """Copy only verified cached resources and request missing members of this listing."""
    previous = parent.joinpath("originals", *key(row))
    folder = SEC.safe_directory(SEC.safe_directory(output / row["cik"]) / row["accession"])
    previous_incomplete = sorted(previous.glob(".incomplete-*")) + sorted(
        folder.glob(".incomplete-*")
    )

    def document(name):
        require(SEC.NAME.fullmatch(name) and ".." not in name, "INVALID_SEC_DOCUMENT_NAME")
        target = folder / name
        if target.exists():
            return SEC.cache_read(target, row, name)
        cached = previous / name
        if not cached.exists():
            # A completed staging write can survive an interruption before the rename.
            for candidate in previous_incomplete:
                if not (candidate / "source.json").is_file():
                    continue
                _, meta = task9.checked(candidate / "source.json")
                if meta["filename"] == name:
                    cached = candidate
                    break
        if cached.exists():
            raw, meta = SEC.cache_read(cached, row, name)
            space(output)
            with TemporaryDirectory(prefix=".reuse-", dir=folder) as temp:
                stage = Path(temp) / "document"
                stage.mkdir()
                task9.bulk.write_new(stage / "content", raw)
                publish(stage / "source.json", meta)
                stage.rename(target)
            return raw, meta
        with open_client() as client:
            try:
                return SEC.get_document(client, output, row, name)
            except ValueError as exc:
                source_error(exc)

    raw, listing = document("index.json")
    index = task9.json.loads(raw)
    verify_sec_listing(index, row)
    names = dict.fromkeys(SEC.documents(row, index) + SEC.taxonomy_files(index))
    require(len(names) <= task9.DOCUMENTS_PER_FILING - 1, "SEC_DOCUMENT_COUNT_LIMIT")
    documents = [listing, *(document(name)[1] for name in names)]
    return checked_original(folder, row, documents)
