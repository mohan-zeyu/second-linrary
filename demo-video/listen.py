#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Let a speech recognizer listen to the film, and print what it hears differently.

This shows where the voice is hard to understand. The film does not need it. Words that sound alike
(plain, plane) and other spellings of a name mean nothing.

  listen.py [SOUND [SUBTITLES]]   a film or a sound file; build/narration.wav and demo.srt

It needs faster-whisper (pip install faster-whisper) and ffmpeg, and takes a few minutes.

environment variable:
  WHISPER_MODEL   a directory with a model for faster-whisper, or the name of one that it downloads;
                  default: small.en
"""

import argparse
import difflib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import speech

HERE = Path(__file__).resolve().parent
RATE = 16000  # samples per second, as Whisper wants them


class Word(NamedTuple):
    text: str
    time: str  # when its caption begins; empty for a word that was heard


def words(text: str, time: str = "") -> list[Word]:
    """The words of a text without punctuation; numbers in words, like the voice reads them."""
    text = speech.numbers_in_words(text).lower().replace("\u2019", "'")  # an apostrophe, too
    return [Word(word, time) for word in re.findall(r"[a-z0-9']+", text)]


def read_subtitles(path: Path) -> list[Word]:
    """The words of a SubRip file: blocks with a number, a line with times, and the text."""
    said = []
    for block in re.split(r"\n\s*\n", path.read_text().strip()):
        _, times, *lines = block.splitlines()
        said += words(" ".join(lines), times[3:8])
    return said


def read_sound(path: Path) -> bytes:
    """One channel of 32-bit numbers. faster-whisper 1.2.1 cannot decode files with PyAV 19."""
    if not shutil.which("ffmpeg"):
        sys.exit("listen.py: ffmpeg is missing (Ubuntu: apt-get install ffmpeg)")
    options = f"-ac 1 -ar {RATE} -f f32le -".split()
    command = ["ffmpeg", "-loglevel", "error", "-i", str(path), *options]
    return subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout


def listen(sound: Path) -> list[Word]:
    """The words that Whisper hears."""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
    except ImportError as e:
        sys.exit(f"listen.py: {e.name} is missing: pip install faster-whisper")
    samples = np.frombuffer(read_sound(sound), np.float32)
    name = os.environ.get("WHISPER_MODEL", "small.en")
    try:
        model = WhisperModel(name, device="cpu", compute_type="int8")
    except (OSError, RuntimeError, ValueError) as e:
        sys.exit(f"listen.py: no model {name}; WHISPER_MODEL can name a directory\n{e}")
    segments, _ = model.transcribe(samples, language="en", condition_on_previous_text=False)
    return [word for segment in segments for word in words(segment.text)]


def compare(said: list[Word], heard: list[Word]) -> int:
    """Print the differences, with a word before and behind them. Returns the number of words."""

    def text(part: list[Word]) -> str:
        return " ".join(word.text for word in part)

    texts = [word.text for word in said], [word.text for word in heard]
    different = 0
    for kind, i, j, k, m in difflib.SequenceMatcher(None, *texts, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        different += max(j - i, m - k)
        time = said[min(i, len(said) - 1)].time
        context = f"{text(said[max(0, i - 1) : i])} [{text(said[i:j])}] {text(said[j : j + 1])}"
        print(f"{time}  {context}   heard: [{text(heard[k:m])}]")
    return different


def main() -> int:
    summary, _, details = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("sound", nargs="?", type=Path, default=HERE / "build/narration.wav")
    parser.add_argument("subtitles", nargs="?", type=Path, default=HERE / "demo.srt")
    args = parser.parse_args()
    for path in (args.sound, args.subtitles):
        if not path.exists():
            sys.exit(f"listen.py: {path} does not exist")
    said = read_subtitles(args.subtitles)
    different = compare(said, listen(args.sound))
    print(f"{len(said)} words, {different} heard differently ({100 * different / len(said):.1f} %)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
