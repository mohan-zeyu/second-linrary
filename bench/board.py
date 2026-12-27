#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Measure the calls of the performance report on a RISC-V machine, before and after.

Every call of results/cycles.csv runs with each version, five times in turn; the median counts, in
MB of data per second:
  upstream   upstream's libraries
  scalar     these libraries with GF_COMPLETE_DISABLE_RVV=1
  present    these libraries with the vector kernels
  isa-l      ISA-L with its RVV assembly, for encoding with 8-bit words
With --core, how many times as fast as "scalar" the kernels were estimated to be on this core stands
in brackets beside what was measured.

Needs an idle machine with a fixed clock (docs/hardware-run-guide.md), and the programs of
  scripts/build.sh rv-rvv-gcc up-rv-scalar-gcc
Versions without a program are left out. The results are build/results/board.csv, and board.txt with
a description of the machine. This file needs no other one of the repository but results/cycles.csv.

environment variable:
  NATIVE_RUNNER   a command to put before the programs, to try this script in an emulator
"""

import argparse
import csv
import os
import platform
import re
import shlex
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "build/results"
CALL = ("operation", "k", "m", "w", "bytes", "devices", "packet", "offset")
VERSIONS = ("upstream", "scalar", "present", "isa-l")
CORES = ("x60", "c920v2", "x100", "p870")
DISABLE_RVV = "GF_COMPLETE_DISABLE_RVV"
RUNS = 5
MB = 1e6

Call = tuple[str, ...]


def calls_and_estimates(core: str | None) -> tuple[list[Call], dict[tuple[Call, str], float]]:
    """All calls, and their estimated cycles by version."""
    calls: dict[Call, None] = {}
    cycles = {}
    with (REPO / "results/cycles.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            call = tuple(r[column] for column in CALL)
            calls[call] = None
            if r["core"] == core:
                cycles[call, r["code"]] = float(r["cycles"])
    return list(calls), cycles


class Program:
    """A version of the code on one processor."""

    def __init__(self, version: str, build: str, cpu: int):
        self.version = version
        build = "up-rv-scalar-gcc" if version == "upstream" else build
        self.path = REPO / "build" / build / "bin" / self.name
        start = shlex.split(os.environ.get("NATIVE_RUNNER", ""))
        if not start and shutil.which("taskset"):
            start = ["taskset", "-c", str(cpu)]
        self.command = [*start, str(self.path)]
        self.environment = {k: v for k, v in os.environ.items() if k != DISABLE_RVV}
        if version == "scalar":
            self.environment[DISABLE_RVV] = "1"

    @property
    def name(self) -> str:
        return "isal_bench" if self.version == "isa-l" else "ec_shapes"

    def has(self, call: Call) -> bool:
        operation, _, _, w, *_ = call
        return self.version != "isa-l" or (operation, w) == ("encode", "8")

    def speed(self, call: Call, repetitions: int) -> float:
        """MB of data per second."""
        operation, k, m, w, size, devices, packet, offset = call
        if self.version == "isa-l":
            arguments = [k, m, size, str(repetitions), "time"]
        else:
            devices = "0" if devices == "-" else devices
            packet = "2048" if packet == "0" else packet
            arguments = [operation, k, m, w, size, str(repetitions), devices, packet, offset]
        command = [*self.command, *arguments]
        p = subprocess.run(
            command, env=self.environment, capture_output=True, text=True, check=False
        )
        found = re.search(r"([\d.]+) MB/s", p.stdout)
        if p.returncode or not found:
            sys.exit(f"{shlex.join(command)}: exit status {p.returncode}\n{p.stdout}{p.stderr}")
        return float(found[1])

    def repetitions(self, call: Call, seconds: float) -> int:
        """How many repetitions take about so many seconds."""
        megabytes = int(call[1]) * int(call[4]) / MB
        n = 1
        while megabytes * n / self.speed(call, n) < seconds / 8:
            n *= 4
        return max(1, int(seconds * self.speed(call, n) / megabytes))


def measure(programs: list[Program], call: Call, seconds: float) -> list[list[object]]:
    """A row for each version: repetitions, the median and the fastest run."""
    programs = [p for p in programs if p.has(call)]
    repetitions = [p.repetitions(call, seconds) for p in programs]
    speeds: list[list[float]] = [[] for _ in programs]
    for _ in range(RUNS):
        for p, n, all_runs in zip(programs, repetitions, speeds, strict=True):
            all_runs.append(p.speed(call, n))
    return [
        [p.version, n, f"{statistics.median(s):.1f}", f"{max(s):.1f}"]
        for p, n, s in zip(programs, repetitions, speeds, strict=True)
    ]


def line(call: Call, rows: list[list[object]], cycles: dict[tuple[Call, str], float]) -> str:
    """The speeds, and how many times as fast as the others the kernels are."""
    operation, k, m, w, size, devices, *_ = call
    speeds = {str(version): float(str(median)) for version, _, median, _ in rows}
    text = f"{operation} {k}+{m} w={w} {size} bytes {devices.strip('-')}"
    text = f"{text:44}" + "".join(
        f" {speeds[v]:9.0f}" if v in speeds else f" {'':9}" for v in VERSIONS
    )
    for version in ("upstream", "scalar"):
        if version in speeds:
            text += f" {speeds['present'] / speeds[version]:7.2f}"
    if (call, "present") in cycles:
        text += f" ({cycles[call, 'scalar'] / cycles[call, 'present']:.2f})"
    return text


def describe_machine(cpu: int, program: Path) -> str:
    """The system, the compiler that made the program, the processor and its clock."""
    compilers = re.findall(rb"GCC: \([^)]*\) [\d.]+|clang version [\d.]+", program.read_bytes())
    lines = [platform.platform(), *sorted({c.decode() for c in compilers})]
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        wanted = re.compile(r"(isa|uarch|model name|mmu)\b")
        lines += sorted(set(filter(wanted.match, cpuinfo.read_text().splitlines())))
    clock = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq")
    for name in ("scaling_governor", "scaling_cur_freq", "cpuinfo_max_freq"):
        if (clock / name).exists():
            lines.append(f"{name}: {(clock / name).read_text().strip()}")
    return "\n".join(lines) + "\n"


def parse_arguments() -> argparse.Namespace:
    description, _, epilog = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--core", choices=CORES, help="also show the estimate for this core")
    parser.add_argument("--cpu", type=int, default=2, help="processor to run on (default: 2)")
    parser.add_argument("--only", metavar="OPERATION", help="only calls such as encode or raid6")
    parser.add_argument("--seconds", type=float, default=0.1, help="of each run (default: 0.1)")
    parser.add_argument("--build", default="rv-rvv-gcc", help="of these libraries (%(default)s)")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    calls, cycles = calls_and_estimates(args.core)
    calls = [call for call in calls if args.only in (None, call[0])]
    if not calls:
        sys.exit(f"no calls of the operation {args.only}")
    programs = [Program(version, args.build, args.cpu) for version in VERSIONS]
    for p in programs:
        if not p.path.exists():
            print(f"{p.version}: left out, {p.path.relative_to(REPO)} does not exist")
    programs = [p for p in programs if p.path.exists()]
    if "present" not in [p.version for p in programs]:
        sys.exit(f"nothing to measure: run scripts/build.sh {args.build}")

    others = [p.version for p in programs if p.version in ("upstream", "scalar")]
    heads = "".join(f" {version:>9}" for version in VERSIONS)
    print(f"{'MB of data per second':44}{heads}  times as fast as {', '.join(others)}")
    rows = []
    for call in calls:
        measured = measure(programs, call, args.seconds)
        print(line(call, measured, cycles), flush=True)
        rows += [[*call, *row] for row in measured]
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "board.csv").open("w", newline="") as f:
        header = [*CALL, "code", "repetitions", "mb_per_s_median", "mb_per_s_fastest"]
        csv.writer(f, lineterminator="\n").writerows([header, *rows])
    (RESULTS / "board.txt").write_text(describe_machine(args.cpu, programs[-1].path))
    print(f"wrote board.csv and board.txt in {RESULTS.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
