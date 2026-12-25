// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The clock of the film. A scene builds its elements once and says when they change; seek(t) shows
// the film as it is t seconds after its beginning. Everything that moves is a paused Web Animation
// or a function of time, so a frame does not depend on the frames before it, and render.js knows
// which frames differ from the one before.
"use strict";

const EASE = "cubic-bezier(.2,.7,.2,1)";
const LINEAR = { easing: "linear" };
const FADE = [{ opacity: 0 }, { opacity: 1 }];
const RISE = [
  { opacity: 0, transform: "translateY(18px)" },
  { opacity: 1, transform: "none" },
];

const film = {
  length: DATA.timeline.length,
  scenes: [],
  animations: [],
  painters: [], // functions of the time
  spans: [], // [begin, end] of everything that moves
};

/** An element with a class, a text or HTML, and a place in pixels, as a child of parent. */
function add(parent, className, { html = "", x, y, w, h, tag = "div" } = {}) {
  const element = document.createElement(tag);
  element.className = className;
  element.innerHTML = html;
  for (const [property, value] of Object.entries({ left: x, top: y, width: w, height: h })) {
    if (value !== undefined) element.style[property] = `${value}px`;
  }
  if (x !== undefined || y !== undefined) element.style.position = "absolute";
  parent.append(element);
  return element;
}

class Scene {
  constructor(name, className = "") {
    this.data = DATA.timeline.scenes.find((s) => s.name === name);
    if (!this.data) throw new Error(`the narration has no scene ${name}`);
    this.root = add(document.getElementById("stage"), `scene ${className}`);
    const last = this.data === DATA.timeline.scenes.at(-1);
    this.animate(this.root, FADE, this.data.start, 0.4, LINEAR);
    if (!last) this.hide(this.root, this.data.end - 0.3);
    film.scenes.push(this);
  }

  /** Seconds in the film: of a mark of the narration, or a number of seconds after the start. */
  at(when, offset = 0) {
    if (typeof when === "number") return this.data.start + when + offset;
    if (!(when in this.data.marks)) throw new Error(`${this.data.name} has no mark [${when}]`);
    return this.data.marks[when] + offset;
  }

  animate(element, keyframes, begin, seconds, options = {}) {
    const animation = element.animate(keyframes, {
      delay: begin * 1000,
      duration: seconds * 1000,
      fill: "both",
      easing: EASE,
      ...options,
    });
    animation.pause();
    film.animations.push(animation);
    film.spans.push([begin, begin + seconds]);
  }

  show(element, begin, keyframes = RISE, seconds = 0.5) {
    this.animate(element, keyframes, begin, seconds);
    return element;
  }

  hide(element, begin, opacity = 0) {
    this.animate(element, [{}, { opacity }], begin, 0.3, { fill: "forwards", ...LINEAR });
    return element;
  }

  /** From begin to end, draw(progress) is called with a number from 0 to 1. */
  paint(begin, end, draw) {
    film.painters.push((t) => draw(Math.min(1, Math.max(0, (t - begin) / (end - begin)))));
    film.spans.push([begin, end]);
  }

  /** The title of a scene, or of a part of it from one mark to another. */
  title(html, begin, end) {
    const title = add(this.root, "title", { html });
    if (begin !== undefined) this.show(title, this.at(begin), FADE, 0.4);
    if (end !== undefined) this.hide(title, this.at(end, -0.35));
    return title;
  }

  /** A layer of the picture that is there from one mark to another. */
  layer(begin, end) {
    const layer = add(this.root, "layer");
    this.show(layer, this.at(begin, -0.05), FADE, 0.3);
    if (end !== undefined) this.hide(layer, this.at(end, -0.35));
    return layer;
  }
}

function addCaptions() {
  const band = document.getElementById("captions");
  const clock = new Scene(DATA.timeline.scenes[0].name);
  clock.root.remove();
  film.scenes.pop();
  for (const { captions } of DATA.timeline.scenes) {
    for (const { text, start, end } of captions) {
      const html = text.replace(/(\w)-(\w)/g, "$1&#8209;$2"); // no line ends behind a hyphen
      const caption = add(band, "caption", { html });
      clock.show(caption, start - 0.1, FADE, 0.2);
      clock.hide(caption, end + 0.1);
    }
  }
}

/** Show the film as it is after t seconds. */
function seek(t) {
  for (const animation of film.animations) animation.currentTime = t * 1000;
  for (const paint of film.painters) paint(t);
  for (const { root, data } of film.scenes) {
    root.style.display = data.start - 0.1 <= t && t <= data.end + 0.1 ? "" : "none";
  }
}
