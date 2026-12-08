"""Exercise fixed-window 2022 pricing and historical cash settlement."""

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import run_f01_historical_2022 as runner  # noqa: E402


def test_price_label_binds_the_historical_ticker_and_both_price_bases():
    first, end = date(2022, 1, 3), date(2022, 1, 4)
    case = {
        "request_symbol": "ABC",
        "cusip": "123456789",
        "first": "2022-01-03",
        "last": "2022-01-04",
    }
    raw = {
        first: {"o": Decimal(100), "c": Decimal(100)},
        end: {"o": Decimal(110), "c": Decimal(110)},
    }
    adjusted = {day: {k: v / 2 for k, v in row.items()} for day, row in raw.items()}
    assert runner.price_label(case, first, end, raw, adjusted, [])[0] == 0.1
    assert runner.price_label(case, first, end, raw, {first: adjusted[first]}, [])[0] is None


def test_citrix_uses_the_bound_cash_settlement_after_delisting():
    first, end = date(2022, 9, 1), date(2022, 10, 3)
    case = {
        "request_symbol": "CTXS",
        "cusip": "177376100",
        "first": "2021-01-29",
        "last": "2022-09-29",
    }
    raw = {first: {"o": Decimal(100), "c": Decimal(100)}}
    action = {
        "corporate_actions": {
            "cash_mergers": [
                {
                    "id": "test",
                    "effective_date": "2022-09-30",
                    "acquiree_cusip": "177376100",
                    "acquiree_symbol": "CTXS",
                    "rate": 104,
                }
            ]
        }
    }
    value, basis = runner.price_label(case, first, end, raw, raw, [action])
    assert value == 0.04 and basis == "REVIEWED_CASH_CONSIDERATION"
    assert runner.price_label(case, first, end, raw, raw, [])[0] is None
