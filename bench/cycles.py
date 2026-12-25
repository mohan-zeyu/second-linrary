#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Estimated cycles of the calls that Ceph and liberasurecode make, on four RISC-V cores.

An instruction count cannot tell vle8.v from vlseg4e8.v, nor a loop that reads a region once from
one that reads it four times. plugins/rvvcost.c charges each vector instruction its measured cost on
four cores and simulates their caches; bench/ec_shapes.c makes the calls. The numbers are per call:
the difference of two runs with different numbers of repetitions.

versions of the code:
  scalar          these libraries without the RVV kernels
  1.1             version 1.1, built from the history of this repository
  present         these libraries, compiled with GCC
  present-clang   these libraries, compiled with clang
  isa-l           ISA-L's RVV assembly, for encoding with 8-bit words

Needs plugins/build.sh, the sources of scripts/fetch_upstream.sh for ISA-L, and
  scripts/build.sh rv-scalar-gcc v1.1-rv-rvv-gcc rv-rvv-gcc rv-rvv-clang
The result, build/results/cycles.csv, takes about 25 minutes on four processors.
"""

import os
import sys
from argparse import Namespace
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
import clay_calls
import result_files
import rvvcost
import toolchain

RESULT = "cycles.csv"
BUILDS = {
    "scalar": "rv-scalar-gcc",
    "1.1": "v1.1-rv-rvv-gcc",
    "present": "rv-rvv-gcc",
    "present-clang": "rv-rvv-clang",
}
VERSIONS = [*BUILDS, "isa-l"]

KIB, MIB = 1 << 10, 1 << 20
SWIFT = (MIB + 9) // 10  # bytes of a region: 1 MiB, Swift's segment, over 10 data fragments
SWIFT_BITS = -(-MIB // (10 * 4 * KIB)) * 4 * KIB  # the same in whole packets for w = 4
SWIFT_HEADER = 80  # bytes before the data in the buffers of liberasurecode


class Shape(NamedTuple):
    """The arguments of ec_shapes; a row of the result begins with them."""

    operation: str
    k: int
    m: int
    w: int
    bytes: int
    devices: str = "-"
    packet: int = 0
    offset: int = 0


def shapes() -> list[Shape]:
    """Every call that is measured."""
    raid6 = [(4, 8, 4 * KIB), (6, 8, 4 * KIB), (8, 8, 4 * KIB), (8, 16, 4 * KIB), (8, 32, 4 * KIB)]
    local = [(8, 4 * KIB), (16, 64 * KIB)]
    small = [(k, m, n) for k, m in ((2, 1), (4, 2), (7, 3)) for n in (64, 256, 1024)]
    clay = clay_calls.shapes()
    return [
        # Ceph's Reed-Solomon codes
        *(Shape("encode", k, m, 8, 4 * KIB) for k, m in ((2, 2), (4, 2), (7, 3), (8, 3))),
        *(Shape("encode", k, m, 8, 4 * KIB) for k, m in ((8, 4), (10, 4))),
        *(Shape("encode", 7, 3, 8, n) for n in (128, 512, 64 * KIB, MIB)),
        *(Shape("encode", 10, 4, 8, n) for n in (64 * KIB, MIB)),
        *(Shape("decode", 7, 3, 8, 4 * KIB, lost) for lost in ("0", "0,1", "0,1,2")),
        *(Shape("decode", 7, 3, 8, 4 * KIB, lost) for lost in ("0,8", "0,8,9", "7,8")),
        Shape("decode", 10, 4, 8, 4 * KIB, "0,1,2,3"),
        Shape("repair", 7, 3, 8, 4 * KIB, "0,8,9"),
        Shape("repair", 10, 4, 8, 4 * KIB, "0,11,12,13"),
        Shape("repair", 7, 3, 8, 4 * KIB, "9,0,1"),
        Shape("repair", 10, 4, 16, SWIFT, "2,11,12,13", offset=SWIFT_HEADER),
        *(Shape("delta", 7, 3, 8, n, "3") for n in (4 * KIB, 64 * KIB)),
        # Ceph's RAID-6 and Cauchy codes
        *(Shape("raid6", k, 2, w, n) for k, w, n in [*raid6, (8, 8, 64 * KIB)]),
        *(Shape("schedule", 7, 3, 8, n, packet=2048) for n in (16 * KIB, MIB)),
        *(Shape("unschedule", 7, 3, 8, 16 * KIB, lost, 2048) for lost in ("0", "0,1")),
        Shape("unschedule", 7, 3, 8, MIB, "0,1", 2048),
        # Swift's codes
        *(Shape("encode", k, m, 16, 4 * KIB) for k, m in ((4, 2), (10, 4))),
        Shape("encode", 10, 4, 16, SWIFT, offset=SWIFT_HEADER),
        Shape("reconstruct", 10, 4, 16, SWIFT, "2", offset=SWIFT_HEADER),
        Shape("decode", 10, 4, 16, SWIFT, "0,1", offset=SWIFT_HEADER),
        Shape("bits", 10, 4, 4, SWIFT_BITS, "-", 1024, SWIFT_HEADER),
        *(Shape("unbits", 10, 4, 4, n, "0,1", 1024, SWIFT_HEADER) for n in (4 * KIB, SWIFT_BITS)),
        *(Shape("encode", 7, 3, 32, n) for n in (4 * KIB, 64 * KIB)),
        # small regions, where the set-up counts: network packets, and Ceph's clay code
        Shape("decode", 20, 4, 8, 1400, "3,7"),
        *(Shape("decode", k, m, 8, n, "0") for k, m, n in small),
        Shape("decode", 2, 1, 8, 256, "2"),
        Shape("encode", 2, 1, 8, 128),
        Shape("encode", 2, 2, 8, 512),
        Shape("encode", 2, 2, 16, 4 * KIB),
        Shape("decode", 2, 2, 8, 512, "3"),
        *(Shape("clay", k, m, 8, n, lost) for k, m, lost, n in clay),
        # locally repairable codes
        *(Shape("local", 12, 4, w, n) for w, n in local),
        *(Shape("unlocal", 12, 4, w, n, "0,3") for w, n in local),
        # one source and one destination
        *(Shape("multiply", 2, 1, 8, n) for n in (16, 160)),
        *(Shape("multiply", 2, 1, w, n) for w in (8, 16, 32) for n in (4 * KIB, 64 * KIB)),
        *(Shape("xor", 2, 1, 8, n) for n in (4 * KIB, 64 * KIB)),
    ]


# The columns that are measured, and their names in what rvvcost.per_call() returns.
MEASURED = {
    "cycles": ["cycles.serial"],
    "cycles_overlapped": ["cycles.overlapped"],
    "vload": ["cycles.vload"],
    "vstore": ["cycles.vstore"],
    "varith": ["cycles.varith"],
    "scalar_memory": ["cycles.smem"],
    "scalar_other": ["cycles.salu", "cycles.vset"],
    "instructions": ["insns.total"],
    "l1_misses": ["mem.l1miss"],
    "l2_misses": ["mem.l2miss"],
    "dram_bytes": ["mem.dram"],
}
HEADER = [*Shape._fields, "code", "core", "vlen", *MEASURED]


class Job(NamedTuple):
    shape: Shape
    version: str
    core: str


def command(shape: Shape, version: str, repetitions: int) -> list[object]:
    if version == "isa-l":
        program = toolchain.BUILD / "rv-rvv-gcc/bin/isal_bench"
        return [program, shape.k, shape.m, shape.bytes, repetitions]
    program = toolchain.BUILD / BUILDS[version] / "bin/ec_shapes"
    first = [shape.operation, shape.k, shape.m, shape.w, shape.bytes, repetitions]
    devices = "0" if shape.devices == "-" else shape.devices
    return [program, *first, devices, shape.packet or 2048, shape.offset]


def repetitions(shape: Shape, version: str) -> int:
    """How many more the second run has: enough to process some hundred KiB of data."""
    total, least = (MIB // 2, 1) if version == "scalar" else (2 * MIB, 2)
    return max(least, min(1000, total // (shape.k * shape.bytes)))


def measure(job: Job) -> list[object]:
    shape, version, core = job
    more = repetitions(shape, version)
    r = rvvcost.per_call(core, lambda n: command(shape, version, n), 1, 1 + more)
    if version != "isa-l" and ": ok" not in r["output"]:
        raise RuntimeError(r["output"])
    for warning in r["warnings"]:
        print(f"warning: {job}: {warning}", file=sys.stderr)
    numbers = [f"{sum(r[name] for name in names):.0f}" for names in MEASURED.values()]
    return [*shape, version, core, rvvcost.CORES[core].vlen, *numbers]


def jobs(args: Namespace) -> list[Job]:
    """What has to be measured, in the order of the result file."""
    return [
        Job(shape, version, core)
        for shape in shapes()
        for core in rvvcost.CORES
        for version in VERSIONS
        if (version != "isa-l" or (shape.operation, shape.w) == ("encode", 8))
        and (not args.operations or shape.operation in args.operations)
        and (not args.versions or version in args.versions)
    ]


def ratios(measured: dict[tuple[str, str], dict[str, str]], core: str) -> str:
    """The part of a line of show() for one core; measured: the rows by core and version."""
    present = measured[core, "present"]

    def ratio(version: str, column: str = "cycles") -> str:
        other = measured.get((core, version))
        return f"{float(other[column]) / float(present[column]):.2f}" if other else "-"

    per_byte = float(present["cycles"]) / (int(present["k"]) * int(present["bytes"]))
    line = f"{core} {per_byte:.3f} {ratio('1.1')} ({ratio('1.1', 'cycles_overlapped')})"
    return f"{line} s{ratio('scalar')} c{ratio('present-clang')} i{ratio('isa-l')}"


def show(path: Path) -> None:
    """Print a table of ratios, one line for each call."""
    rows: dict[tuple, dict] = {}
    for r in result_files.read(path):
        shape = tuple(r[name] for name in Shape._fields)
        rows.setdefault(shape, {})[r["core"], r["code"]] = r
    print("for each core: cycles per byte of data, and how many times as many the others need:")
    print("version 1.1 (with perfect overlap of the units), s: scalar code, c: clang, i: ISA-L")
    for shape, measured in rows.items():
        operation, k, m, w, nbytes, devices, *_ = shape
        parts = [f"{operation:11} {k}+{m:2} w={w:2} {nbytes:>7} {devices:12}"]
        parts += [ratios(measured, c) for c in rvvcost.CORES if (c, "present") in measured]
        print(" | ".join(parts))


def needs(wanted: list[Job]) -> set[tuple[str, str]]:
    builds = {(BUILDS[job.version], "ec_shapes") for job in wanted if job.version in BUILDS}
    isal = {("rv-rvv-gcc", "isal_bench") for job in wanted if job.version == "isa-l"}
    return builds | isal


def measure_all(wanted: list[Job], processes: int) -> tuple[list[list[object]], int]:
    """The rows, and how many measurements failed."""

    def attempt(job: Job) -> list[object] | None:
        try:
            return measure(job)
        except RuntimeError as e:
            print(f"FAILED  {job}: {e}", file=sys.stderr)
            return None

    rows = []
    for number, row in enumerate(toolchain.in_parallel(attempt, wanted, processes), 1):
        if row:
            rows.append(row)
        if number % 100 == 0:
            print(f"  {number} of {len(wanted)}", file=sys.stderr, flush=True)
    return rows, len(wanted) - len(rows)


def parse_arguments() -> Namespace:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument(
        "--operations", nargs="+", metavar="NAME", help="only these operations of ec_shapes"
    )
    parser.add_argument("--versions", nargs="+", choices=VERSIONS, help="only these versions")
    parser.add_argument(
        "--show",
        nargs="?",
        type=Path,
        const=result_files.PUBLISHED / RESULT,
        metavar="FILE",
        help="measure nothing, print FILE (results/cycles.csv) as a table of ratios",
    )
    parser.add_argument(
        "--update", action="store_true", help="copy the result to results/ if nothing failed"
    )
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time")
    args = parser.parse_args()
    if args.update and (args.operations or args.versions):
        parser.error("--update needs all rows: not with --operations or --versions")
    return args


def main() -> int:
    args = parse_arguments()
    if args.show:
        show(args.show)
        return 0
    wanted = jobs(args)
    toolchain.require_programs(needs(wanted))
    rows, failed = measure_all(wanted, args.jobs)
    path = result_files.write(RESULT, HEADER, rows)
    print(f"{toolchain.relative(path)}: {len(rows)} rows, {failed} failed")
    if failed or not rows:
        return 1
    if args.update:
        result_files.publish([RESULT])
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
