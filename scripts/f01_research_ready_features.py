"""Screen the published SEC snapshot for historical research readiness."""

import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from datetime import date
from importlib.metadata import version
from pathlib import Path

import run_f01_task100 as runner
from f01_readiness_inventory import read_database
from f01_research_ready_storage import save
from f01_task1001_export import Published

from trading_system.config import load_strategy_config
from trading_system.data.market_sessions import regular_session_bounds, trading_sessions_between
from trading_system.fundamentals.quality import accounting_state_as_of, attach_market_price

SNAPSHOT = runner.ARTIFACTS / (
    "f01-task1001-fundamental-expansion-v1/6e1a5ff33a747b1e391ca7a8/manifest.json"
)
SNAPSHOT_SHA = "fa713a361cfe7f8879403b6175efb01ed5af9f6aba0afb92265cd96164461dc1"
PILOT_DATE = date(2023, 4, 26)
ADVANCED = ("operating_cash_flow", "cash", "total_assets")
CHAMPION = (
    "shares_outstanding",
    "operating_cash_flow",
    "free_cash_flow",
    "capital_expenditures",
    "eps_diluted",
    "ebit_or_ebitda",
    "cash",
    "total_debt",
)


def anchors(first, last):
    month_ends = {}
    for day in trading_sessions_between(first, last):
        month_ends[day.year, day.month] = day
    monthly = list(month_ends.values())
    return monthly, sorted(set(monthly) | ({PILOT_DATE} if first <= PILOT_DATE <= last else set()))


def row_for(book, cik, symbol, day):
    selection = book.select(cik, day)
    state = accounting_state_as_of([row.fact for row in selection.rows], day)
    current, balance = state.current, state.balance
    metrics = attach_market_price(state, None)
    values = {
        "shares_outstanding": balance.shares_outstanding,
        "operating_cash_flow": current.operating_cash_flow,
        "free_cash_flow": current.free_cash_flow,
        "capital_expenditures": current.capital_expenditures,
        "eps_diluted": current.eps_diluted,
        "ebit_or_ebitda": current.ebitda if current.ebitda is not None else current.ebit,
        "cash": balance.cash,
        "total_debt": balance.total_debt,
        "total_assets": balance.total_assets,
        "revenue_growth": metrics.revenue_growth,
        "eps_growth": metrics.eps_growth,
        "operating_margin": metrics.operating_margin,
        "roic": metrics.roic,
        "debt_to_ebitda": metrics.debt_to_ebitda,
    }
    return {
        "mode": book.quality,
        "date": day.isoformat(),
        "cik": cik,
        "issuer_catalog_label": symbol,
        "historical_sic": None,
        "values": {key: None if value is None else str(value) for key, value in values.items()},
        "advanced_missing": [k for k in ADVANCED if values[k] is None],
        "champion_missing": [k for k in CHAMPION if values[k] is None],
        "pit_exclusions": selection.excluded,
    }


def summarize_months(rows, monthly):
    groups = defaultdict(list)
    for row in rows:
        groups[row["mode"], row["date"]].append(row)
    panels = {}
    summary = []
    for (mode, day), records in sorted(groups.items()):
        members = {r["cik"] for r in records if not r["advanced_missing"]}
        panels[mode, day] = members
        summary.append(
            {
                "mode": mode,
                "date": day,
                "advanced_joint": len(members),
                "advanced_missing": dict(
                    Counter(k for r in records for k in r["advanced_missing"])
                ),
                "champion_available_shares": sum(
                    r["values"]["shares_outstanding"] is not None for r in records
                ),
                "champion_candidate_before_market": sum(not r["champion_missing"] for r in records),
                "champion_missing": dict(
                    Counter(k for r in records for k in r["champion_missing"])
                ),
                "historical_sic_status": "UNBOUND",
            }
        )
    dates = [d.isoformat() for d in monthly]
    best = None
    for mode in ("strict", "expanded-research"):
        for i in range(len(dates) - 5):
            window = dates[i : i + 6]
            common = set.intersection(*(panels.get((mode, day), set()) for day in window))
            if common and (best is None or len(common) > len(best["ciks"])):
                best = {"mode": mode, "anchors": window, "ciks": sorted(common)}
    return summary, best


def gap_rows(source, candidates, at):
    binding = source.binding["task1001"]
    _, cutoff = regular_session_bounds(date.fromisoformat(at))
    with read_database(Path(binding["database"]), {}, binding["db_sha256"]) as db:
        for cik in candidates:
            latest = set()
            for accession, period, metric, status, reason, observation_id in db.execute(
                "SELECT f.id, json_extract(o.evidence,'$.period_end'), o.metric, o.status,"
                " json_extract(o.evidence,'$.reason'), o.id"
                " FROM filing f JOIN observation o ON f.id=o.filing"
                " WHERE f.cik=? AND o.metric IN ('shares_outstanding','operating_cash_flow',"
                " 'cash','total_assets','eps_diluted','capital_expenditures','free_cash_flow',"
                " 'debt','ebitda','ebit','total_debt','operating_income')"
                " AND julianday(json_extract(f.metadata,'$.acceptance_utc')) <= julianday(?)"
                " AND json_extract(f.metadata,'$.reporting_period_end') > ?"
                " ORDER BY 2 DESC, f.id, o.id",
                (cik, cutoff.isoformat(), f"{int(at[:4]) - 2}-01-01"),
            ):
                if metric in latest:
                    continue
                latest.add(metric)
                yield cik, metric, period, accession, status, reason, observation_id
            for metric in ("shares_outstanding", *ADVANCED):
                if metric not in latest:
                    yield cik, metric, "", "", "NO_RECENT_OBSERVATION_IN_SNAPSHOT", "", ""


def run(output):
    output.mkdir(parents=True, exist_ok=True)
    if hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() != SNAPSHOT_SHA:
        raise ValueError("SEC_SNAPSHOT_MANIFEST_MISMATCH")
    config = load_strategy_config(runner.CONFIG)
    first, last = runner.sec.START, runner.sec.DEVELOPMENT_CUTOFF
    binding = {
        "snapshot": str(SNAPSHOT),
        "snapshot_sha256": SNAPSHOT_SHA,
        "git_head": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=runner.REPO, text=True
        ).strip(),
        "calendar": version("exchange-calendars"),
        "code": {
            str(path.relative_to(runner.REPO)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (
                Path(__file__).resolve(),
                runner.CONFIG,
                runner.REPO / "scripts/f01_task1001_export.py",
                runner.REPO / "src/trading_system/research/sec_champion_inputs.py",
                runner.REPO / "src/trading_system/fundamentals/metrics.py",
                runner.REPO / "src/trading_system/fundamentals/quality.py",
            )
        },
        "anchor_sampling": "LAST_XNYS_SESSION_PER_MONTH_PLUS_BT04",
    }
    source = Published(runner.ARTIFACTS, SNAPSHOT)
    books, _, issuers = source.facts(["strict", "expanded-research"])
    monthly, dates = anchors(first, min(last, source.end))
    rows = []
    reused = 0
    for year in sorted({d.year for d in dates}):
        path = output / f"features-{year}.json"
        chunk = json.loads(path.read_bytes()) if path.exists() else None
        if (
            chunk
            and chunk["binding"] == binding
            and hashlib.sha256(json.dumps(chunk["rows"], sort_keys=True).encode()).hexdigest()
            == chunk["rows_sha256"]
        ):
            reused += 1
        else:
            values = [
                row_for(book, cik, symbol, day)
                for day in dates
                if day.year == year
                for book in books.values()
                for cik, symbol in sorted(issuers.items())
            ]
            chunk = {
                "binding": binding,
                "rows": values,
                "rows_sha256": hashlib.sha256(
                    json.dumps(values, sort_keys=True).encode()
                ).hexdigest(),
            }
            save(path, chunk)
        rows.extend(chunk["rows"])
    coverage, best = summarize_months(rows, monthly)
    gaps_path = output / "sec_evidence_queue.csv"
    with gaps_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("cik", "metric", "period", "filing", "status", "reason", "observation_id"))
        for row in gap_rows(source, ["0000789019"], PILOT_DATE.isoformat()):
            writer.writerow(row)
        if best:
            writer.writerows(gap_rows(source, best["ciks"], best["anchors"][-1]))
    result = {
        "status": "FEATURE_PREFLIGHT_COMPLETE",
        "binding": binding,
        "issuers": len(issuers),
        "issuer_catalog": issuers,
        "anchor_count": len(dates),
        "reused_years": reused,
        "champion": {
            "peer_minimum": config.peers.min_peer_count,
            "qualified_group": None,
            "blockers": ["SIC_EPOCHS_UNBOUND", "JOINT_MARKET_PREFLIGHT_PENDING"],
            "max_issuers_with_shares": max(r["champion_available_shares"] for r in coverage),
            "max_pre_market_candidates": max(
                r["champion_candidate_before_market"] for r in coverage
            ),
        },
        "advanced_candidate": best,
        "shared_scope": None,
        "market_scope": "SYMBOL_EPOCHS_AND_RETURN_LABEL_HORIZON_PENDING",
        "coverage": coverage,
    }
    if not result["champion"]["max_issuers_with_shares"]:
        result["champion"]["blockers"].insert(0, "NO_PIT_ISSUER_SHARES_ON_SAMPLED_SESSIONS")
    save(output / "research_preflight.json", result)
    return result
