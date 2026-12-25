// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What the two libraries do and who uses them; then what they lack on RISC-V.
"use strict";
{
  const scene = new Scene("who");
  const HALF = 828; // width of one side
  const RIGHT = 996; // left edge of the other one

  function addLibrary(layer, { mark, name, what, users, x }) {
    const html = `<div>${name}<span>${what}</span></div>`;
    const library = add(layer, "box library-box", { html, x, y: 736, w: HALF, h: 142 });
    scene.show(library, scene.at(mark));
    const width = (HALF - 24 * (users.length - 1)) / users.length;
    users.forEach(([userMark, user, note], i) => {
      const box = add(layer, "box user", {
        html: `<div>${user}${note ? `<span>${note}</span>` : ""}</div>`,
        x: x + i * (width + 24),
        y: 600,
        w: width,
        h: 112,
      });
      scene.show(box, scene.at(userMark));
    });
  }

  /** Three oscillations together, and how strong each of them is. */
  function addSignal(layer) {
    const middle = 375;
    const height = (x) => {
      const t = (x / 380) * 2 * Math.PI;
      return middle - 76 * Math.sin(2 * t) - 44 * Math.sin(5 * t) - 26 * Math.sin(9 * t);
    };
    const places = Array.from({ length: 191 }, (_, i) => 2 * i);
    const line = places.map((x) => `${LEFT + x} ${height(x).toFixed(1)}`).join("L");
    const strengths = [0, 0, 236, 0, 0, 137, 0, 0, 0, 81, 0, 0];
    const bars = strengths.map((strength, i) => {
      const at = `x="${600 + i * 27}" y="${494 - strength}" width="18" height="${strength + 6}"`;
      return `<rect ${at} rx="3" fill="#2a78d6"/>`;
    });
    const drawing = addDrawing(
      layer,
      `<path class="wave" d="M${line}" fill="none" stroke="#104281" stroke-width="6"
        stroke-linejoin="round"/>
      <g class="spectrum">${arrow(504, middle, 566, middle)}${bars.join("")}</g>`,
    );
    draw(scene, drawing.querySelector(".wave"), scene.at("fft", 0.2), 1.6);
    scene.show(drawing.querySelector(".spectrum"), scene.at("signal"), FADE);
  }

  /** Seven blocks of data and three more; three of the ten get lost and come back. */
  function addBlocks(layer) {
    const size = { y: 300, w: 70, h: 150 };
    const place = (i) => ({ x: RIGHT + i * 84, ...size });
    for (let i = 0; i < 10; i++) {
      const isParity = i >= 7;
      const className = `cell ${isParity ? "orange" : "blue"}`;
      const block = add(layer, className, place(i));
      const begin = isParity ? scene.at("blocks", 0.15 * (i - 7)) : scene.at("ec", 0.4 + 0.06 * i);
      scene.show(block, begin);
      if (i % 3 === 1) {
        const lost = scene.at("lost", 0.05 * i);
        scene.show(add(layer, "dashed", place(i)), lost, FADE, 0.3);
        scene.hide(block, lost);
        scene.show(add(layer, className, place(i)), scene.at("restored", 0.05 * i), FADE, 0.4);
      }
    }
  }

  function addWork() {
    scene.title("Two libraries, and who uses them", 0, "x86");
    const layer = scene.layer(0, "x86");
    addSignal(layer);
    addLibrary(layer, {
      mark: "fft",
      name: "pocketfft",
      what: "Fourier transforms",
      users: [
        ["numpy", "NumPy"],
        ["scipy", "SciPy", "up to 1.17"],
        ["torch", "PyTorch"],
        ["itk", "ITK"],
      ],
      x: LEFT,
    });
    addBlocks(layer);
    addLibrary(layer, {
      mark: "ec",
      name: "gf-complete and jerasure",
      what: "erasure codes",
      users: [
        ["ceph", "Ceph"],
        ["swift", "OpenStack Swift"],
      ],
      x: RIGHT,
    });
  }

  /** 16 numbers, of which one instruction after the other takes so many. */
  function addRace(layer, { name, y, begin, start, lanes, className }) {
    const cell = { w: 68, h: 92, gap: 8 };
    const step = cell.w + cell.gap;
    const clock = 0.36; // seconds for an instruction
    const label = add(layer, "row-name", { html: name, x: LEFT, y, w: 420, h: cell.h });
    scene.show(label, begin, FADE);
    const cells = addCells(layer, 16, { ...cell, x: 600, y });
    cells.forEach((element) => scene.show(element, begin, FADE));
    const frame = add(layer, "frame", { x: 592, y: y - 8, w: lanes * step + 8, h: cell.h + 16 });
    scene.show(frame, begin, FADE);
    const counter = add(layer, "race-count", { x: 600, y: y + cell.h + 22 });
    const count = 16 / lanes;
    scene.paint(start, start + count * clock, (progress) => {
      const done = Math.floor(progress * count + 1e-6);
      const at = Math.min(done, count - 1);
      frame.style.transform = `translateX(${at * lanes * step}px)`;
      counter.textContent = done ? `${done} instruction${done === 1 ? "" : "s"}` : "";
      cells.forEach((element, i) => element.classList.toggle(className, i < done * lanes));
    });
  }

  function addGap() {
    scene.title("What they lack on RISC-V", "x86");
    const layer = scene.layer("x86");
    addRace(layer, {
      name: "x86, ARM<span>vector code</span>",
      y: 250,
      begin: scene.at("x86", 0.2),
      start: scene.at("many"),
      lanes: 4,
      className: "blue",
    });
    addRace(layer, {
      name: "RISC-V<span>scalar code</span>",
      y: 580,
      begin: scene.at("riscv"),
      start: scene.at("riscv", 0.8),
      lanes: 1,
      className: "grey",
    });
  }

  addWork();
  addGap();
}
