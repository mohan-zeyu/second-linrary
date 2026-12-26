#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the pocketfft-rvv and gf-complete-rvv authors
"""Does tests/mistakes.py tell a mistake that a check notices from one that only breaks something?

It runs in a temporary directory with a single source file, whose only word says how the check of
this file ends. This takes some seconds and needs no compiler.

This program is the same in the repositories pocketfft-rvv and gf-complete-rvv.
"""

import csv
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PROGRAM = "tests/mistakes.py"
PARTS = (PROGRAM, "scripts/toolchain.py", "scripts/result_files.py")

# What tests/run.py prints and returns when the word stands for the outcome of a program
CHECK = """\
#!/bin/sh
case "$(cat source/word)" in
  right | unnoticed)
    echo "ok      the word" ;;
  wrong)
    printf 'FAILED  the word  1 of 1 runs failed\\n        program: wrong bytes\\n'; exit 1 ;;
  endless)
    printf 'FAILED  the word  1 of 1 runs failed\\n        program: no end after 9 s\\n'; exit 1 ;;
  incompatible)
    printf 'FAILED  the word\\n        the build fails\\n'; exit 1 ;;
  misspelt)
    echo "run.py: the program cannot be built"; exit 1 ;;
  hanging)
    sleep 99 ;;
esac
"""


class PlantedMistakes(unittest.TestCase):
    """The exit status of tests/mistakes.py, and what it says and writes."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name).resolve()
        for name in ("scripts", "tests", "source", "results"):
            (self.repo / name).mkdir()
        for name in PARTS:
            shutil.copy2(REPO / name, self.repo / name)
        self.put("source/word", "right\n")
        self.put("source/check", CHECK)
        (self.repo / "source/check").chmod(0o755)

    def put(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text)

    def list_mistakes(self, *words: str, **more: object) -> None:
        """One mistake for each word, which takes the place of the right one."""
        lines = ['sources = ["source"]', "[checks]", '"the word" = "source/check"']
        for word in words:
            entry = {"name": word, "file": "source/word", "what": "another word", "old": "right"}
            entry |= {"new": word, "checks": ["the word"], **more}
            lines += ["[[mistake]]"] + [f"{key} = {json.dumps(v)}" for key, v in entry.items()]
        self.put("tests/mistakes.toml", "\n".join(lines))

    def run_program(self, *options: str) -> tuple[int, str]:
        p = subprocess.run(
            [sys.executable, PROGRAM, "-j", "2", *options],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        return p.returncode, p.stdout + p.stderr

    def rows(self, directory: str = "build/results") -> list[list[str]]:
        with (self.repo / directory / "mistakes.csv").open(newline="") as f:
            return list(csv.reader(f))[1:]

    def test_noticed(self) -> None:
        self.list_mistakes("wrong")
        status, output = self.run_program()
        self.assertEqual(status, 0, output)
        self.assertIn("1 of 1 mistakes were noticed", output)
        expected = ["wrong", "source/word", "another word", "the word", "program: wrong bytes"]
        self.assertEqual(self.rows(), [expected])
        self.assertEqual((self.repo / "source/word").read_text(), "right\n")

    def test_not_noticed(self) -> None:
        self.list_mistakes("wrong", "unnoticed")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("MISSED  unnoticed", output)
        self.assertIn("1 of 2 mistakes were noticed", output)
        self.assertEqual([row[3] for row in self.rows()], ["the word", "MISSED"])

    def test_nothing_compared(self) -> None:
        """A program that cannot be built or finds no end shows nothing about the check."""
        self.list_mistakes("misspelt", "endless", "incompatible")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("the program cannot be built", output)
        self.assertIn("0 of 3 mistakes were noticed, 3 could not be tried", output)

    def test_expected_message(self) -> None:
        self.list_mistakes("incompatible", message="the build fails")
        self.assertEqual(self.run_program()[0], 0)
        self.list_mistakes("wrong", message="the build fails")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("ERROR   wrong", output)

    def test_time_limit(self) -> None:
        """What the check has started ends with it: otherwise this takes as long as its sleep."""
        text = (self.repo / PROGRAM).read_text()
        self.assertEqual(text.count("\nTIME_LIMIT = 600 "), 1)
        self.put(PROGRAM, text.replace("\nTIME_LIMIT = 600 ", "\nTIME_LIMIT = 1 "))
        self.list_mistakes("hanging")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("no end after 1 s", output)

    def test_list_does_not_fit(self) -> None:
        self.list_mistakes("wrong", old="wright")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("source/word has the text to change 0 times instead of once", output)
        self.assertFalse((self.repo / "build").exists(), "something was run")

    def test_check_fails_without_mistake(self) -> None:
        self.put("source/word", "wrong\n")
        self.list_mistakes("unnoticed", old="wrong")
        status, output = self.run_program()
        self.assertEqual(status, 1, output)
        self.assertIn("the word fails without a mistake: program: wrong bytes", output)

    def test_results(self) -> None:
        """results/ gets a complete list in which every mistake was noticed, and nothing else."""
        self.list_mistakes("wrong", "unnoticed")
        self.assertEqual(self.run_program("--update", "wrong")[0], 2)
        self.assertEqual(self.run_program("--update")[0], 1)
        self.assertEqual(list((self.repo / "results").iterdir()), [])
        self.list_mistakes("wrong")
        status, output = self.run_program("--update")
        self.assertEqual(status, 0, output)
        self.assertEqual(self.rows("results"), self.rows())


if __name__ == "__main__":
    unittest.main()
