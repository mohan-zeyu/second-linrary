#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Measure the calls of the performance report on a RISC-V machine, with and without the kernels.

Every call of results/cycles.csv runs with the vector kernels and with GF_COMPLETE_DISABLE_RVV=1,
five times each in turn. The result is the median, in MB of data per second. With --core, the ratio
that was estimated for this core stands beside the measured one.

Needs build/rv-rvv-gcc/bin/ec_shapes (scripts/build.sh rv-rvv-gcc), an idle machine and a fixed
clock, see docs/hardware-run-guide.md. Writes build/results/board.csv and board.txt, which describes
the machine.

environment variable:
  RUNNER   a command to put before the program, to try this script in an emulator
"""

import argparse
import csv
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RESULTS = REPO / "build/results"
CALL = ("operation", "k", "m", "w", "bytes", "devices", "packet", "offset")
SCALAR, PRESENT = "scalar", "present"  # in the column "code" of cycles.csv
CORES = ("x60", "c920v2", "x100", "p870")
RUNS = 5
MB = 1e6

Call = tuple[str, ...]


def estimates() -> dict[tuple[Call, str], dict[str, float]]:
    """Estimated cycles by call and core, for scalar code and for the kernels."""
    result: dict[tuple[Call, str], dict[str, float]] = {}
    with (REPO / "results/cycles.csv").open(newline="") as f:
        for r in csv.DictReader(f):
            if r["code"] in (SCALAR, PRESENT):
                key = tuple(r[c] for c in CALL), r["core"]
                result.setdefault(key, {})[r["code"]] = float(r["cycles"])
    return result


class Program:
    """ec_shapes on one processor."""

    def __init__(self, path: Path, cpu: int):
        runner = os.environ.get("RUNNER", "").split()
        if not runner and shutil.which("taskset"):
            runner = ["taskset", "-c", str(cpu)]
        self.command = [*runner, str(path)]

    def speed(self, call: Call, repetitions: int, kernels: bool) -> float:
        """MB of data per second."""
        operation, k, m, w, size, devices, packet, offset = call
        devices = "0" if devices == "-" else devices
        packet = "2048" if packet == "0" else packet
        arguments = [operation, k, m, w, size, str(repetitions), devices, packet, offset]
        environment = dict(os.environ)
        environment.pop("GF_COMPLETE_DISABLE_RVV", None)
        if not kernels:
            environment["GF_COMPLETE_DISABLE_RVV"] = "1"
        p = subprocess.run(
            [*self.command, *arguments],
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        found = re.search(r": ok, ([\d.]+) MB/s", p.stdout)
        if p.returncode or not found:
            sys.exit(f"{' '.join(self.command + arguments)}: {p.stdout}{p.stderr}")
        return float(found[1])

    def measure(self, call: Call, seconds: float) -> tuple[float, float]:
        """The medians without and with the kernels."""
        megabytes = int(call[1]) * int(call[4]) / MB
        repetitions = {}
        for kernels in (False, True):
            n = 1
            while megabytes * n / self.speed(call, n, kernels) < seconds / 10:
                n *= 4
            repetitions[kernels] = max(1, int(seconds * self.speed(call, n, kernels) / megabytes))
        speeds: dict[bool, list[float]] = {False: [], True: []}
        for _ in range(RUNS):
            for kernels, all_runs in speeds.items():
                all_runs.append(self.speed(call, repetitions[kernels], kernels))
        return statistics.median(speeds[False]), statistics.median(speeds[True])


def describe_machine() -> str:
    lines = [platform.platform()]
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        wanted = re.compile(r"isa|uarch|model name|mmu")
        lines += sorted({line for line in cpuinfo.read_text().splitlines() if wanted.match(line)})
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
    default = REPO / "build/rv-rvv-gcc/bin/ec_shapes"
    parser.add_argument("--program", type=Path, default=default, help="another build of ec_shapes")
    return parser.parse_args()


def main() -> int:
    args = parse_arguments()
    if not args.program.exists():
        sys.exit(f"{args.program} does not exist: run scripts/build.sh rv-rvv-gcc")
    estimated = estimates()
    calls = [c for c in dict.fromkeys(c for c, _ in estimated) if args.only in (None, c[0])]
    if not calls:
        sys.exit(f"no calls of the operation {args.only}")
    program = Program(args.program, args.cpu)
    rows = []
    print(f"{'call':44} {'scalar MB/s':>11} {'kernels':>9} {'ratio':>6}  estimated")
    for call in calls:
        scalar, kernels = program.measure(call, args.seconds)
        operation, k, m, w, size, devices, *_ = call
        name = f"{operation} {k}+{m} w={w} {size} bytes {devices.strip('-')}"
        cycles = estimated.get((call, args.core))
        guess = f"{cycles[SCALAR] / cycles[PRESENT]:9.2f}" if cycles else ""
        print(f"{name:44} {scalar:11.0f} {kernels:9.0f} {kernels / scalar:6.2f}{guess}", flush=True)
        rows.append([*call, f"{scalar:.1f}", f"{kernels:.1f}"])
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "board.csv").open("w", newline="") as f:
        header = [*CALL, "scalar_mb_per_s", "kernels_mb_per_s"]
        csv.writer(f, lineterminator="\n").writerows([header, *rows])
    (RESULTS / "board.txt").write_text(describe_machine())
    print(f"wrote board.csv and board.txt in {RESULTS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
