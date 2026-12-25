// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What one call has to do, and the first two ideas: separate arrays between the first and the last
// step, and lines in lock step.
"use strict";

// The scene goes on in fft_matrix.js.
const fftIdea = new Scene("fft_idea");

{
  const scene = fftIdea;

  function addLabel(layer, html, y, begin, w = 220) {
    scene.show(add(layer, "row-name", { html, x: LEFT, y, w, h: 76 }), begin, FADE);
  }

  /** Many lines, one of which goes through several steps. */
  function addCall() {
    scene.title("What one call has to do", 0, "pairs");
    const layer = scene.layer(0, "pairs");
    const LINES = 9;
    const NUMBERS = 14;
    const y = (line) => 210 + line * 72;
    const cell = { w: 44, h: 54, gap: 6, className: () => "pale-blue" };
    for (let line = 0; line < LINES; line++) {
      const row = add(layer, "", { x: LEFT, y: y(line) });
      addCells(row, NUMBERS, { ...cell, x: 0, y: 0 });
      scene.show(row, scene.at("call", 0.12 * line), FADE);
    }
    const middle = y((LINES - 1) / 2);
    const frame = { x: LEFT - 8, y: middle - 8, w: NUMBERS * 50 + 10, h: 70 };
    scene.show(add(layer, "frame", frame), scene.at("steps", -0.3), FADE);
    ["step 1", "step 2", "step 3", "…"].forEach((html, i) => {
      const x = 930 + i * 234;
      const from = i ? x - 38 : x - 104;
      const drawing = addDrawing(layer, arrow(from, middle + 27, x - 8, middle + 27));
      scene.show(drawing, scene.at("steps", 0.2 * i), FADE);
      const box = add(layer, "box step", { html, x, y: middle - 33, w: 190, h: 120 });
      scene.show(box, scene.at("steps", 0.2 * i), FADE);
    });
  }

  // ---- idea one ----

  const NUMBER = { w: 82, h: 72 };
  const isImaginary = (i) => i % 2 === 1;

  /** Left edge of number i of eight pairs: as it is in pairs, or in its own array. */
  const inPairs = (i) => 346 + i * 92;
  const inArrays = (i) => 330 + Math.floor(i / 2) * 92 + (isImaginary(i) ? 768 : 0);

  function addNumber(layer, i, x, y) {
    const className = `cell ${isImaginary(i) ? "orange" : "blue"}`;
    return add(layer, className, { html: isImaginary(i) ? "im" : "re", x, y, ...NUMBER });
  }

  /** The numbers move from their places in the row above to those in this one. */
  function moveNumbers(layer, { from, to, y, distance, begin }) {
    for (let i = 0; i < 16; i++) {
      const start = `translate(${from(i) - to(i)}px, ${-distance}px)`;
      const move = [
        { opacity: 0, transform: start },
        { opacity: 1, transform: start, offset: 0.05 },
        { opacity: 1, transform: "none" },
      ];
      const options = { easing: "ease-in-out" };
      scene.animate(addNumber(layer, i, to(i), y), move, begin + 0.03 * i, 1.1, options);
    }
  }

  /** A vector for each array goes over it in two steps and writes the row at y. */
  function sweepArrays(layer, { y, begin, seconds }) {
    const numbers = Array.from({ length: 16 }, (_, i) => addNumber(layer, i, inArrays(i), y));
    const size = { w: 4 * 92 + 6, h: NUMBER.h + 16 };
    const frames = [0, 1].map((i) =>
      add(layer, "frame", { x: inArrays(i) - 8, y: y - 8, ...size }),
    );
    scene.paint(begin, begin + seconds, (progress) => {
      const isActive = progress > 0 && progress < 1;
      const part = progress < 0.5 ? 0 : 1;
      frames.forEach((frame) => {
        frame.style.opacity = isActive ? 1 : 0;
        frame.style.transform = `translateX(${part * 4 * 92}px)`;
      });
      numbers.forEach((number, i) => {
        const isWritten = progress === 1 || (isActive && Math.floor(i / 8) <= part);
        number.style.opacity = isWritten ? 1 : 0;
      });
    });
  }

  function addSeparateArrays() {
    scene.title("1. Separate arrays between the first and the last step", "pairs", "lock_step");
    const layer = scene.layer("pairs", "lock_step");
    addLabel(layer, "input<span>pairs</span>", 196, scene.at("pairs", 0.2));
    for (let i = 0; i < 16; i++) {
      const number = addNumber(layer, i, inPairs(i), 200);
      scene.show(number, scene.at("pairs", 0.3 + 0.04 * i), FADE, 0.3);
    }

    const split = scene.at("split", -1.0);
    addLabel(layer, "first step", 346, split - 0.4);
    moveNumbers(layer, { from: inPairs, to: inArrays, y: 350, distance: 150, begin: split });

    const middle = scene.at("middle", 0.1);
    addLabel(layer, "steps<br>in between", 534, middle);
    sweepArrays(layer, { y: 482, begin: middle, seconds: 1.4 });
    sweepArrays(layer, { y: 594, begin: middle + 1.5, seconds: 1.4 });

    const join = scene.at("join", -0.7);
    addLabel(layer, "last step<span>pairs</span>", 756, join - 0.5);
    moveNumbers(layer, { from: inArrays, to: inPairs, y: 760, distance: 166, begin: join });
  }

  // ---- idea two ----

  const LINES = 8;
  const COLUMNS = 13;
  const LINE = { x: 250, w: 78, h: 66, gap: 8 };
  const lineY = (line) => 206 + line * 82;

  /** The vector to the right: every line has its place in it. */
  function addVector(layer, height) {
    const x = 1590;
    const w = 226;
    const begin = scene.at("lane", -0.2);
    const vector = add(layer, "frame", { x: x - 8, y: lineY(0) - 8, w: w + 16, h: height });
    scene.show(vector, begin, FADE);
    for (let line = 0; line < LINES; line++) {
      const html = `line ${line + 1}`;
      const lane = add(layer, "cell blue", { html, x, y: lineY(line), w, h: LINE.h });
      scene.show(lane, begin + 0.1 * line, FADE, 0.3);
    }
    const label = add(layer, "between", {
      html: "one vector",
      x,
      y: lineY(LINES - 1) + 80,
      w,
      h: 40,
    });
    scene.show(label, begin, FADE);
    const lit = [{ boxShadow: "0 0 0 0 #148a5f00" }, { boxShadow: "0 0 0 8px #148a5f" }];
    scene.animate(vector, lit, scene.at("full", -0.1), 0.4);
  }

  function addLockStep() {
    scene.title("2. Many lines in lock step", "lock_step", "long");
    const layer = scene.layer("lock_step", "long");
    const rows = Array.from({ length: LINES }, (_, line) => {
      const begin = scene.at("lock_step", 0.06 * line);
      const y = lineY(line);
      scene.show(add(layer, "side", { html: `line ${line + 1}`, x: LEFT, y: y + 13 }), begin, FADE);
      const cells = addCells(layer, COLUMNS, { ...LINE, y, className: () => "pale-blue" });
      cells.forEach((cell) => scene.show(cell, begin, FADE));
      return cells;
    });
    const height = lineY(LINES - 1) - lineY(0) + LINE.h + 16;
    const place = { x: LINE.x - 8, y: lineY(0) - 8, w: LINE.w + 16, h: height };
    const frame = add(layer, "frame", place);
    const begin = scene.at("lock_step", 1.5);
    scene.show(frame, begin, FADE);
    addVector(layer, height);

    // twice through all numbers, as if the transform had two steps
    scene.paint(begin + 0.3, scene.at("long", -0.5), (progress) => {
      const now = Math.min(2 * COLUMNS - 1, Math.floor(progress * 2 * COLUMNS));
      frame.style.transform = `translateX(${(now % COLUMNS) * (LINE.w + LINE.gap)}px)`;
      rows.flat().forEach((cell, i) => {
        const steps = Math.floor(now / COLUMNS) + (i % COLUMNS <= now % COLUMNS ? 1 : 0);
        cell.classList.toggle("middle-blue", progress > 0 && steps === 1);
        cell.classList.toggle("blue", progress > 0 && steps === 2);
      });
    });
  }

  addCall();
  addSeparateArrays();
  addLockStep();
}
