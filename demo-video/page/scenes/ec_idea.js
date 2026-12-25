// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Erasure codes: what they are for, multiplication with two small tables, and one pass over the
// memory instead of one for each product.
"use strict";
{
  const scene = new Scene("ec_idea");
  const K = 7; // blocks of data
  const M = 3; // parity blocks

  function addProtection() {
    scene.title("Seven blocks of data, three of parity", 0, "constant");
    const layer = scene.layer(0, "constant");
    const at = { y: 330, w: 150, h: 260, gap: 24 };
    const step = at.w + at.gap;
    const labels = [
      ["data", "data", LEFT, 0],
      ["parity", "parity", LEFT + K * step, -0.3],
    ];
    labels.forEach(([mark, html, x, offset]) =>
      scene.show(add(layer, "row-name", { html, x, y: 266, h: 48 }), scene.at(mark, offset), FADE),
    );
    const data = addCells(layer, K, { ...at, x: LEFT, className: () => "blue" });
    data.forEach((block, i) => scene.show(block, scene.at("data", 0.1 * i)));
    const parity = addCells(layer, M, { ...at, x: LEFT + K * step, className: () => "orange" });
    parity.forEach((block, i) => scene.show(block, scene.at("parity", -0.3 + 0.2 * i)));

    [data[1], data[4], parity[1]].forEach((block, i) => {
      const x = parseFloat(block.style.left);
      const lost = scene.at("lost", 0.2 * i);
      scene.show(add(layer, "dashed", { x, y: at.y, w: at.w, h: at.h }), lost, FADE, 0.3);
      const fall = [
        { opacity: 1, transform: "none" },
        { opacity: 0, transform: "translateY(120px)" },
      ];
      scene.animate(block, fall, lost, 0.5, { fill: "forwards" });
      const copy = add(layer, block.className, { x, y: at.y, w: at.w, h: at.h });
      scene.show(copy, scene.at("restored", -0.2 + 0.2 * i), FADE, 0.4);
    });
  }

  // ---- a product in GF(2^8), the field of w = 8, with the polynomial 0x11d ----

  const CONSTANT = 0x1b;
  const BYTE = 0x53;

  function product(a, b) {
    let result = 0;
    for (let bit = 0; bit < 8; bit++) {
      if ((b >> bit) & 1) result ^= a << bit;
    }
    for (let bit = 14; bit > 7; bit--) {
      if ((result >> bit) & 1) result ^= 0x11d << (bit - 8);
    }
    return result;
  }

  const hex = (value, digits = 2) => value.toString(16).toUpperCase().padStart(digits, "0");
  const TABLE = { x: 420, w: 80, h: 66, gap: 8 };

  function addTable(layer, { y, name, digit, entry, mark }) {
    const begin = scene.at("tables", mark === "low" ? -0.4 : 0);
    scene.show(add(layer, "row-name", { html: name, x: LEFT, y: y - 4, w: 310, h: 74 }), begin, FADE);
    const cells = addCells(layer, 16, { ...TABLE, y, className: () => "code", html: (i) => hex(entry(i)) });
    cells.forEach((cell, i) => scene.show(cell, begin + 0.03 * i, FADE, 0.2));
    addCells(layer, 16, { ...TABLE, y: y - 36, h: 32, className: () => "index", html: (i) => hex(i, 1) }).forEach(
      (cell) => scene.show(cell, begin, FADE),
    );
    const found = add(layer, "cell code blue", {
      html: hex(entry(digit)),
      x: TABLE.x + digit * (TABLE.w + TABLE.gap),
      y,
      w: TABLE.w,
      h: TABLE.h,
    });
    scene.show(found, scene.at(mark, 0.5), FADE, 0.3);
  }

  function addTables() {
    scene.title("A product from two small tables", "constant", "blockwise");
    const layer = scene.layer("constant", "blockwise");
    const high = BYTE >> 4;
    const low = BYTE & 15;
    const size = { y: 190, w: 84, h: 92 };
    const y = size.y;
    scene.show(add(layer, "row-name", { html: "one byte", x: LEFT, y, w: 310, h: 92 }), scene.at("constant", -1), FADE);
    const digits = [high, low].map((digit, i) =>
      add(layer, "cell code digit", { html: hex(digit, 1), x: TABLE.x + i * 88, ...size }),
    );
    digits.forEach((digit) => scene.show(digit, scene.at("constant", -1), FADE));
    const times = add(layer, "row-name", { html: `times the constant ${hex(CONSTANT)}`, x: 640, y, w: 520, h: 92 });
    scene.show(times, scene.at("constant"), FADE);
    [
      ["low", digits[1]],
      ["high", digits[0]],
    ].forEach(([mark, digit]) => {
      const lit = [{}, { background: "#2a78d6", color: "#fff" }];
      scene.animate(digit, lit, scene.at(mark, 0.1), 0.3, { fill: "forwards" });
    });
    addTable(layer, { y: 356, name: "for the low half", digit: low, entry: (i) => product(CONSTANT, i), mark: "low" });
    addTable(layer, {
      y: 494,
      name: "for the high half",
      digit: high,
      entry: (i) => product(CONSTANT, i << 4),
      mark: "high",
    });
    const parts = [product(CONSTANT, low), product(CONSTANT, high << 4)];
    const sum = `${hex(parts[0])} <span class="quiet">xor</span> ${hex(parts[1])} = ${hex(parts[0] ^ parts[1])}`;
    const result = add(layer, "code sum", { html: sum, x: 1240, y, h: 92 });
    scene.show(result, scene.at("high", 1.0));
    addRegister(layer);
  }

  /** All bytes of a register get their products at the same time. */
  function addRegister(layer) {
    const y = 660;
    const begin = scene.at("register", -1.6);
    const bytes = Array.from({ length: 16 }, (_, i) => (BYTE + 67 * i) & 255);
    const looks = [
      ["a register of bytes", y, bytes, "pale-blue", 0],
      ["their products", y + 118, bytes.map((b) => product(CONSTANT, b)), "blue", 1.3],
    ];
    looks.forEach(([name, top, values, className, offset]) => {
      const label = add(layer, "row-name", { html: name, x: LEFT, y: top - 4, w: 320, h: 74 });
      scene.show(label, begin + offset, FADE);
      const cells = addCells(layer, 16, {
        ...TABLE,
        y: top,
        className: () => `code ${className}`,
        html: (i) => hex(values[i]),
      });
      cells.forEach((cell) => scene.show(cell, begin + offset, FADE, 0.3));
    });
    const width = 16 * (TABLE.w + TABLE.gap) + 8;
    const frame = add(layer, "frame", { x: TABLE.x - 8, y: y + 110, w: width, h: TABLE.h + 16 });
    scene.show(frame, begin + 1.3, FADE);
  }

  // ---- one pass for each product, or one for all ----

  const BLOCK = { w: 100, h: 130, gap: 16 };
  const BLOCK_STEP = BLOCK.w + BLOCK.gap;
  const DATA_Y = 270;
  const PARITY_Y = 590;
  const RIGHT = 1016;

  function addPanel(layer, { x, name, begin, loads, stores }) {
    scene.show(add(layer, "row-name", { html: name, x, y: 180, w: 800, h: 60 }), begin, FADE);
    const data = addCells(layer, K, { ...BLOCK, x, y: DATA_Y, className: () => "pale-blue" });
    const parityX = x + 2 * BLOCK_STEP;
    const parity = addCells(layer, M, { ...BLOCK, x: parityX, y: PARITY_Y, className: () => "pale-orange" });
    [...data, ...parity].forEach((block) => scene.show(block, begin, FADE));
    const counters = [
      ["loads", loads, 0],
      ["stores", stores, 420],
    ].map(([what, , offset]) => {
      const counter = add(layer, "counter", { html: `<b>0</b> ${what}`, x: x + offset, y: 780, h: 110 });
      scene.show(counter, begin, FADE);
      return counter.querySelector("b");
    });
    return { data, parity, parityX, count: (values) => counters.forEach((c, i) => (c.textContent = values[i])) };
  }

  /** Product after product: load a data block and the parity, store the parity. */
  function addBlockwise(layer) {
    const begin = scene.at("blockwise", -0.3);
    const panel = addPanel(layer, { x: LEFT, name: "product by product", begin });
    const lines = addDrawing(layer, '<path fill="none" stroke="#104281" stroke-width="6"/>');
    const line = lines.querySelector("path");
    const products = K * M;
    scene.paint(begin + 0.6, scene.at("one_pass", -0.4), (progress) => {
      const done = Math.min(products, Math.floor(progress * products + 1e-6));
      const active = progress > 0 && progress < 1 ? done : -1;
      panel.data.forEach((block, i) => block.classList.toggle("blue", active >= 0 && active % K === i));
      panel.parity.forEach((block, i) => {
        block.classList.toggle("orange", active >= 0 ? Math.floor(active / K) >= i : progress >= 1);
      });
      lines.style.opacity = active >= 0 ? 1 : 0;
      if (active >= 0) {
        const from = LEFT + (active % K) * BLOCK_STEP + BLOCK.w / 2;
        const to = panel.parityX + Math.floor(active / K) * BLOCK_STEP + BLOCK.w / 2;
        line.setAttribute("d", `M${from} ${DATA_Y + BLOCK.h + 10}L${to} ${PARITY_Y - 10}`);
      }
      const rows = Math.ceil(done / K); // the first product of a parity block loads no parity
      panel.count([2 * done - rows, done]);
    });
  }

  /** Piece after piece of all blocks; the sums stay in registers until they are stored. */
  function addOnePass(layer) {
    const begin = scene.at("one_pass", -0.3);
    const panel = addPanel(layer, { x: RIGHT, name: "one pass for all products", begin });
    const PIECES = 10;
    const slice = BLOCK.w / PIECES;
    const fills = [...panel.data, ...panel.parity].map((block, i) => {
      const colour = i < K ? "blue" : "orange";
      return add(block, `slices ${colour}`, { x: 0, y: 0, w: 0, h: BLOCK.h });
    });
    const y = 470;
    scene.show(add(layer, "side quiet", { html: "sums in registers", x: RIGHT, y: y + 6 }), begin + 0.4, FADE);
    const sums = addCells(layer, M, { ...BLOCK, h: 50, x: panel.parityX, y, className: () => "orange" });
    sums.forEach((sum) => scene.show(sum, begin + 0.4, FADE));
    scene.paint(begin + 1.0, scene.at("once", 0.3), (progress) => {
      const done = Math.min(PIECES, Math.floor(progress * PIECES + 1e-6));
      fills.forEach((fill) => (fill.style.width = `${done * slice}px`));
      panel.count([Math.floor((K * done) / PIECES), Math.floor((M * done) / PIECES)]);
    });
  }

  function addPasses() {
    scene.title("Load and store every block once", "blockwise");
    const layer = scene.layer("blockwise");
    addBlockwise(layer);
    addOnePass(layer);
  }

  addProtection();
  addTables();
  addPasses();
}
