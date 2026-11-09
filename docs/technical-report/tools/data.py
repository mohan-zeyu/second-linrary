"""Shared access to results/*.csv for the report's figure and table generators.

Every number in the report comes from a file in results/ (or, for the GCC-scheduling "before" rows,
from results/region_counts.csv as committed at a845e81, the last full measurement before the pragma).
"""
import csv
import os
import subprocess
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(REPORT))
RES = os.path.join(REPO, "results")
MiB = 1 << 20


@lru_cache(None)
def load(name):
    with open(os.path.join(RES, name), newline="") as f:
        return list(csv.DictReader(f))


@lru_cache(None)
def load_git(rev, name):
    """A results file as committed at <rev> (used only for the pre-pragma GCC counts)."""
    out = subprocess.run(["git", "-C", REPO, "show", f"{rev}:results/{name}"], capture_output=True,
                         text=True, check=True).stdout
    return list(csv.DictReader(out.splitlines()))


PREPRAGMA_REV = "a845e81"


def region(build, w, vlen="-", method="DEFAULT", xor=1, nbytes=MiB, rows=None):
    rows = rows or load("region_counts.csv")
    for r in rows:
        if (r["build"] == build and r["w"] == str(w) and r["vlen"] == str(vlen) and r["method"] == method
                and r["xor"] == str(xor) and r["bytes"] == str(nbytes)):
            return float(r["insns_per_byte"])
    raise KeyError((build, w, vlen, method, xor, nbytes))


def xregion(build, w, vlen="-", method="DEFAULT", xor=1):
    return region(build, w, vlen, method, xor, MiB, rows=load("xisa_region_counts.csv"))


def jer(build, tech, k, m, w, phase, vlen="-", chunk=MiB, rows=None):
    rows = rows or load("jerasure_counts.csv")
    for r in rows:
        if (r["build"] == build and r["technique"] == tech and r["k"] == str(k) and r["m"] == str(m)
                and r["w"] == str(w) and r["phase"] == phase and r["vlen"] == str(vlen)
                and r["chunk"] == str(chunk)):
            return float(r["insns_per_data_byte"])
    raise KeyError((build, tech, k, m, w, phase, vlen, chunk))


def xjer(build, tech, k, m, w, phase, vlen="-"):
    return jer(build, tech, k, m, w, phase, vlen, MiB, rows=load("xisa_jerasure_counts.csv"))


def rvvclass(build, vlen, bench):
    for r in load("rvvclass.csv"):
        if r["build"] == build and r["vlen"] == str(vlen) and r["bench"] == bench:
            return {k: float(r[k]) for k in ("per_byte_total", "scalar", "vsetvl", "vload", "vstore", "vgather", "valu")}
    raise KeyError((build, vlen, bench))


def c7count(build, cpu, rvv, op, backend, k, m, w):
    for r in load("c7_counts.csv"):
        if (r["build"] == build and r["cpu"] == str(cpu) and r["rvv"] == rvv and r["op"] == op
                and r["backend"] == backend and r["k"] == str(k) and r["m"] == str(m) and r["w"] == str(w)):
            return float(r["insns_per_data_byte"])
    raise KeyError((build, cpu, rvv, op, backend, k, m, w))


def kernel_name(w, method="DEFAULT"):
    return "region XOR" if method == "XOR" else f"$w{{=}}{w}$"
