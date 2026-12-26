// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The third idea of the scene in fft_idea.js: a long line as a matrix whose rows are stored in the
// order in which they are read.
"use strict";
{
  const scene = fftIdea;
  const SIDE = 8; // the line has 64 numbers, the matrix 8 x 8
  const LANES = 4; // so many rows or columns move in lock step
  const MATRIX = { x: LEFT, y: 336, size: 48, step: 54 };

  /** A line of 64 numbers, twice as long as the cache, folds into a matrix. */
  function addLine(layer) {
    const y = 206;
    const step = 27;
    const cells = Array.from({ length: SIDE * SIDE }, (_, i) => {
      const cell = add(layer, "cell pale-blue", { x: LEFT + i * step, y, w: step - 3, h: 60 });
      scene.show(cell, scene.at("long", 0.012 * i), FADE, 0.2);
      return cell;
    });
    const fold = scene.at("matrix", -0.4);
    const half = { x: LEFT - 8, y: y - 8, w: (cells.length / 2) * step + 13, h: 76 };
    const cache = add(layer, "frame", half);
    const label = add(layer, "side strong", { html: "the cache holds this much", x: LEFT, y: 290 });
    [cache, label].forEach((element) => {
      scene.show(element, scene.at("long", 1.6), FADE);
      scene.hide(element, fold);
    });
    cells.forEach((cell, i) => {
      const x = MATRIX.x + (i % SIDE) * MATRIX.step - (LEFT + i * step);
      const down = MATRIX.y + Math.floor(i / SIDE) * MATRIX.step - y;
      const size = { width: `${MATRIX.size}px`, height: `${MATRIX.size}px` };
      const folded = [{}, { transform: `translate(${x}px, ${down}px)`, ...size }];
      const options = { fill: "forwards", easing: "ease-in-out" };
      scene.animate(cell, folded, fold + 0.008 * i, 0.9, options);
    });
    return cells;
  }

  /** One group of columns after the other, then one group of rows after the other. */
  function sweepMatrix(layer, cells) {
    const group = LANES * MATRIX.step;
    const long = SIDE * MATRIX.step + 10;
    const place = { x: MATRIX.x - 8, y: MATRIX.y - 8 };
    const begin = scene.at("columns");
    const between = scene.at("rows", -0.2);
    const label = { html: "each group fits into the cache", x: LEFT, y: MATRIX.y + long + 8 };
    scene.show(add(layer, "side quiet", label), begin, FADE);

    const sweep = (frame, start, end, axis, groupOf, className) =>
      scene.paint(start, end, (progress) => {
        const isActive = progress > 0 && progress < 1;
        const part = progress < 0.5 ? 0 : 1;
        frame.style.opacity = isActive ? 1 : 0;
        frame.style.transform = `translate${axis}(${part * group}px)`;
        cells.forEach((cell, i) => {
          const isDone = progress === 1 || (isActive && groupOf(i) <= part);
          cell.classList.toggle(className, isDone);
        });
      });
    const columns = add(layer, "frame", { ...place, w: group + 10, h: long });
    const rows = add(layer, "frame", { ...place, w: long, h: group + 10 });
    const columnGroup = (i) => Math.floor((i % SIDE) / LANES);
    const rowGroup = (i) => Math.floor(i / SIDE / LANES);
    sweep(columns, begin, between, "X", columnGroup, "middle-blue");
    sweep(rows, between, between + 1.8, "Y", rowGroup, "blue");
  }

  const STRIP = { x: 672, step: 18, h: 54 };

  /**
   * The numbers of the matrix as they lie in memory, and a vector that collects one number from
   * each of four rows; place(row, column) is where that number lies.
   */
  function addStrip(layer, { name, y, begin, start, seconds, place }) {
    scene.show(add(layer, "side strong", { html: name, x: STRIP.x, y: y - 50 }), begin, FADE);
    const at = { x: STRIP.x, y, w: STRIP.step - 2, h: STRIP.h, gap: 2 };
    const cells = addCells(layer, SIDE * SIDE, { ...at, className: () => "pale-blue" });
    cells.forEach((cell, i) => scene.show(cell, begin + 0.006 * i, FADE, 0.2));

    const apart = (place(1, 0) - place(0, 0)) * STRIP.step;
    const width = (LANES - 1) * apart + 8;
    const comb = add(layer, "comb", { x: STRIP.x + 4, y: y + STRIP.h + 8, w: width, h: 34 });
    for (let lane = 0; lane < LANES; lane++) add(comb, "tooth", { x: lane * apart, y: 0 });

    const vectors = (SIDE * SIDE) / LANES;
    const places = Array.from({ length: vectors }, (_, vector) => {
      const row = LANES * Math.floor(vector / SIDE);
      return [0, 1, 2, 3].map((lane) => place(row + lane, vector % SIDE));
    });
    scene.paint(start, start + seconds, (progress) => {
      const vector = Math.min(vectors - 1, Math.floor(progress * vectors));
      const read = new Set(progress > 0 ? places.slice(0, vector + 1).flat() : []);
      cells.forEach((cell, i) => cell.classList.toggle("blue", read.has(i)));
      comb.style.opacity = progress > 0 && progress < 1 ? 1 : 0;
      comb.style.transform = `translateX(${places[vector][0] * STRIP.step}px)`;
    });
  }

  function addStrips(layer) {
    const start = scene.at("strip", 1.6);
    addStrip(layer, {
      name: "a plain matrix in memory",
      y: 336,
      begin: scene.at("strip", -0.2),
      start,
      seconds: scene.at("reading", -0.9) - start,
      place: (row, column) => row * SIDE + column,
    });
    addStrip(layer, {
      name: "here",
      y: 530,
      begin: scene.at("reading", -0.8),
      start: scene.at("reading", 0.3),
      seconds: 3.2,
      place: (row, column) =>
        SIDE * LANES * Math.floor(row / LANES) + LANES * column + (row % LANES),
    });
  }

  /** The two trips of the data from main memory to the cache and back. */
  function addTrips(layer) {
    const begin = scene.at("twice", -0.9);
    const size = { y: 716, w: 290, h: 150 };
    const memory = add(layer, "box", { html: "main memory", x: STRIP.x, ...size });
    const cache = add(layer, "box", { html: "cache", x: 1824 - size.w, ...size });
    [memory, cache].forEach((box) => scene.show(box, begin, FADE));
    ["1. columns", "2. rows"].forEach((html, i) => {
      const y = 756 + i * 70;
      const drawing = addDrawing(
        layer,
        arrow(STRIP.x + size.w + 14, y, 1824 - size.w - 14, y, true),
      );
      scene.show(drawing, begin + 0.3 + 0.5 * i, FADE);
      const label = add(layer, "trip", { html, x: 1158, y: y - 22, w: 180, h: 44 });
      scene.show(label, begin + 0.3 + 0.5 * i, FADE);
    });
  }

  scene.title("3. A long line as a matrix, stored in reading order", "long");
  const layer = scene.layer("long");
  sweepMatrix(layer, addLine(layer));
  addStrips(layer);
  addTrips(layer);
}
