#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Do the programs that run the checks see failures? Here they run with emulators that are scripts.

They are copied into a temporary directory, whose build/ has programs that print nothing. In PATH
there is no other emulator. This takes some seconds and needs no compiler.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import result_files
import toolchain
from checks import CHECKS
from checks.base import SHORT_PROGRAM

CHECK = CHECKS["region-functions"]  # its last line says what was compared
BUILD = "rv-rvv-gcc"
ANSWERS_VERSION = 'case "$1" in --version) echo "qemu-riscv64 version 0"; exit ;; esac\n'
KERNELS = """\
case "$*" in
  *v=false* | *DISABLE_RVV*) kernels=scalar ;;
  *) kernels=RVV ;;
esac
"""
RIGHT = f'{ANSWERS_VERSION}{KERNELS}echo "1000 comparisons, 0 failed, kernels: $kernels"\n'


class InACopy(unittest.TestCase):
    """The scripts in a temporary directory, with silent programs in build/."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name).resolve()
        for part in ("scripts", "tests", "bench", "liberasurecode", "plugins"):
            shutil.copytree(toolchain.REPO / part, self.repo / part)
        self.tools = self.repo / "tools"
        self.tools.mkdir()
        (self.tools / "env").symlink_to(shutil.which("env"))

    def put(self, *names: str) -> None:
        """Programs in build/ that end well and print nothing."""
        for name in names:
            path = self.repo / "build" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("#!/bin/sh\n")
            path.chmod(0o755)

    def run_with(self, emulator: str | None, *command: str) -> tuple[int, str]:
        """Status and output of a Python program if qemu-riscv64 is this shell script."""
        if emulator is not None:
            script = self.tools / "qemu-riscv64"
            script.write_text(f"#!/bin/sh\n{emulator}")
            script.chmod(0o755)
        environment = {**os.environ, "PATH": str(self.tools)}
        environment.pop("QEMU_PREFIX", None)
        p = subprocess.run(
            [sys.executable, *command],
            cwd=self.repo,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        return p.returncode, p.stdout + p.stderr


class Driver(InACopy):
    """The exit status of tests/run.py, and what it says."""

    PROGRAM = f"{BUILD}/bin/{CHECK.program}"
    COMMAND = ("tests/run.py", "--quick", "--builds", BUILD, CHECK.name)

    def setUp(self) -> None:
        super().setUp()
        self.put(self.PROGRAM, f"{BUILD}/bin/{SHORT_PROGRAM}")

    def assert_fails(self, emulator: str | None, message: str) -> None:
        status, output = self.run_with(emulator, *self.COMMAND)
        self.assertEqual(status, 1, output)
        self.assertIn(message, output)

    def test_passes_if_all_is_well(self) -> None:
        status, output = self.run_with(RIGHT, *self.COMMAND)
        self.assertEqual(status, 0, output)
        self.assertIn("all 1 checks passed", output)
        rows = result_files.read(self.repo / "build/results/quick" / CHECK.results)
        self.assertEqual({row["comparisons"] for row in rows}, {"1000"})

    def test_older_emulator(self) -> None:
        """An option of the processor that it does not know is left out, and the user is told."""
        older = 'case "$*" in *rvv_vl_half_avl*) exit 1 ;; esac\n'
        status, output = self.run_with(older + RIGHT, *self.COMMAND)
        self.assertEqual(status, 0, output)
        self.assertIn("does not know rvv_vl_half_avl=true", output)

    def test_no_emulator(self) -> None:
        self.assert_fails(None, "qemu-riscv64 is not in PATH")

    def test_native(self) -> None:
        """A RISC-V machine needs no emulator, and runs what it can show: with V, and without."""
        (self.repo / "build" / self.PROGRAM).write_text(
            "#!/bin/sh\n"
            "kernels=${GF_COMPLETE_DISABLE_RVV:+scalar}\n"
            'echo "1000 comparisons, 0 failed, kernels: ${kernels:-RVV}"\n'
        )
        status, output = self.run_with(None, *self.COMMAND, "--native", "256")
        self.assertEqual(status, 0, output)
        self.assertIn("2 runs", output)

    def test_emulator_does_not_start(self) -> None:
        self.assert_fails("exit 1\n", "does not work: exit status 1")

    def test_program_is_missing(self) -> None:
        (self.repo / "build" / self.PROGRAM).unlink()
        self.assert_fails(RIGHT, f"build/{BUILD}/bin lacks {CHECK.program}")

    def test_program_crashes(self) -> None:
        self.assert_fails(f"{ANSWERS_VERSION}kill -SEGV $$\n", "exit status 139")

    def test_program_prints_nothing(self) -> None:
        self.assert_fails(ANSWERS_VERSION, "exit status 0, no result")

    def test_program_fails_after_a_good_result(self) -> None:
        self.assert_fails(f"{RIGHT}exit 1\n", "exit status 1")

    def test_nothing_is_compared(self) -> None:
        self.assert_fails(RIGHT.replace("1000", "0"), "nothing was compared")

    def test_results_are_wrong(self) -> None:
        self.assert_fails(RIGHT.replace("0 failed", "3 failed"), "3 failed")

    def test_kernels_are_not_used(self) -> None:
        self.assert_fails(RIGHT.replace("=RVV", "=scalar"), "RVV kernels expected: True")


class OtherPrograms(InACopy):
    """Those that have a driver of their own: nothing may look like a result if programs fail."""

    PLUGINS = ("plugins/libinstruction_classes.so", "plugins/librvvcost.so")
    TESTS = (
        *("lec_interop", "liberasurecode_test", "liberasurecode_threaded_test"),
        *("test_xor_hd_code", "liberasurecode_rs_vand_test", "rs_galois_test"),
    )
    COMMANDS = (
        ("bench/counts.py", "isal-classes"),
        ("bench/cycles.py", "--operations", "xor", "--versions", "present"),
        ("liberasurecode/check_stack.py", "suite"),
        ("liberasurecode/check_stack.py", "cross-builds"),
    )

    def setUp(self) -> None:
        super().setUp()
        names = subprocess.run(
            [sys.executable, "liberasurecode/check_stack.py", "--list-builds"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=True,
        )
        stacks = [f"liberasurecode/{b}/bin/{p}" for b in names.stdout.split() for p in self.TESTS]
        self.put(*self.PLUGINS, f"{BUILD}/bin/isal_oracle", f"{BUILD}/bin/ec_shapes", *stacks)

    def test_programs_fail(self) -> None:
        for emulator in ("exit 1\n", f"{ANSWERS_VERSION}exit 1\n", ANSWERS_VERSION):
            for command in self.COMMANDS:
                with self.subTest(command=command, emulator=emulator):
                    status, output = self.run_with(emulator, *command)
                    self.assertEqual(status, 1, output)
                    self.assertNotIn("Traceback", output)


class ResultFiles(unittest.TestCase):
    """A file that is missing or has no rows is an error, and then nothing goes into results/."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.new, self.published = (Path(directory.name) / d for d in ("new", "published"))
        self.published.mkdir()
        environment = self.published / "environment.txt"
        patch = mock.patch.multiple(
            result_files, NEW=self.new, PUBLISHED=self.published, ENVIRONMENT=environment
        )
        patch.start()
        self.addCleanup(patch.stop)
        result_files.write("full.csv", ["a", "b"], [[1, 2]], self.new)
        result_files.write("empty.csv", ["a", "b"], [], self.new)

    def test_read(self) -> None:
        self.assertEqual(result_files.read(self.new / "full.csv"), [{"a": "1", "b": "2"}])
        for name in ("empty.csv", "missing.csv"):
            with self.subTest(name), self.assertRaises(toolchain.Missing):
                result_files.read(self.new / name)

    def test_publish_all_or_nothing(self) -> None:
        for name in ("empty.csv", "missing.csv"):
            with self.subTest(name), self.assertRaises(toolchain.Missing):
                result_files.publish(["full.csv", name])
            self.assertEqual(list(self.published.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
