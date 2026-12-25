// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// How the speeds are estimated, and why a count of instructions is not enough.
"use strict";
{
  const scene = new Scene("measure");

  function addNoBoard() {
    scene.title("Every speed in this film is an estimate", 0, "prices");
    const layer = scene.layer(0, "prices");
    const pins = Array.from({ length: 6 }, (_, i) => {
      const y = 372 + i * 34;
      return `<path d="M392 ${y}h34M694 ${y}h34" stroke="#a8a69e" stroke-width="8"/>`;
    });
    const board = addDrawing(
      layer,
      `<g fill="none" stroke="#a8a69e" stroke-width="6">
        <rect x="260" y="280" width="600" height="360" rx="24" stroke-dasharray="20 14"/>
        <rect x="430" y="346" width="260" height="228" rx="14"/></g>${pins.join("")}
        <text x="560" y="476" class="sketch-label">RISC-V</text>`,
    );
    scene.show(board, scene.at("board"), FADE);
    scene.show(
      add(layer, "big-label quiet", { html: "no board", x: 260, y: 676, w: 600 }),
      scene.at("board", 0.3),
    );
    scene.show(
      add(layer, "about center", { html: "≈", x: 1060, y: 280, w: 600, h: 360 }),
      scene.at("estimate"),
    );
    scene.show(
      add(layer, "big-label", { html: "estimates", x: 1060, y: 676, w: 600 }),
      scene.at("estimate", 0.2),
    );
  }

  // ---- the costs of four instructions, added up again and again ----

  const ROW = 78;
  const FIRST_ROW = 300;

  function addPrices(layer) {
    DATA.loop.forEach(({ instruction, prices }, i) => {
      const y = FIRST_ROW + i * ROW;
      const name = add(layer, "code price-row", { html: instruction, x: LEFT, y, w: 1728, h: ROW - 8 });
      scene.show(name, scene.at("prices", 0.12 * i));
      prices.forEach((price, core) => {
        const cell = add(layer, "price number", {
          html: price.toFixed(2),
          x: CORE_X[core],
          y,
          w: 200,
          h: ROW - 8,
        });
        scene.show(cell, scene.at("cores", 0.15 * core + 0.05 * i), FADE);
      });
    });
  }

  function addSums(layer) {
    const y = FIRST_ROW + DATA.loop.length * ROW + 36;
    const begin = scene.at("sum", -0.3);
    const end = scene.at("segment", -1.2);
    scene.show(add(layer, "rule", { x: LEFT, y: y - 20, w: 1728, h: 3 }), begin, FADE);
    scene.show(add(layer, "row-name", { html: "cycles", x: LEFT, y, w: 390, h: 70 }), begin, FADE);
    const sums = CORE_X.map((x) => add(layer, "price number strong", { x, y, w: 200, h: 70 }));
    sums.forEach((sum) => scene.show(sum, begin, FADE));

    const marker = add(layer, "marker", { x: LEFT - 16, y: FIRST_ROW - 4, w: 1744, h: ROW });
    const start = scene.at("emulator", 0.3);
    scene.show(marker, start, FADE, 0.2);
    const instructions = 48;
    scene.paint(start, end, (progress) => {
      const done = Math.min(instructions - 1, Math.floor(progress * instructions));
      marker.style.transform = `translateY(${(done % DATA.loop.length) * ROW}px)`;
      sums.forEach((sum, core) => {
        let cycles = 0;
        for (let i = 0; i <= done; i++) cycles += DATA.loop[i % DATA.loop.length].prices[core];
        sum.textContent = cycles.toFixed(1);
      });
    });
  }

  function addCaches(layer) {
    const y = 784;
    const begin = scene.at("caches", -0.4);
    scene.show(add(layer, "row-name", { html: "data traffic", x: LEFT, y, w: 390, h: 84 }), begin, FADE);
    ["L1 cache", "L2 cache", "main memory"].forEach((name, i) => {
      const box = add(layer, "box", { html: name, x: CORE_X[0] + i * 368, y, w: 300, h: 84 });
      scene.show(box, begin + 0.2 * i);
    });
    const arrows = [0, 1].map((i) => {
      const x = CORE_X[0] + 312 + i * 368;
      return `<path d="M${x} 826h40" stroke="#52514e" stroke-width="4" marker-start="url(#head)"
        marker-end="url(#head)"/>`;
    });
    scene.show(addDrawing(layer, ARROW_HEAD + arrows.join("")), begin + 0.3, FADE);
  }

  function addModel() {
    scene.title("Add up what every instruction costs", "prices", "segment");
    const layer = scene.layer("prices", "segment");
    addCoreNames(scene, layer, 196, scene.at("cores"));
    addPrices(layer);
    addSums(layer);
    addCaches(layer);
  }

  // ---- one load instruction, or two ----

  const SIZE = { w: 84, h: 66, gap: 10 };

  /** Memory with four pairs, and the two registers into which they are loaded. */
  function addLoad(layer, { x, begin, name, code, pairs }) {
    scene.show(add(layer, "load-name", { html: `${name} <code>${code}</code>`, x, y: 178 }), begin, FADE);
    const kind = pairs ? (i) => i % 2 : (i) => Math.floor(i / 4);
    const look = (i) => (kind(i) ? "pale-orange" : "pale-blue");
    const step = SIZE.w + SIZE.gap;
    addCells(layer, 8, { ...SIZE, x, y: 240, className: look }).forEach((c) => scene.show(c, begin, FADE));
    for (let i = 0; i < 8; i++) {
      const place = pairs ? Math.floor(i / 2) : i % 4;
      const to = { x: x + kind(i) * 4 * step + place * step + (kind(i) ? 4 : -4), y: 404 };
      const cell = add(layer, `cell ${kind(i) ? "orange" : "blue"}`, { ...to, w: SIZE.w, h: SIZE.h });
      const from = `translate(${x + i * step - to.x}px, ${240 - to.y}px)`;
      const move = [
        { opacity: 0, transform: from },
        { opacity: 1, transform: from, offset: 0.1 },
        { opacity: 1, transform: "none" },
      ];
      scene.animate(cell, move, begin + 0.6 + (pairs ? 0 : 0.5 * kind(i)), 0.9);
    }
    [0, 1].forEach((register) => {
      const left = x + register * (4 * step + 4) - (register ? 4 : 12);
      const frame = add(layer, "frame", { x: left, y: 396, w: 4 * step + 6, h: SIZE.h + 16 });
      scene.show(frame, begin + 0.4, FADE);
    });
  }

  function addCount() {
    scene.title("Why not just count instructions?", "segment");
    const layer = scene.layer("segment");
    const segment = { name: "One instruction:", code: "vlseg2e64.v", pairs: true };
    addLoad(layer, { x: LEFT, begin: scene.at("segment", 0.2), ...segment });
    const plain = { name: "Two instructions:", code: "vle64.v", pairs: false };
    addLoad(layer, { x: 1040, begin: scene.at("plain", -0.6), ...plain });

    const begin = scene.at("as_fast", -1.0);
    const scale = 66;
    addCoreNames(scene, layer, 560, begin);
    addReference(scene, layer, { y: 672, h: 172, scale, begin, name: "two instructions = 1" });
    const fast = DATA.segmentLoad.indexOf(Math.min(...DATA.segmentLoad));
    addBars(scene, layer, {
      name: "time of the<br>one instruction",
      values: DATA.segmentLoad,
      y: 702,
      scale,
      begin,
      className: "cost",
      delays: DATA.segmentLoad.map((_, i) => (i === fast ? 1.0 : scene.at("slower") - begin)),
    });
  }

  addNoBoard();
  addModel();
  addCount();
}
