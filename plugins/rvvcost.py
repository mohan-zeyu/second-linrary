#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
"""Run a riscv64 program under the rvvcost plugin and report its estimated cost on a real core.

As a module: run() returns the numbers of one run, per_call() those of one repetition, from two
runs that differ in the number of repetitions, so that start-up, set-up and printing cancel.

The four cores are those in rvv-bench whose vector unit implements RVV 1.0 with registers of 128 or
256 bits. Sizes and ways of the caches are from the Linux device trees of the boards; the SiFive
P870 is a configurable core without a board: assumed are 64 KiB and 2 MiB. The program runs with the
register length of the core, so that the measured costs apply.

rvv-bench measures vector instructions only. The costs of the scalar ones are assumptions: one
over the width of the decoder for integer operations; one load or store per cycle on the X60, two on
the others, three on the P870, as many as it does vector loads; one floating-point pipe on the X60,
two on the others. They matter for comparisons with scalar code and hardly for those of two vector
versions.

environment variables:
  QEMU_RV          the emulator to use, or a script that starts it; else qemu-riscv64 from PATH
  QEMU_PREFIX      an installation of QEMU, if qemu-riscv64 is not in PATH
  RVVCOST_PLUGIN   the plugin, if it is not build/plugins/librvvcost.so
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
PLUGIN = Path(os.environ.get("RVVCOST_PLUGIN", HERE.parent / "build/plugins/librvvcost.so"))


class Core(NamedTuple):
    name: str
    vlen: int  # bits of a vector register
    l1: str  # KiB:ways
    l2: str
    scalar: str  # cycles of integer:memory:floating-point:branch instructions


CORES = {
    # in order, two instructions per cycle
    "x60": Core("SpacemiT X60 (K1)", 256, "32:4", "512:16", "0.5:1:1:1"),
    # out of order: three, four and six
    "c920v2": Core("XuanTie C920v2 (SG2044)", 128, "64:2", "2048:16", "0.33:0.5:0.5:1"),
    "x100": Core("SpacemiT X100 (K3)", 256, "64:4", "4096:16", "0.25:0.5:0.5:1"),
    "p870": Core("SiFive P870", 128, "64:8", "2048:16", "0.17:0.33:0.5:0.5"),
}


def emulator() -> str:
    """The command that emulates riscv64: QEMU_RV, or from PATH, or from QEMU_PREFIX."""
    prefix = os.environ.get("QEMU_PREFIX")
    found = os.environ.get("QEMU_RV") or shutil.which("qemu-riscv64")
    found = found or (prefix and shutil.which(f"{prefix}/bin/qemu-riscv64"))
    if not found:
        raise FileNotFoundError("qemu-riscv64 is not in PATH; set QEMU_PREFIX to its installation")
    return found


def cpu(vlen: int) -> str:
    """QEMU's name for a processor with vector registers of so many bits; 0: without vectors."""
    vectors = f"v=true,vlen={vlen},elen=64" if vlen else "v=false"
    return f"rv64,{vectors},zba=true,zbb=true,zbs=true"


def command(core, argv, log, syms=0, vlen=None, marks=0) -> list[str]:
    """The command that runs argv as on that core and writes the plugin's output to the file log."""
    if not PLUGIN.exists():
        raise FileNotFoundError(f"{PLUGIN} does not exist: run plugins/build.sh")
    c = CORES[core]
    vlen = c.vlen if vlen is None else vlen
    options = {
        "table": HERE / "costs" / f"{core}.tsv",
        "vlen": vlen or 128,
        "l1": c.l1,
        "l2": c.l2,
        "scalar": c.scalar,
        "syms": syms,
        "marks": marks,
    }
    plugin = ",".join([str(PLUGIN), *(f"{name}={value}" for name, value in options.items())])
    qemu = [emulator(), "-cpu", cpu(vlen), "-plugin", plugin, "-d", "plugin", "-D", str(log)]
    return qemu + [str(a) for a in argv]


def parse(text: str) -> dict:
    """The plugin's output as {"insns.total": ..., "cycles.serial": ..., "mem.l1miss": ...}.

    Three keys hold lists: "marks" the same numbers up to every mark, "syms" the lines of the most
    expensive functions, "warnings" everything else.
    """
    result = {"warnings": [], "syms": [], "marks": []}
    numbers = result
    for line in text.splitlines():
        kind = line.split(" ", 1)[0]
        if kind == "mark":
            numbers = {}
            result["marks"].append(numbers)
        elif kind == "exit":
            numbers = result
        elif kind == "sym":
            result["syms"].append(line)
        elif kind in ("insns", "cycles", "mem"):
            for name, value in re.findall(r"(\w+)=(\d+)", line):
                numbers[f"{kind}.{name}"] = int(value)
        else:
            result["warnings"].append(line)
    return result


def run(core: str, argv: Sequence, syms: int = 0, vlen: int | None = None, marks: int = 0) -> dict:
    """What parse() makes of one run, and "output": what the program printed."""
    with tempfile.TemporaryDirectory() as directory:
        log = Path(directory, "log")
        cmd = command(core, argv, log, syms, vlen, marks)
        p = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if p.returncode:
            tail = p.stdout[-300:] + p.stderr[-300:]
            raise RuntimeError(f"{' '.join(cmd)}: exit status {p.returncode}\n{tail}")
        result = parse(log.read_text()) if log.exists() else {}
    if not result.get("insns.total"):
        raise RuntimeError(f"{' '.join(cmd)}: the plugin has counted nothing")
    result["output"] = p.stdout.strip()
    return result


def per_call(
    core: str, argv_for: Callable[[int], Sequence], a: int = 1, b: int = 3, vlen: int | None = None
) -> dict:
    """The numbers of one repetition: the difference of runs with b and with a, divided by b - a.

    argv_for(n) is the command with n repetitions. "cycles.overlapped" is the time of the busiest of
    three units (memory, vector arithmetic, scalar) if they overlapped perfectly; the truth lies
    between it and "cycles.serial".
    """
    first, second = run(core, argv_for(a), vlen=vlen), run(core, argv_for(b), vlen=vlen)
    r = {k: (v - first[k]) / (b - a) for k, v in second.items() if isinstance(v, int)}
    memory = r["cycles.vload"] + r["cycles.vstore"] + r["cycles.smem"]
    r["cycles.overlapped"] = max(memory, r["cycles.varith"], r["cycles.salu"] + r["cycles.vset"])
    r["output"], r["warnings"] = second["output"], second["warnings"]
    return r


def main() -> int:
    description, _, epilog = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=description,
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("core", choices=CORES, help="core whose costs are charged")
    parser.add_argument(
        "--syms", type=int, default=0, metavar="N", help="also print the N most expensive functions"
    )
    parser.add_argument("program", nargs=argparse.REMAINDER, help="riscv64 program and arguments")
    args = parser.parse_args()
    if not args.program:
        parser.error("no program given")
    with tempfile.TemporaryDirectory() as directory:
        log = Path(directory, "log")
        status = subprocess.call(command(args.core, args.program, log, args.syms))
        if log.exists():
            print(log.read_text(), end="")
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FileNotFoundError as e:
        sys.exit(f"rvvcost.py: {e}")
