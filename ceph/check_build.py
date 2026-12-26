#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Build both libraries for riscv64 with Ceph's CMake files, and run test programs with them.

ceph/cmake-emulation evaluates Ceph's own code, with the patch and the libraries of this repository.
Only the RVV kernels may contain vector instructions, and the programs have to work on processors
with V and without, also after link-time optimization. A compiler without the intrinsics that the
kernels need has to build the libraries without them. The configuration "unpatched" shows what Ceph
builds today, with upstream's libraries.

Needs cmake, ninja, clang-17, clang-18, lld-18 and gcc-14 for riscv64, and scripts/fetch_upstream.sh
for the unpatched build. The result is build/results/ceph_build.csv, the output of the builds
build/logs/ceph-<name>.log. Exit status 1 if a build or a program fails.
"""

import os
import re
import shutil
import sys
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from toolchain import BUILD, DISABLE_RVV, REPO, Situation, quote, run

Row = list[object]
RESULT = "ceph_build.csv"
HEADER = ["config", "check", "result", "detail"]
SIGILL = 128 + 4  # the exit status after an illegal instruction
PROGRAMS = ("reed_sol_test_gf", "gf_unit", "jerasure_bench", "gf_region_check")
UPSTREAM = REPO / "upstream/gf-complete"


@dataclass(frozen=True)
class Configuration:
    """One build of ceph/cmake-emulation."""

    name: str
    compiler: str  # clang or gcc
    options: tuple[str, ...]
    is_patched: bool = True
    has_kernels: bool = True

    @property
    def directory(self) -> Path:
        return BUILD / "ceph" / self.name

    @property
    def programs(self) -> tuple[str, ...]:
        return PROGRAMS if self.is_patched else PROGRAMS[:-1]


@dataclass(frozen=True)
class Test:
    """A run of a program. Its exit status has to be 0, and the output as described."""

    name: str
    situation: Situation
    program: str
    arguments: tuple[object, ...]
    expected: str = ""  # has to stand in the output
    unexpected: str = ""  # must not
    detail: str = ""  # expression for the part of the output that goes into the result


CONFIGURATIONS = [
    Configuration("patched", "clang", ()),
    Configuration("unpatched", "clang", (), is_patched=False),
    Configuration("patched-debug", "clang", ("-DGF_DEBUG_CPU=ON",)),
    Configuration(
        "patched-old-compiler", "clang", ("-DCMAKE_C_COMPILER=clang-17",), has_kernels=False
    ),
    Configuration("patched-lto", "gcc", ("-DCMAKE_INTERPROCEDURAL_OPTIMIZATION=ON",)),
    Configuration("patched-cflags-lto", "gcc", ("-DCMAKE_C_FLAGS=-flto=auto",)),
]

NO_V = Situation("rv-rvv-ceph")
V_128, V_256, V_512 = (Situation("rv-rvv-ceph", vlen) for vlen in (128, 256, 512))


# ---- the programs that run in each configuration -------------------------------------------------


def where(s: Situation) -> str:
    return f"vlen={s.vlen}" if s.vlen else "v=false"


def bench(s: Situation, environment: str = "") -> Test:
    arguments = ("count", "reed_sol_van", 7, 3, 8, 65536, 2)
    name = " ".join(filter(None, [where(s), environment]))
    name = f"jerasure_bench reed_sol_van 7+3 [{name}]"
    detail = r"verify=\w+ coding_hash=\w+"
    return Test(name, s, "jerasure_bench", arguments, "verify=OK", detail=detail)


REGION_CHECK = Test(
    "gf_region_check 8 quick [vlen=256]",
    V_256,
    "gf_region_check",
    (8, "quick"),
    "rvv=1 total mismatches=0",
    detail=r"rvv=.*",
)


def tests_everywhere() -> list[Test]:
    """With V, with V switched off, and without V."""
    with_v = [t for s in (V_128, V_256, V_512) for t in (s, replace(s, environment=DISABLE_RVV))]
    tests = []
    for s in [*with_v, NO_V]:
        environment = s.environment or "default"
        place = f"[{where(s)} {environment}]"
        example = ("reed_sol_test_gf", (7, 3, 8, 1, "-"), "successful")
        tests += [Test(f"reed_sol_test_gf 7 3 8 {place}", s, *example), bench(s, environment)]
        for w in (8, 16, 32):
            tests.append(Test(f"gf_unit {w} A {place}", s, "gf_unit", (w, "A", 1, "-"), "Args:"))
    return [*tests, REGION_CHECK]


def tests_of(configuration: Configuration) -> list[Test]:
    if configuration.name == "patched":
        return tests_everywhere()
    if configuration.name == "patched-debug":  # tells which vectors it has found
        example = ("reed_sol_test_gf", (7, 3, 8, 1, "-"))
        name, line = "detected vectors [{}]", "#gf_cpu_supports_riscv_rvv"
        with_v = [
            Test(name.format(where(s)), s, *example, f"{line} (VLEN={s.vlen})", detail=f"{line}.*")
            for s in (V_256, V_128)
        ]
        without_v = Test(name.format(where(NO_V)), NO_V, *example, "successful", unexpected=line)
        return [*with_v, without_v]
    if configuration.is_patched:
        region_check = REGION_CHECK
        if not configuration.has_kernels:
            region_check = replace(region_check, expected="rvv=0 total mismatches=0")
        return [region_check, bench(V_256), bench(NO_V)]
    return []


# ---- building and inspecting ---------------------------------------------------------------------


def build(configuration: Configuration, jobs: int) -> str:
    """Configure and build from nothing; returns what went wrong, or an empty string."""
    source, directory = REPO / "ceph/cmake-emulation", configuration.directory
    log = BUILD / "logs" / f"ceph-{configuration.name}.log"
    shutil.rmtree(directory, ignore_errors=True)
    log.parent.mkdir(parents=True, exist_ok=True)
    patched = "ON" if configuration.is_patched else "OFF"
    configure = ["cmake", "-S", str(source), "-B", str(directory), "-G", "Ninja"]
    configure += [f"-DCMAKE_TOOLCHAIN_FILE={source}/riscv64-{configuration.compiler}.cmake"]
    configure += ["-DCMAKE_BUILD_TYPE=Release", f"-DCEPH_PATCHED={patched}", *configuration.options]
    text = ""
    for command in (configure, ["cmake", "--build", str(directory), "-j", str(jobs)]):
        r = run(command, merge=True)
        text += f"{quote(command)}\n{r.output}\n"
        log.write_text(text)
        if r.status:
            problem = f"{' '.join(command[:2])}: exit status {r.status}"
            return f"the build fails: {problem}, see {toolchain.relative(log)}"
    missing = [p for p in configuration.programs if not (directory / p).exists()]
    return f"the build fails: no {', '.join(missing)}" if missing else ""


def vector_objects(objects: list[Path]) -> list[str]:
    """The names of those that contain vector instructions."""
    objdump = toolchain.find_tool("riscv64-linux-gnu-objdump", "binutils-riscv64-linux-gnu")
    found = []
    for path in objects:
        code = run([objdump, "-d", str(path)]).output
        if re.search(r"\tv[a-z0-9.]+\t", code):
            found.append(path.name)
    return found


def inspect(configuration: Configuration) -> list[Row]:
    """The objects of gf-complete: how many kernels, and which others contain vector code."""
    sources = list((REPO / "gf-complete/src/rvv").glob("*.c"))
    objects = sorted(configuration.directory.glob("**/gf-complete_objs.dir/**/*.o"))
    kernels = [path for path in objects if "rvv" in path.parts]
    others = vector_objects([path for path in objects if path not in kernels])
    detail = f"{len(others)}: {' '.join(others)}" if others else "0"
    if configuration.is_patched:
        expected = len(sources) if configuration.has_kernels else 0
        verdicts = [verdict(len(kernels) == expected), verdict(not others)]
    else:
        verdicts = ["info", "info"]
    return [
        ["RVV objects in jerasure_vendored", verdicts[0], len(kernels)],
        ["non-RVV gf-complete objects containing V instructions", verdicts[1], detail],
    ]


def verdict(passed: bool) -> str:
    return "pass" if passed else "FAIL"


def execute(configuration: Configuration, test: Test) -> Row:
    path = configuration.directory / test.program
    r = run([*test.situation.emulation(), str(path), *map(str, test.arguments)])
    output = r.output + r.errors
    found = re.search(test.detail, output) if test.detail else None
    passed = r.status == 0 and test.expected in output
    if test.unexpected and test.unexpected in output:
        passed = False
    return [test.name, verdict(passed), found[0] if found else f"rc={r.status}"]


def without_the_patch(configuration: Configuration) -> list[Row]:
    """Ceph's present code works with V and stops without it, which is a known defect."""
    example = Test("", V_256, "reed_sol_test_gf", (7, 3, 8, 1, "-"), "successful", detail="Enc.*")
    rows = [["reed_sol_test_gf 7 3 8 (V cpu)", *execute(configuration, example)[1:]]]
    path = configuration.directory / "gf_unit"
    status = run([*NO_V.emulation(), str(path), "8", "A", "1", "-"]).status
    result = "SIGILL-preexisting" if status == SIGILL else "FAIL"
    detail = f"rc={status}: auto-vectorized scalar code"
    return [*rows, ["gf_unit 8 A on CPU without V (current Ceph main)", result, detail]]


def check(configuration: Configuration, jobs: int) -> list[Row]:
    """All rows of a configuration."""
    problem = build(configuration, jobs)
    if problem:
        return [[configuration.name, "build", "FAIL", problem]]
    programs = f"{len(configuration.programs)} programs"
    rows: list[Row] = [["build", "pass", programs], *inspect(configuration)]
    tests = tests_of(configuration)
    rows += toolchain.in_parallel(lambda test: execute(configuration, test), tests, jobs)
    if not configuration.is_patched:
        rows += without_the_patch(configuration)
    return [[configuration.name, *row] for row in rows]


def main() -> int:
    parser = toolchain.argument_parser(__doc__)
    names = [c.name for c in CONFIGURATIONS]
    parser.add_argument("configurations", nargs="*", metavar="name", help=f"of {', '.join(names)}")
    parser.add_argument("--quick", action="store_true", help="only the patched builds")
    parser.add_argument(
        "--update", action="store_true", help="copy the result to results/ if all is well"
    )
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time")
    args = parser.parse_args()
    if unknown := set(args.configurations) - set(names):
        parser.error(f"unknown configuration {', '.join(unknown)}; there are {', '.join(names)}")
    if args.update and (args.configurations or args.quick):
        parser.error("--update needs all configurations")
    chosen = [c for c in CONFIGURATIONS if c.name in (args.configurations or names)]
    if args.quick:
        chosen = [c for c in chosen if c.is_patched]
    for tool, package in (("cmake", "cmake"), ("ninja", "ninja-build"), ("patch", "patch")):
        toolchain.find_tool(tool, package)
    if not all(c.is_patched for c in chosen) and not UPSTREAM.exists():
        raise toolchain.Missing(
            f"{toolchain.relative(UPSTREAM)} does not exist: run scripts/fetch_upstream.sh"
        )

    rows = []
    for configuration in chosen:
        of_this = check(configuration, args.jobs)
        failed = [row for row in of_this if row[2] == "FAIL"]
        status = "FAILED" if failed else "ok    "
        print(f"{status}  {configuration.name}: {len(of_this)} rows", flush=True)
        for _, name, _, detail in failed:
            print(f"        {name}: {detail}")
        rows += of_this
    result_files.write(RESULT, HEADER, rows)
    if any(row[2] == "FAIL" for row in rows):
        return 1
    if args.update:
        result_files.publish([RESULT])
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
