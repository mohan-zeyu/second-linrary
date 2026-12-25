// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Erasure codes: what they are for, and multiplication with two small tables.
"use strict";

// The scene goes on in ec_passes.js.
const ecIdea = new Scene("ec_idea");

{
  const scene = ecIdea;

  /** Seven blocks and three more; three of the ten get lost and come back. */
  function addProtection() {
    scene.title("Seven blocks of data, three of parity", 0, "constant");
    const layer = scene.layer(0, "constant");
    const place = (i) => ({ x: LEFT + i * 175, y: 330, w: 153, h: 340 });
    [
      ["data", "data", 0],
      ["parity", "parity", 7],
    ].forEach(([mark, html, i]) => {
      const label = add(layer, "side strong", { html, x: place(i).x, y: 270 });
      scene.show(label, scene.at(mark, -0.3), FADE);
    });
    for (let i = 0; i < 10; i++) {
      const isParity = i >= 7;
      const className = `cell ${isParity ? "orange" : "blue"}`;
      const block = add(layer, className, place(i));
      const begin = isParity ? scene.at("parity", 0.2 * (i - 7) - 0.3) : scene.at("data", 0.1 * i);
      scene.show(block, begin);
      if (i % 3 === 1) {
        const lost = scene.at("lost", 0.07 * i);
        scene.show(add(layer, "dashed", place(i)), lost, FADE, 0.3);
        scene.hide(block, lost);
        const back = scene.at("restored", 0.07 * i - 0.2);
        scene.show(add(layer, className, place(i)), back, FADE, 0.4);
      }
    }
  }

  // ---- a product in GF(2^8), the field of w = 8, with the polynomial 0x11d ----

  const CONSTANT = 0x1b;
  const BYTE = 0x53;
  const LOW = BYTE & 15;
  const HIGH = BYTE >> 4;

  function product(a, b) {
    let result = 0;
    for (let bit = 0; bit < 8; bit++) if ((b >> bit) & 1) result ^= a << bit;
    for (let bit = 14; bit > 7; bit--) if ((result >> bit) & 1) result ^= 0x11d << (bit - 8);
    return result;
  }

  function hex(value, digits = 2) {
    return value.toString(16).toUpperCase().padStart(digits, "0");
  }

  const TABLE = { x: 420, w: 80, h: 66, gap: 8 };

  function addRow(layer, { name, y, begin, className, html }) {
    scene.show(add(layer, "row-name", { html: name, x: LEFT, y, w: 316, h: 66 }), begin, FADE);
    const cells = addCells(layer, 16, { ...TABLE, y, className: () => className, html });
    cells.forEach((cell) => scene.show(cell, begin, FADE));
  }

  /** The products of all digits; the one that is looked up lights up at the mark. */
  function addTable(layer, { name, y, begin, digit, entry, mark }) {
    addRow(layer, { name, y, begin, className: "code", html: (i) => hex(entry(i)) });
    const index = { ...TABLE, y: y - 36, h: 32, className: () => "index" };
    addCells(layer, 16, { ...index, html: (i) => hex(i, 1) }).forEach((cell) =>
      scene.show(cell, begin, FADE),
    );
    const x = TABLE.x + digit * (TABLE.w + TABLE.gap);
    const size = { w: TABLE.w, h: TABLE.h };
    const found = add(layer, "cell code blue", { html: hex(entry(digit)), x, y, ...size });
    scene.show(found, scene.at(mark, 0.5), FADE, 0.3);
  }

  /** The byte with its two halves, the constant, and the product at the end. */
  function addFactors(layer) {
    const place = { y: 184, h: 92 };
    const begin = scene.at("constant", -1);
    scene.show(add(layer, "row-name", { html: "one byte", x: LEFT, ...place }), begin, FADE);
    [
      [HIGH, "high"],
      [LOW, "low"],
    ].forEach(([digit, mark], i) => {
      const at = { x: TABLE.x + i * 88, w: 84, ...place };
      scene.show(add(layer, "cell code digit", { html: hex(digit, 1), ...at }), begin, FADE);
      const lit = add(layer, "cell code digit blue", { html: hex(digit, 1), ...at });
      scene.show(lit, scene.at(mark, 0.1), FADE, 0.3);
    });
    const constant = `times the constant ${hex(CONSTANT)}`;
    const factor = add(layer, "row-name", { html: constant, x: 640, ...place });
    scene.show(factor, scene.at("constant"), FADE);
    const parts = [product(CONSTANT, LOW), product(CONSTANT, HIGH << 4)];
    const total = hex(parts[0] ^ parts[1]);
    const html = `${hex(parts[0])}<i>xor</i>${hex(parts[1])} = ${total}`;
    const sum = add(layer, "sum code", { html, x: 1300, w: 516, ...place });
    scene.show(sum, scene.at("high", 1.0), FADE);
  }

  /** All bytes of a register get their products at the same time. */
  function addRegister(layer) {
    const bytes = Array.from({ length: 16 }, (_, i) => (BYTE + 67 * i) & 255);
    const begin = scene.at("register", -1.4);
    addRow(layer, {
      name: "a whole register",
      y: 668,
      begin,
      className: "code pale-blue",
      html: (i) => hex(bytes[i]),
    });
    addRow(layer, {
      name: "its products<span>two vrgather.vv, one xor</span>",
      y: 790,
      begin: begin + 1.2,
      className: "code blue",
      html: (i) => hex(product(CONSTANT, bytes[i])),
    });
  }

  function addTables() {
    scene.title("A product from two small tables", "constant", "blockwise");
    const layer = scene.layer("constant", "blockwise");
    addFactors(layer);
    addTable(layer, {
      name: "for the low half",
      y: 352,
      begin: scene.at("tables", -0.4),
      digit: LOW,
      entry: (i) => product(CONSTANT, i),
      mark: "low",
    });
    addTable(layer, {
      name: "for the high half",
      y: 492,
      begin: scene.at("tables"),
      digit: HIGH,
      entry: (i) => product(CONSTANT, i << 4),
      mark: "high",
    });
    addRegister(layer);
  }

  addProtection();
  addTables();
}
