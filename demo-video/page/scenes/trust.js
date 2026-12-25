// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// With what the results were compared, the tests of the projects, and one of the defects.
"use strict";
{
  const scene = new Scene("trust");
  const RIGHT = 996;
  const HALF = 828;

  function addComparisons() {
    scene.title("Compared with other libraries", 0, "suites");
    const layer = scene.layer(0, "suites");
    const columns = [
      [LEFT, "pocketfft", "agrees up to rounding with"],
      [RIGHT, "gf-complete, jerasure", "same bytes as"],
    ];
    columns.forEach(([x, name, relation], i) => {
      const html = `<div>${name}</div>`;
      const box = add(layer, "box library-box", { html, x, y: 200, w: HALF, h: 110 });
      scene.show(box, scene.at("compare", 0.2 * i));
      scene.show(add(layer, "relation", { html: relation, x, y: 340, w: HALF }), scene.at("compare", 0.6), FADE);
    });
    [
      ["numpy", 0, LEFT, 0, "NumPy"],
      ["numpy", 0.8, LEFT, 1, "FFTW"],
      ["isal", 0, RIGHT, 0, "ISA-L"],
      ["isal", 0.9, RIGHT, 1, "liberasurecode"],
      ["original", 0, LEFT, 2, "the original pocketfft"],
      ["original", 0, RIGHT, 2, "the original libraries"],
    ].forEach(([mark, offset, x, row, html]) => {
      const box = add(layer, "box reference-box", { html, x, y: 420 + row * 140, w: HALF, h: 112 });
      scene.show(box, scene.at(mark, offset));
    });
  }

  function addSuites() {
    scene.title("The projects' own tests", "suites", "defects");
    const layer = scene.layer("suites", "defects");
    const width = 414;
    ["NumPy", "SciPy", "PyTorch", "PyECLib"].forEach((name, i) => {
      const x = LEFT + i * (width + 24);
      const user = name === "PyECLib" ? "Swift" : "FFT";
      const box = add(layer, "box suite", { html: `<div>${name}<span>${user}</span></div>`, x, y: 260, w: width, h: 200 });
      scene.show(box, scene.at("suites", 0.45 * i));
      const passed = add(layer, "box passed", { html: "✓ pass", x, y: 490, w: width, h: 130 });
      scene.show(passed, scene.at("ubuntu", -0.8 + 0.15 * i));
      if (name === "SciPy") {
        const html = "✓ all but two";
        const except = add(layer, "box passed except", { html, x, y: 490, w: width, h: 130 });
        scene.show(except, scene.at("scipy", -1.0), FADE);
      }
    });
    const note = "on RISC-V with vectors of 128 to 1,024 bits, in the emulator";
    scene.show(add(layer, "subtitle", { html: note, x: LEFT, y: 670 }), scene.at("ubuntu"), FADE);
  }

  // ---- the race ----

  const TIME = { x: 430, h: 88 };

  function addThreads(layer, { y, name, begin, tables, reader, result }) {
    scene.show(add(layer, "row-name", { html: name, x: LEFT, y: y - 64, w: 900, h: 48 }), begin, FADE);
    const bar = (row, html, className, x, w, time, seconds) => {
      const top = y + row * (TIME.h + 16);
      const element = add(layer, `span ${className}`, { html, x: TIME.x + x, y: top, w, h: TIME.h });
      const grow = [{ clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0 0 0)" }];
      scene.animate(element, grow, time, seconds, LINEAR);
    };
    ["thread 1", "thread 2"].forEach((thread, row) => {
      const top = y + row * (TIME.h + 16);
      scene.show(add(layer, "side", { html: thread, x: LEFT, y: top + 22 }), begin, FADE);
    });
    bar(0, "prepares the tables", "neutral", 0, 760, tables.begin, tables.seconds);
    bar(1, ...reader);
    bar(1, ...result);
  }

  function addDefects() {
    const words = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
    const number = words[DATA.defects] ?? DATA.defects;
    const title = `${number} older defects, for example this one`;
    scene.title(title[0].toUpperCase() + title.slice(1), "defects");
    const layer = scene.layer("defects");
    addThreads(layer, {
      y: 270,
      name: "before",
      begin: scene.at("defects", 0.6),
      tables: { begin: scene.at("prepares"), seconds: 3.0 },
      reader: ["reads half a table", "bad", 380, 380, scene.at("reads", -0.3), 1.2],
      result: ["wrong parity", "bad strong", 776, 618, scene.at("wrong", -0.2), 0.6],
    });
    addThreads(layer, {
      y: 630,
      name: "here",
      begin: scene.at("fixed", -1.6),
      tables: { begin: scene.at("fixed", -1.3), seconds: 0.7 },
      reader: ["waits", "neutral", 380, 380, scene.at("fixed", -0.9), 0.4],
      result: ["reads all, right parity", "good strong", 776, 618, scene.at("fixed", -0.3), 0.6],
    });
  }

  addComparisons();
  addSuites();
  addDefects();
}
