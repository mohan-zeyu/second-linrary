// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The end of the scene in ec_idea.js: one pass over the memory for each product, or one for all.
"use strict";
{
  const scene = ecIdea;
  const K = 7; // blocks of data
  const M = 3; // parity blocks
  const BLOCK = { w: 100, h: 130, gap: 16 };
  const STEP = BLOCK.w + BLOCK.gap;
  const DATA_Y = 270;
  const PARITY_Y = 590;

  /** Blocks of data and parity, and below them how many blocks were loaded and stored. */
  function addPanel(layer, { x, name, begin }) {
    scene.show(add(layer, "side strong", { html: name, x, y: 192 }), begin, FADE);
    const parityX = x + 2 * STEP;
    const data = addCells(layer, K, { ...BLOCK, x, y: DATA_Y, className: () => "pale-blue" });
    const place = { x: parityX, y: PARITY_Y, className: () => "pale-orange" };
    const parity = addCells(layer, M, { ...BLOCK, ...place });
    [...data, ...parity].forEach((block) => scene.show(block, begin, FADE));
    const counters = ["loads", "stores"].map((what, i) => {
      const at = { html: `<b>0</b>${what}`, x: x + 410 * i, y: 780 };
      const counter = add(layer, "counter", at);
      scene.show(counter, begin, FADE);
      return counter.querySelector("b");
    });
    const count = (loads, stores) => {
      counters[0].textContent = loads;
      counters[1].textContent = stores;
    };
    return { data, parity, parityX, count };
  }

  /** Each product loads a block of data and the parity block, and stores the parity block. */
  function addBlockwise(layer) {
    const begin = scene.at("blockwise", -0.3);
    const panel = addPanel(layer, { x: LEFT, name: "block by block", begin });
    const drawing = addDrawing(layer, '<path stroke="#104281" stroke-width="6"/>');
    const line = drawing.querySelector("path");
    const products = K * M;
    scene.paint(begin + 0.6, scene.at("one_pass", -0.4), (progress) => {
      const done = Math.floor(progress * products + 1e-6);
      const isActive = progress > 0 && done < products;
      const [j, i] = [done % K, Math.floor(done / K)];
      panel.data.forEach((block, n) => block.classList.toggle("blue", isActive && n === j));
      panel.parity.forEach((block, n) => {
        block.classList.toggle("orange", done === products || (isActive && n <= i));
      });
      drawing.style.opacity = isActive ? 1 : 0;
      const from = LEFT + j * STEP + BLOCK.w / 2;
      const to = panel.parityX + i * STEP + BLOCK.w / 2;
      line.setAttribute("d", `M${from} ${DATA_Y + BLOCK.h + 10}L${to} ${PARITY_Y - 10}`);
      const started = Math.ceil(done / K); // the first product of a parity block loads no parity
      panel.count(2 * done - started, done);
    });
  }

  /** Piece after piece of all blocks; the sums stay in registers until they are stored. */
  function addOnePass(layer) {
    const x = 1016;
    const begin = scene.at("one_pass", -0.3);
    const panel = addPanel(layer, { x, name: "one pass", begin });
    const y = 470;
    const label = add(layer, "side quiet", { html: "in registers", x, y: y + 5 });
    scene.show(label, begin + 0.4, FADE);
    const at = { ...BLOCK, h: 50, x: panel.parityX, y, className: () => "orange" };
    addCells(layer, M, at).forEach((sum) => scene.show(sum, begin + 0.4, FADE));

    const pieces = 10;
    const fills = [...panel.data, ...panel.parity].map((block, i) => {
      return add(block, `fill ${i < K ? "blue" : "orange"}`, { x: 0, y: 0, h: BLOCK.h });
    });
    scene.paint(begin + 1.0, scene.at("once", 0.3), (progress) => {
      const done = Math.floor(progress * pieces + 1e-6);
      fills.forEach((fill) => (fill.style.width = `${(done * BLOCK.w) / pieces}px`));
      panel.count(Math.floor((K * done) / pieces), Math.floor((M * done) / pieces));
    });
  }

  scene.title("Load and store every block once", "blockwise");
  const layer = scene.layer("blockwise");
  addBlockwise(layer);
  addOnePass(layer);
}
