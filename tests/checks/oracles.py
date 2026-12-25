# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Comparisons with the libraries of other projects, whose sources stand in upstream/."""

from toolchain import Run, Situation

from .base import GCC, SCALAR_GCC, Check, Job, Row


class Oracle(Check):
    """A program that calls both libraries and prints a table of what it compared."""

    program: str
    unit: str  # of what is compared

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        if quick:
            return []
        with_vectors = [Situation(GCC, vlen) for vlen in (128, 256, 512)]
        scalar = [Situation(SCALAR_GCC.build, 256), SCALAR_GCC]  # the other library may use V
        return [Job(s, self.program) for s in [*with_vectors, *scalar]]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        s = job.situation
        first = [s.build, f"vlen={s.vlen}" if s.vlen else "no-V"]
        rows = [[*first, *line.split(",")] for line in r.output.splitlines()[1:]]
        if any(row[-2] == "0" for row in rows):
            return rows, "nothing was compared in some of the lines"
        wrong = [row for row in rows if row[-1] != "0"]
        return rows, f"differences: {','.join(map(str, wrong[0]))}" if wrong else ""

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        compared = sum(float(row[-2]) for row in rows)
        return f"{len(rows)} comparisons, {compared:.2e} {self.unit}", []


class IsalOracle(Oracle):
    name = "isal-oracle"
    about = "products, encoding and decoding against Intel ISA-L, also its RVV assembly"
    results = "isal_oracle.csv"
    header = "build,cpu,check,k,m,chunk,bytes_compared,mismatches"
    program = "isal_oracle"
    unit = "bytes"


class LiberasurecodeOracle(Oracle):
    name = "liberasurecode-oracle"
    about = "GF(2^16) against the arithmetic that is built into liberasurecode"
    results = "liberasurecode_oracle.csv"
    header = "build,cpu,check,cases,elements_compared,mismatches"
    program = "rsvand16_oracle"
    unit = "elements"
