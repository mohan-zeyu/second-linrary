# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""The numbers of the film, read from the result files of both repositories.

Names of files, columns and versions of the code are known in this module only. The environment
variable POCKETFFT_RVV names a checkout of pocketfft-rvv; by default it is beside this repository.
"""

import csv
import json
import math
import os
import re
import sys
from functools import cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FFT = Path(os.environ.get("POCKETFFT_RVV", REPO.parent / "pocketfft-rvv"))
SESSIONS = Path(__file__).resolve().parent / "capture/sessions.json"

sys.path.insert(0, str(REPO / "plugins"))
import rvvcost  # noqa: E402

# The cores of the estimates, in the order in which every picture shows them.
CORES = tuple(rvvcost.CORES)

# How the column "code" of cycles.csv calls the versions.
SCALAR = "scalar"
ENGINE = "engine"  # pocketfft-rvv
PRESENT = "present"  # this repository

KIB = 1 << 10
SWIFT_REGION = 104858  # bytes: a segment of 1 MiB in ten parts, in whole words of 16 bits

# The erasure codes of the film as bench/ec_shapes.c calls them:
# operation, k, m, w, bytes of a region, lost devices, packet, offset
CODES = {
    "reed_solomon": ("encode", 7, 3, 8, 4 * KIB, "-", 0, 0),
    "raid6": ("raid6", 4, 2, 8, 4 * KIB, "-", 0, 0),
    "cauchy": ("schedule", 7, 3, 8, 16 * KIB, "-", 2048, 0),
    "swift": ("encode", 10, 4, 16, SWIFT_REGION, "-", 0, 80),
    "repair": ("decode", 7, 3, 8, 4 * KIB, "0", 0, 0),
}
# One data chunk changes, and a product of its own updates each of the coding chunks.
UPDATE = ("delta", 7, 3, 8, 4 * KIB, "3", 0, 0)

# The call of the terminal scene in results/torch_distro_cycles.csv: one layer of a vision model.
LAYER = "torch.fft.rfft2(x, dim=(1, 2)), 4 x 14 x 14 x 384"

# A loop that every numerical program has, y = a * x + y, for the table of prices.
LOOP = ("vle64.v", "vle64.v", "vfmacc.vf", "vse64.v")

PerCore = dict[str, float]  # a value for each of CORES


class MissingResult(Exception):
    """A result file, or a row that the film needs, is not there."""


@cache
def rows(repository: Path, name: str) -> list[dict[str, str]]:
    """The rows of a result file, at least one."""
    path = repository / "results" / name
    if not path.exists():
        raise MissingResult(f"{path} does not exist (POCKETFFT_RVV names pocketfft-rvv)")
    with path.open(newline="") as f:
        found = list(csv.DictReader(f))
    if not found:
        raise MissingResult(f"{path} is empty")
    return found


# ---- Fourier transforms ----

# How the calls of a library begin in the column "call".
FUNCTIONS = {"numpy": "numpy", "torch": "torch", "scipy": ("dct", "dst", "fftpack")}


@cache
def calls_of(library: str) -> list[dict[str, str]]:
    """The rows with a library's calls: the groups of the performance report of pocketfft-rvv.

    That report has two groups for NumPy. The film shows the one for arrays; a single line, of the
    shape 1,n, gains about as much.
    """
    found = [r for r in rows(FFT, "cycles.csv") if r["call"].startswith(FUNCTIONS[library])]
    return [r for r in found if not (library == "numpy" and r["shape"].startswith("1,"))]


@cache
def fft_gains(library: str) -> PerCore:
    """Cycles of scalar code over those of the engine: the mean over a library's calls."""
    cycles = {}
    for r in calls_of(library):
        call = (r["call"], r["type"], r["shape"], r["axes"])
        cycles[r["code"], r["core"], call] = float(r["cycles"])
    calls = {call for code, _, call in cycles if code == ENGINE}
    if not calls:
        raise MissingResult(f'{FFT}: cycles.csv has no calls of {library} with the code "{ENGINE}"')

    def mean_gain(core: str) -> float:
        logarithms = [
            math.log(cycles[SCALAR, core, call] / cycles[ENGINE, core, call]) for call in calls
        ]
        return math.exp(sum(logarithms) / len(logarithms))

    return {core: mean_gain(core) for core in CORES}


def single_precision_share(library: str) -> float:
    """The part of a library's calls in the benchmark that work with float32 numbers."""
    calls = calls_of(library)
    return sum(r["type"] == "float" for r in calls) / len(calls)


@cache
def layer_gains() -> PerCore:
    """The same for one call from Python in Ubuntu's PyTorch, without and with the extension."""
    cycles = {
        (r["kernels"], r["core"]): float(r["cycles"])
        for r in rows(FFT, "torch_distro_cycles.csv")
        if r["call"].replace("`", "") == LAYER
    }
    if not cycles:
        raise MissingResult(f"torch_distro_cycles.csv has no call {LAYER}")
    return {core: cycles["distro", core] / cycles["engine", core] for core in CORES}


# ---- erasure codes ----


@cache
def code_costs() -> dict[tuple[str, str, str], dict[str, float]]:
    """Costs per byte of data: {(code of the film, version, core): {column: value}}."""
    columns = ("cycles", "vload", "vstore", "scalar_memory")
    names = {shape: name for name, shape in CODES.items()} | {UPDATE: "update"}
    found = {}
    for r in rows(REPO, "cycles.csv"):
        k, m, w, region = (int(r[c]) for c in ("k", "m", "w", "bytes"))
        packet, offset = int(r["packet"]), int(r["offset"])
        shape = (r["operation"], k, m, w, region, r["devices"], packet, offset)
        if shape in names:
            costs = {c: float(r[c]) / (k * region) for c in columns}
            found[names[shape], r["code"], r["core"]] = costs
    return found


def cost(code: str, version: str, core: str, column: str = "cycles") -> float:
    try:
        return code_costs()[code, version, core][column]
    except KeyError as e:
        raise MissingResult(f"cycles.csv has no {code}, version {version}, for {core}") from e


def code_gains(code: str) -> PerCore:
    return {core: cost(code, SCALAR, core) / cost(code, PRESENT, core) for core in CORES}


def memory_share(core: str) -> float:
    """The part of the cycles that loads and stores take when every product loads its data again."""
    columns = ("vload", "vstore", "scalar_memory")
    memory = sum(cost("update", PRESENT, core, column) for column in columns)
    return memory / cost("update", PRESENT, core)


# ---- checks ----

# The files of the checks that the film names, and their columns with the number of failures.
CHECKS = (
    (REPO, "isal_oracle.csv", ("mismatches",)),
    (REPO, "liberasurecode_oracle.csv", ("mismatches",)),
    (REPO, "jerasure_upstream.csv", ("failed",)),
    (REPO, "ubuntu_pyeclib_tests.csv", ("failures", "errors")),
    (FFT, "check_numpy.csv", ("failed",)),
    (FFT, "check_fftw.csv", ("failed",)),
    (FFT, "check_arrays.csv", ("failed",)),
)

# The column that says with which code a project's own tests ran, and how it calls the engine.
PROJECT_TESTS = {
    "numpy": ("variant", "rvv"),
    "scipy": ("module", "rvv"),
    "torch": ("kernels", "engine"),
}


def failed_checks() -> dict[str, int]:
    """How often the results differed from those of other libraries, for each file."""
    return {
        name: sum(int(r[column]) for r in rows(repository, name) for column in columns)
        for repository, name, columns in CHECKS
    }


def failed_project_tests() -> dict[str, set[int]]:
    """How many of the tests of NumPy, SciPy and PyTorch fail with vectors, over all lengths."""
    failed = {}
    for library, (column, engine) in PROJECT_TESTS.items():
        found = rows(FFT, f"{library}_distro_tests.csv")
        runs = [r for r in found if r[column] == engine and r["cpu"] != "novec"]
        if not runs:
            raise MissingResult(f"{FFT}: {library}_distro_tests.csv has no runs with the engine")
        failed[library] = {int(r["failed"]) + int(r["errors"]) for r in runs}
    return failed


def fixed_defects() -> int:
    """The number of defects of upstream that the correctness report lists as fixed."""
    report = (REPO / "docs/correctness-report.md").read_text()
    section = re.search(r"^## [\d. ]*Defects of upstream.*?\n(.*?)(?=^## |\Z)", report, re.M | re.S)
    count = len(re.findall(r"^\d+\. ", section[1], re.M)) if section else 0
    if not count:
        raise MissingResult("docs/correctness-report.md has no list of the defects of upstream")
    return count


# ---- published costs of instructions ----


@cache
def price(core: str, instruction: str) -> float:
    """Cycles of an instruction on one full register of 64-bit elements."""
    lines = (REPO / "plugins/costs" / f"{core}.tsv").read_text().splitlines()
    header, *body = [line.split("\t") for line in lines if not line.startswith("#")]
    row = next(r for r in body if r[0] == instruction)
    return float(row[header.index("e64m1")].split("/")[0])


def segment_load_ratios() -> PerCore:
    """A load that separates pairs, over the two plain loads that read as much."""
    return {core: price(core, "vlseg2e64.v") / (2 * price(core, "vle64.v")) for core in CORES}


# ---- the terminal scenes ----


@cache
def sessions() -> dict[str, list[dict]]:
    """What capture/record.py has recorded: {session: [step]}."""
    if not SESSIONS.exists():
        raise MissingResult(f"{SESSIONS} does not exist: capture/record.py makes it")
    return json.loads(SESSIONS.read_text())


def recorded(session: str, key: str) -> list[str]:
    """The lines that a command of a terminal scene has printed."""
    for step in sessions()[session]:
        if step["key"] == key:
            return step["output"]
    raise MissingResult(f"{SESSIONS} has no step {key} in the session {session}")


def recorded_cycles() -> tuple[PerCore, PerCore]:
    """Cycles per byte in the terminal scene: with the original libraries, and with these."""
    numbers = [line.split()[-2:] for line in recorded("ec", "cycles")[-len(CORES) :]]
    original, present = zip(*numbers, strict=True)
    return (
        dict(zip(CORES, map(float, original), strict=True)),
        dict(zip(CORES, map(float, present), strict=True)),
    )


# ---- what the pages show ----


def in_order(values: PerCore) -> list[float]:
    return [round(values[core], 3) for core in CORES]


def film_data() -> dict:
    """The numbers of all pictures; every list has one value for each core."""
    return {
        "cores": [
            {"name": rvvcost.CORES[c].name.split(" (")[0], "bits": rvvcost.CORES[c].vlen}
            for c in CORES
        ],
        "loop": [
            {"instruction": i, "prices": [round(price(core, i), 2) for core in CORES]} for i in LOOP
        ],
        "segmentLoad": in_order(segment_load_ratios()),
        "fft": {name: in_order(fft_gains(name)) for name in ("numpy", "scipy", "torch")},
        "layer": in_order(layer_gains()),
        "codes": {name: in_order(code_gains(name)) for name in CODES},
    }
