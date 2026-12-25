#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Result files: written to build/results/, and copied to results/ only when the user says so.

The checks and benchmarks use this file as a module. From a shell script:

  scripts/result_files.py publish <file>...

copies complete files from build/results/ to results/ and notes in results/environment.txt which
commit and which tools made them. A file that is missing or has no rows is an error.
"""

import csv
import platform
import shutil
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import toolchain

NEW = toolchain.BUILD / "results"
PUBLISHED = toolchain.REPO / "results"
ENVIRONMENT = PUBLISHED / "environment.txt"

INTRODUCTION = """\
Which commit and which tools made the files of this directory. The programs that make them write
this file when they are called with --update.
"""

TOOLS = [
    "riscv64-linux-gnu-gcc-14",
    "clang-18",
    "aarch64-linux-gnu-gcc-14",
    "gcc",
    "qemu-riscv64",
]


def write(
    name: str, header: Sequence[str], rows: Iterable[Sequence], directory: Path = NEW
) -> Path:
    """Write a CSV file; the directory is made if it is not there."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    with path.open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return path


def read(path: Path) -> list[dict[str, str]]:
    """The rows of a CSV file, of which there must be at least one."""
    if not path.exists():
        raise toolchain.Missing(f"{toolchain.relative(path)} does not exist")
    with path.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise toolchain.Missing(f"{toolchain.relative(path)} has no rows")
    return rows


# ---- results/ and how they were made -------------------------------------------------------------


def tool_versions() -> list[str]:
    """The first line that each tool prints about its version, for those that are installed."""
    lines = []
    for name in TOOLS:
        try:
            emulated = name.removeprefix("qemu-")
            path = toolchain.emulator(emulated) if emulated != name else name
            r = toolchain.run([path, "--version"])
        except toolchain.Missing:
            continue
        if r.status == 0:
            lines.append(r.output.splitlines()[0])
    return [*lines, f"Python {platform.python_version()}, Linux {platform.release()}"]


def commit() -> str:
    """The commit of the working tree, and whether files besides results and documents differ."""

    def git(*arguments: str) -> str:
        return toolchain.run(["git", "-C", str(toolchain.REPO), *arguments]).output.strip()

    changed = git("status", "--porcelain", "--untracked-files=no", "--", ".", ":!results", ":!docs")
    return (git("rev-parse", "--short", "HEAD") or "unknown") + (" with changes" if changed else "")


def note_environment(names: Iterable[str], heading: str, tools: list[str]) -> None:
    """Move the names into the paragraph of environment.txt with this heading and these tools."""
    names = set(names)
    paragraphs: dict[tuple[str, ...], set[str]] = {(heading, *tools): set()}
    old = ENVIRONMENT.read_text() if ENVIRONMENT.exists() else ""
    for text in old.split("\n\n")[1:]:
        *key, files = text.strip().splitlines()
        paragraphs.setdefault(tuple(key), set()).update(files.removeprefix("made: ").split())
    paragraphs = {key: files - names for key, files in paragraphs.items()}
    paragraphs[(heading, *tools)] |= names
    texts = [
        "\n".join([*key, "made: " + " ".join(sorted(files))])
        for key, files in paragraphs.items()
        if files
    ]
    ENVIRONMENT.write_text("\n\n".join([INTRODUCTION.strip(), *texts]) + "\n")


def publish(names: Iterable[str]) -> None:
    """Copy finished files from build/results/ to results/ and note how they were made."""
    names = list(names)
    for name in names:
        read(NEW / name)  # nothing is copied unless every file has rows
    for name in names:
        shutil.copyfile(NEW / name, PUBLISHED / name)
    today = datetime.now(UTC).date()
    note_environment(names, f"{today}, commit {commit()}", tool_versions())
    print(f"copied to results/: {', '.join(names)}")


def main() -> int:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("action", choices=["publish"])
    parser.add_argument("files", nargs="+", help="names of files in build/results/")
    args = parser.parse_args()
    publish(args.files)
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
