#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Estimated cycles of ./encode-original and ./encode for each byte of a file, on four cores.

Each program encodes the file, and a file of twice the length. The difference is the cost of the
bytes; the start of the program cancels. plugins/rvvcost.py has the cost model.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plugins"))
import rvvcost  # noqa: E402

PROGRAMS = ("./encode-original", "./encode")


def cycles(core: str, program: str, file: Path) -> int:
    with tempfile.TemporaryDirectory() as directory:
        log = Path(directory, "log")
        command = rvvcost.command(core, [program, file], log)
        subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
        return rvvcost.parse(log.read_text())["cycles.serial"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    content = parser.parse_args().file.read_bytes()

    print(f"{'cycles per byte':18}" + "".join(f"{program:>20}" for program in PROGRAMS))
    with tempfile.TemporaryDirectory() as directory:
        once, twice = Path(directory, "once"), Path(directory, "twice")
        once.write_bytes(content)
        twice.write_bytes(content + content)
        for name, core in rvvcost.CORES.items():
            costs = [
                (cycles(name, program, twice) - cycles(name, program, once)) / len(content)
                for program in PROGRAMS
            ]
            print(f"{core.name.split(' (')[0]:18}" + "".join(f"{cost:20.2f}" for cost in costs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
