// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What the two libraries do and who uses them; then what they lack on RISC-V.
"use strict";
{
  const scene = new Scene("who");
  const HALF = 828; // width of one side
  const RIGHT = 996; // left edge of the other one

  function addUsers(layer, users, x) {
    const width = (HALF - 24 * (users.length - 1)) / users.length;
    users.forEach(([mark, name, note], i) => {
      const box = add(layer, "box user", {
        html: `<div>${name}${note ? `<span>${note}</span>` : ""}</div>`,
        x: x + i * (width + 24),
        y: 590,
        w: width,
        h: 112,
      });
      scene.show(box, scene.at(mark));
    });
  }

  function addLibrary(layer, mark, name, what, x) {
    const html = `<div>${name}<span>${what}</span></div>`;
    scene.show(add(layer, "box library-box", { html, x, y: 726, w: HALF, h: 142 }), scene.at(mark));
  }

  function wave(x) {
    const t = (x / 380) * 2 * Math.PI;
    return 330 - 58 * Math.sin(2 * t) - 34 * Math.sin(5 * t) - 20 * Math.sin(9 * t);
  }

  function addSignal(layer) {
    const points = Array.from({ length: 191 }, (_, i) => `${LEFT + 2 * i} ${wave(2 * i).toFixed(1)}`);
    const heights = [0, 0, 174, 0, 0, 102, 0, 0, 0, 60, 0, 0];
    const bars = heights.map((h, i) => {
      const y = 424 - h - 6;
      return `<rect x="${584 + i * 28}" y="${y}" width="18" height="${h + 6}" rx="3" fill="#2a78d6"/>`;
    });
    const drawing = addDrawing(
      layer,
      `${ARROW_HEAD}<path class="wave" d="M${points.join("L")}" fill="none" stroke="#104281"
        stroke-width="6" stroke-linejoin="round"/>
      <g class="spectrum">${arrow(498, 330, 556, 330)}${bars.join("")}</g>`,
    );
    draw(scene, drawing.querySelector(".wave"), scene.at("fft", 0.2), 1.6);
    scene.show(drawing.querySelector(".spectrum"), scene.at("signal"), FADE);
  }

  function addBlocks(layer) {
    const at = { y: 280, w: 70, h: 100, gap: 14 };
    const data = addCells(layer, 7, { ...at, x: RIGHT, className: () => "blue" });
    const parity = addCells(layer, 3, { ...at, x: RIGHT + 7 * 84, className: () => "orange" });
    data.forEach((cell, i) => scene.show(cell, scene.at("ec", 0.4 + 0.06 * i)));
    parity.forEach((cell, i) => scene.show(cell, scene.at("blocks", 0.15 * i)));
    [data[1], data[4], parity[0]].forEach((cell, i) => {
      const x = parseFloat(cell.style.left);
      scene.show(add(layer, "dashed", { ...at, x }), scene.at("lost", 0.1 * i), FADE, 0.3);
      scene.animate(
        cell,
        [
          { opacity: 1, transform: "none" },
          { opacity: 0, transform: "translateY(60px)" },
        ],
        scene.at("lost", 0.1 * i),
        0.4,
        { fill: "forwards" },
      );
      const copy = add(layer, cell.className, { ...at, x });
      scene.show(copy, scene.at("restored", 0.1 * i), FADE, 0.4);
    });
  }

  function addWork() {
    scene.title("Two libraries, and who uses them", 0, "x86");
    const layer = scene.layer(0, "x86");
    addSignal(layer);
    addLibrary(layer, "fft", "pocketfft", "Fourier transforms", LEFT);
    addUsers(
      layer,
      [
        ["numpy", "NumPy"],
        ["scipy", "SciPy", "up to 1.17"],
        ["torch", "PyTorch"],
        ["itk", "ITK"],
      ],
      LEFT,
    );
    addBlocks(layer);
    addLibrary(layer, "ec", "gf-complete and jerasure", "erasure codes", RIGHT);
    addUsers(
      layer,
      [
        ["ceph", "Ceph"],
        ["swift", "OpenStack Swift"],
      ],
      RIGHT,
    );
  }

  /** 16 numbers, of which one instruction after the other takes so many. */
  function addRace(layer, { name, y, begin, lanes }) {
    const cell = { w: 68, h: 92, gap: 8 };
    const step = cell.w + cell.gap;
    const clock = 0.36; // seconds for an instruction
    const label = add(layer, "row-name", { x: LEFT, y: y - 10, w: 420, h: 112 });
    label.innerHTML = `${name}<span></span>`;
    scene.show(label, begin);
    const counter = label.querySelector("span");
    const cells = addCells(layer, 16, { ...cell, x: 600, y });
    cells.forEach((element) => scene.show(element, begin, FADE));
    const frame = add(layer, "frame", { x: 592, y: y - 8, w: lanes * step + 8, h: cell.h + 16 });
    scene.show(frame, begin, FADE);
    const count = 16 / lanes;
    scene.paint(begin + 0.7, begin + 0.7 + count * clock, (progress) => {
      const done = Math.floor(progress * count + 1e-6);
      const at = Math.min(done, count - 1);
      frame.style.transform = `translateX(${at * lanes * step}px)`;
      counter.textContent = done ? `${done} ${done === 1 ? "instruction" : "instructions"}` : "";
      cells.forEach((element, i) => element.classList.toggle("blue", i < done * lanes));
    });
  }

  function addGap() {
    scene.title("What they lack on RISC-V", "x86");
    const layer = scene.layer("x86");
    addRace(layer, { name: "x86, ARM: vector code", y: 300, begin: scene.at("many", -0.5), lanes: 4 });
    addRace(layer, { name: "RISC-V: scalar code", y: 580, begin: scene.at("riscv"), lanes: 1 });
  }

  addWork();
  addGap();
}
