#!/usr/bin/env python3
"""Summarise repeated ctest runs into a per-test flake rate.

The flakiness workflow runs every job several times and each run uploads its
JUnit output. Reading those together says how often each test failed across the
repeats, which is the number that decides whether a test is flaky and whether a
fix worked. Reading it out of the job logs instead means reading every log.

Usage: summarize_ctest_results.py DIR [DIR ...]
"""
from __future__ import annotations

import argparse
import collections
import pathlib
import sys
import xml.etree.ElementTree as ET


def artifact_run_of(root: pathlib.Path, path: pathlib.Path) -> tuple[str, str]:
    """Return `(build, run_key)` from a result file's artifact directory."""
    try:
        head = path.relative_to(root).parts[0]
    except (ValueError, IndexError):
        return "unknown", "unknown"
    trimmed = head.removeprefix("ctest_results_")
    build = trimmed.rsplit("-", 1)[0] if "-" in trimmed else trimmed
    return build, trimmed


def build_of(root: pathlib.Path, path: pathlib.Path) -> str:
    """Name the build a result file came from.

    Each repeat arrives as its own artifact directory, named for the build and
    the repeat, so the first path component below the download root identifies
    the build once the repeat suffix is taken off. Counting a test's runs across
    builds instead would average a break in one build against a pass in
    another, and report neither.
    """
    return artifact_run_of(root, path)[0]


def collect(roots: list[str]):
    runs: collections.Counter[tuple[str, str]] = collections.Counter()
    failures: collections.Counter[tuple[str, str]] = collections.Counter()
    repeats_by_build: dict[str, set[str]] = collections.defaultdict(set)
    unreadable: list[pathlib.Path] = []
    files = 0
    for raw_root in roots:
        root = pathlib.Path(raw_root)
        for path in sorted(root.rglob("*.xml")):
            try:
                tree = ET.parse(path)
            except (ET.ParseError, OSError, ValueError):
                print(f"skipped unreadable {path}", file=sys.stderr)
                unreadable.append(path)
                continue
            files += 1
            build, run_key = artifact_run_of(root, path)
            repeats_by_build[build].add(run_key)
            for case in tree.iter("testcase"):
                # A test ctest never ran tells us nothing about whether it
                # fails, and counting it would understate the rate of one that
                # fails whenever it does run. ctest reports an execution as
                # either run or fail and gives anything it declined to start a
                # status of its own.
                if case.find("skipped") is not None or case.get("status") not in ("run", "fail"):
                    continue
                key = (build, case.get("name") or "<unnamed>")
                runs[key] += 1
                # ctest writes <failure> for a failing test and marks skipped
                # ones separately; anything with a failure child counts.
                if case.find("failure") is not None or case.find("error") is not None:
                    failures[key] += 1
    return runs, failures, files, unreadable, repeats_by_build


def main() -> int:
    parser = argparse.ArgumentParser(description="Summarise repeated ctest runs into a per-test flake rate.")
    parser.add_argument(
        "--expected-build",
        action="append",
        default=[],
        help="Build name expected to be present in the collected results (repeatable).",
    )
    parser.add_argument(
        "--expected-repeats",
        type=int,
        default=None,
        help="Expected number of repeat artifacts per build.",
    )
    parser.add_argument("roots", nargs="+", metavar="DIR", help="Result directories to scan.")
    args = parser.parse_args()
    if args.expected_repeats is not None and args.expected_repeats < 1:
        parser.error("--expected-repeats must be >= 1")

    runs, failures, files, unreadable, repeats_by_build = collect(args.roots)

    issues: list[str] = []
    if unreadable:
        issues.append(f"{len(unreadable)} unreadable result file(s) were skipped.")
    if args.expected_build:
        for build in dict.fromkeys(args.expected_build):
            found_repeats = len(repeats_by_build.get(build, set()))
            if found_repeats == 0:
                issues.append(f"Missing result files for expected build `{build}`.")
            elif args.expected_repeats is not None and found_repeats < args.expected_repeats:
                issues.append(f"Expected {args.expected_repeats} repeat(s) for `{build}`, found {found_repeats}.")
    elif args.expected_repeats is not None:
        for build in sorted(repeats_by_build):
            found_repeats = len(repeats_by_build[build])
            if found_repeats < args.expected_repeats:
                issues.append(f"Expected {args.expected_repeats} repeat(s) for `{build}`, found {found_repeats}.")

    if not files:
        print("No ctest result files found.")
        for issue in issues:
            print(f"- {issue}")
        return 1

    total_runs = sum(runs.values())
    flaky = sorted(failures.items(), key=lambda kv: (-kv[1], kv[0]))

    print(f"Read {files} result file(s): {len(runs)} build/test pairs, {total_runs} executions.\n")
    if total_runs == 0:
        print("No test executions were observed in the result files.")
        for issue in issues:
            print(f"- {issue}")
        return 1

    if not flaky:
        if issues:
            print("No failures observed in available repeats, but results are incomplete:")
            for issue in issues:
                print(f"- {issue}")
            return 1
        print("No failures across any repeat.")
        return 0

    print("| build | test | failed | of runs | rate |")
    print("| --- | --- | ---: | ---: | ---: |")
    for key, failed in flaky:
        build, name = key
        n = runs[key]
        print(f"| {build} | `{name}` | {failed} | {n} | {failed / n:.0%} |")

    always = [k for k, f in flaky if f == runs[k]]
    sometimes = [k for k, f in flaky if f != runs[k]]
    print()
    print(f"{len(sometimes)} test(s) failed on some runs but not all, which is the flaky set.")
    if always:
        print(f"{len(always)} test(s) failed on every run, which is a break rather than a flake.")
    if issues:
        print()
        print("Results are incomplete:")
        for issue in issues:
            print(f"- {issue}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
