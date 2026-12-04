#!/usr/bin/env python3
"""Process a completed Task 9.9 acquisition batch using only local evidence."""

import argparse

import f01_task1001_pipeline as pipeline
from run_f01_task1001 import entry, run_jobs, work_limits


def run(args, *, root=pipeline.OUTPUT, acquisition_root=pipeline.acquisition.OUTPUT):
    source, jobs = pipeline.batch_jobs(acquisition_root, args.batch)
    return run_jobs(args, source, jobs, root=root, name=f"TASK99:{source['plan_sha256']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="latest completed batch or exact plan ID")
    work_limits(parser)
    return entry(run, parser.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
