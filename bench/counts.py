#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Executed instructions of regions, of whole calls and of ISA-L, for several architectures.

QEMU counts exactly and the same every time. The numbers are per byte: the difference of a run with
N repetitions and one with a single repetition, divided by N - 1 and by the bytes that a repetition
processes; start-up and tables that are made once cancel. Each program checks or hashes its result.
An instruction count compares work, not time: see bench/cycles.py.

  regions        every region kernel, by vector length and compiler
  jerasure       encoding and decoding, by code, chunk size, vector length and compiler
  architectures  the same benchmarks on x86-64, AArch64 and riscv64
  classes        what kinds of instructions the RVV kernels consist of
  upstream       calls of these libraries and of upstream's, on RISC-V without V, x86-64 and AArch64
  isal           Reed-Solomon encode: ISA-L's RVV assembly and this gf-complete
  isal-classes   the comparison with ISA-L in tests/isal_oracle.c: proof that ISA-L used vectors

Needs the builds of `bench/counts.py --list-builds` (scripts/build.sh), plugins/build.sh, and for
the last three the sources of scripts/fetch_upstream.sh. Results go to build/results/.
"""

import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from toolchain import DISABLE_RVV, Situation, count_instructions

KIB, MIB = 1 << 10, 1 << 20
CLASSES = ["scalar", "vsetvl", "vload", "vstore", "vgather", "valu"]
SCALAR_BUILDS = ("rv-scalar-gcc", "rv-scalar-clang")
RVV_BUILDS = ("rv-rvv-gcc", "rv-rvv-clang")
COMPILERS = {"gcc": "gcc14", "clang": "clang18"}  # of the builds for riscv64

Row = list[object]


@dataclass
class Task:
    """One row of a result file."""

    label: str
    needs: list[tuple[str, str]]  # (build, program)
    measure: Callable[[], Row]


@dataclass
class Table:
    """A result file, and what has to be measured for it."""

    header: str
    tasks: list[Task]


def per_repetition(
    situation: Situation, command: Callable[[int], tuple], repetitions: int
) -> tuple[dict[str, float], str]:
    """The instructions of one repetition, and what the longer run printed.

    command(n) is the program and its arguments for n repetitions.
    """
    once, _ = count_instructions(situation, *command(1))
    often, output = count_instructions(situation, *command(repetitions))
    return {name: (often[name] - once[name]) / (repetitions - 1) for name in once}, output


def repetitions_for(nbytes: int, total: int = 8 * MIB, most: int = 4097) -> int:
    """So many that about total bytes are processed, but at least 3."""
    return max(3, min(most, total // nbytes + 1))


def describe(build: str, vlen: int) -> list[object]:
    """The columns build, isa, compiler, kind and vlen."""
    isa, kind, *compiler = build.split("-")
    name = COMPILERS[compiler[0]] if compiler else {"x86": "gcc13", "a64": "gcc14"}[isa]
    return [build, isa, name, kind, vlen if kind == "rvv" else "-"]


# ---- regions and jerasure ------------------------------------------------------------------------

REGION_HEADER = "build,isa,compiler,kind,vlen,w,method,xor,bytes,reps,insns_per_byte,output"
JERASURE_HEADER = (
    "build,isa,compiler,kind,vlen,technique,k,m,w,chunk,packetsize,phase,iters,"
    "insns_per_data_byte,output"
)


def region(build: str, vlen: int, w: int, method: str, xor: int, nbytes: int) -> Task:
    """One region function (bench/gf_region_bench.c)."""
    repetitions = repetitions_for(nbytes)
    key = [*describe(build, vlen), w, method, xor, nbytes, repetitions]

    def measure() -> Row:
        counts, output = per_repetition(
            Situation(build, vlen),
            lambda n: ("gf_region_bench", "count", w, method, nbytes, n, xor),
            repetitions,
        )
        return [*key, f"{counts['total'] / nbytes:.4f}", output.split("hash=")[-1]]

    return Task(f"{build} {vlen} w={w} {method}", [(build, "gf_region_bench")], measure)


def jerasure(
    build: str, vlen: int, technique: str, k: int, m: int, w: int, chunk: int, phase: str
) -> Task:
    """Encoding or decoding (bench/jerasure_bench.c)."""
    data = k * chunk
    repetitions = repetitions_for(data, most=513)
    packet = min(2048, chunk // w) if technique == "cauchy_good" else 2048
    shown = packet if technique == "cauchy_good" else "-"
    key = [*describe(build, vlen), technique, k, m, w, chunk, shown, phase, repetitions]
    name = f"{technique}:{phase}"

    def measure() -> Row:
        counts, output = per_repetition(
            Situation(build, vlen),
            lambda n: ("jerasure_bench", "count", name, k, m, w, chunk, n, packet),
            repetitions,
        )
        return [*key, f"{counts['total'] / data:.4f}", output.split("coding_hash=")[-1]]

    return Task(f"{build} {vlen} {name} {k}+{m} w={w}", [(build, "jerasure_bench")], measure)


def region_table() -> Table:
    sizes = (4 * KIB, 64 * KIB, MIB)
    tasks = []
    for build in SCALAR_BUILDS:
        methods = [
            (w, m) for w in (4, 8, 16, 32) for m in ("DEFAULT", "NOSIMD") if w > 4 or m[0] == "D"
        ]
        tasks += [region(build, 128, w, m, x, n) for w, m in methods for x in (0, 1) for n in sizes]
        tasks += [region(build, 128, 8, "XOR", 1, n) for n in sizes]
    for build in RVV_BUILDS:
        for vlen in (128, 256, 512, 1024):
            words = (4, 8, 16, 32)
            tasks += [
                region(build, vlen, w, "DEFAULT", x, n)
                for w in words
                for x in (0, 1)
                for n in sizes
            ]
            tasks += [region(build, vlen, 8, "XOR", 1, n) for n in sizes]
    return Table(REGION_HEADER, tasks)


def jerasure_table() -> Table:
    tasks = []
    lengths = [(build, 128) for build in SCALAR_BUILDS]
    lengths += [(build, vlen) for build in RVV_BUILDS for vlen in (128, 256, 512)]
    for build, vlen in lengths:
        for phase in ("enc", "dec"):
            for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (10, 4)):
                for chunk in (4 * KIB, 64 * KIB, MIB):
                    for technique in ("reed_sol_van", "cauchy_good"):
                        tasks.append(jerasure(build, vlen, technique, k, m, 8, chunk, phase))
            for k, m in ((4, 2), (7, 3)):
                for w in (16, 32):
                    tasks.append(jerasure(build, vlen, "reed_sol_van", k, m, w, MIB, phase))
            tasks.append(jerasure(build, vlen, "reed_sol_r6_op", 4, 2, 8, MIB, phase))
    return Table(JERASURE_HEADER, tasks)


OTHER_ARCHITECTURES = [
    *((build, 0) for build in ("x86-sse", "x86-scalar", "a64-neon", "a64-scalar")),
    ("rv-scalar-gcc", 128),
    *(("rv-rvv-gcc", vlen) for vlen in (128, 256, 512)),
]


def region_table_of_architectures() -> Table:
    tasks = []
    for build, vlen in OTHER_ARCHITECTURES:
        tasks += [region(build, vlen, w, "DEFAULT", x, MIB) for w in (8, 16, 32) for x in (0, 1)]
        tasks.append(region(build, vlen, 8, "XOR", 1, MIB))
    return Table(REGION_HEADER, tasks)


def jerasure_table_of_architectures() -> Table:
    tasks = [
        jerasure(build, vlen, technique, k, m, 8, MIB, phase)
        for build, vlen in OTHER_ARCHITECTURES
        for k, m in ((4, 2), (7, 3))
        for phase in ("enc", "dec")
        for technique in ("reed_sol_van", "cauchy_good")
    ]
    return Table(JERASURE_HEADER, tasks)


# ---- classes of instructions ---------------------------------------------------------------------


def class_table() -> Table:
    kernels = [(8, "DEFAULT", 0), (8, "XOR", 1), *((w, "DEFAULT", 1) for w in (4, 8, 16, 32))]

    def task(build: str, vlen: int, w: int, method: str, xor: int) -> Task:
        def measure() -> Row:
            counts, _ = per_repetition(
                Situation(build, vlen),
                lambda n: ("gf_region_bench", "count", w, method, MIB, n, xor),
                repetitions=9,
            )
            numbers = [f"{counts[c] / MIB:.4f}" for c in ("total", *CLASSES)]
            return [build, vlen, f"w{w}-{method}-xor{xor}", MIB, *numbers]

        return Task(f"{build} {vlen} w={w}", [(build, "gf_region_bench")], measure)

    header = ",".join(["build,vlen,bench,bytes,per_byte_total", *CLASSES])
    tasks = [task(b, vlen, *k) for b in RVV_BUILDS for vlen in (128, 256, 512) for k in kernels]
    return Table(header, tasks)


# ---- upstream's libraries ------------------------------------------------------------------------

# What applications call often: first with data, then to prepare for that.  R: the repetitions.
UPSTREAM_CALLS = {
    "ec_shapes": """
        encode 2 1 8 4096 R             encode 2 2 8 256 R           encode 4 2 8 4096 R
        encode 7 3 8 4096 R             encode 7 3 8 65536 R         encode 10 4 16 104832 R
        encode 7 3 32 65536 R           decode 2 1 8 1024 R 0        decode 4 2 8 1024 R 0
        decode 7 3 8 4096 R 0           decode 7 3 8 4096 R 0,1      decode 7 3 8 4096 R 0,8,9
        decode 7 3 8 65536 R 0,1,2      raid6 8 2 8 4096 R           schedule 7 3 8 16384 R 0 2048
        unschedule 7 3 8 16384 R 0 2048              unschedule 7 3 8 16384 R 0,1 2048
        unschedule 7 3 8 1048576 R 0,1 2048          bits 10 4 4 106496 R 0 1024
        unbits 10 4 4 106496 R 0,1 1024              multiply 1 1 8 64 R
        decode 2 1 8 64 R 2             decode 2 1 8 256 R 0         decode 2 1 8 4096 R 2
        decode 2 2 8 64 R 1,3           decode 4 2 8 512 R 0,1       schedule 7 3 8 64 R 0 8
        bits 7 3 8 64 R 0 8
        multiply 1 1 8 4096 R           multiply 1 1 16 4096 R       multiply 1 1 32 4096 R
        xor 1 1 8 64 R                  xor 1 1 8 4096 R
        """,
    "ec_setup": """
        parity 2 1 8 64 R               parity 7 3 8 4096 R          double 1 1 8 64 R
        double 1 1 8 4096 R             vandermonde 7 3 8 64 R       vandermonde 10 4 16 64 R
        cauchy 7 3 8 64 R               invert 7 3 8 64 R            smart 4 2 4 64 R
        smart 7 3 8 64 R                dumb 4 2 4 64 R              dumb 7 3 8 64 R
        cache 6 2 8 64 R
        """,
}
SLOW_FUNCTIONS = ("vandermonde", "cauchy", "cache")


def upstream_table() -> Table:
    def task(build: str, program: str, arguments: str) -> Task:
        function, k, _, _, nbytes, *_ = arguments.split()
        slow = function in SLOW_FUNCTIONS
        repetitions = 3 if slow else repetitions_for(int(nbytes) * int(k), 2 * MIB, 1025)
        builds = (f"up-{build}", build)

        def command(n: int) -> tuple:
            return (program, *arguments.replace("R", str(n)).split())

        def measure() -> Row:
            both = [per_repetition(Situation(b), command, repetitions) for b in builds]
            # "...: ok, 123.4 MB/s of data": the speed is of no interest here
            outputs = [output.split(", ")[0] for _, output in both]
            if outputs[0] != outputs[1]:
                raise RuntimeError(f"different results: {outputs}")
            numbers = [f"{counts['total']:.0f}" for counts, _ in both]
            return [build.split("-")[0], program, arguments, repetitions, *numbers, outputs[1]]

        return Task(f"{build} {arguments}", [(b, program) for b in builds], measure)

    tasks = [
        task(build, program, arguments)
        for build in ("rv-scalar-gcc", "x86-sse", "a64-neon")
        for program, calls in UPSTREAM_CALLS.items()
        for arguments in re.split(r"\s{2,}", calls.strip())
    ]
    return Table("isa,program,arguments,reps,upstream,present,output", tasks)


# ---- ISA-L ---------------------------------------------------------------------------------------


def isal_table() -> Table:
    def task(library: str, build: str, vlen: int, k: int, m: int, chunk: int) -> Task:
        repetitions = 257 if chunk == 4 * KIB else 5

        def command(n: int) -> tuple:
            if library == "isa-l":
                return ("isal_bench", k, m, chunk, n)
            return ("jerasure_bench", "count", "reed_sol_van:enc", k, m, 8, chunk, n)

        def measure() -> Row:
            counts, output = per_repetition(Situation(build, vlen), command, repetitions)
            number = f"{counts['total'] / (k * chunk):.4f}"
            shown = "isal-bench" if library == "isa-l" else build
            digest = output.split("coding_hash=")[-1]
            return [library, shown, k, m, chunk, vlen or "nov", repetitions, number, digest]

        return Task(f"{library} {k}+{m} {chunk} {vlen}", [(build, command(1)[0])], measure)

    tasks = []
    for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (10, 4)):
        for chunk in (4 * KIB, MIB):
            for vlen in (0, 128, 256, 512):
                build = "rv-rvv-gcc" if vlen else "rv-scalar-gcc"
                tasks.append(task("isa-l", "rv-rvv-gcc", vlen, k, m, chunk))
                tasks.append(task("jerasure+gf-complete", build, vlen, k, m, chunk))
    return Table("library,build,k,m,chunk,cpu,reps,insns_per_data_byte,output", tasks)


def isal_class_table() -> Table:
    def task(vlen: int) -> Task:
        # without gf-complete's kernels every look-up that is counted is one of ISA-L
        situation = Situation("rv-rvv-gcc", vlen, environment=DISABLE_RVV)

        def measure() -> Row:
            counts, _ = count_instructions(situation, "isal_oracle")
            numbers = [counts[c] for c in ("total", *CLASSES)]
            return [f"vlen={vlen}" if vlen else "no-V", "disabled", *numbers]

        return Task(f"isal_oracle {vlen}", [("rv-rvv-gcc", "isal_oracle")], measure)

    header = ",".join(["cpu,gf_complete_rvv,total", *CLASSES])
    return Table(header, [task(vlen) for vlen in (128, 256, 512, 0)])


# ---- command line --------------------------------------------------------------------------------

SETS: dict[str, dict[str, Callable[[], Table]]] = {
    "regions": {"instructions_regions.csv": region_table},
    "jerasure": {"instructions_jerasure.csv": jerasure_table},
    "architectures": {
        "instructions_regions_other_isa.csv": region_table_of_architectures,
        "instructions_jerasure_other_isa.csv": jerasure_table_of_architectures,
    },
    "classes": {"instruction_classes.csv": class_table},
    "upstream": {"instructions_upstream.csv": upstream_table},
    "isal": {"isal_compare.csv": isal_table},
    "isal-classes": {"isal_instruction_classes.csv": isal_class_table},
}
IN_ORDER_OF_TASKS = ("isal_compare.csv", "isal_instruction_classes.csv")  # the others are sorted


def measure_table(name: str, table: Table, jobs: int) -> int:
    """Measure and write one result file; returns the number of failures."""

    def attempt(task: Task) -> Row | None:
        try:
            return task.measure()
        except RuntimeError as e:
            print(f"FAILED  {task.label}: {e}", file=sys.stderr)
            return None

    measured = list(toolchain.in_parallel(attempt, table.tasks, jobs))
    rows = [row for row in measured if row is not None]
    if name not in IN_ORDER_OF_TASKS:
        rows.sort(key=lambda row: [str(cell) for cell in row])
    path = result_files.write(name, table.header.split(","), rows)
    failed = len(measured) - len(rows) if rows else max(1, len(measured))
    print(f"{toolchain.relative(path)}: {len(rows)} rows, {failed} failed", flush=True)
    return failed


def main() -> int:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("sets", nargs="*", metavar="set", help="what to count; default: all")
    parser.add_argument("--list-builds", action="store_true", help="list the builds they need")
    parser.add_argument(
        "--update", action="store_true", help="copy the results to results/ if nothing failed"
    )
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time")
    args = parser.parse_args()
    if unknown := [name for name in args.sets if name not in SETS]:
        parser.error(f"unknown set {', '.join(unknown)}; there are {', '.join(SETS)}")
    makers = {file: maker for name in args.sets or SETS for file, maker in SETS[name].items()}
    tables = {file: maker() for file, maker in makers.items()}
    needs = {need for table in tables.values() for task in table.tasks for need in task.needs}
    if args.list_builds:
        print("\n".join(sorted({build for build, _ in needs})))
        return 0
    toolchain.require_programs(needs)
    failed = sum(measure_table(file, table, args.jobs) for file, table in tables.items())
    if failed:
        print(f"{failed} measurements failed")
        return 1
    if args.update:
        result_files.publish(tables)
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
