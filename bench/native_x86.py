#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Time on this x86-64 machine: the libraries with SSE kernels and without.

It shows on real silicon what fewer instructions of the split-table kernels, the twins of the RVV
kernels, mean for the time. The program runs on one processor. The two builds take turns, so that a
change of the machine's speed affects both; the result is the median, and the smallest and largest
speed.

Needs scripts/build.sh x86-sse x86-scalar. The result is build/results/native_x86.csv.
"""

import os
import platform
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from toolchain import Situation

RESULT = "native_x86.csv"
HEADER = "bench,x86_scalar_MBps,x86_sse_MBps,speedup,scalar_range,sse_range,runs,host"
BUILDS = ("x86-scalar", "x86-sse")
MIB = 1 << 20


def benchmarks() -> list[tuple[str, str, tuple]]:
    """(name, the word before the speed in the output, the program and its arguments)"""
    found: list[tuple[str, str, tuple]] = []
    for w in (8, 16, 32):
        arguments = ("time", w, "DEFAULT", MIB, 400, 1)
        found.append((f"region multiply-xor w={w} 1 MiB", "MB/s", ("gf_region_bench", *arguments)))
    found.append(("region XOR 1 MiB", "MB/s", ("gf_region_bench", "time", 8, "XOR", MIB, 400, 1)))
    for technique in ("reed_sol_van", "cauchy_good"):
        for phase in ("encode", "decode"):
            name = f"jerasure {technique} 7+3 1 MiB chunks {phase}"
            arguments = ("time", technique, 7, 3, 8, MIB, 40, 2048)
            found.append((name, f"{phase}_MB/s", ("jerasure_bench", *arguments)))
    return found


def speed(build: str, field: str, command: tuple, processor: int) -> float:
    pinned = ["taskset", "-c", str(processor), *Situation(build).command(*command)]
    r = toolchain.run(pinned)
    found = re.search(rf"\b{field}=([0-9.]+)", r.output)
    if r.status or not found:
        raise RuntimeError(f"{toolchain.quote(pinned)}: exit status {r.status}: {r.last_line()}")
    return float(found[1])


def host() -> str:
    with Path("/proc/cpuinfo").open() as f:
        models = [line.split(":", 1)[1].strip() for line in f if line.startswith("model name")]
    return models[0] if models else platform.processor()


def measure(name: str, field: str, command: tuple, runs: int, processor: int) -> list[object]:
    speeds: dict[str, list[float]] = {build: [] for build in BUILDS}
    for _ in range(runs):
        for build in BUILDS:
            speeds[build].append(speed(build, field, command, processor))
    scalar, sse = (statistics.median_low(speeds[build]) for build in BUILDS)
    ranges = [f"{min(speeds[build])}-{max(speeds[build])}" for build in BUILDS]
    return [name, scalar, sse, f"{sse / scalar:.1f}x", *ranges, runs, host()]


def main() -> int:
    last = (os.cpu_count() or 1) - 1
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("--runs", type=int, default=9, help="of each build (%(default)s)")
    parser.add_argument("--processor", type=int, default=last, help="number (%(default)s)")
    parser.add_argument("--update", action="store_true", help="copy the result to results/")
    args = parser.parse_args()
    toolchain.require_programs((b, command[0]) for b in BUILDS for _, _, command in benchmarks())
    toolchain.find_tool("taskset", "util-linux")
    rows = []
    for benchmark in benchmarks():
        rows.append(measure(*benchmark, args.runs, args.processor))
        print(",".join(map(str, rows[-1])), flush=True)
    result_files.write(RESULT, HEADER.split(","), rows)
    if args.update:
        result_files.publish([RESULT])
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
