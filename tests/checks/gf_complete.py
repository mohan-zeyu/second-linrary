# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Checks of gf-complete: its kernels, its choice of kernels, its own unit test."""

import re
from collections import defaultdict

from toolchain import DISABLE_RVV, Run, Situation, quote, run

from .base import (
    CLANG,
    GCC,
    NO_VECTORS,
    OTHER_ARCHITECTURES,
    SCALAR_CLANG,
    SCALAR_GCC,
    SWITCHED_OFF,
    VECTORS,
    Check,
    Job,
    RandomCases,
    Row,
)


def environment_label(situation: Situation) -> str:
    return situation.environment if situation.environment == DISABLE_RVV else "default"


class RegionKernels(Check):
    name = "region-kernels"
    about = "every region method of gf-complete against a multiplication bit by bit"
    results = "region_kernels.csv"
    header = "build,vlen,rvv_env,rc,w,method,multipliers,cases,bytes_compared,mismatches,hash"

    # The kernels for SSE and NEON want source and destination equally aligned.  With this variable
    # a build without them leaves out the same cases, so that the hashes can be compared.
    CONGRUENT = "GF_REGION_CHECK_CONGRUENT_ONLY=1"

    def situations(self, quick: bool) -> list[Situation]:
        if quick:
            others = [Situation(s.build, environment=self.CONGRUENT) for s in OTHER_ARCHITECTURES]
            return [*VECTORS, SWITCHED_OFF, NO_VECTORS, SCALAR_GCC, *others]
        return [*VECTORS, SWITCHED_OFF, SCALAR_GCC, SCALAR_CLANG]

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        mode = "quick" if quick else "full"
        return [
            Job(s, "gf_region_check", (w, mode))
            for w in (32, 16, 8, 4)  # the longest runs first
            for s in self.situations(quick)
        ]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        s = job.situation
        first = [s.build, s.vlen or "-", environment_label(s), r.status]
        # w,method,region_fn,multipliers,cases,bytes_compared,mismatches,hash
        lines = [line.split(",") for line in r.output.splitlines() if re.match(r"\d+,", line)]
        rows = [[*first, w, method, *rest] for w, method, _, *rest in lines]
        kernels = re.search(r"^rvv=(-?\d) ", r.errors, re.MULTILINE)
        if any(row[-2] != "0" for row in rows):
            return rows, f"wrong products: {r.last_line()}"
        if any(row[-3] == "0" for row in rows):
            return rows, "nothing was compared for some of the methods"
        if rows and (not kernels or (kernels[1] == "1") != s.uses_rvv):
            return rows, f"RVV kernels expected: {s.uses_rvv}; {r.last_line()}"
        return rows, ""

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        # The methods without SIMD are the scalar twins of the others: they have the same hash.
        hashes = defaultdict(set)
        for build, _, _, _, w, method, *_, digest in rows:
            congruent = not str(build).startswith("rv")
            hashes[w, method.removesuffix("-NOSIMD"), congruent].add(digest)
        different = [f"w={w} {m}: outputs differ" for (w, m, _), h in hashes.items() if len(h) > 1]
        methods = len({(w, method) for w, method, _ in hashes})
        compared = sum(float(row[8]) for row in rows)
        text = f"{methods} methods, each with one output, {compared:.2e} bytes compared"
        return text, different


class ExhaustiveMultipliers(RegionKernels):
    name = "region-kernels-exhaustive"
    about = "the default methods for w = 16 and 32 with 65,536 multipliers"
    results = "region_kernels_exhaustive.csv"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        situations = [] if quick else [*VECTORS, SWITCHED_OFF, SCALAR_GCC]
        return [Job(s, "gf_region_check", (w, "exhaustive")) for w in (32, 16) for s in situations]


class RegionFunctions(RandomCases):
    name = "region-functions"
    about = "gf-complete's functions for many regions, called directly, with random arguments"
    results = "region_functions.csv"
    program = "gf_regions_test"
    arguments = "{seed} {cases}"
    cases_for_riscv = 1200
    cases_for_others = 5000
    complete_cases = 10000


# The methods of gf_region_check for which there is an RVV kernel, by word size.
METHODS_WITH_KERNEL = {
    "4": ("DEFAULT", "TABLE"),
    "8": ("DEFAULT", "SPLIT-8-4", "BYTWO_b"),
    "16": ("DEFAULT", "SPLIT-16-4"),
    "32": ("DEFAULT", "SPLIT-32-4"),
}


class KernelChoice(Check):
    name = "kernel-choice"
    about = "which function gf-complete chooses for each method"
    results = "kernel_choice.csv"
    header = "build,vlen,rvv_env,w,method,region_fn"

    BUILD = "rv-rvv-gcc-dbg"  # knows the names of the functions

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        if quick:
            return []
        switched_off = Situation(self.BUILD, 256, environment=DISABLE_RVV)
        situations = [Situation(self.BUILD, 256), switched_off, Situation(self.BUILD)]
        return [
            Job(s, "gf_region_check", (w, "quick")) for s in situations for w in METHODS_WITH_KERNEL
        ]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        s = job.situation
        first = [s.build, s.vlen or "no-V-cpu", environment_label(s)]
        lines = [line for line in r.output.splitlines() if re.match(r"\d", line)]
        rows = [[*first, *line.split(",")[:3]] for line in lines]
        for *_, w, method, function in rows:
            expected = s.uses_rvv and method in METHODS_WITH_KERNEL[w]
            if function.endswith("_rvv") != expected:
                return rows, f"w={w} {method} uses {function}"
        return rows, ""

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        kernels = sum(str(row[-1]).endswith("_rvv") for row in rows)
        return f"{kernels} methods with an RVV kernel, where V may be used and nowhere else", []


class GfUnit(Check):
    name = "gf-unit"
    about = "gf-complete's own unit test, for every method that gf_methods lists"
    results = "gf_unit.csv"
    header = "build,vlen,w,gf_unit_args,rc,unexpected_output_lines"

    def situations(self, quick: bool) -> list[Situation]:
        if quick:
            return [Situation(GCC, 256)]
        lengths = [Situation(GCC, vlen) for vlen in (128, 256, 512)]
        return [s for s in (*lengths, Situation(CLANG, 256), SCALAR_GCC) if s.is_possible]

    def needs(self, quick: bool, only: str = "") -> list[tuple[str, str]]:
        """Those of all runs: jobs() has to ask gf_methods what there is to run."""
        programs = ("gf_unit", "gf_methods")
        return [(s.build, program) for s in self.situations(quick) for program in programs]

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        # A build without gf_methods is not part of this run: run.py has looked for those that are.
        built = [s for s in self.situations(quick) if s.program("gf_methods").exists()]
        jobs = []
        for s in built:
            for w in (4, 8, 16, 32) if quick else (4, 8, 16, 32, 64, 128):
                tests = self.list_of_tests(s, w)
                if quick:
                    tests = [f"{w} A 1 -", *(t for t in tests if self.is_mapped_otherwise(t))]
                jobs += [Job(s, "gf_unit", tuple(t.split()), merge=True) for t in tests]
        return jobs

    @staticmethod
    def is_mapped_otherwise(test: str) -> bool:
        """Whether the regions have the alternate mapping. No RVV kernel knows it, so gf-complete
        has to refuse such a field or to use scalar code."""
        return "SPLIT" in test and "ALTMAP" in test

    @staticmethod
    def list_of_tests(s: Situation, w: int) -> list[str]:
        """The arguments of gf_unit with which `make check` calls it for this word size."""
        r = run(s.command("gf_methods", w, "-A", "-U"))
        tests = re.findall(r"gf_unit (.*)", r.output)
        if r.status or not tests:
            raise RuntimeError(f"{quote(r.command)}: exit status {r.status}: {r.last_line()}")
        return tests

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        s = job.situation
        expected = re.compile(r"^(Args:|size \(bytes\))")
        lines = r.output.splitlines()
        unexpected = [line for line in lines if not expected.match(line)]
        w, arguments = job.arguments[0], " ".join(map(str, job.arguments))
        row = [s.build, s.vlen, w, arguments, r.status, len(unexpected)]
        if not lines and r.status == 0:
            return [row], "no output"
        return [row], unexpected[0] if unexpected else ""

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        rows.sort(key=lambda row: ",".join(map(str, row)))
        return f"{len(rows)} calls of gf_unit", []
