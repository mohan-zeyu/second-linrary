# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""What all checks share: the situations in which programs run, jobs, and the class Check."""

import functools
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from toolchain import DISABLE_RVV, Run, Situation, quote, run

Row = list[object]

# ---- situations ----------------------------------------------------------------------------------

# What the vector extension leaves open: elements behind the end of a vector or masked off may
# become ones instead of keeping their values, and vsetvl may return less than the maximum.
ONES = "rvv_ta_all_1s=true,rvv_ma_all_1s=true"
HALF = "rvv_vl_half_avl=true"

GCC, CLANG = "rv-rvv-gcc", "rv-rvv-clang"
LENGTHS = (128, 256, 512, 1024)
VECTORS = [Situation(build, vlen) for build in (GCC, CLANG) for vlen in LENGTHS]
SWITCHED_OFF = Situation(GCC, 256, environment=DISABLE_RVV)
NO_VECTORS = Situation(GCC)  # the same programs on a processor without V
SCALAR_GCC, SCALAR_CLANG = Situation("rv-scalar-gcc"), Situation("rv-scalar-clang")
TRAPS = Situation("rv-rvv-gcc-ubsan", 256)  # undefined behaviour ends the program
SSE, X86_SCALAR, NEON = Situation("x86-sse"), Situation("x86-scalar"), Situation("a64-neon")
OTHER_ARCHITECTURES = [SSE, X86_SCALAR, NEON]


def with_kernels(build: str) -> list[Situation]:
    """Every situation in which a build with RVV kernels is tried."""
    return [
        *(Situation(build, vlen) for vlen in LENGTHS),
        Situation(build, 128, ONES),
        Situation(build, 256, HALF),
        Situation(build, 512, f"{ONES},{HALF}"),
        Situation(build),
        Situation(build, 256, environment=DISABLE_RVV),
    ]


EVERYWHERE = [*with_kernels(GCC), *with_kernels(CLANG), TRAPS, SCALAR_GCC, *OTHER_ARCHITECTURES]


SHORT_PROGRAM = "gf_methods"  # runs in no time


@functools.cache
def knows_option(build: str, option: str) -> bool:
    """Whether this version of QEMU has such a property of its processor."""
    return run(Situation(build, 128, option).command(SHORT_PROGRAM, 8, "-A", "-L")).status == 0


def supported(situation: Situation) -> Situation:
    """The situation without the options that this version of QEMU does not know."""
    if not situation.cpu_options:
        return situation
    known = [o for o in situation.cpu_options.split(",") if knows_option(situation.build, o)]
    return Situation(situation.build, situation.vlen, ",".join(known), situation.environment)


# ---- jobs ----------------------------------------------------------------------------------------

HOUR = 3600


@dataclass
class Job:
    """One run of a test program."""

    situation: Situation
    program: str
    arguments: tuple[object, ...] = ()
    label: str = ""  # what the check calls it
    timeout: float = 2 * HOUR
    merge: bool = False  # standard error belongs to the output

    def needs(self) -> list[tuple[str, str]]:
        """The programs that must have been built, as (build, program)."""
        programs = [self.program, *([SHORT_PROGRAM] if self.situation.cpu_options else [])]
        return [(self.situation.build, program) for program in programs]

    def command(self) -> list[str]:
        return self.situation.command(self.program, *self.arguments)

    def execute(self) -> Run:
        return run(self.command(), self.timeout, self.merge)

    def repeat(self) -> str:
        """What the user types to run it alone."""
        return quote(self.command())

    def __str__(self) -> str:
        words = [self.program, *map(str, self.arguments)]
        return f"{self.situation.build} [{self.situation}] {self.label or ' '.join(words)}"


# ---- checks --------------------------------------------------------------------------------------

# What failed and why; without a job if only the comparison of several runs shows it.
Failure = tuple[Job | None, Run | None, str]


@dataclass
class Verdict:
    """What a check found."""

    rows: list[Row] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    summary: str = ""


class Check:
    """A list of jobs, and what must come out."""

    name: str
    about: str
    results: str  # file in results/
    header: str  # its columns

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        """The runs; none if the check has no quick form. cases: of the checks with random cases."""
        raise NotImplementedError

    def needs(self, quick: bool, only: str = "") -> list[tuple[str, str]]:
        """The programs that must have been built, as (build, program), for the runs whose names
        contain this text."""
        return [need for job in self.jobs(quick, None) if only in str(job) for need in job.needs()]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        """Rows for the result file, and what is wrong with this run, or an empty string."""
        raise NotImplementedError

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        """A summary, and what is wrong between the rows, after every run was fine by itself."""
        raise NotImplementedError

    def judge(self, finished: Iterable[tuple[Job, Run]]) -> Verdict:
        """The rows of all runs, and every failure; a check without results has failed."""
        verdict = Verdict()
        columns = len(self.header.split(","))
        for job, r in finished:
            rows, problem = self.examine(job, r)
            if not problem and r.status:
                problem = f"exit status {r.status}: {r.last_line()}"
            if not problem and not rows:
                problem = f"no results: {r.last_line()}"
            if not problem and any(len(row) != columns for row in rows):
                problem = f"unexpected output: {r.last_line()}"
            if problem:
                verdict.failures.append((job, r, problem))
            verdict.rows += rows
        if not verdict.rows and not verdict.failures:
            verdict.failures.append((None, None, "no results"))
        if not verdict.failures:
            verdict.summary, problems = self.conclude(verdict.rows)
            verdict.failures += [(None, None, problem) for problem in problems]
        return verdict


class RandomCases(Check):
    """A program that compares random cases; its last line says how many and how many failed."""

    program: str
    arguments: str  # of the program, with {cases} and {seed}
    cases_for_riscv: int  # in the quick form
    cases_for_others: int
    complete_cases: int
    header = "build,situation,seed,rc,comparisons,failed,one_pass_kernels"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        """Every situation has a seed of its own, so more cases are tried."""
        jobs = []
        for seed, s in enumerate(EVERYWHERE, 1):
            if quick and s == SCALAR_GCC:
                continue
            number = self.complete_cases
            if quick:
                is_riscv = s.architecture == "riscv64"
                number = self.cases_for_riscv if is_riscv else self.cases_for_others
            arguments = self.arguments.format(cases=cases or number, seed=seed).split()
            jobs.append(Job(s, self.program, tuple(arguments), f"seed {seed}"))
        return jobs

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        last = r.last_line()
        counts = re.search(r"(\d+) (?:checks|comparisons), (\d+) failed", last)
        kernels = re.search(r"kernels: ([^,]+)", last)
        if not counts or not kernels:
            return [], f"exit status {r.status}, no result: {last}"
        s, seed = job.situation, job.label.removeprefix("seed ")
        row = [s.build, s, seed, r.status, *counts.groups(), kernels[1]]
        if counts[1] == "0":
            return [row], "nothing was compared"
        if counts[2] != "0":
            return [row], r.output.splitlines()[0]
        if (kernels[1] in ("RVV", "yes")) != s.uses_rvv:
            return [row], f"RVV kernels expected: {s.uses_rvv}; {last}"
        return [row], ""

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        return f"{sum(int(row[4]) for row in rows):,} comparisons in {len(rows)} situations", []
