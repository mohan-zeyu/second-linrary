// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Three ideas for fast Fourier transforms: separate arrays between the first and the last step, lines
// in lock step, and a long line as a matrix that is stored in reading order.
"use strict";
{
  const scene = new Scene("fft_idea");

  function addLabel(layer, html, y, begin) {
    const label = add(layer, "row-name side", { html, x: LEFT, y, w: 220, h: 76 });
    scene.show(label, begin, FADE);
  }

  function addCall() {
    scene.title("What one call has to do", 0, "pairs");
    const layer = scene.layer(0, "pairs");
    const cell = { w: 44, h: 52, gap: 6 };
    for (let line = 0; line < 9; line++) {
      const row = add(layer, "", { x: LEFT, y: 210 + line * 70 });
      addCells(row, 14, { ...cell, x: 0, y: 0, className: () => "pale-blue" });
      scene.show(row, scene.at("call", 0.12 * line));
    }
    const chosen = 4;
    const y = 210 + chosen * 70;
    const frame = add(layer, "frame", { x: LEFT - 8, y: y - 8, w: 14 * 50 + 10, h: 68 });
    scene.show(frame, scene.at("steps", -0.3), FADE);
    const arrows = [0, 1, 2, 3].map((i) => {
      const x = i ? 918 + i * 236 - 42 : 826;
      return arrow(x, y + 26, x + (i ? 34 : 80), y + 26);
    });
    scene.show(addDrawing(layer, ARROW_HEAD + arrows.join("")), scene.at("steps"), FADE);
    ["step 1", "step 2", "step 3", "…"].forEach((name, i) => {
      const box = add(layer, "box step", { html: name, x: 918 + i * 236, y: y - 34, w: 190, h: 120 });
      scene.show(box, scene.at("steps", 0.2 * i));
    });
  }

  // ---- idea one ----

  const PAIR = { w: 84, h: 72, gap: 10 };
  const PAIR_STEP = PAIR.w + PAIR.gap;
  const PAIRS_X = 330;
  const isImaginary = (i) => i % 2;
  /** The place of number i of eight pairs if all real parts stand before the imaginary ones. */
  const apart = (i) => Math.floor(i / 2) + 8 * isImaginary(i);
  const colour = (imaginary) => (imaginary ? "orange" : "blue");

  function addPairs(layer, y, begin) {
    const className = (i) => colour(isImaginary(i));
    const html = (i) => (isImaginary(i) ? "im" : "re");
    const cells = addCells(layer, 16, { ...PAIR, x: PAIRS_X, y, className, html });
    cells.forEach((cell, i) => scene.show(cell, begin + 0.04 * i, FADE, 0.3));
  }

  /** The 16 numbers move from one row to the next; place(i) is where number i was and will be. */
  function moveRow(layer, { from, to, y, distance, begin }) {
    for (let i = 0; i < 16; i++) {
      const x = PAIRS_X + to(i) * PAIR_STEP;
      const html = isImaginary(i) ? "im" : "re";
      const cell = add(layer, `cell ${colour(isImaginary(i))}`, { html, x, y, w: PAIR.w, h: PAIR.h });
      const start = `translate(${(from(i) - to(i)) * PAIR_STEP}px, ${-distance}px)`;
      const move = [
        { opacity: 0, transform: start },
        { opacity: 1, transform: start, offset: 0.05 },
        { opacity: 1, transform: "none" },
      ];
      scene.animate(cell, move, begin + 0.03 * i, 1.1, { easing: "ease-in-out" });
    }
  }

  /** Two vectors, one for each array, go through a row and write the next one. */
  function sweepRow(layer, { y, begin, seconds }) {
    const cells = Array.from({ length: 16 }, (_, place) =>
      add(layer, `cell ${colour(place >= 8)}`, {
        html: place < 8 ? "re" : "im",
        x: PAIRS_X + place * PAIR_STEP,
        y,
        w: PAIR.w,
        h: PAIR.h,
      }),
    );
    const frames = [0, 1].map((array) => {
      const x = PAIRS_X + 8 * array * PAIR_STEP - 8;
      return add(layer, "frame", { x, y: y - 8, w: 4 * PAIR_STEP + 6, h: PAIR.h + 16 });
    });
    scene.paint(begin, begin + seconds, (progress) => {
      const half = progress < 0.5 ? 0 : 1;
      const active = progress > 0 && progress < 1;
      frames.forEach((frame) => {
        frame.style.opacity = active ? 1 : 0;
        frame.style.transform = `translateX(${half * 4 * PAIR_STEP}px)`;
      });
      cells.forEach((cell, place) => {
        const written = progress > 0 && (progress >= 1 || Math.floor((place % 8) / 4) <= half);
        cell.style.opacity = written ? 1 : 0;
      });
    });
  }

  function addSeparateArrays() {
    scene.title("1. Separate arrays between the first and the last step", "pairs", "lock_step");
    const layer = scene.layer("pairs", "lock_step");
    const place = (i) => i;
    addLabel(layer, "input<span>pairs</span>", 196, scene.at("pairs", 0.2));
    addPairs(layer, 200, scene.at("pairs", 0.3));

    addLabel(layer, "first step", 346, scene.at("split", -1.4));
    moveRow(layer, { from: place, to: apart, y: 350, distance: 150, begin: scene.at("split", -1.0) });

    const middle = scene.at("middle", 0.1);
    addLabel(layer, "steps<br>in between", 534, middle);
    sweepRow(layer, { y: 482, begin: middle, seconds: 1.5 });
    sweepRow(layer, { y: 594, begin: middle + 1.6, seconds: 1.5 });

    addLabel(layer, "last step<span>pairs</span>", 756, scene.at("join", -1.4));
    moveRow(layer, { from: apart, to: place, y: 760, distance: 166, begin: scene.at("join", -0.6) });
  }

  // ---- idea two ----

  function addLockStep() {
    scene.title("2. Many lines in lock step", "lock_step", "long");
    const layer = scene.layer("lock_step", "long");
    const LINES = 8;
    const COLUMNS = 13;
    const cell = { w: 78, h: 66, gap: 8 };
    const step = cell.w + cell.gap;
    const x = 250;
    const y = (line) => 206 + line * (cell.h + 16);
    const rows = Array.from({ length: LINES }, (_, line) => {
      const label = add(layer, "row-name side", { html: `line ${line + 1}`, x: LEFT, y: y(line), h: cell.h });
      scene.show(label, scene.at("lock_step", 0.06 * line), FADE);
      const cells = addCells(layer, COLUMNS, { ...cell, x, y: y(line), className: () => "pale-blue" });
      cells.forEach((element) => scene.show(element, scene.at("lock_step", 0.06 * line), FADE));
      return cells;
    });

    const height = y(LINES - 1) + cell.h - y(0) + 16;
    const frame = add(layer, "frame", { x: x - 8, y: y(0) - 8, w: cell.w + 16, h: height });
    const begin = scene.at("lock_step", 1.5);
    scene.show(frame, begin, FADE);
    const registerX = 1580;
    const lanes = scene.at("lane", -0.2);
    const register = add(layer, "frame", { x: registerX - 8, y: y(0) - 8, w: 236, h: height });
    scene.show(register, lanes, FADE);
    const lane = { w: 220, h: cell.h, gap: 0, x: registerX };
    for (let line = 0; line < LINES; line++) {
      const [place] = addCells(layer, 1, { ...lane, y: y(line), className: () => "blue" });
      place.textContent = `line ${line + 1}`;
      scene.show(place, lanes + 0.1 * line, FADE, 0.3);
    }
    const label = add(layer, "row-name", { html: "one vector", x: registerX, y: y(LINES - 1) + 84, h: 40 });
    scene.show(label, lanes, FADE);

    // twice through all numbers: two steps of the transforms
    const end = scene.at("long", -0.5);
    scene.paint(begin + 0.3, end, (progress) => {
      const done = Math.min(2 * COLUMNS - 1, Math.floor(progress * 2 * COLUMNS));
      frame.style.transform = `translateX(${(done % COLUMNS) * step}px)`;
      rows.forEach((cells) =>
        cells.forEach((element, column) => {
          const passes = Math.floor(done / COLUMNS) + (column <= done % COLUMNS ? 1 : 0);
          element.classList.toggle("middle-blue", progress > 0 && passes === 1);
          element.classList.toggle("blue", progress > 0 && passes === 2);
        }),
      );
    });
    const full = [{ boxShadow: "0 0 0 0 #148a5f00" }, { boxShadow: "0 0 0 8px #148a5f" }];
    scene.animate(register, full, scene.at("full", -0.1), 0.4);
  }

  // ---- idea three ----

  const SIDE = 8; // the line has 64 numbers, the matrix 8 x 8
  const CACHE = 16; // numbers that fit into the cache of the picture
  const MATRIX = { x: LEFT, y: 420, size: 48, step: 54 };

  /** The 64 numbers of the long line, which fold into a matrix. */
  function addLine(layer) {
    const y = 200;
    const width = 1728 / 64;
    const cells = Array.from({ length: 64 }, (_, i) => {
      const x = LEFT + i * width;
      const cell = add(layer, "cell pale-blue", { x, y, w: width - 3, h: 56 });
      scene.show(cell, scene.at("long", 0.012 * i), FADE, 0.2);
      return cell;
    });
    const cache = add(layer, "frame", { x: LEFT - 8, y: y - 8, w: CACHE * width + 13, h: 72 });
    scene.show(cache, scene.at("long", 1.8), FADE);
    const label = add(layer, "row-name", { html: "the cache holds this much", x: LEFT, y: 278, h: 44 });
    scene.show(label, scene.at("long", 1.8), FADE);

    const begin = scene.at("matrix", -0.4);
    cells.forEach((cell, i) => {
      const x = MATRIX.x + (i % SIDE) * MATRIX.step - (LEFT + i * width);
      const down = MATRIX.y + Math.floor(i / SIDE) * MATRIX.step - y;
      const size = { width: `${MATRIX.size}px`, height: `${MATRIX.size}px` };
      const to = { transform: `translate(${x}px, ${down}px)`, ...size };
      scene.animate(cell, [{}, to], begin + 0.008 * i, 0.9, { fill: "forwards", easing: "ease-in-out" });
    });
    return cells;
  }

  /** Half of the columns in lock step, then the other half; the same with the rows. */
  function sweepMatrix(layer, cells) {
    const half = (SIDE / 2) * MATRIX.step;
    const place = { x: MATRIX.x - 8, y: MATRIX.y - 8 };
    const long = SIDE * MATRIX.step + 10;
    const columns = add(layer, "frame", { ...place, w: half + 10, h: long });
    const rows = add(layer, "frame", { ...place, w: long, h: half + 10 });
    const sweep = (frame, begin, end, axis, group, className) => {
      scene.paint(begin, end, (progress) => {
        const active = progress > 0 && progress < 1;
        const part = progress < 0.5 ? 0 : 1;
        frame.style.opacity = active ? 1 : 0;
        frame.style.transform = `translate${axis}(${part * half}px)`;
        cells.forEach((cell, i) => {
          const done = progress > 0 && (progress >= 1 || group(i) <= part);
          cell.classList.toggle(className, done);
        });
      });
    };
    const column = (i) => Math.floor((i % SIDE) / 4);
    const row = (i) => Math.floor(i / SIDE / 4);
    const first = scene.at("columns");
    const second = scene.at("rows", -0.2);
    sweep(columns, first, second, "X", column, "middle-blue");
    sweep(rows, second, second + 1.8, "Y", row, "blue");
  }

  const STRIP = { x: 672, w: 1152, h: 50 };

  /**
   * The numbers of the matrix as they lie in memory. Four rows move in lock step; the vector takes the
   * numbers at place(row, column).
   */
  function addStrip(layer, { name, y, begin, vectorBegin, seconds, place }) {
    const step = STRIP.w / 64;
    const label = add(layer, "row-name", { html: name, x: STRIP.x, y: y - 56, w: 1152, h: 44 });
    scene.show(label, begin, FADE);
    const at = { x: STRIP.x, y, w: step - 2, h: STRIP.h, gap: 2 };
    const cells = addCells(layer, 64, { ...at, className: () => "pale-blue" });
    cells.forEach((cell, i) => scene.show(cell, begin + 0.006 * i, FADE, 0.2));
    const marks = [0, 1, 2, 3].map(() =>
      add(layer, "pointer", { x: STRIP.x - 1, y: y + STRIP.h + 6, w: step, h: 26 }),
    );
    scene.paint(vectorBegin, vectorBegin + seconds, (progress) => {
      const active = progress > 0;
      const vector = Math.min(15, Math.floor(progress * 16)); // 16 vectors of four numbers
      const read = new Set();
      for (let v = 0; active && v <= vector; v++) {
        for (let lane = 0; lane < 4; lane++) read.add(place(4 * Math.floor(v / 8) + lane, v % 8));
      }
      cells.forEach((cell, i) => cell.classList.toggle("blue", read.has(i)));
      marks.forEach((mark, lane) => {
        const i = place(4 * Math.floor(vector / 8) + lane, vector % 8);
        mark.style.opacity = active && progress < 1 ? 1 : 0;
        mark.style.transform = `translateX(${i * step}px)`;
      });
    });
  }

  function addTrips(layer) {
    const begin = scene.at("twice", -0.9);
    const y = 800;
    const text = (html, x, w) => scene.show(add(layer, "box", { html, x, y, w, h: 96 }), begin, FADE);
    text("main memory", STRIP.x, 330);
    text("cache", STRIP.x + 822, 330);
    ["columns", "rows"].forEach((name, i) => {
      const x = STRIP.x + 358 + i * 234;
      const drawing = addDrawing(
        layer,
        `${ARROW_HEAD}<path d="M${x} 866h196" stroke="#52514e" stroke-width="4"
          marker-start="url(#head)" marker-end="url(#head)"/>`,
      );
      scene.show(drawing, begin + 0.5 * i, FADE);
      const label = add(layer, "trip", { html: name, x, y: y + 8, w: 196 });
      scene.show(label, begin + 0.5 * i, FADE);
    });
  }

  function addMatrix() {
    scene.title("3. A long line as a matrix, stored in reading order", "long");
    const layer = scene.layer("long");
    sweepMatrix(layer, addLine(layer));
    addStrip(layer, {
      name: "plain matrix: one vector comes from four places",
      y: 440,
      begin: scene.at("order", -0.2),
      vectorBegin: scene.at("order", 1.6),
      seconds: scene.at("reading") - scene.at("order", 1.6) - 0.4,
      place: (row, column) => row * SIDE + column,
    });
    addStrip(layer, {
      name: "here: one vector after the other",
      y: 640,
      begin: scene.at("reading", -1.2),
      vectorBegin: scene.at("reading", 0.4),
      seconds: 3.4,
      place: (row, column) => 32 * Math.floor(row / 4) + 4 * column + (row % 4),
    });
    addTrips(layer);
  }

  addCall();
  addSeparateArrays();
  addLockStep();
  addMatrix();
}
