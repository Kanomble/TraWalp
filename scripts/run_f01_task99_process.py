#!/usr/bin/env python3
"""Process a completed Task 9.9 acquisition batch using only local evidence."""

import argparse

import f01_task1001_pipeline as pipeline
from f01_task1002_ingestion import bound_batch
from run_f01_task1001 import entry, run_jobs, work_limits


def run(args, *, root=pipeline.OUTPUT, acquisition_root=pipeline.acquisition.OUTPUT):
    source, jobs, _ = bound_batch(acquisition_root, args.batch)
    expected = getattr(args, "expect_acquisition_sha", None)
    pipeline.require(
        expected is None or expected == source["manifest_sha256"],
        "TASK1002_ACQUISITION_MANIFEST_HASH_CHANGED",
    )
    return run_jobs(
        args, source, jobs, root=root, name=f"TASK99:{source['plan_sha256']}", batch=True
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="latest completed batch or exact plan ID")
    parser.add_argument("--expect-acquisition-sha", help=argparse.SUPPRESS)
    parser.add_argument("--review-dts", action="append", default=[], metavar="CIK/ACCESSION")
    parser.add_argument("--review-reason", help="evidence for the explicitly deferred DTS filings")
    work_limits(parser)
    args = parser.parse_args(argv)
    if bool(args.review_dts) != bool((args.review_reason or "").strip()):
        parser.error("--review-dts and a non-empty --review-reason are required together")
    if args.review_dts and args.batch == "latest":
        parser.error("--review-dts requires an exact batch identifier")
    return entry(run, args)


if __name__ == "__main__":
    raise SystemExit(main())
