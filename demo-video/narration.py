# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""What the film says.

A scene is a list of captions, each of one to three short sentences. A mark such as [numpy] is the
moment at which the picture that belongs to the next word appears; page/scenes/ refers to it as
"numpy". Words in braces are numbers from the results. speech.py turns the text into what the voice
reads.
"""

from typing import NamedTuple

import results
from speech import span, whole_in_words


class Caption(NamedTuple):
    text: str
    pause: float = 0.0  # seconds of silence after it, in addition to the usual ones


def numbers() -> dict[str, str]:
    """The values for the braces; a span reaches from the smallest to the largest of the cores."""
    per_core = {name: results.fft_gains(name) for name in ("numpy", "scipy", "torch")}
    per_core["layer"] = results.layer_gains()
    per_core |= {name: results.code_gains(name) for name in results.CODES}
    per_core["original_cycles"], per_core["cycles"] = results.recorded_cycles()
    spans = {name: span(list(values.values())) for name, values in per_core.items()}
    return spans | {"defects": whole_in_words(results.fixed_defects())}


SCENES = {
    "title": [
        Caption(
            "Many programs are built on the same few [libraries]libraries. "
            "This film is about [names]two of them, "
            "and about making them fast on RISC-V processors with vectors."
        ),
    ],
    "who": [
        Caption(
            "The first one is [fft]pocketfft. It finds the [signal]frequencies in a signal: "
            "for [numpy]NumPy, [scipy]SciPy, [torch]PyTorch and [itk]ITK."
        ),
        Caption(
            "The second is a pair: [ec]gf-complete and jerasure. "
            "It adds [coding]coding chunks to stored data, so that [lost]lost chunks can be "
            "[restored]restored: for [ceph]Ceph and [swift]OpenStack Swift."
        ),
        Caption(
            "On [x86]x86 and ARM, both have vector code: "
            "one instruction [many]works on many numbers at once."
        ),
        Caption(
            "On [riscv]RISC-V, as most Linux distributions build them, "
            "they handle [single]one number after the other: scalar code.",
            pause=1.0,
        ),
    ],
    "measure": [
        Caption(
            "This work adds the vector code. How fast is it? [board]No RISC-V board was available, "
            "so every speed in this film is an [estimate]estimate."
        ),
        Caption(
            "The [prices]cost of each vector instruction has been measured and published, "
            "for [cores]four real processor cores."
        ),
        Caption(
            "An [emulator]emulator runs the complete program, [sum]adds up these costs, "
            "and simulates the [caches]caches.",
            pause=0.6,
        ),
        Caption(
            "Why not just [count]count instructions? This one loads pairs of numbers and "
            "separates them: the work of [plain]two plain loads."
        ),
        Caption(
            "But only [as_fast]one of the four cores is as fast with it. "
            "The [slower]others need about three times as long.",
            pause=1.0,
        ),
    ],
    "fft_idea": [
        Caption(
            "One [call]call of NumPy's FFT transforms many lines of numbers, "
            "and each line takes [steps]several steps. Three ideas make this fast."
        ),
        Caption(
            "[pairs]Idea one: complex numbers come in pairs, but vectors work best on plain "
            "arrays. So the first step takes the pairs [split]apart."
        ),
        Caption(
            "All [middle]steps in between work on two plain arrays. "
            "Only the last step puts the pairs [join]together again.",
            pause=0.5,
        ),
        Caption(
            "[lock_step]Idea two: many lines move in lock step. Every line has its own "
            "[lane]place in the vector. Nothing is rearranged between the steps, "
            "and the vectors stay [full]full to the last one.",
            pause=0.5,
        ),
        Caption(
            "[long]Idea three: a long line does not fit into the cache. "
            "So it is folded into a [matrix]matrix. "
            "First all [columns]columns are transformed, then all [rows]rows."
        ),
        Caption(
            "What matters is the [order]order in memory. Rows move in lock step, too. "
            "In a plain matrix, their numbers would lie [jump]far apart."
        ),
        Caption(
            "Here, they are stored in the [reading]order in which they will be read. "
            "And the data goes to main memory and back only [twice]twice.",
            pause=0.6,
        ),
    ],
    "fft_demo": [
        Caption(
            "This is [start]PyTorch for RISC-V, as Ubuntu ships it. "
            "The vector code comes as an extension. One [load]line loads it."
        ),
        Caption(
            "The [call]rest of the program stays as it is. "
            "And the [agree]result agrees with NumPy's.",
            pause=0.8,
        ),
        Caption(
            "The extension's architecture [tag]tag has no V: "
            "it also loads on processors without vectors."
        ),
        Caption(
            "So the [loop]same file runs on five processors: with vectors of 128 to 1,024 bits, "
            "and without vectors. The [difference]differences from NumPy are rounding errors.",
            pause=0.8,
        ),
    ],
    "fft_results": [
        Caption(
            "How much faster are [chart]whole calls? [numpy]NumPy's are on average {numpy} times "
            "as fast as [scalar]scalar code, depending on the core. "
            "Those of [scipy]SciPy, {scipy} times."
        ),
        Caption(
            "[torch]PyTorch gains most, {torch} times. It mostly works in single precision, "
            "where twice as many numbers fit into a vector.",
            pause=0.6,
        ),
        Caption(
            "And in the [layer]PyTorch that you have just seen, "
            "the transform of one layer of a vision model is {layer} times as fast.",
            pause=1.0,
        ),
    ],
    "ec_idea": [
        Caption(
            "The other two libraries protect stored data. From [data]seven data chunks, they "
            "calculate [coding]three coding chunks. Any [lost]three of the ten can get lost: "
            "the others are enough to [restored]restore them."
        ),
        Caption(
            "For that, every byte is multiplied by a [constant]constant, in a special arithmetic. "
            "Two small [tables]tables do it."
        ),
        Caption(
            "The [low]low half of the byte looks into one, the [high]high half into the other. "
            "One vector instruction looks up a [register]whole register.",
            pause=0.6,
        ),
        Caption(
            "With that, moving the data is about half of the work. "
            "The [passes]original code passes over the memory 21 times, once for each product.",
            pause=1.0,
        ),
        Caption(
            "[one_pass]One pass is enough: take a small piece of all seven data chunks, "
            "keep the three sums in registers, and store them [once]once.",
            pause=1.0,
        ),
    ],
    "ec_demo": [
        Caption(
            "This program encodes a [encode]file as Ceph does: "
            "for every seven data chunks, it writes three coding chunks."
        ),
        Caption(
            "At [lengths]four vector lengths, [no_v]without vectors, and with the vector code "
            "[off]switched off, the bytes are the same. "
            "And they are the bytes of the [original]original libraries.",
            pause=1.6,
        ),
        Caption(
            "The [costs]cost model adds up the cycles for each byte of the file: "
            "{original_cycles} with the original, {cycles} here.",
            pause=1.0,
        ),
    ],
    "ec_results": [
        Caption(
            "The [reed_solomon]default code of Ceph's jerasure plugin, Reed-Solomon 7+3, "
            "is {reed_solomon} times as fast."
        ),
        Caption("[raid6]RAID-6, {raid6} times. A [cauchy]Cauchy code, {cauchy} times."),
        Caption(
            "A 10+4 code in [swift]Swift gains less, {swift} times: "
            "there, jerasure works with numbers of 16 bits, which need more look-ups."
        ),
        Caption(
            "And [repair]restoring one lost chunk is {repair} times as fast.",
            pause=1.0,
        ),
    ],
    "trust": [
        Caption(
            "Are the [compare]results right? They were compared with [numpy]NumPy and FFTW, "
            "with Intel's library [isal]ISA-L, with liberasurecode, "
            "and with the [original]original code."
        ),
        Caption(
            "[suites]NumPy, SciPy, PyTorch and Swift's library have tests of their own. "
            "They pass with [ubuntu]Ubuntu's packages, except for two of [scipy]SciPy: "
            "these allow less than a rounding error."
        ),
        Caption(
            "[defects]The work also uncovered {defects} older defects. In one of them, a thread "
            "[prepares]prepares its tables, and a second one [reads]reads them too early."
        ),
        Caption(
            "The coding chunks are [wrong]wrong, and nobody notices. "
            "All {defects} are [fixed]fixed here.",
            pause=0.8,
        ),
    ],
    "limits": [
        Caption(
            "What is [unknown]not known? The speed on a real board. The estimate does not see how "
            "instructions [overlap]overlap, nor how long [memory]memory takes: "
            "[large]large chunks will gain less."
        ),
        Caption(
            "[command]One command measures the real speed, and shows it next to the estimates.",
            pause=1.0,
        ),
    ],
    "close": [
        Caption(
            "[places]Code, documents and all results are in the two repositories. "
            "Thank you for watching.",
            pause=1.5,
        ),
    ],
}


def scenes() -> dict[str, list[Caption]]:
    """The scenes with the numbers filled in."""
    values = numbers()
    return {
        name: [c._replace(text=c.text.format(**values)) for c in captions]
        for name, captions in SCENES.items()
    }
