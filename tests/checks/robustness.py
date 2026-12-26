# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Programs that try what must not go wrong in unusual surroundings."""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import toolchain
from toolchain import BUILD, Run, Situation, quote, run

from .base import CLANG, GCC, NEON, NO_VECTORS, OTHER_ARCHITECTURES, SSE, TRAPS, Check, Job, Row

REGION_CHECK = "gf_region_check"


@dataclass
class Probe(Job):
    """A run, and what the result file says about it."""

    processor: str = ""  # the column cpu; empty: the vector length
    quoted: str = ""  # expression for the part of the output that the result file quotes
    required: str = ""  # has to stand in that part


@dataclass
class VectorInstructions(Probe):
    """Look for vector instructions: the objects of src/rvv have some, and no other object has."""

    def needs(self) -> list[tuple[str, str]]:
        return [(self.situation.build, REGION_CHECK)]  # built with the libraries

    def command(self) -> list[str]:
        objdump = toolchain.find_tool("riscv64-linux-gnu-objdump", "binutils-riscv64-linux-gnu")
        objects = BUILD / self.situation.build / "obj"
        of_libraries = [*objects.glob("gf/**/*.o"), *objects.glob("jerasure/**/*.o")]
        return [objdump, "-d", *map(str, sorted(of_libraries))]

    def repeat(self) -> str:
        return quote(self.command()[:2]) + f" build/{self.situation.build}/obj/gf/*.o"

    def execute(self) -> Run:
        r = run(self.command())
        found: Counter[str] = Counter()  # object: vector instructions
        name = ""
        for line in r.output.splitlines():
            if m := re.match(r"(\S+\.o):\s+file format", line):
                name = m[1]
            elif re.search(r"\tv[a-z0-9.]+\t", line):
                found[name] += 1
        kernels = {name: n for name, n in found.items() if "/rvv/" in name}
        others = [Path(name).name for name in found if name not in kernels]
        control = f"{sum(kernels.values())} V instructions in src/rvv objects"
        text = f"{' '.join(others) or 'none'} (positive control: {control})"
        failed = bool(r.status or others or not kernels)
        return Run(r.command, int(failed), text, r.errors, r.seconds)


# ---- the probes ----------------------------------------------------------------------------------


def without_undefined_behaviour() -> list[Job]:
    example = (7, 3, 8, 1, "-")
    return [
        *(
            Probe(TRAPS, REGION_CHECK, (w, "quick"), f"ubsan-trap gf_region_check w={w}")
            for w in (4, 8, 16, 32)
        ),
        Probe(TRAPS, "reed_sol_test_gf", example, "ubsan-trap reed_sol_test_gf 7 3 8"),
    ]


def without_vectors() -> list[Job]:
    """The programs with RVV kernels on a processor without V."""
    label = "RVV binary on CPU without V"
    flag = {"processor": "v=false", "quoted": r"rvv=-?\d", "required": "rvv=0"}
    verified = {"processor": "v=false", "quoted": r"verify=\w+", "required": "verify=OK"}
    arguments = ("count", "reed_sol_van", 7, 3, 8, 65536, 2)
    name = f"{label}: jerasure encode/decode"
    return [
        *(
            Probe(NO_VECTORS, REGION_CHECK, (w, "quick"), f"{label} w={w}", **flag)
            for w in (4, 8, 16, 32)
        ),
        Probe(NO_VECTORS, "jerasure_bench", arguments, name, **verified),
    ]


def systems_with_v() -> list[Job]:
    """Every answer that a system can give to the questions about V."""
    texts = {"processor": "simulated", "quoted": r"^cpu_check: (.*)", "required": " 0 failed"}
    label = "which systems get the kernels"
    return [Probe(Situation(b, 128), "cpu_check", (), label, **texts) for b in (GCC, CLANG)]


def draft_of_v() -> list[Job]:
    """Processors with the draft 0.7.1 under a kernel that reports it as V."""
    label = "V 0.7.1 and a kernel without riscv_hwprobe"
    texts = {"processor": "simulated", "quoted": r"^v071_check: (.*)", "required": "kernels: no"}
    return [Probe(Situation(b), "v071_check", (), label, **texts) for b in (GCC, CLANG)]


def first_calls(situations: list[Situation]) -> list[Job]:
    label = "every function that can be the first call of a process"
    return [
        Probe(
            s,
            "first_call",
            (),
            label,
            processor="native" if s.architecture == "x86_64" else "emulated",
            quoted=r"^first_call: (.*)",
            required=" 0 failed",
        )
        for s in situations
    ]


def failing_allocations(situations: list[Situation], cases: int) -> list[Job]:
    texts = {"quoted": r"^alloc_check: (.*)", "required": " 0 failed"}
    label = "every allocation fails once"
    return [Probe(s, "alloc_check", (1, cases), label, **texts) for s in situations]  # seed 1


def vectors_only_in_kernels() -> list[Job]:
    label = "no V instructions outside src/rvv objects"
    return [VectorInstructions(NO_VECTORS, "", (), label, processor="objdump", quoted=".+")]


class Robustness(Check):
    name = "robustness"
    about = "undefined behaviour, no memory, no V, another V, any function as the first call"
    results = "robustness.csv"
    header = "check,build,cpu,result,detail"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        on_128 = [Situation(build, 128) for build in (GCC, CLANG, TRAPS.build)]
        if quick:
            first = [Situation(b, vlen) for b in (GCC, CLANG) for vlen in (128, 512, 0)]
            return [
                *systems_with_v(),
                *draft_of_v(),
                *first_calls([*first, *OTHER_ARCHITECTURES]),
                *failing_allocations([on_128[0], on_128[2], *OTHER_ARCHITECTURES], cases=15),
                *vectors_only_in_kernels(),
            ]
        first = [Situation(GCC, 256), Situation(CLANG, 256), TRAPS, SSE, NEON]
        return [
            *without_undefined_behaviour(),
            *without_vectors(),
            *systems_with_v(),
            *draft_of_v(),
            *first_calls(first),
            *failing_allocations(on_128, cases=15),
            *failing_allocations([SSE], cases=40),
            *vectors_only_in_kernels(),
        ]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        assert isinstance(job, Probe)
        found = re.search(job.quoted, r.output + r.errors, re.MULTILINE) if job.quoted else None
        text = found[found.lastindex or 0].replace(",", ";") if found else ""
        passed = r.status == 0 and job.required in text
        detail = text if job.processor == "objdump" else f"rc={r.status} {text}".strip()
        processor = job.processor or str(job.situation)
        row = [job.label, job.situation.build, processor, "pass" if passed else "FAIL", detail]
        return [row], "" if passed else f"exit status {r.status}: {text or r.last_line()}"

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        return f"{len(rows)} probes", []
