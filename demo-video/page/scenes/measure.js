// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// How the speeds are estimated, and why a count of instructions is not enough.
"use strict";
{
  const scene = new Scene("measure");

  /** The race of the scene before, with vectors on RISC-V. */
  function addVectorCode() {
    scene.title("This work: vector code for RISC-V", 0, "board");
    const layer = scene.layer(0, "board");
    addRace(scene, layer, {
      name: "x86, ARM<span>vector code</span>",
      y: 250,
      begin: scene.at(0),
      start: scene.at(-10), // it has ended
      lanes: 4,
    });
    addRace(scene, layer, {
      name: "RISC-V<span>vector code</span>",
      y: 580,
      begin: scene.at(0.1),
      start: scene.at(0.9),
      lanes: 4,
    });
  }

  function addNoBoard() {
    scene.title("Every speed in this film is an estimate", "board", "prices");
    const layer = scene.layer("board", "prices");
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
    const noBoard = add(layer, "big-label quiet", { html: "no board", x: 260, y: 676, w: 600 });
    scene.show(board, scene.at("board"), FADE);
    scene.show(noBoard, scene.at("board", 0.2), FADE);
    const symbol = add(layer, "about", { html: "≈", x: 1060, y: 280, w: 600, h: 360 });
    const estimates = add(layer, "big-label", { html: "estimates", x: 1060, y: 676, w: 600 });
    scene.show(symbol, scene.at("estimate", -0.3));
    scene.show(estimates, scene.at("estimate", -0.1));
  }

  // ---- the costs of four instructions, added up again and again ----

  const ROW = 78;
  const FIRST_ROW = 300;

  function addPrices(layer) {
    const loop = add(layer, "core", {
      html: "y = a · x + y<span>one loop</span>",
      x: LEFT,
      y: 190,
    });
    scene.show(loop, scene.at("prices"), FADE);
    const size = { h: ROW - 8 };
    DATA.loop.forEach(({ instruction, prices }, i) => {
      const y = FIRST_ROW + i * ROW;
      const name = add(layer, "price code", { html: instruction, x: LEFT, y, ...size });
      scene.show(name, scene.at("prices", 0.3 + 0.12 * i), FADE);
      prices.forEach((price, core) => {
        const cell = add(layer, "price", { html: price.toFixed(2), x: CORE_X[core], y, ...size });
        scene.show(cell, scene.at("cores", 0.15 * core + 0.05 * i), FADE);
      });
    });
  }

  /** A marker runs through the loop again and again, and the cost of its row is added. */
  function addSums(layer) {
    const y = FIRST_ROW + DATA.loop.length * ROW + 36;
    const begin = scene.at("sum", -0.3);
    scene.show(add(layer, "rule", { x: LEFT, y: y - 20, w: 1728, h: 3 }), begin, FADE);
    scene.show(add(layer, "row-name", { html: "cycles", x: LEFT, y, h: 70 }), begin, FADE);
    const sums = CORE_X.map((x) => add(layer, "price strong", { x, y, h: 70 }));
    sums.forEach((sum) => scene.show(sum, begin, FADE));

    const marker = add(layer, "marker", { x: LEFT - 16, y: FIRST_ROW - 4, w: 1744, h: ROW });
    const start = scene.at("emulator", 0.3);
    scene.show(marker, start, FADE, 0.2);
    const instructions = 48;
    scene.paint(start, scene.at("count", -1.2), (progress) => {
      const last = Math.min(instructions - 1, Math.floor(progress * instructions));
      marker.style.transform = `translateY(${(last % DATA.loop.length) * ROW}px)`;
      sums.forEach((sum, core) => {
        let cycles = 0;
        for (let i = 0; i <= last; i++) cycles += DATA.loop[i % DATA.loop.length].prices[core];
        sum.textContent = cycles.toFixed(1);
      });
    });
  }

  function addCaches(layer) {
    const y = 784;
    const begin = scene.at("caches", -0.4);
    scene.show(add(layer, "row-name", { html: "data traffic", x: LEFT, y, h: 84 }), begin, FADE);
    ["L1 cache", "L2 cache", "main memory"].forEach((name, i) => {
      const x = CORE_X[0] + i * 368;
      scene.show(add(layer, "box", { html: name, x, y, w: 280, h: 84 }), begin + 0.2 * i, FADE);
      if (i) {
        const drawing = addDrawing(layer, arrow(x - 76, y + 42, x - 12, y + 42, true));
        scene.show(drawing, begin + 0.2 * i, FADE);
      }
    });
  }

  function addModel() {
    scene.title("Add up what every instruction costs", "prices", "count");
    const layer = scene.layer("prices", "count");
    addCoreNames(scene, layer, 190, scene.at("cores"));
    addPrices(layer);
    addSums(layer);
    addCaches(layer);
  }

  // ---- one load instruction, or two ----

  const SIZE = { w: 84, h: 66, gap: 10 };
  const STEP = SIZE.w + SIZE.gap;
  const MEMORY_Y = 246;
  const REGISTERS_Y = 410;

  /**
   * Eight numbers in memory and the two registers into which they are loaded: register(i) and
   * place(i) say where number i goes.
   */
  function addLoad(layer, { x, begin, name, code, register, place }) {
    const html = `${name} <code>${code}</code>`;
    scene.show(add(layer, "load-name", { html, x, y: 182 }), begin, FADE);
    const className = (i) => (register(i) ? "pale-orange" : "pale-blue");
    const memory = addCells(layer, 8, { ...SIZE, x, y: MEMORY_Y, className });
    memory.forEach((cell) => scene.show(cell, begin, FADE));
    for (let i = 0; i < 8; i++) {
      const target = 4 * register(i) + place(i);
      const cell = add(layer, `cell ${register(i) ? "orange" : "blue"}`, {
        x: x + target * STEP + (register(i) ? 5 : -5),
        y: REGISTERS_Y,
        w: SIZE.w,
        h: SIZE.h,
      });
      const start = `translate(${(i - target) * STEP}px, ${MEMORY_Y - REGISTERS_Y}px)`;
      const move = [
        { opacity: 0, transform: start },
        { opacity: 1, transform: start, offset: 0.1 },
        { opacity: 1, transform: "none" },
      ];
      scene.animate(cell, move, begin + 0.6, 0.9);
    }
    [x - 13, x + 4 * STEP - 3].forEach((left) => {
      const size = { w: 4 * STEP + 6, h: SIZE.h + 16 };
      scene.show(add(layer, "frame", { x: left, y: REGISTERS_Y - 8, ...size }), begin + 0.4, FADE);
    });
  }

  /** How long the one instruction takes; the core on which it is no slower comes first. */
  function addTimes(layer) {
    const begin = scene.at("as_fast", -1.0);
    const scale = 66;
    addCoreNames(scene, layer, 566, begin);
    const name = "two instructions = 1";
    addReference(scene, layer, { y: 672, h: 130, scale, begin, name });
    const fastest = Math.min(...DATA.segmentLoad);
    addBars(scene, layer, {
      name: "time of the<br>one instruction",
      values: DATA.segmentLoad,
      y: 714,
      scale,
      begin,
      className: "cost",
      delays: DATA.segmentLoad.map((v) => (v === fastest ? 1.0 : scene.at("slower") - begin)),
    });
  }

  function addCount() {
    scene.title("Why not just count instructions?", "count");
    const layer = scene.layer("count");
    addLoad(layer, {
      x: LEFT + 13,
      begin: scene.at("count", 0.2),
      name: "one instruction:",
      code: "vlseg2e64.v",
      register: (i) => i % 2,
      place: (i) => Math.floor(i / 2),
    });
    addLoad(layer, {
      x: 1072,
      begin: scene.at("plain", -0.6),
      name: "two instructions:",
      code: "vle64.v",
      register: (i) => Math.floor(i / 4),
      place: (i) => i % 4,
    });
    ["memory", "registers"].forEach((html, i) => {
      const y = i ? REGISTERS_Y : MEMORY_Y;
      const label = add(layer, "between", { html, x: 872, y, w: 176, h: SIZE.h });
      scene.show(label, scene.at("count", 0.2 + 0.4 * i), FADE);
    });
    addTimes(layer);
  }

  addVectorCode();
  addNoBoard();
  addModel();
  addCount();
}
