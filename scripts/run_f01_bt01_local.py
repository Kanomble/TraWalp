"""Evaluate the MSFT/SPY pilot and optionally run its authorized Alpaca acquisition."""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

RUNNER = Path(__file__).resolve().with_name("run_f01_task1005.py")
ARTIFACTS = Path("G:/TraWalpResearch/import-artifacts")
SHARES_AUDIT = (
    ARTIFACTS / "f01-task1004-issuer-shares-evidence-v1/62367d0b9dbbcb7f61279604/manifest.json"
)
MARKET_AUDIT = (
    ARTIFACTS
    / "f01-task1003-historical-market-security-v1"
    / "511a9c70e7cbd03cbe5a308f/source_evidence_manifest.json"
)
LOGS = ARTIFACTS / "f01-local-backtest-logs"


def run_step(command, log):
    log.write(f"\nSTEP {command[0]}\n")
    log.flush()
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(RUNNER), *command],
        cwd=RUNNER.parent.parent,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    log.write(result.stdout)
    log.write(result.stderr)
    log.flush()
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    return result


def report_paths(result, log):
    publication = Path(json.loads(result.stdout)["directory"])
    plan = publication / "provider_request_plan.json"
    with plan.open("rb") as stream:
        plan_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    summary = json.dumps(
        {"report": str(publication / "final_report.md"), "plan": str(plan), "plan_sha256": plan_sha}
    )
    print(summary, flush=True)
    log.write(summary + "\n")
    log.flush()
    return plan, plan_sha


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("market-pack", "review", "qualified-market", "class-evidence", "authorization"):
        parser.add_argument(f"--{name}", nargs=2, metavar=("PATH", "SHA256"))
    parser.add_argument("--log-directory", type=Path, default=LOGS)
    args = parser.parse_args(argv)
    if args.review and not args.market_pack:
        parser.error("--review requires --market-pack")
    if args.market_pack and args.qualified_market:
        parser.error("Use --market-pack or --qualified-market")
    if args.authorization and args.qualified_market:
        parser.error("A published market bundle is evaluated without acquisition")

    sources = [
        "--candidate",
        "0000789019",
        "--shares-audit",
        str(SHARES_AUDIT),
        "--shares-sha256",
        "762b8a1f2d1d48605386dd56d81106d7179a30be021d8da2dc921b0e221932c2",
        "--market-audit",
        str(MARKET_AUDIT),
        "--market-sha256",
        "d6aa47338706bed3f8fd80490e7f3994c20a81c2faf761a3b8d05cad4b2db770",
    ]
    evaluation = ["--evaluate", *sources]
    for name, binding in (
        ("market-pack", args.market_pack),
        ("review", args.review),
        ("qualified-market", args.qualified_market),
        ("class-evidence", args.class_evidence),
    ):
        if binding:
            path, digest = binding
            prefix = "class" if name == "class-evidence" else name
            evaluation.extend(
                (f"--{name}", str(Path(path).resolve()), f"--{prefix}-sha256", digest)
            )

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    args.log_directory.mkdir(parents=True, exist_ok=True)
    log_path = args.log_directory.resolve() / f"bt01-msft-spy-{stamp}-{uuid4().hex[:8]}.log"
    print(f"Log: {log_path}", flush=True)
    with log_path.open("x", encoding="utf-8") as log:
        code = 1
        try:
            planned = run_step(["--plan", *sources], log)
            code = planned.returncode
            if code:
                return code
            report_paths(planned, log)
            checked = run_step(evaluation, log)
            code = checked.returncode
            if code:
                return code
            plan, plan_sha = report_paths(checked, log)
            if args.authorization:
                authorization, digest = args.authorization
                code = 1
                code = run_step(
                    [
                        "--acquire",
                        "--request-plan",
                        str(plan),
                        "--request-plan-sha256",
                        plan_sha,
                        "--authorization",
                        str(Path(authorization).resolve()),
                        "--authorization-sha256",
                        digest,
                    ],
                    log,
                ).returncode
        except KeyboardInterrupt:
            code = 130
        except (OSError, ValueError, KeyError) as exc:
            code = 1
            print(str(exc), file=sys.stderr)
            log.write(f"{exc}\n")
        finally:
            log.write(f"\nEXIT_CODE={code}\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
