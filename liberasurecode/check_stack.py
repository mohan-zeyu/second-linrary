#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Check OpenStack Swift's path to these libraries: liberasurecode, unchanged, as shared libraries.

Swift's storage policy -> PyECLib -> liberasurecode.so.1 -> dlopen("libJerasure.so.2") ->
libgf_complete.so.1. The programs run in the build, on the processor and with the setting of
GF_COMPLETE_DISABLE_RVV of each situation. Without names all parts run (half an hour):

  suite             upstream's test programs of liberasurecode
  interoperability  encode, lose fragments, decode and rebuild, with the policies of Swift; the
                    fragments have to be the same everywhere
  cross-builds      one build or architecture reads what another one has written
  abi               the libraries can replace those that upstream's sources give
  instructions      executed instructions of liberasurecode_encode and _decode per byte of an object

Needs `liberasurecode/build.sh $(liberasurecode/check_stack.py --list-builds)`, and plugins/build.sh
for the last part. Results go to build/results/. Exit status 1 if anything is wrong.
"""

import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from abi import Comparison, Interface
from toolchain import BUILD, DISABLE_RVV, Run, Situation

Row = list[object]
STACK = BUILD / "liberasurecode"
SEED = 20261108  # of the objects
MIB = 1 << 20

RVV_BUILDS = ("rv-rvv-gcc", "rv-rvv-clang")
UPSTREAM = "up-rv-scalar-gcc"
VECTORS = {b: [Situation(b, vlen) for vlen in (128, 256, 512, 1024)] for b in RVV_BUILDS}
SWITCHED_OFF = {b: Situation(b, 256, environment=DISABLE_RVV) for b in RVV_BUILDS}
SITUATIONS = [
    *VECTORS["rv-rvv-gcc"],
    SWITCHED_OFF["rv-rvv-gcc"],
    Situation("rv-rvv-gcc"),
    *VECTORS["rv-rvv-clang"],
    SWITCHED_OFF["rv-rvv-clang"],
    Situation("rv-scalar-gcc"),
    Situation("rv-scalar-clang"),
    Situation(UPSTREAM),
    Situation(UPSTREAM, 256),
    Situation("x86-sse"),
    Situation("x86-scalar"),
]

ALL_BUILDS = tuple(sorted({s.build for s in SITUATIONS}))

# Policies as in Swift: backend, k, m, w.  liberasurecode_rs_vand does not use gf-complete.
POLICIES = [
    ("jerasure_rs_vand", 10, 4, 16),
    ("jerasure_rs_vand", 4, 2, 16),
    ("jerasure_rs_vand", 6, 3, 16),
    ("jerasure_rs_vand", 4, 2, 8),
    ("jerasure_rs_vand", 8, 3, 8),
    ("jerasure_rs_vand", 6, 3, 32),
    ("jerasure_rs_cauchy", 10, 4, 4),
    ("jerasure_rs_cauchy", 4, 2, 4),
    ("jerasure_rs_cauchy", 4, 2, 8),
    ("jerasure_rs_cauchy", 4, 8, 8),
    ("liberasurecode_rs_vand", 10, 4, 16),
]
SEGMENT = MIB + 3  # Swift's segment and an odd size
SIZES = (SEGMENT, 65543, 4099, 1)


def command(
    s: Situation, program: str, *arguments: object, qemu_options: list[str] = ()
) -> list[str]:
    """A program of the stack; of its libraries, two come from scripts/build.sh."""
    libraries = [STACK / s.build / "lib", BUILD / s.build / "lib"]
    path = STACK / s.build / "bin" / program
    return s.shared_command(libraries, path, *arguments, qemu_options=qemu_options)


def run(s: Situation, program: str, *arguments: object) -> Run:
    return toolchain.run(command(s, program, *arguments), timeout=3600, merge=True)


def columns(s: Situation) -> list[object]:
    """build, cpu and rvv"""
    cpu = "native" if s.architecture == "x86_64" else s.vlen or "nov"
    return [s.build, cpu, "off" if s.environment else "on" if s.uses_rvv else "-"]


def result_line(r: Run) -> list[str]:
    """What lec_interop prints after RESULT."""
    found = re.search(r"^RESULT (.*)$", r.output, re.MULTILINE)
    return found[1].split(",") if found else []


# ---- the parts -----------------------------------------------------------------------------------


def suite_cases(output: str) -> dict[str, Counter]:
    """The cases of liberasurecode_test: how many of each backend passed, and so on.

    A case is a line "N - {function}: backend (idx=i) ... ok". What the libraries write to standard
    error can stand between the dots and the result. Where a backend is not installed, the case
    says so and returns.
    """
    cases: dict[str, Counter] = defaultdict(Counter)
    unfinished = ""
    for line in output.splitlines():
        start = re.match(r"^\d+ - \{[^}]*\}: (\S*) \(idx=\d+\) \.\.\. (.*)$", line)
        backend = (start[1] or "(generic)") if start else unfinished
        text = start[2] if start else line.strip()
        if start and unfinished:
            cases[unfinished]["unfinished"] += 1
            unfinished = ""
        if not backend:
            continue
        if text == "ok":
            cases[backend]["pass"] += 1
            unfinished = ""
        elif "not available" in text:
            cases[backend]["not available"] += 1
            unfinished = ""
        else:
            unfinished = backend
    if unfinished:
        cases[unfinished]["unfinished"] += 1
    return cases


def suite(jobs: int) -> list[Row]:
    """Upstream's own test programs."""

    def one(s: Situation) -> list[Row]:
        first, rows = columns(s), []
        r = run(s, "liberasurecode_test")
        for backend, n in sorted(suite_cases(r.output).items()) or [("(none)", Counter())]:
            passed = r.status == 0 and n.total() and not n["unfinished"]
            numbers = [n["pass"], n["not available"], n["unfinished"], r.status]
            rows.append([*first, "liberasurecode_test", backend, *numbers, status(passed)])
        r = run(s, "liberasurecode_threaded_test")
        lines = r.output.splitlines()
        numbers = [sum(x.endswith(" ok") for x in lines), sum("skip" in x for x in lines), 0]
        passed = r.status == 0 and numbers[0]
        name = "liberasurecode_threaded_test"
        rows.append([*first, name, "(all)", *numbers, r.status, status(passed)])
        # these print nothing if all is well
        for name in ("test_xor_hd_code", "liberasurecode_rs_vand_test", "rs_galois_test"):
            r = run(s, name)
            rows.append([*first, name, "(builtin)", "", "", "", r.status, status(r.status == 0)])
        return rows

    return [row for rows in toolchain.in_parallel(one, SITUATIONS, jobs) for row in rows]


def interoperability(jobs: int) -> list[Row]:
    """Every loss of fragments, and the same fragments in every situation."""

    def one(job: tuple) -> Row:
        s, (backend, k, m, w), size = job
        r = run(s, "lec_interop", "check", backend, k, m, w, size, SEED)
        fields = result_line(r) or [backend, k, m, w, size, *[""] * 5]
        return ["check", *columns(s), *fields, status(r.status == 0 and result_line(r))]

    work = [(s, policy, size) for s in SITUATIONS for policy in POLICIES for size in SIZES]
    rows = list(toolchain.in_parallel(one, work, jobs))
    hashes = defaultdict(set)
    for row in rows:
        hashes[tuple(map(str, row[4:9]))].add(row[10])
    for row in rows:
        if len(hashes[tuple(map(str, row[4:9]))]) > 1:
            row[-1] = "FAIL"  # the fragments of this policy and size differ
    return rows


def cross_builds(jobs: int) -> list[Row]:
    """Fragments written in one situation are read in another."""
    gcc, clang = (VECTORS[b] for b in RVV_BUILDS)  # 128, 256, 512, 1024
    pairs = [
        (gcc[1], Situation(UPSTREAM)),
        (Situation(UPSTREAM), clang[0]),
        (Situation("x86-sse"), gcc[2]),
        (gcc[3], Situation("x86-scalar")),
        (clang[1], SWITCHED_OFF["rv-rvv-gcc"]),
        (Situation("x86-scalar"), clang[3]),
    ]

    def one(job: tuple) -> Row:
        writer, reader, (backend, k, m, w) = job
        with tempfile.TemporaryDirectory() as directory:
            arguments = (backend, k, m, w, SEGMENT, SEED, directory)
            wrote = run(writer, "lec_interop", "write", *arguments)
            read = run(reader, "lec_interop", "read", *arguments)
        a, b = result_line(wrote) or [""] * 10, result_line(read) or [""] * 10
        passed = wrote.status == read.status == 0 and a[6] and a[6] == b[6]
        names = [":".join(map(str, columns(s))) for s in (writer, reader)]
        return [*names, backend, k, m, w, SEGMENT, a[6], *b[6:], status(passed)]

    work = [(*pair, policy) for pair in pairs for policy in POLICIES]
    return list(toolchain.in_parallel(one, work, jobs))


def abi(jobs: int) -> list[Row]:
    """The libraries beside those that upstream's sources give."""
    new, reference = "rv-rvv-gcc", UPSTREAM
    names = [("libgf_complete.so.1", BUILD), ("libJerasure.so.2", BUILD)]
    names += [(f"{name}.so.1", STACK) for name in ("liberasurecode", "libXorcode")]
    names += [(f"{name}.so.1", STACK) for name in ("liberasurecode_rs_vand", "libnullcode")]
    rows = []
    for name, base in names:
        c = Comparison(*(Interface.of(base / b / "lib" / name) for b in (new, reference)))
        needed = [" ".join(library.needed) for library in (c.new, c.old)]
        counts = [len(x) for x in (c.new.symbols, c.old.symbols, c.removed, c.added)]
        removed, added = (" ".join(x) or "none" for x in (c.removed, c.added))
        detail = f"removed: {removed}; added: {added}"
        sonames = [c.new.soname, c.old.soname]
        rows.append(
            [name, new, reference, *sonames, *needed, *counts, status(c.compatible), detail]
        )
    return rows


def instructions(jobs: int) -> list[Row]:
    """Executed instructions per byte of an object of 1 MiB."""
    situations = [s for b in RVV_BUILDS for s in [*VECTORS[b][:3], SWITCHED_OFF[b]]]
    situations.append(Situation(UPSTREAM))
    policies = [POLICIES[i] for i in (0, 1, 3, 4, 5, 6, 8, 10)]
    more = 3  # repetitions in the second run

    def one(job: tuple) -> Row:
        s, (backend, k, m, w), operation = job

        def total(repetitions: int) -> int:
            arguments = (operation, backend, k, m, w, MIB, SEED, repetitions)
            # liberasurecode calls getenv() for every fragment: no environment, the same count
            counts, _ = toolchain.count(
                lambda options: command(s, "lec_interop", *arguments, qemu_options=options),
                environment={},
            )
            return counts["total"]

        per_byte = (total(1 + more) - total(1)) / more / MIB
        return [*columns(s), operation, backend, k, m, w, MIB, f"{per_byte:.4f}"]

    work = [(s, policy, op) for s in situations for policy in policies for op in ("enc", "dec")]
    return list(toolchain.in_parallel(one, work, jobs))


def status(passed: object) -> str:
    return "PASS" if passed else "FAIL"


# ---- command line --------------------------------------------------------------------------------


class Part(NamedTuple):
    function: Callable[[int], list[Row]]
    file: str
    header: str
    builds: tuple[str, ...] = ALL_BUILDS  # that it needs


PARTS = {
    "suite": Part(
        suite,
        "swift_liberasurecode_suite.csv",
        "build,cpu,rvv,program,backend,pass,not_available,unfinished,exit,status",
    ),
    "interoperability": Part(
        interoperability,
        "swift_interoperability.csv",
        "mode,build,cpu,rvv,backend,k,m,w,bytes,frag_len,frag_hash,patterns,decode_bad,recon_bad,"
        "status",
    ),
    "cross-builds": Part(
        cross_builds,
        "swift_cross_builds.csv",
        "writer,reader,backend,k,m,w,bytes,writer_hash,reader_hash,patterns,decode_bad,recon_bad,"
        "status",
    ),
    "abi": Part(
        abi,
        "swift_abi.csv",
        "library,new_build,ref_build,soname_new,soname_ref,needed_new,needed_ref,symbols_new,"
        "symbols_ref,removed,added,status,detail",
        ("rv-rvv-gcc", UPSTREAM),
    ),
    "instructions": Part(
        instructions,
        "swift_instructions.csv",
        "build,cpu,rvv,op,backend,k,m,w,bytes,insns_per_data_byte",
        (*RVV_BUILDS, UPSTREAM),
    ),
}


def check(name: str, jobs: int) -> bool:
    """Run a part, write its result file and say what failed."""
    part = PARTS[name]
    rows = part.function(jobs)
    names = part.header.split(",")
    result_files.write(part.file, names, rows)
    judged = names.index("status") if "status" in names else None
    failed = [row for row in rows if judged is not None and row[judged] != "PASS"]
    for row in failed[:10]:
        print(f"        {','.join(map(str, row))}")
    passed = bool(rows) and not failed
    print(f"{'ok    ' if passed else 'FAILED'}  {name:18} {len(rows)} rows, {len(failed)} failed")
    return passed


def main() -> int:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("parts", nargs="*", metavar="part", help="what to check; default: all")
    parser.add_argument("--list-builds", action="store_true", help="list the builds it needs")
    parser.add_argument(
        "--update", action="store_true", help="copy the results to results/ if all is well"
    )
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time")
    args = parser.parse_args()
    if unknown := [name for name in args.parts if name not in PARTS]:
        parser.error(f"unknown part {', '.join(unknown)}; there are {', '.join(PARTS)}")
    parts = args.parts or list(PARTS)
    builds = sorted({build for name in parts for build in PARTS[name].builds})
    if args.list_builds:
        print("\n".join(builds))
        return 0
    missing = [b for b in builds if not (STACK / b / "bin/lec_interop").exists()]
    if missing:
        raise toolchain.Missing(f"run liberasurecode/build.sh {' '.join(missing)}")
    failed = [name for name in parts if not check(name, args.jobs)]
    if failed:
        print(f"failed: {', '.join(failed)}")
        return 1
    if args.update:
        result_files.publish(PARTS[name].file for name in parts)
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
