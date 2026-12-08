"""Verify dated SIC availability, cover evidence and exact market gap batches."""

import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import f01_bt05_market as market  # noqa: E402
import f01_bt05_shares as shares  # noqa: E402
import run_f01_bt05_sic as sic  # noqa: E402


def test_sic_assignment_waits_for_the_filing_and_refuses_conflicts():
    original = {
        "sic": "7372",
        "accepted_sec_local": "2022-01-03 15:00:00.0",
        "accession": "a",
    }
    new = original | {
        "sic": "3571",
        "accepted_sec_local": "2022-02-01 16:00:00.0",
        "accession": "b",
    }
    history = sic.witness_lookup([original, new])
    assert sic.known_sic(history, datetime(2022, 1, 3, 14, tzinfo=sic.NY)) is None
    assert sic.known_sic(history, datetime(2022, 2, 1, 16, tzinfo=sic.NY)) == original
    assert sic.known_sic(history, datetime(2022, 2, 2, 16, tzinfo=sic.NY)) == new
    conflict = new | {"accession": "c", "sic": "7777"}
    assert (
        sic.known_sic(
            sic.witness_lookup([original, new, conflict]), datetime(2022, 2, 2, 16, tzinfo=sic.NY)
        )
        is None
    )


def test_market_gap_batches_respect_existing_pages_and_scope():
    first, second, third = date(2022, 1, 3), date(2022, 1, 4), date(2022, 1, 5)
    assert market.gaps([first, second, third], {"A": {second}, "B": {second, third}}) == [
        {"start": "2022-01-03", "end": "2022-01-03", "symbols": ("A", "B")},
        {"start": "2022-01-05", "end": "2022-01-05", "symbols": ("A",)},
    ]


def test_share_witness_retains_class_and_date_instead_of_summing():
    raw = b"""
    <xbrli:context id="point"><xbrli:identifier>0000000001</xbrli:identifier>
    <xbrli:instant>2021-11-01</xbrli:instant>
    <xbrldi:explicitMember dimension="ClassAxis">ClassAMember</xbrldi:explicitMember>
    </xbrli:context>
    <ix:nonFraction name="dei:EntityCommonStockSharesOutstanding"
      contextRef="point">10</ix:nonFraction>
    <ix:nonFraction name="us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding"
      contextRef="point">5</ix:nonFraction>"""
    findings = shares.extract(raw)
    assert len(findings) == 1
    assert findings[0]["filed_text"] == "10"
    assert findings[0]["context_members"] == ["ClassAMember"]
    assert findings[0]["context_instants"] == ["2021-11-01"]
