"""Extract dated DEI cover witnesses from the selected, hash-bound SEC originals."""

import re
from html.parser import HTMLParser
from pathlib import Path

import run_f01_advanced_security_scope as sec


class SharedCover(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = None
        self.values = []

    def handle_starttag(self, tag, attrs):
        if tag != "ix:nonfraction":
            return
        attr = dict(attrs)
        if attr.get("name", "").lower() == "dei:entitycommonstocksharesoutstanding":
            self.active = attr, []

    def handle_data(self, data):
        if self.active is not None:
            self.active[1].append(data)

    def handle_endtag(self, tag):
        if tag == "ix:nonfraction" and self.active is not None:
            attr, pieces = self.active
            self.values.append({"attributes": attr, "filed_text": "".join(pieces).strip()})
            self.active = None


def cover_bytes(cover, cik):
    if "saved_original" in cover:
        path = Path(cover["saved_original"])
    else:
        receipt, digest = sec.json_member(Path(cover["receipt"]))
        if digest != cover["receipt_sha256"] or receipt["filing"] != [cik, cover["filing"]]:
            raise ValueError("TARGET_COVER_RECEIPT_MISMATCH")
        entry = next(d for d in receipt["original"]["documents"] if d["url"] == cover["url"])
        path = sec.TASK97 / "originals" / cik / cover["filing"] / entry["filename"] / "content"
    raw = path.read_bytes()
    if sec.sha(raw) != cover["source_sha256"]:
        raise ValueError("TARGET_COVER_ORIGINAL_MISMATCH")
    return raw


def extract(raw):
    cover = raw[:1_000_000].decode("utf-8-sig", errors="replace")
    parser = SharedCover()
    parser.feed(cover)
    contexts = dict(
        re.findall(
            r'<xbrli:context\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</xbrli:context>',
            cover,
            re.I | re.S,
        )
    )
    for row in parser.values:
        xml = contexts.get(row["attributes"].get("contextref"), "")
        row["context_identifiers"] = re.findall(r"<xbrli:identifier\b[^>]*>([^<]+)", xml, re.I)
        row["context_instants"] = re.findall(r"<xbrli:instant>([^<]+)", xml, re.I)
        row["context_members"] = re.findall(r"<xbrldi:explicitMember\b[^>]*>([^<]+)", xml, re.I)
    return parser.values


def witnesses(target, listing):
    results = {}
    for cik, rows in target.items():
        if not rows:
            continue
        accession = rows[0]["filing"].split("/")[1]
        cover = next((r for r in listing[cik]["covers"] if r["filing"] == accession), None)
        if not cover or "source_sha256" not in cover:
            results[cik] = {"status": "BOUND_COVER_MISSING", "filing": accession}
            continue
        raw = cover_bytes(cover, cik)
        observed = extract(raw)
        results[cik] = {
            "status": "DATED_DEI_COVER_WITNESS" if observed else "DEI_COVER_WITNESS_NOT_FOUND",
            "filing": accession,
            "source": cover["url"],
            "sha256": cover["source_sha256"],
            "accepted": cover["acceptance"],
            "cover_classes": cover["classes"],
            "observations": observed,
        }
    return results
