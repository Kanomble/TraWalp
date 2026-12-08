"""Launch the existing Champion F research runner locally and keep a per-run log."""

import argparse
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

REPO = Path(__file__).absolute().parents[1]
ARTIFACTS = Path("G:/TraWalpResearch/import-artifacts")
FUNDAMENTALS = (
    ARTIFACTS / "f01-task1001-fundamental-expansion-v1/6e1a5ff33a747b1e391ca7a8/manifest.json"
)
LOGS = ARTIFACTS / "f01-local-backtest-logs"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="execute a qualified backtest")
    parser.add_argument("--fundamentals-manifest", type=Path, default=FUNDAMENTALS)
    parser.add_argument("--market-manifest", type=Path)
    parser.add_argument("--quality", choices=("strict", "expanded-research"))
    parser.add_argument("--period", choices=("development", "holdout"), default="development")
    parser.add_argument("--log-directory", type=Path, default=LOGS)
    args = parser.parse_args(argv)
    if args.run and not args.market_manifest:
        parser.error("--run requires --market-manifest")
    for path in (args.fundamentals_manifest, args.market_manifest):
        if path is not None and not path.is_file():
            parser.error(f"manifest file not found: {path}")

    command = [
        sys.executable,
        "-B",
        "-X",
        "utf8",
        str(REPO / "scripts/run_f01_task100.py"),
        "--fundamentals-manifest",
        str(args.fundamentals_manifest.absolute()),
        "--period",
        args.period,
    ]
    if args.market_manifest:
        command.extend(("--market-manifest", str(args.market_manifest.absolute())))
    if args.quality:
        command.extend(("--quality", args.quality))
    if args.run:
        command.append("--run")

    mode = "backtest" if args.run else "preflight"
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    args.log_directory.mkdir(parents=True, exist_ok=True)
    log_path = args.log_directory.absolute() / f"champion-f-{mode}-{stamp}-{uuid4().hex[:8]}.log"
    print(f"Log: {log_path}", flush=True)
    with log_path.open("x", encoding="utf-8") as log:
        with subprocess.Popen(
            command,
            cwd=REPO,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
        ) as child:
            try:
                for line in child.stdout:
                    log.write(line)
                    log.flush()
                    print(line, end="", flush=True)
                code = child.wait()
            except KeyboardInterrupt:
                child.terminate()
                child.wait()
                code = 130
        log.write(f"\nEXIT_CODE={code}\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
