# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Where the tools are, and how a program of build/ runs on which processor.

Tools are looked up in PATH. scripts/lib.sh is the twin of this module for shell scripts.
Environment variables:
  QEMU_PREFIX     an installation of QEMU, if its programs are not in PATH
  NATIVE_RUNNER   a command to put before programs that run on this machine, to try
                  "tests/run.py --native" and bench/board.py without a RISC-V board
"""

import argparse
import functools
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "build"
COUNTING_PLUGIN = BUILD / "plugins/libinstruction_classes.so"
RISCV_SYSROOT = Path("/usr/riscv64-linux-gnu")  # shared C library of Ubuntu's cross compiler

DISABLE_RVV = "GF_COMPLETE_DISABLE_RVV=1"
TIMED_OUT = 124  # the status that timeout(1) reports

# The bits of a vector register if programs for riscv64 run on this machine instead of in QEMU
# (tests/run.py --native), or 0.
native_bits = 0


class Missing(Exception):
    """A tool, a program or a file is missing; the message says how to get it."""


# ---- command lines -------------------------------------------------------------------------------


def argument_parser(documentation: str) -> argparse.ArgumentParser:
    """A parser whose --help shows the documentation of the program, line by line."""
    summary, _, details = documentation.partition("\n")
    return argparse.ArgumentParser(
        description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter
    )


def exit_with(main: Callable[[], int]) -> NoReturn:
    """Run a program; what is missing or broken gives a message and status 1, no traceback."""
    try:
        sys.exit(main())
    except (Missing, RuntimeError, FileNotFoundError) as e:
        sys.exit(f"{Path(sys.argv[0]).name}: {e}")
    except BrokenPipeError:  # the reader of the output, such as head, has seen enough
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(1)


def relative(path: Path) -> str:
    """A path as one types it at the top of the repository."""
    return str(path.relative_to(REPO) if path.is_relative_to(REPO) else path)


# ---- tools and processors ------------------------------------------------------------------------


def find_tool(name: str, package: str) -> str:
    """The path of a program, or Missing with the package of Ubuntu that has it."""
    found = shutil.which(name)
    if not found:
        raise Missing(f"{name} is missing (Ubuntu: apt-get install {package})")
    return found


def native_runner() -> list[str]:
    """What stands before a program that runs on this machine: usually nothing."""
    return shlex.split(os.environ.get("NATIVE_RUNNER", ""))


@functools.cache
def emulator(architecture: str) -> str:
    """The path of QEMU's user-mode emulator, after a test that it works."""
    name = f"qemu-{architecture}"
    prefix = os.environ.get("QEMU_PREFIX")
    found = shutil.which(name) or (prefix and shutil.which(f"{prefix}/bin/{name}"))
    if not found:
        raise Missing(
            f"{name} is not in PATH (Ubuntu: apt-get install qemu-user); "
            "for another installation set QEMU_PREFIX"
        )
    r = run([found, "--version"])
    if r.status or "version" not in r.output:
        raise Missing(f"{found} does not work: exit status {r.status} {r.last_line()}")
    return found


def riscv_cpu(vlen: int, options: str = "") -> str:
    """QEMU's name of a processor with vector registers of vlen bits; 0: without vectors.

    QEMU 8.2 prints a message among the results if the version of V is not named.
    """
    vectors = f"v=true,vext_spec=v1.0,vlen={vlen},elen=64" if vlen else "v=false"
    return ",".join(filter(None, ["rv64", vectors, "zba=true,zbb=true,zbs=true", options]))


@dataclass(frozen=True)
class Situation:
    """A build, and the processor and the environment in which its programs run."""

    build: str  # a variant of scripts/build.sh
    vlen: int = 0  # bits of a vector register; 0: a processor without vectors
    cpu_options: str = ""  # more properties of QEMU's processor
    environment: str = ""  # VARIABLE=value

    @property
    def architecture(self) -> str:
        """The name in QEMU's programs."""
        variant = self.build.removeprefix("up-").removeprefix("v1.1-")
        return {"rv": "riscv64", "a64": "aarch64", "x86": "x86_64"}[variant.split("-")[0]]

    @property
    def uses_rvv(self) -> bool:
        """Whether gf-complete has to choose its RVV kernels."""
        has_kernels = "rv-rvv" in self.build
        return has_kernels and self.vlen > 0 and self.environment != DISABLE_RVV

    @property
    def is_possible(self) -> bool:
        """Whether its programs can run: in QEMU everything can, a RISC-V machine is as it is."""
        has_these_vectors = self.vlen == native_bits or "rv-scalar" in self.build
        is_this_machine = self.architecture == "riscv64" and has_these_vectors
        return not native_bits or (is_this_machine and not self.cpu_options)

    def __str__(self) -> str:
        processor = {"aarch64": "qemu", "x86_64": "native"}.get(self.architecture)
        if processor is None:
            processor = f"vlen={self.vlen}" if self.vlen else "no V"
        options = self.cpu_options.replace(",", " ")
        return " ".join(filter(None, [processor, options, self.environment]))

    def emulation(self, qemu_options: Iterable[str] = (), always: bool = False) -> list[str]:
        """What stands before a program; for x86-64 the emulator only if always is set."""
        if native_bits:
            return [*(["env", self.environment] if self.environment else []), *native_runner()]
        if self.architecture == "x86_64" and not always:
            # ThreadSanitizer cannot live with the address randomisation of newer kernels
            fixed_addresses = ["setarch", "-R"] if self.build.endswith("-tsan") else []
            return [*fixed_addresses, *(["env", self.environment] if self.environment else [])]
        cpu = riscv_cpu(self.vlen, self.cpu_options) if self.architecture == "riscv64" else "max"
        variables = ["-E", self.environment] if self.environment else []
        return [emulator(self.architecture), "-cpu", cpu, *variables, *qemu_options]

    def program(self, name: str) -> Path:
        return BUILD / self.build / "bin" / name

    def command(self, program: str, *arguments: object) -> list[str]:
        return [*self.emulation(), str(self.program(program)), *map(str, arguments)]

    def shared_command(
        self,
        libraries: Iterable[Path],
        program: Path,
        *arguments: object,
        qemu_options: Iterable[str] = (),
    ) -> list[str]:
        """For a program that is linked dynamically: with the libraries of these directories."""
        path = "LD_LIBRARY_PATH=" + ":".join(map(str, libraries))
        if self.architecture == "x86_64":
            return ["env", path, str(program), *map(str, arguments)]
        if native_bits:
            return ["env", path, *self.emulation(), str(program), *map(str, arguments)]
        options = ["-L", str(RISCV_SYSROOT), "-E", path, *qemu_options]
        return [*self.emulation(options), str(program), *map(str, arguments)]


def require_programs(wanted: Iterable[tuple[str, str]]) -> None:
    """Raise Missing if one of these (build, program) has not been built."""
    missing: dict[str, list[str]] = {}
    for build, program in sorted(set(wanted)):
        if not Situation(build).program(program).exists():
            missing.setdefault(build, []).append(program)
    if missing:
        lines = [f"build/{build}/bin lacks {', '.join(p)}" for build, p in missing.items()]
        raise Missing("\n".join([*lines, f"run scripts/build.sh {' '.join(missing)}"]))


# ---- running programs ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Run:
    """A finished command."""

    command: list[str]
    status: int  # as a shell reports it: 128 + n after signal n
    output: str  # undecodable bytes are kept as surrogates, see output_bytes()
    errors: str
    seconds: float = 0

    def output_bytes(self) -> bytes:
        return self.output.encode("utf-8", "surrogateescape")

    def last_line(self) -> str:
        lines = (self.output + self.errors).strip().splitlines()
        return lines[-1] if lines else ""


def run(
    command: list[str],
    timeout: float | None = None,
    merge: bool = False,
    directory: Path | None = None,
    environment: dict[str, str] | None = None,
) -> Run:
    """Run a command to its end; merge puts standard error into the output, as 2>&1 does."""
    start = time.monotonic()
    try:
        p = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if merge else subprocess.PIPE,
            timeout=timeout,
            cwd=directory,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return Run(command, TIMED_OUT, "", f"no end after {timeout:.0f} s", timeout)
    except OSError as e:
        return Run(command, 127, "", str(e))
    status = p.returncode if p.returncode >= 0 else 128 - p.returncode
    texts = [(t or b"").decode("utf-8", "surrogateescape") for t in (p.stdout, p.stderr)]
    return Run(command, status, *texts, time.monotonic() - start)


def quote(command: list[str]) -> str:
    """The command as one types it at the top of the repository."""
    return shlex.join(command).replace(f"{REPO}/", "")


def in_parallel[Item, Result](
    function: Callable[[Item], Result], items: Iterable[Item], jobs: int
) -> Iterator[Result]:
    """The results in the order of the items, with so many jobs at a time."""
    with ThreadPoolExecutor(jobs) as pool:
        yield from pool.map(function, items)


# ---- counting instructions -----------------------------------------------------------------------


def count(
    command_with: Callable[[list[str]], list[str]], environment: dict[str, str] | None = None
) -> tuple[dict[str, int], str]:
    """Executed instructions of a command, {"total": ...} and more for RISC-V, and its output.

    command_with(options) is the command with these options for QEMU.
    """
    if not COUNTING_PLUGIN.exists():
        raise Missing(f"{relative(COUNTING_PLUGIN)} does not exist: run plugins/build.sh")
    with tempfile.NamedTemporaryFile("r", suffix=".txt") as log:
        plugin = ["-plugin", str(COUNTING_PLUGIN), "-d", "plugin", "-D", log.name]
        r = run(command_with(plugin), environment=environment)
        counts = {name: int(n) for name, n in re.findall(r"(\w+)=(\d+)", log.read())}
    if r.status or not counts.get("total"):
        raise RuntimeError(f"{quote(r.command)}: exit status {r.status}: {r.last_line()}")
    return counts, r.output.strip()


def count_instructions(
    situation: Situation, program: str, *arguments: object
) -> tuple[dict[str, int], str]:
    """count() for a program of a build; those for x86-64 run in the emulator, too."""
    path = str(situation.program(program))
    return count(
        lambda options: [*situation.emulation(options, always=True), path, *map(str, arguments)]
    )
