#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Test what the film says in words against the results and the recorded terminal sessions.

New measurements change the numbers of the film by themselves. They can also make a sentence of
narration.py false, such as "PyTorch gains most". Then this program names the sentence, and its exit
status is 1.
"""

import argparse
import re
import sys

import results
from results import CORES, FFT, PRESENT, REPO, SCALAR

FASTER = 1.1  # a smaller ratio of two estimates says nothing


class FalseClaim(Exception):
    """The film says something that the results do not support."""


def claim(holds: bool, sentence: str) -> None:
    if not holds:
        raise FalseClaim(f'the results do not support "{sentence}"')


def check_speed() -> None:
    gains = {name: results.fft_gains(name) for name in ("numpy", "scipy", "torch")}
    gains |= {name: results.code_gains(name) for name in results.CODES}
    for name, values in gains.items():
        claim(min(values.values()) > FASTER, f"{name} is faster on all four cores")
    for core in CORES:
        others = max(gains["numpy"][core], gains["scipy"][core])
        claim(gains["torch"][core] > others, "PyTorch gains most")
        claim(results.layer_gains()[core] > gains["torch"][core], "the layer gains even more")
        largest = max(gains[name][core] for name in results.CODES)
        claim(gains["reed_solomon"][core] == largest, "Ceph's Reed-Solomon code gains most")
        claim(gains["swift"][core] < gains["reed_solomon"][core], "a 10+4 code in Swift gains less")
    for name, is_single in (("numpy", False), ("scipy", False), ("torch", True)):
        share = results.single_precision_share(name)
        claim(share > 0.7 if is_single else share < 0.3, f"the precision that {name} mostly uses")


def check_costs() -> None:
    for core in CORES:
        share = results.memory_share(core)
        claim(1 / 3 < share < 2 / 3, "block by block, moving the data is about half of the work")
    equal, *slower = sorted(results.segment_load_ratios().values())
    claim(equal < FASTER, "on one core a segment load is as fast as two plain loads")
    claim(all(2.5 < r < 3.5 for r in slower), "the others need about three times as long")


def check_comparisons() -> None:
    """The files of the checks that the film names: they are there, and nothing differs."""
    for name, column in (
        ("isal_oracle.csv", "mismatches"),
        ("liberasurecode_oracle.csv", "mismatches"),
        ("jerasure_upstream.csv", "failed"),
        ("ubuntu_pyeclib_tests.csv", "failures"),
        ("ubuntu_pyeclib_tests.csv", "errors"),
    ):
        failures = {int(r[column]) for r in results.rows(REPO, name)}
        claim(failures == {0}, f"the results are right ({name})")
    for name in ("check_numpy.csv", "check_fftw.csv", "check_arrays.csv"):
        failures = {r["failed"] for r in results.rows(FFT, name)}
        claim(failures == {"0"}, f"the results are right ({name})")


def check_project_tests() -> None:
    """The tests of NumPy, SciPy and PyTorch with vectors of any length."""
    for library, column, engine, failing in (
        ("numpy", "variant", "rvv", 0),
        ("torch", "kernels", "engine", 0),
        ("scipy", "module", "rvv", 2),
    ):
        found = [r for r in results.rows(FFT, f"{library}_distro_tests.csv") if r[column] == engine]
        failures = {int(r["failed"]) + int(r["errors"]) for r in found if r["cpu"] != "novec"}
        claim(failures == {failing}, "all tests pass, except for two of SciPy")


def check_board_command() -> None:
    """The command in the scene "limits" is there, with the options that it shows."""
    for repository in (REPO, FFT):
        program = repository / "bench/board.py"
        text = program.read_text() if program.exists() else ""
        claim("--core" in text and "--cpu" in text, f"one command measures it ({program})")


def check_sessions() -> None:
    """What the narration says about the terminal scenes is on the screen."""
    machine = " ".join(results.recorded("fft", "version"))
    claim("riscv64" in machine, "this is PyTorch for RISC-V")
    difference = float(results.recorded("fft", "difference")[0])
    claim(difference < 1e-6, "the result agrees with NumPy's")
    tag = " ".join(results.recorded("fft", "tag"))
    claim("rv64" in tag and not re.search(r"_v\d|_zve\d", tag), "the architecture tag has no V")
    differences = [float(line.split()[-1]) for line in results.recorded("fft", "processors")]
    claim(len(differences) == 5 and max(differences) < 1e-6, "five processors agree with NumPy")

    checksums = [
        line.split()[0]
        for key in ("lengths", "no_v", "off", "original")
        for line in results.recorded("ec", key)
    ]
    claim(len(checksums) == 7 and len(set(checksums)) == 1, "the bytes are the same")
    for costs, version in zip(results.recorded_cycles(), (SCALAR, PRESENT), strict=True):
        for core in CORES:
            published = results.cost("reed_solomon", version, core)
            claim(
                abs(costs[core] / published - 1) < 0.1,
                f"the terminal and the results agree: {core}",
            )


def main() -> int:
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args()
    try:
        check_speed()
        check_costs()
        check_comparisons()
        check_project_tests()
        check_board_command()
        check_sessions()
    except (FalseClaim, results.MissingResult) as e:
        print(f"claims.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
