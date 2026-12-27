#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
"""Plant mistakes in copies of the sources, one at a time, and see whether the checks notice them.

tests/mistakes.toml is the list: which text in which file becomes which other text, and which checks
have to fail then. The text has to occur exactly once; if it does not, the code has changed, and the
list has to follow it.

The checks run on unchanged sources first, where they have to pass. Each mistake then gets a copy of
these sources and of all that was built from them, build/mistakes/<name>/, so that only the files
that depend on the change are built again. A mistake that does not compile and a check that cannot
run or finds no end are errors of this test: they do not count as noticed.

The result is build/results/mistakes.csv, the output of the checks is in build/logs/mistakes/. The
exit status is 1 unless every mistake was noticed.

This program is the same in the repositories pocketfft-rvv and gf-complete-rvv.
"""

import argparse
import contextlib
import itertools
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import tomllib
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from toolchain import relative

LIST = toolchain.REPO / "tests/mistakes.toml"
WORK = toolchain.BUILD / "mistakes"
UNCHANGED = WORK / "unchanged"  # stays, so that the next run finds everything built
LOGS = toolchain.BUILD / "logs/mistakes"
RESULT = "mistakes.csv"
HEADER = ("name", "file", "mistake", "found by", "message")
TIME_LIMIT = 600  # seconds for one check of one mistake, which needs a minute at most

# A check that fails says so in a line that begins with this word, and what is wrong in that line or
# in indented lines below it.
FAILURE = re.compile(r"^FAILED\b.*", re.MULTILINE | re.DOTALL)
# What it says about a program that came to no result, so that nothing was compared.
NO_RESULT = re.compile(r"no end after|exit status 12[4-7]\b|the build fails")


@dataclass(frozen=True)
class Mistake:
    """An entry of the list."""

    name: str
    file: str
    what: str  # in words
    old: str
    new: str
    checks: list[str]  # names of commands; they run in this order until one of them fails
    message: str = ""  # has to be a part of what the check says, if the reason is not obvious
    sample: bool = False  # one of the few for --sample


@dataclass(frozen=True)
class Plan:
    """What tests/mistakes.toml says."""

    sources: list[str]  # the files and directories that the checks need
    checks: dict[str, str]  # commands by their names; they get -j and a number in addition
    mistakes: list[Mistake]


@dataclass(frozen=True)
class Outcome:
    """What came of a mistake."""

    status: str
    check: str = ""  # the one that failed
    message: str = ""  # what it said
    seconds: float = 0


FOUND, MISSED, ERROR = "found", "MISSED", "ERROR"


# ---- the list ------------------------------------------------------------------------------------


def read_list() -> Plan:
    try:
        content = tomllib.loads(LIST.read_text())
        mistakes = [Mistake(**entry) for entry in content["mistake"]]
        plan = Plan(content["sources"], content["checks"], mistakes)
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"{relative(LIST)}: {type(e).__name__}: {e}") from None
    if problems := list(problems_of(plan)):
        raise RuntimeError("\n  ".join([f"{relative(LIST)} does not fit the code:", *problems]))
    return plan


def problems_of(plan: Plan) -> Iterator[str]:
    """Why the list cannot be used."""
    for name, count in Counter(m.name for m in plan.mistakes).items():
        if count > 1:
            yield f"{name}: {count} mistakes have this name"
    for m in plan.mistakes:
        path = toolchain.REPO / m.file
        count = path.read_text().count(m.old) if path.is_file() else 0
        if count != 1:
            yield f"{m.name}: {m.file} has the text to change {count} times instead of once"
        if m.old == m.new:
            yield f"{m.name}: changes nothing"
        if not m.checks or not set(m.checks) <= set(plan.checks):
            yield f"{m.name}: checks {m.checks}; there are {list(plan.checks)}"


# ---- running checks ------------------------------------------------------------------------------


class Commands:
    """Runs commands, several at a time, each in a process group of its own."""

    def __init__(self) -> None:
        self.running: set[int] = set()

    def run(self, command: str, directory: Path, log: Path) -> tuple[int, str]:
        """Exit status and output of a command, which the log keeps, too."""
        p = subprocess.Popen(
            shlex.split(command),
            cwd=directory,
            # the checks have to notice a mistake, not the compiler that warns of an unused variable
            env={**os.environ, "WERROR": ""},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.running.add(p.pid)
        try:
            output = p.communicate(timeout=TIME_LIMIT)[0].decode(errors="replace")
        except subprocess.TimeoutExpired:
            self.stop(p.pid)
            output = p.communicate()[0].decode(errors="replace")
            output += f"\nno end after {TIME_LIMIT} s\n"
        finally:
            self.running.discard(p.pid)
        with log.open("a") as f:
            f.write(f"$ {command}\n{output}\nexit status {p.returncode}\n\n")
        return p.returncode, output

    def stop(self, *groups: int) -> None:
        """End these commands, or all, together with everything that they have started."""
        for group in groups or list(self.running):
            with contextlib.suppress(ProcessLookupError):  # it has just ended by itself
                os.killpg(group, signal.SIGKILL)


def judge(status: int, output: str, expected: str) -> tuple[str, str]:
    """What it means that a check ended like this, and its message."""
    if status == 0:
        return MISSED, ""
    failure = FAILURE.search(output)
    if not failure:
        return ERROR, (output.strip().splitlines() or [f"exit status {status}"])[-1]
    first, *others = failure[0].splitlines()
    indented = [line.strip() for line in itertools.takewhile(lambda s: s.startswith("  "), others)]
    problem = itertools.takewhile(lambda line: not line.startswith("repeat:"), indented)
    message = ": ".join(itertools.islice(problem, 2)) or first.removeprefix("FAILED").strip()
    if expected:
        return (FOUND if expected in failure[0] else ERROR), message
    return (ERROR if NO_RESULT.search(failure[0]) else FOUND), message


# ---- copies of the sources -----------------------------------------------------------------------


def copy(path: Path, to: Path) -> None:
    """Copy a file or a directory with the times of the files, which tell `make` what is new."""
    if path.is_dir():
        shutil.copytree(path, to, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    else:
        shutil.copy2(path, to)


def remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def renew_unchanged(sources: Iterable[str]) -> None:
    """Bring the copy without a mistake up to date, and remove the others."""
    UNCHANGED.mkdir(parents=True, exist_ok=True)
    for path in (*WORK.iterdir(), *UNCHANGED.iterdir()):
        if path not in (UNCHANGED, UNCHANGED / "build"):
            remove(path)
    for name in sources:
        copy(toolchain.REPO / name, UNCHANGED / name)


def check_unchanged(commands: Commands, plan: Plan, names: list[str], jobs: int) -> None:
    """Every check has to pass before a mistake is planted. This builds everything, too."""
    renew_unchanged(plan.sources)
    log = LOGS / "unchanged.txt"
    start = time.monotonic()
    for name in names:
        status, output = commands.run(f"{plan.checks[name]} -j {jobs}", UNCHANGED, log)
        if status:
            _, message = judge(status, output, "")
            raise RuntimeError(
                f"{name} fails without a mistake: {message} (all output: {relative(log)})"
            )
    seconds = time.monotonic() - start
    print(f"unchanged sources: {len(names)} checks pass ({seconds:.0f} s)", flush=True)


def plant(commands: Commands, plan: Plan, mistake: Mistake, keep: bool) -> Outcome:
    """Make the mistake in a copy, and run its checks until one of them fails."""
    start = time.monotonic()
    directory = WORK / mistake.name
    copy(UNCHANGED, directory)
    file = directory / mistake.file
    file.write_text(file.read_text().replace(mistake.old, mistake.new))
    status = check = message = ""
    for check in mistake.checks:
        result = commands.run(f"{plan.checks[check]} -j 1", directory, log_of(mistake))
        status, message = judge(*result, mistake.message)
        if status != MISSED:
            break
    if status == FOUND and not keep:
        shutil.rmtree(directory)
    return Outcome(status, check, message, time.monotonic() - start)


# ---- the program ---------------------------------------------------------------------------------


def log_of(mistake: Mistake) -> Path:
    return LOGS / f"{mistake.name}.txt"


def parse_arguments() -> argparse.Namespace:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("names", nargs="*", metavar="name", help="only these mistakes")
    parser.add_argument("--sample", action="store_true", help="only a few, as in the CI")
    parser.add_argument("--list", action="store_true", help="look at the list and print it")
    parser.add_argument("--keep", action="store_true", help="keep the copies of noticed mistakes")
    parser.add_argument(
        "--update", action="store_true", help="copy the result to results/ if all were noticed"
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=os.cpu_count(), help="mistakes at a time (%(default)s)"
    )
    args = parser.parse_args()
    if args.update and (args.names or args.sample):
        parser.error("--update needs all mistakes: not with names or --sample")
    return args


def select(args: argparse.Namespace, plan: Plan) -> list[Mistake]:
    if unknown := set(args.names) - {m.name for m in plan.mistakes}:
        raise RuntimeError(f"no such mistake: {', '.join(sorted(unknown))}; see --list")
    chosen = [m for m in plan.mistakes if m.name in args.names or not args.names]
    return [m for m in chosen if m.sample or not args.sample]


def report(mistake: Mistake, outcome: Outcome) -> None:
    line = f"{outcome.status:7} {mistake.name}: {mistake.file}: {mistake.what}"
    if outcome.status == FOUND:
        print(f"{line} -> {outcome.check} ({outcome.seconds:.0f} s)", flush=True)
        return
    print(line)
    if outcome.status == ERROR:
        print(f"        {outcome.check}: {outcome.message}")
    print(f"        output: {relative(log_of(mistake))}", flush=True)


def try_all(plan: Plan, mistakes: list[Mistake], jobs: int, keep: bool) -> list[Outcome]:
    """The outcomes in the order of the mistakes; each one is reported when it is there."""
    commands = Commands()
    pool = ThreadPoolExecutor(jobs)
    outcomes = []
    try:
        needed = dict.fromkeys(check for m in mistakes for check in m.checks)
        check_unchanged(commands, plan, list(needed), jobs)
        for mistake, outcome in zip(
            mistakes, pool.map(lambda m: plant(commands, plan, m, keep), mistakes), strict=True
        ):
            report(mistake, outcome)
            outcomes.append(outcome)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        commands.stop()
    return outcomes


def main() -> int:
    args = parse_arguments()
    plan = read_list()
    mistakes = select(args, plan)
    if args.list:
        for m in mistakes:
            print(f"{m.name}: {m.file}: {m.what} -> {', '.join(m.checks)}")
        return 0
    if not mistakes:
        raise RuntimeError("the list has no such mistake")
    shutil.rmtree(LOGS, ignore_errors=True)
    LOGS.mkdir(parents=True)
    start = time.monotonic()
    outcomes = try_all(plan, mistakes, args.jobs, args.keep)
    rows = [
        (m.name, m.file, m.what, o.check if o.status == FOUND else o.status, o.message)
        for m, o in zip(mistakes, outcomes, strict=True)
    ]
    result_files.write(RESULT, HEADER, rows)
    count = Counter(outcome.status for outcome in outcomes)
    words = f"{count[FOUND]} of {len(mistakes)} mistakes were noticed"
    if count[ERROR]:
        words += f", {count[ERROR]} could not be tried"
    print(f"{words} ({time.monotonic() - start:.0f} s)")
    if count[FOUND] < len(mistakes):
        return 1
    if args.update:
        result_files.publish([RESULT])
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
