// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What several scenes draw: rows of cells, drawings with lines, a chart with a column for each of
// the four cores, and terminals.
"use strict";

// The four cores stand in the same places whenever they appear; names of rows are left of them.
const LEFT = 96;
const CORE_X = [500, 836, 1172, 1508];
const CORE_WIDTH = 316;

/** n cells beside each other; html(i) is what cell i shows, className(i) how it looks. */
function addCells(parent, n, { x, y, w, h, gap, className = () => "", html = () => "" }) {
  return Array.from({ length: n }, (_, i) =>
    add(parent, `cell ${className(i)}`, { html: html(i), x: x + i * (w + gap), y, w, h }),
  );
}

function addDrawing(parent, content, { x = 0, y = 0, w = 1920, h = 948 } = {}) {
  const drawing = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  drawing.setAttribute("viewBox", `0 0 ${w} ${h}`);
  Object.assign(drawing.style, {
    left: `${x}px`,
    top: `${y}px`,
    width: `${w}px`,
    height: `${h}px`,
  });
  drawing.innerHTML = content;
  parent.append(drawing);
  return drawing;
}

/** Let the lines of a drawing appear as if somebody drew them. */
function draw(scene, path, begin, seconds) {
  const length = path.getTotalLength();
  path.style.strokeDasharray = `${length} ${length}`;
  const keyframes = [{ strokeDashoffset: length }, { strokeDashoffset: 0 }];
  scene.animate(path, keyframes, begin, seconds, { easing: "ease-in-out" });
}

/** An arrow for a drawing, with a head at its end or at both ends; index.html has the head. */
function arrow(x1, y1, x2, y2, both = false) {
  const start = both ? 'marker-start="url(#head)"' : "";
  return `<path d="M${x1} ${y1}L${x2} ${y2}" stroke="#52514e" stroke-width="4" ${start}
    marker-end="url(#head)"/>`;
}

/**
 * 16 numbers, of which one instruction after the other takes as many as there are lanes. They are
 * there from the time begin on, and the first instruction runs at the time start.
 */
function addRace(scene, layer, { name, y, begin, start, lanes }) {
  const cell = { w: 68, h: 92, gap: 8 };
  const step = cell.w + cell.gap;
  const clock = 0.36; // seconds for an instruction
  scene.show(add(layer, "row-name", { html: name, x: LEFT, y, w: 420, h: cell.h }), begin, FADE);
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
    const className = lanes > 1 ? "blue" : "grey";
    cells.forEach((element, i) => element.classList.toggle(className, i < done * lanes));
  });
}

/** Name and length of the vector registers of the four cores, above their columns. */
function addCoreNames(scene, parent, y, begin) {
  DATA.cores.forEach(({ name, bits }, i) => {
    const html = `${name}<span>${bits}-bit vectors</span>`;
    scene.show(add(parent, "core", { html, x: CORE_X[i], y, w: CORE_WIDTH }), begin + 0.12 * i);
  });
}

/**
 * A row of a chart: its name, and a bar for each core on a common scale; scale is the length in
 * pixels of a value of 1. The bars grow at begin plus delays, by default shortly after each other.
 */
function addBars(scene, parent, options) {
  const {
    name,
    values,
    y,
    scale,
    begin,
    className = "",
    delays = [0.25, 0.37, 0.49, 0.61],
  } = options;
  const height = 40;
  const label = add(parent, "row-name", { html: name, x: LEFT, y: y - 24, w: 390, h: height + 48 });
  scene.show(label, begin, FADE);
  values.forEach((value, i) => {
    const time = begin + delays[i];
    const bar = add(parent, `bar ${className}`, { x: CORE_X[i], y, w: value * scale, h: height });
    scene.animate(bar, [{ transform: "scaleX(0)" }, { transform: "none" }], time, 0.7);
    const x = CORE_X[i] + value * scale + 14;
    const number = add(parent, "value", { html: value.toFixed(1), x, y: y + height / 2 - 24 });
    scene.show(number, time + 0.5, FADE);
  });
}

/** The grey lines at 1, behind the bars; name says what they stand for. */
function addReference(scene, parent, { y, h, scale, begin, name }) {
  CORE_X.forEach((x) => {
    const line = add(parent, "reference", { x: x + scale - 1, y, h });
    scene.show(line, begin, FADE);
  });
  if (name)
    scene.show(add(parent, "key", { html: `<i></i> ${name}`, x: LEFT, y: y - 84 }), begin, FADE);
}

// ---- terminals ----

const TYPING = 75; // characters per second

function escaped(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
}

function marked(text, pattern) {
  return pattern ? escaped(text).replace(pattern, '<span class="mark">$&</span>') : escaped(text);
}

function addTerminal(scene, head) {
  const terminal = add(scene.root, "terminal", { x: LEFT, y: 170, w: 1728, h: 742 });
  add(terminal, "head", { html: head });
  return terminal;
}

/**
 * Type the lines of a command one after the other from the time begin on, and return the time of
 * the end. What stress matches stands out as soon as it is typed.
 */
function typeCommand(scene, page, { prompt, command }, begin, stress) {
  let time = begin;
  command.split("\n").forEach((text, i) => {
    const html = `<span class="prompt">${escaped(i ? "> " : prompt)}</span>`;
    const line = add(page, "line typed", { html });
    scene.show(line, time, FADE, 0.05);
    const typed = add(line, "", { tag: "span" });
    const seconds = 0.15 + text.length / TYPING;
    scene.paint(time, time + seconds, (progress) => {
      const part = text.slice(0, Math.round(progress * text.length));
      typed.innerHTML = progress < 1 ? escaped(part) : marked(part, stress);
    });
    time += seconds;
  });
  return time;
}

/**
 * A page of a terminal from the time begin to the time end, with steps of a recorded session:
 * {key, begin, stress, mark}. A step begins when the one before it has ended, but not before its
 * own time; stress and mark are regular expressions for what stands out in the command and in its
 * output. size is that of the type.
 */
function addTerminalPage(scene, terminal, session, { begin, end, size }, steps) {
  const page = add(terminal, "page");
  page.style.fontSize = `${size}px`;
  scene.show(page, begin, FADE, 0.2);
  if (end !== undefined) scene.hide(page, end);
  let time = begin;
  for (const { key, begin: earliest, stress, mark } of steps) {
    const step = session.find((recorded) => recorded.key === key);
    time = typeCommand(scene, page, step, Math.max(time, earliest), stress) + 0.2;
    for (const printed of step.output) {
      const line = add(page, "line", { html: marked(printed, mark) || " " });
      scene.show(line, time, FADE, 0.1);
      time += 0.1;
    }
    time += 0.15;
  }
}
