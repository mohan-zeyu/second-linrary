#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Record the terminal scenes: run their commands and keep what they print.

Every command runs exactly as the film shows it, in build/demo/, which demo/build.sh fills. The
Python session is an interactive one on a terminal. The result is capture/sessions.json.

environment variables:
  QEMU_PREFIX      an installation of QEMU, if qemu-riscv64 is not in PATH
  UBUNTU_RISCV64   the packages of Ubuntu, see demo/riscv64-python3
"""

import argparse
import json
import os
import pty
import subprocess
import sys
import termios
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = HERE.parent / "build/demo"
RESULT = HERE / "sessions.json"

SHELL, PYTHON = "$ ", ">>> "
ENCODE = "qemu-riscv64 -cpu rv64,v=true,vlen=256 ./encode report.pdf"

# For each session the key, the prompt and the command of every step. Python runs from the first
# command that starts it to the next one of the shell.
SESSIONS = {
    "fft": [
        ("start", SHELL, "./riscv64-python3 -q"),
        ("import", PYTHON, "import numpy, platform, torch"),
        ("version", PYTHON, "platform.machine(), torch.__version__"),
        ("load", PYTHON, 'torch.ops.load_library("./fft_plugin.so")'),
        ("input", PYTHON, "x = torch.randn(4, 14, 14, 384)"),
        ("call", PYTHON, "y = torch.fft.rfft2(x, dim=(1, 2)).numpy()"),
        ("reference", PYTHON, "z = numpy.fft.rfft2(x.double(), axes=(1, 2))"),
        ("difference", PYTHON, "print(abs(y - z).max() / abs(z).max())"),
        ("tag", SHELL, "riscv64-linux-gnu-readelf -A fft_plugin.so | grep arch"),
        (
            "processors",
            SHELL,
            "for bits in 128 256 512 1024 0; do\n"
            '  echo "$bits bits: $(VLEN=$bits ./riscv64-python3 layer.py)"\n'
            "done",
        ),
    ],
    "ec": [
        ("encode", SHELL, f"{ENCODE} > coding"),
        ("size", SHELL, "wc -c report.pdf coding"),
        (
            "lengths",
            SHELL,
            "for bits in 128 256 512 1024; do\n"
            "  qemu-riscv64 -cpu rv64,v=true,vlen=$bits ./encode report.pdf | sha256sum\n"
            "done",
        ),
        ("no_v", SHELL, "qemu-riscv64 -cpu rv64,v=false ./encode report.pdf | sha256sum"),
        ("off", SHELL, f"GF_COMPLETE_DISABLE_RVV=1 {ENCODE} | sha256sum"),
        ("original", SHELL, f"{ENCODE.replace('./encode', './encode-original')} | sha256sum"),
        ("cycles", SHELL, "./cycles.py report.pdf"),
    ],
}


def environment() -> dict[str, str]:
    """The variables of the caller, with paths that are right in build/demo/ too."""
    result = dict(os.environ)
    for name in {"QEMU_PREFIX", "UBUNTU_RISCV64"} & result.keys():
        result[name] = ":".join(os.path.abspath(path) for path in result[name].split(":"))
    if "QEMU_PREFIX" in result:
        result["PATH"] += f":{result['QEMU_PREFIX']}/bin"
    return result


def shell(command: str) -> str:
    """What the command prints; the end of this program if it fails."""
    done = subprocess.run(
        ["bash", "-o", "pipefail", "-c", command],
        cwd=DEMO,
        env=environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if done.returncode:
        sys.exit(f"record.py: exit status {done.returncode}\n$ {command}\n{done.stdout}")
    return done.stdout


class Python:
    """An interactive Python, on a terminal that does not repeat what is typed."""

    def __init__(self, command: str) -> None:
        self.terminal, inside = pty.openpty()
        settings = termios.tcgetattr(inside)
        settings[3] &= ~termios.ECHO
        termios.tcsetattr(inside, termios.TCSANOW, settings)
        self.process = subprocess.Popen(
            ["bash", "-c", command],
            cwd=DEMO,
            env=environment(),
            stdin=inside,
            stdout=inside,
            stderr=inside,
        )
        os.close(inside)

    def printed(self) -> str:
        """Everything up to the next prompt."""
        text = b""
        while not text.endswith(PYTHON.encode()):
            try:
                text += os.read(self.terminal, 65536)
            except OSError:  # the program has ended
                sys.exit(f"record.py: Python ended early\n{text.decode()}")
        return text.decode().replace("\r\n", "\n").removesuffix(PYTHON)

    def run(self, statement: str) -> str:
        os.write(self.terminal, f"{statement}\n".encode())
        return self.printed()

    def end(self) -> None:
        os.write(self.terminal, termios.tcgetattr(self.terminal)[6][termios.VEOF])
        self.process.wait()
        os.close(self.terminal)


def record(session: str) -> list[dict]:
    steps, python = [], None
    for key, prompt, command in SESSIONS[session]:
        if prompt == SHELL and python:
            python.end()
            python = None
        if "python3 -q" in command:
            python = Python(command)
            output = python.printed()
        else:
            output = python.run(command) if prompt == PYTHON else shell(command)
        print(f"{prompt}{command}\n{output}", end="", flush=True)
        steps.append(
            {"key": key, "prompt": prompt, "command": command, "output": output.splitlines()}
        )
    return steps


def main() -> int:
    summary, _, details = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("session", nargs="*", help=f"one of {', '.join(SESSIONS)}; default: all")
    chosen = parser.parse_args().session or list(SESSIONS)
    if unknown := set(chosen) - set(SESSIONS):
        parser.error(f"no session {', '.join(sorted(unknown))}")
    if not (DEMO / "encode").exists():
        sys.exit("record.py: build/demo/ is empty; demo/build.sh fills it")
    recorded = json.loads(RESULT.read_text()) if RESULT.exists() else {}
    recorded |= {name: record(name) for name in chosen}
    RESULT.write_text(
        json.dumps({name: recorded.get(name, []) for name in SESSIONS}, indent=1) + "\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
