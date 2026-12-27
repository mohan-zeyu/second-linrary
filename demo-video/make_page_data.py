#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Collect what page/index.html shows into build/data.js: time line, numbers, terminal sessions."""

import argparse
import json
import sys
from pathlib import Path

import results
from speech import whole_in_words

BUILD = Path(__file__).resolve().parent / "build"


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    timeline = json.loads((BUILD / "timeline.json").read_text())
    defects = results.fixed_defects()
    data = {
        "timeline": timeline,
        "sessions": results.sessions(),
        "defects": {"number": defects, "words": whole_in_words(defects)},
        **results.film_data(),
    }
    (BUILD / "data.js").write_text(f"const DATA = {json.dumps(data, indent=1)};\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
