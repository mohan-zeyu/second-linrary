# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""What a shared library shows to the programs that load it, and whether another can replace it."""

import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import toolchain


def binutils(tool: str, *arguments: str) -> str:
    """The output of nm or readelf for riscv64."""
    path = toolchain.find_tool(f"riscv64-linux-gnu-{tool}", "binutils-riscv64-linux-gnu")
    r = toolchain.run([path, *arguments])
    if r.status:
        raise RuntimeError(f"{toolchain.quote(r.command)}: {r.last_line()}")
    return r.output


def names_of(symbols: Iterable[str]) -> list[str]:
    """The names of symbols "type name", in the order of the types."""
    return [symbol.split()[1] for symbol in sorted(symbols)]


def undefined_symbols(library: Path) -> list[str]:
    """The names that a library expects from others."""
    lines = binutils("nm", "-D", "--undefined-only", str(library)).splitlines()
    return sorted(line.split()[1] for line in lines)


@dataclass(frozen=True)
class Interface:
    """The interface of a shared library."""

    soname: str
    needed: tuple[str, ...]  # the libraries it loads
    symbols: frozenset[str]  # that it exports, as "type name"
    glibc: str  # the newest symbol version of glibc that it needs

    @classmethod
    def of(cls, library: Path) -> "Interface":
        if not library.exists():
            raise toolchain.Missing(f"{toolchain.relative(library)} does not exist")
        dynamic = binutils("readelf", "-d", str(library))
        entries = re.findall(r"\((SONAME|NEEDED)\).*\[(.*)\]", dynamic)
        lines = binutils("nm", "-D", "--defined-only", str(library)).splitlines()
        versions = re.findall(r"GLIBC_([0-9.]+)", binutils("readelf", "-V", str(library)))
        newest = max(versions, key=lambda v: [int(n) for n in v.split(".")], default="")
        return cls(
            soname=" ".join(name for kind, name in entries if kind == "SONAME"),
            needed=tuple(sorted(name for kind, name in entries if kind == "NEEDED")),
            symbols=frozenset(" ".join(line.split()[1:3]) for line in lines),
            glibc=f"GLIBC_{newest}" if newest else "",
        )

    def names(self) -> set[str]:
        return set(names_of(self.symbols))


@dataclass(frozen=True)
class Comparison:
    """A new library beside the one that it replaces."""

    new: Interface
    old: Interface

    @property
    def removed(self) -> list[str]:
        return names_of(self.old.symbols - self.new.symbols)

    @property
    def added(self) -> list[str]:
        return names_of(self.new.symbols - self.old.symbols)

    @property
    def compatible(self) -> bool:
        """New symbols are allowed; everything else has to be the same."""
        same = self.new.soname == self.old.soname and self.new.needed == self.old.needed
        return same and not self.removed
