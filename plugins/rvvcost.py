#!/usr/bin/env python3
"""Run a program under the rvvcost plugin and return its estimated cost.

    plugins/rvvcost.py <core> [--syms N] <program> [arguments]      one run, printed as the plugin writes it

As a module:  run(core, argv) -> dict of the plugin's numbers;  per_call(core, argv_for, a, b) -> the difference between b and a
repetitions, divided by b - a: start-up, set-up of the benchmark and printing cancel.

The four cores are those with a page in rvv-bench whose vector unit implements RVV 1.0 with VLEN 128 or 256.  Cache sizes and
ways are from the Linux device trees of the boards; the SiFive P870 is a configurable core without a board: assumed 64 KiB, 2 MiB.
Where the vector register file is 256 bits wide the program runs with VLEN 256, so that the measured costs apply.

rvv-bench measures vector instructions only.  Those of the scalar ones are assumptions: 1/width of the decoder for integer
operations; one load or store per cycle on the X60, two on the others (three on the P870, as many as it does vector loads); one
floating-point pipe on the X60, two on the others.  They matter for comparisons with scalar code, hardly for those of two vector versions.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.environ.get("RVVCOST", os.path.join(os.path.dirname(HERE), "build", "plugins", "librvvcost.so"))
QEMU = os.environ.get("Q_RV", "/opt/qemu/bin/qemu-riscv64")

#        name                                VLEN   L1D KiB:ways  L2 KiB:ways  scalar costs: integer:memory:floating point:branch
CORES = {
    "x60": ("SpacemiT X60 (K1)", 256, "32:4", "512:16", "0.5:1:1:1"),                 # in order, two instructions per cycle
    "c920v2": ("XuanTie C920v2 (SG2044)", 128, "64:2", "2048:16", "0.33:0.5:0.5:1"),    # out of order, three
    "x100": ("SpacemiT X100 (K3)", 256, "64:4", "4096:16", "0.25:0.5:0.5:1"),           # out of order, four
    "p870": ("SiFive P870", 128, "64:8", "2048:16", "0.17:0.33:0.5:0.5"),               # out of order, six
}


def cpu(vlen):
    v = f"v=true,vlen={vlen},elen=64," if vlen else "v=false,"
    return f"rv64,{v}zba=true,zbb=true,zbs=true"


def command(core, argv, log, syms=0, vlen=None):
    _, v, l1, l2, scalar = CORES[core]
    v = v if vlen is None else vlen
    plugin = f"{LIB},table={HERE}/costs/{core}.tsv,vlen={v or 128},l1={l1},l2={l2},scalar={scalar},syms={syms}"
    return [QEMU, "-cpu", cpu(v), "-plugin", plugin, "-d", "plugin", "-D", log] + [str(a) for a in argv]


def run(core, argv, syms=0, vlen=None):
    """{'insns.total': ..., 'cycles.serial': ..., 'cycles.vload': ..., 'mem.l1miss': ..., 'output': stdout, 'warnings': [...], 'syms': [...]}"""
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log")
        cmd = command(core, argv, log, syms, vlen)
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            raise RuntimeError(f"{' '.join(cmd)}: exit code {p.returncode}\n{p.stdout[-300:]}{p.stderr[-300:]}")
        text = open(log).read()
    r = {"output": p.stdout.strip(), "warnings": [], "syms": []}
    for line in text.splitlines():
        kind = line.split(" ", 1)[0]
        if kind == "sym":
            r["syms"].append(line)
        elif kind in ("insns", "cycles", "mem"):
            for name, value in re.findall(r"(\w+)=(\d+)", line):
                r[f"{kind}.{name}"] = int(value)
        else:
            r["warnings"].append(line)
    return r


def per_call(core, argv_for, a=1, b=3, vlen=None):
    """argv_for(repetitions) -> argv.  Adds 'cycles.overlapped': the busiest of three units (memory, vector arithmetic, scalar)
    if they overlapped perfectly; the truth lies between it and 'cycles.serial'."""
    x, y = run(core, argv_for(a), vlen=vlen), run(core, argv_for(b), vlen=vlen)
    r = {k: (v - x[k]) / (b - a) for k, v in y.items() if isinstance(v, int)}
    r["cycles.overlapped"] = max(r["cycles.vload"] + r["cycles.vstore"] + r["cycles.smem"], r["cycles.varith"],
                                 r["cycles.salu"] + r["cycles.vset"])
    r["output"], r["warnings"] = y["output"], y["warnings"]
    return r


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2 or args[0] not in CORES:
        sys.exit(__doc__ + "\ncores: " + ", ".join(CORES))
    core, syms = args.pop(0), 0
    if args[0] == "--syms":
        syms, args = int(args[1]), args[2:]
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "log")
        rc = subprocess.call(command(core, args, log, syms))
        print(open(log).read(), end="")
    sys.exit(rc)
