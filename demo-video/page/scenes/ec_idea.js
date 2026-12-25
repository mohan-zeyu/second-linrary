// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Erasure codes: what they are for, and multiplication with two small tables.
"use strict";

// The scene goes on in ec_passes.js.
const ecIdea = new Scene("ec_idea");

{
  const scene = ecIdea;

  const CHUNK = { y: 330, w: 153, h: 340 };
  const CHUNK_STEP = 175;
  const chunkX = (i) => LEFT + i * CHUNK_STEP;

  function addChunkLabel(layer, html, i, begin) {
    const label = add(layer, "side strong", { html, x: chunkX(i), y: 270 });
    scene.show(label, begin, FADE);
    return label;
  }

  /** The stored data in one piece, which is cut into seven chunks. */
  function addData(layer) {
    const cut = scene.at("data", -0.2);
    const whole = add(layer, "cell blue", { ...CHUNK, x: LEFT, w: 7 * CHUNK.w });
    const label = addChunkLabel(layer, "stored data", 0, scene.at(0.2));
    scene.show(whole, scene.at(0.2));
    [whole, label].forEach((element) => scene.hide(element, cut));
    addChunkLabel(layer, "data chunks", 0, cut + 0.3);
    return Array.from({ length: 7 }, (_, i) => {
      const chunk = add(layer, "cell blue", { ...CHUNK, x: chunkX(i) });
      const together = `translateX(${i * (CHUNK.w - CHUNK_STEP)}px)`;
      const apart = [
        { opacity: 0, transform: together },
        { opacity: 1, transform: together, offset: 0.01 },
        { opacity: 1, transform: "none" },
      ];
      scene.animate(chunk, apart, cut, 0.8);
      return chunk;
    });
  }

  /** Seven data chunks and three coding chunks; three of the ten get lost and come back. */
  function addProtection() {
    scene.title("Seven data chunks, three coding chunks", 0, "constant");
    const layer = scene.layer(0, "constant");
    const chunks = addData(layer);
    addChunkLabel(layer, "coding chunks", 7, scene.at("coding", -0.3));
    for (let i = 7; i < 10; i++) {
      const chunk = add(layer, "cell orange", { ...CHUNK, x: chunkX(i) });
      scene.show(chunk, scene.at("coding", 0.2 * (i - 7) - 0.3));
      chunks.push(chunk);
    }
    for (const i of [1, 4, 7]) {
      const lost = scene.at("lost", 0.07 * i);
      scene.show(add(layer, "dashed", { ...CHUNK, x: chunkX(i) }), lost, FADE, 0.3);
      scene.hide(chunks[i], lost);
      const back = add(layer, chunks[i].className, { ...CHUNK, x: chunkX(i) });
      scene.show(back, scene.at("restored", 0.07 * i - 0.2), FADE, 0.4);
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
    scene.title("A product from two small tables", "constant", "passes");
    const layer = scene.layer("constant", "passes");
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
