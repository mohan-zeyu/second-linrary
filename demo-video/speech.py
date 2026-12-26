# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""From the written text to a text that the speech program reads correctly.

The narration is written once. Captions show it as it is; spoken() replaces names by spellings with
the right sound and numbers by words. For every name, NAMES also has the phonemes that must come
out, and wrong_names() compares them with those of the speech program.
"""

import re
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple


class Sound(NamedTuple):
    spelling: str
    phonemes: str


NAMES = {
    "pocketfft": Sound("pocket FFT", "pˈɒkɪt ˌɛfˌɛftˈiː"),
    "gf-complete": Sound("GF complete", "dʒˌiːʲˈɛf kəmplˈiːt"),
    "jerasure": Sound("jay erasure", "dʒˈeɪ ɪɹˈeɪʒə"),
    "liberasurecode": Sound("lib erasure code", "lˈɪb ɪɹˈeɪʒə kˈəʊd"),
    "NumPy": Sound("numpie", "nˈʌmpaɪ"),
    "SciPy": Sound("sighpie", "sˈaɪpaɪ"),
    "PyTorch": Sound("pie torch", "pˈaɪ tˈɔːɹtʃ"),
    "ITK": Sound("I T K", "aɪ tˈiː kˈeɪ"),
    "OpenStack": Sound("open stack", "ˈəʊpən stˈak"),
    "RISC-V": Sound("risk five", "ɹˈɪsk fˈaɪv"),
    "ARM": Sound("arm", "ˈɑːm"),
    "ISA-L": Sound("I.S.A.L", "ˌaɪˌɛsˌeɪˈɛl"),
    "Cauchy": Sound("coashy", "kˈəʊʃi"),
    "Reed-Solomon": Sound("Reed Solamon", "ɹˈiːd sˈɒləmən"),
    "RAID-6": Sound("raid six", "ɹˈeɪd sˈɪks"),
}

UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
UNITS += ["eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen"]
UNITS += ["eighteen", "nineteen"]
TENS = ["zero", "ten", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def whole_in_words(n: int) -> str:
    if n < 20:
        return UNITS[n]
    if n < 100:
        return TENS[n // 10] + (f" {UNITS[n % 10]}" if n % 10 else "")
    size, name = (1000, "thousand") if n >= 1000 else (100, "hundred")
    rest = f" {whole_in_words(n % size)}" if n % size else ""
    return f"{whole_in_words(n // size)} {name}{rest}"


def in_words(number: str) -> str:
    """A number as it is written, such as 1,024 or 2.8, in words."""
    whole, _, digits = number.replace(",", "").partition(".")
    words = whole_in_words(int(whole))
    return f"{words} point {' '.join(UNITS[int(d)] for d in digits)}" if digits else words


def numbers_in_words(text: str) -> str:
    """The text with words for its numbers, and for a plus sign between two of them."""
    text = re.sub(r"(?<=\d)\+(?=\d)", " plus ", text)
    return re.sub(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?", lambda m: in_words(m[0]), text)


def spoken(text: str) -> str:
    text = text.replace(":", ",")  # after a colon, the voice makes no pause
    text = re.sub(r"\bx86\b", "x eighty six", text)
    for name, sound in NAMES.items():
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", sound.spelling, text)
    return numbers_in_words(text)


def with_r(british: str, american: str) -> str:
    """The British phonemes of a sentence with the r of words such as core and board.

    An American voice that was trained with British phonemes needs it: in these, "cores" and "cause"
    are the same.
    """
    words, american_words = british.split(" "), american.split(" ")
    if len(words) != len(american_words):
        return british
    pairs = zip(words, american_words, strict=True)
    return " ".join(re.sub("ɔː(?!ɹ)", "ɔːɹ", b) if "ɔːɹ" in a else b for b, a in pairs)


def wrong_names(phonemes_of: Callable[[str], str]) -> list[str]:
    """The names that the speech program would mispronounce; phonemes_of() asks it."""
    return [
        f"{name}: {found} instead of {sound.phonemes}"
        for name, sound in NAMES.items()
        if (found := phonemes_of(sound.spelling)) != sound.phonemes
    ]


def span(values: list[float]) -> str:
    """The smallest and the largest value for an ear: "1.5 to 2.1", from 5 on without decimals."""

    def rounded(value: float) -> str:
        step = Decimal(1) if value >= 5 else Decimal("0.1")
        text = str(Decimal(str(round(value, 3))).quantize(step, ROUND_HALF_UP))
        return text.removesuffix(".0")

    return f"{rounded(min(values))} to {rounded(max(values))}"
