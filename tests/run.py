#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Run the checks of both libraries.

Without names all checks run completely, which takes hours. --quick is the short form that the CI
runs on every push; it needs only packages of Ubuntu 24.04. The programs are built beforehand, or by
--build, which builds no more than these runs need:

  scripts/build.sh $(tests/run.py --quick --list-builds)
  tests/run.py --quick --build region-functions --only 'rv-rvv-gcc [vlen=256]'

With --native the programs run on this machine, a RISC-V board, as far as it can show the situation:
with its vector registers and with vectors switched off. One of the two compilers is enough:

  scripts/build.sh $(tests/run.py --native 256 --builds '*gcc*' --list-builds)
  tests/run.py --native 256 --builds '*gcc*'

Results go to build/results/ (with --quick to build/results/quick/, with --native to
build/results/native/), the output of failed runs to build/logs/. The exit status is 1 if a run
failed, if a check has no results, or if a tool or a program is missing.
"""

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from checks import CHECKS
from checks.base import Check, Failure, Job, Verdict, supported
from toolchain import Missing, Run

LOGS = toolchain.BUILD / "logs"
SHOWN_FAILURES = 5  # of each check; all of them are in build/logs/
QUICK_LIMIT = 15 * 60  # seconds for a run of the short form, which needs one or two minutes


def parse_arguments() -> argparse.Namespace:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("checks", nargs="*", metavar="check", help="names, see --list")
    parser.add_argument("--quick", action="store_true", help="the short form, as in the CI")
    parser.add_argument("--list", action="store_true", help="list the checks")
    parser.add_argument("--list-builds", action="store_true", help="list the builds they need")
    parser.add_argument(
        "--builds",
        type=lambda text: text.split(","),
        metavar="PATTERN,...",
        help="only runs with these builds, such as 'rv-*' or x86-sse,a64-neon",
    )
    parser.add_argument(
        "--native",
        type=int,
        default=0,
        metavar="BITS",
        help="on this RISC-V machine with vector registers of so many bits, without an emulator",
    )
    parser.add_argument(
        "--only", default="", metavar="TEXT", help="only runs whose name contains TEXT"
    )
    parser.add_argument("--build", action="store_true", help="build the programs of the runs first")
    parser.add_argument("--cases", type=int, help="number of cases of the checks with random cases")
    parser.add_argument(
        "--update", action="store_true", help="copy the results to results/ if all checks pass"
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time (%(default)s)"
    )
    args = parser.parse_args()
    if unknown := [name for name in args.checks if name not in CHECKS]:
        parser.error(f"unknown check {', '.join(unknown)}; there are {', '.join(CHECKS)}")
    if args.update and (args.quick or args.builds or args.only or args.cases or args.native):
        parser.error(
            "--update needs complete results: not with --quick, --builds, --only, --cases, --native"
        )
    return args


def select(args: argparse.Namespace) -> list[Check]:
    """The checks that were asked for; with --quick those that have a short form."""
    selected = [CHECKS[name] for name in args.checks or CHECKS]
    if not args.quick:
        return selected
    with_quick_form = [check for check in selected if check.needs(quick=True)]
    if args.checks and len(with_quick_form) < len(selected):
        lacking = [check.name for check in selected if check not in with_quick_form]
        raise Missing(f"no short form, run it without --quick: {', '.join(lacking)}")
    return with_quick_form


def is_wanted(build: str, args: argparse.Namespace) -> bool:
    is_possible = not args.native or build.startswith("rv-")
    return is_possible and (not args.builds or any(fnmatch(build, p) for p in args.builds))


def list_checks(quick: bool) -> None:
    for check in CHECKS.values():
        form = "quick and complete" if check.needs(quick=True) else "complete only"
        if check.needs(quick=True) or not quick:
            print(f"{check.name:26} {check.about}\n{'':26} {form}, results/{check.results}")


# ---- planning ------------------------------------------------------------------------------------


def plan(args: argparse.Namespace, checks: list[Check]) -> dict[Check, list[Job]]:
    """The jobs of each check, after a look at whether everything is there that they need."""
    needs = {need for check in checks for need in check.needs(args.quick, args.only)}
    needs = {(variant, program) for variant, program in needs if is_wanted(variant, args)}
    if args.build:
        build(needs, args.jobs)
    toolchain.require_programs(needs)
    jobs = {}
    for check in checks:
        jobs[check] = [
            job
            for job in check.jobs(args.quick, args.cases)
            if is_wanted(job.situation.build, args)
            and args.only in str(job)
            and job.situation.is_possible
        ]
        for job in jobs[check]:
            job.command()  # raises Missing if there is no emulator
    if args.builds or args.only or args.native:
        jobs = {check: some for check, some in jobs.items() if some}
    if args.quick:
        adapt([job for some in jobs.values() for job in some])
    return jobs


def build(needs: Iterable[tuple[str, str]], processes: int) -> None:
    """Build these (variant, program); scripts/build.sh shows the messages of the compiler."""
    programs: dict[str, list[str]] = {}
    for variant, program in sorted(needs):
        programs.setdefault(variant, []).append(program)
    for variant, names in programs.items():
        options = ["-j", str(processes), "--programs", ",".join(names)]
        if subprocess.run(["scripts/build.sh", *options, variant], check=False).returncode:
            raise RuntimeError(f"{variant} cannot be built")


def adapt(jobs: list[Job]) -> None:
    """For the short form, which also has to run with the QEMU of a distribution."""
    unknown = set()
    for job in jobs:
        job.timeout = min(job.timeout, QUICK_LIMIT)
        asked, known = job.situation, supported(job.situation)
        if known != asked:
            unknown |= set(asked.cpu_options.split(",")) - set(known.cpu_options.split(","))
            job.situation = known
    if unknown:
        print(f"this QEMU does not know {', '.join(sorted(unknown))}: checked without")


# ---- running and reporting -----------------------------------------------------------------------


def execute(jobs: dict[Check, list[Job]], processes: int, directory: Path) -> list[Check]:
    """Run everything, write the result files, and return the checks that failed."""
    failed = []
    pool = ThreadPoolExecutor(processes)
    try:
        futures = {check: [pool.submit(j.execute) for j in js] for check, js in jobs.items()}
        for check, of_check in futures.items():
            runs = [future.result() for future in of_check]
            verdict = check.judge(zip(jobs[check], runs, strict=True))
            result_files.write(check.results, check.header.split(","), verdict.rows, directory)
            report(check, runs, verdict)
            if verdict.failures:
                failed.append(check)
    finally:
        pool.shutdown(cancel_futures=True)
    return failed


def report(check: Check, runs: list[Run], verdict: Verdict) -> None:
    """Print the line for a check, and for a failure what is wrong and how to repeat the run."""
    effort = f"{len(runs)} runs, {sum(r.seconds for r in runs):.0f} s one after the other"
    if not verdict.failures:
        print(f"ok      {check.name:26} {verdict.summary} ({effort})", flush=True)
        return
    print(f"FAILED  {check.name:26} {len(verdict.failures)} failures ({effort})")
    shutil.rmtree(LOGS / check.name, ignore_errors=True)
    for number, failure in enumerate(verdict.failures, 1):
        save_output(LOGS / check.name / f"{number}.txt", failure)
        if number > SHOWN_FAILURES:
            continue
        job, _, problem = failure
        print(f"        {job}: {problem}" if job else f"        {problem}")
        if job:
            print(f"          repeat: {job.repeat()}")
    if len(verdict.failures) > SHOWN_FAILURES:
        print(f"        and {len(verdict.failures) - SHOWN_FAILURES} more")
    print(f"        output: build/logs/{check.name}/", flush=True)


def save_output(path: Path, failure: Failure) -> None:
    """Everything about a failed run in one file."""
    job, r, problem = failure
    text = f"{problem}\n"
    if job and r:
        text = f"{job}: {problem}\n{job.repeat()}\n\n{r.output}\n{r.errors}"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, errors="surrogateescape")


def main() -> int:
    args = parse_arguments()
    if args.list:
        list_checks(args.quick)
        return 0
    os.chdir(toolchain.REPO)
    toolchain.native_bits = args.native
    checks = select(args)
    if args.list_builds:
        builds = {variant for check in checks for variant, _ in check.needs(args.quick, args.only)}
        print("\n".join(sorted(variant for variant in builds if is_wanted(variant, args))))
        return 0
    jobs = plan(args, checks)
    if not jobs:
        raise Missing("these checks have no such run")
    print(f"{sum(map(len, jobs.values()))} runs, {args.jobs} at a time", flush=True)
    kind = "native" if args.native else "quick" if args.quick else ""
    failed = execute(jobs, args.jobs, result_files.NEW / kind)
    if failed:
        names = ", ".join(check.name for check in failed)
        print(f"{len(failed)} of {len(jobs)} checks failed: {names}")
        return 1
    print(f"all {len(jobs)} checks passed")
    if args.update:
        result_files.publish(check.results for check in checks)
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
