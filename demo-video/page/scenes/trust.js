// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// With what the results were compared, the tests of the projects, and one of the defects.
"use strict";
{
  const scene = new Scene("trust");

  function addComparisons() {
    scene.title("Compared with other libraries", 0, "suites");
    const layer = scene.layer(0, "suites");
    const w = 828;
    [
      [LEFT, "pocketfft", "agrees up to rounding with"],
      [996, "gf-complete, jerasure", "makes the same bytes as"],
    ].forEach(([x, name, relation]) => {
      const library = { html: name, x, y: 196, w, h: 110 };
      scene.show(add(layer, "box library-box", library), scene.at("compare"), FADE);
      const text = add(layer, "between", { html: relation, x, y: 330, w, h: 60 });
      scene.show(text, scene.at("compare", 0.5), FADE);
    });
    [
      ["numpy", 0, LEFT, 0, "NumPy"],
      ["numpy", 0.8, LEFT, 1, "FFTW"],
      ["isal", 0, 996, 0, "ISA-L"],
      ["isal", 0.9, 996, 1, "liberasurecode"],
      ["original", 0, LEFT, 2, "the original pocketfft"],
      ["original", 0, 996, 2, "the original libraries"],
    ].forEach(([mark, offset, x, row, html]) => {
      const box = add(layer, "box reference-box", { html, x, y: 414 + row * 144, w, h: 120 });
      scene.show(box, scene.at(mark, offset));
    });
  }

  function addSuites() {
    scene.title("The projects' own tests", "suites", "defects");
    const layer = scene.layer("suites", "defects");
    const w = 414;
    [
      ["NumPy", "numpy.fft"],
      ["SciPy", "scipy.fft"],
      ["PyTorch", "torch.fft"],
      ["PyECLib", "for Swift"],
    ].forEach(([name, part], i) => {
      const x = LEFT + i * (w + 24);
      const what = `<div>${name}<span>${part}</span></div>`;
      const suite = add(layer, "box suite", { html: what, x, y: 270, w, h: 210 });
      scene.show(suite, scene.at("suites", 0.45 * i));
      const isScipy = name === "SciPy";
      const html = isScipy ? "✓ all but two" : "✓ pass";
      const className = `box passed ${isScipy ? "except" : ""}`;
      const result = add(layer, className, { html, x, y: 510, w, h: 140 });
      const begin = isScipy ? scene.at("scipy", -1.2) : scene.at("ubuntu", 0.15 * i - 0.8);
      scene.show(result, begin, FADE);
    });
    const note = "Ubuntu 25.04 for RISC-V, in the emulator";
    scene.show(add(layer, "subtitle", { html: note, x: LEFT, y: 700 }), scene.at("ubuntu"), FADE);
  }

  // ---- the race ----

  /** Two threads as time lines; spans: [thread, text, look, left, width, begin, seconds]. */
  function addThreads(layer, { y, name, begin, spans }) {
    const height = 88;
    const top = (thread) => y + thread * (height + 16);
    scene.show(add(layer, "side strong", { html: name, x: LEFT, y: y - 60 }), begin, FADE);
    ["thread 1", "thread 2"].forEach((html, thread) => {
      const label = add(layer, "side", { html, x: LEFT, y: top(thread) + 24 });
      scene.show(label, begin, FADE);
    });
    const open = [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }];
    for (const [thread, html, look, left, w, start, seconds] of spans) {
      const at = { html, x: 430 + left, y: top(thread), w, h: height };
      scene.animate(add(layer, `span ${look}`, at), open, start, seconds, LINEAR);
    }
  }

  /** A square for each defect: the third one is the example, and in the end all are fixed. */
  function addSquares(layer) {
    const { number } = DATA.defects;
    const place = (i) => ({ x: 1824 + 12 - 64 * (number - i), y: 68, w: 52, h: 48 });
    for (let i = 0; i < number; i++) {
      const square = add(layer, "span neutral", place(i));
      scene.show(square, scene.at("defects", 0.6 + 0.12 * i), FADE, 0.3);
      const fixed = add(layer, "span good strong", { html: "✓", ...place(i) });
      scene.show(fixed, scene.at("fixed", 0.06 * i), FADE, 0.3);
    }
    const example = add(layer, "span bad", place(2));
    scene.show(example, scene.at("prepares", -1.0), FADE, 0.3);
    scene.hide(example, scene.at("fixed", 0.12));
  }

  function addDefects() {
    const { words } = DATA.defects;
    const number = words[0].toUpperCase() + words.slice(1);
    scene.title(`${number} older defects, for example this one`, "defects");
    const layer = scene.layer("defects");
    addSquares(layer);
    addThreads(layer, {
      y: 268,
      name: "before",
      begin: scene.at("prepares", -1.0),
      spans: [
        [0, "prepares the tables", "neutral", 0, 620, scene.at("prepares"), 3.0],
        [1, "reads half a table", "bad", 240, 380, scene.at("reads", -0.3), 1.2],
        [1, "wrong coding chunks", "bad strong", 636, 758, scene.at("wrong", -0.2), 0.6],
      ],
    });
    addThreads(layer, {
      y: 634,
      name: "here",
      begin: scene.at("fixed", -1.8),
      spans: [
        [0, "prepares the tables", "neutral", 0, 620, scene.at("fixed", -1.5), 0.8],
        [1, "prepares its own", "neutral", 240, 620, scene.at("fixed", -1.2), 0.8],
        [1, "right coding chunks", "good strong", 876, 518, scene.at("fixed", -0.4), 0.6],
      ],
    });
  }

  addComparisons();
  addSuites();
  addDefects();
}
