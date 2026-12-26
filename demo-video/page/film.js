// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The clock of the film. A scene builds its elements once and says when they change; seek(t) shows
// the film as it is t seconds after its beginning. Everything that moves is a paused Web Animation
// or a function of time, so a picture does not depend on the ones before it, and render.js knows
// which pictures differ from the one before.
"use strict";

const EASE = "cubic-bezier(.2,.7,.2,1)";
const LINEAR = { easing: "linear" };
const FADE = [{ opacity: 0 }, { opacity: 1 }];
const RISE = [
  { opacity: 0, transform: "translateY(18px)" },
  { opacity: 1, transform: "none" },
];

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

/** Something that is on the screen from one second to another, and what moves in it. */
class Part {
  constructor(root, start, end) {
    Object.assign(this, { root, start, end });
    this.animations = [];
    this.painters = []; // functions of the time
    this.spans = []; // [begin, end] of every movement
  }

  animate(element, keyframes, begin, seconds, options = {}) {
    const timing = { delay: begin * 1000, duration: seconds * 1000, fill: "both", easing: EASE };
    const animation = element.animate(keyframes, { ...timing, ...options });
    animation.pause();
    this.animations.push(animation);
    this.spans.push([begin, begin + seconds]);
  }

  /** From begin to end, draw(progress) is called with a number from 0 to 1. */
  paint(begin, end, draw) {
    this.painters.push((t) => draw(Math.min(1, Math.max(0, (t - begin) / (end - begin)))));
    this.spans.push([begin, end]);
  }

  show(element, begin, keyframes = RISE, seconds = 0.5) {
    this.animate(element, keyframes, begin, seconds);
  }

  hide(element, begin) {
    this.animate(element, [{}, { opacity: 0 }], begin, 0.3, { fill: "forwards", ...LINEAR });
  }

  seek(t) {
    const isVisible = this.start <= t && t <= this.end;
    this.root.style.display = isVisible ? "" : "none";
    if (!isVisible) return;
    for (const animation of this.animations) animation.currentTime = t * 1000;
    for (const paint of this.painters) paint(t);
  }
}

class Scene extends Part {
  constructor(name, className = "") {
    const data = DATA.timeline.scenes.find((scene) => scene.name === name);
    if (!data) throw new Error(`the narration has no scene ${name}`);
    super(add(document.getElementById("stage"), `scene ${className}`), data.start, data.end);
    this.data = data;
    // The first picture of a film is often its preview, and the last one stays on the screen.
    const { scenes } = DATA.timeline;
    if (data !== scenes[0]) this.animate(this.root, FADE, data.start, 0.4, LINEAR);
    if (data !== scenes.at(-1)) this.hide(this.root, data.end - 0.3);
    film.parts.push(this);
  }

  /** Seconds in the film: of a mark of the narration, or a number of seconds after the start. */
  at(when, offset = 0) {
    if (typeof when === "number") return this.start + when + offset;
    if (!(when in this.data.marks)) throw new Error(`${this.data.name} has no mark [${when}]`);
    return this.data.marks[when] + offset;
  }

  /** The title of a scene, or of a part of it from one mark to another. */
  title(html, begin, end) {
    const title = add(this.root, "title", { html });
    if (begin !== undefined) this.show(title, this.at(begin), FADE, 0.4);
    if (end !== undefined) this.hide(title, this.at(end, -0.35));
  }

  /** A layer of the picture that is there from one mark to another. */
  layer(begin, end) {
    const layer = add(this.root, "layer");
    this.show(layer, this.at(begin, -0.05), FADE, 0.3);
    if (end !== undefined) this.hide(layer, this.at(end, -0.35));
    return layer;
  }
}

const film = {
  length: DATA.timeline.length,
  parts: [],

  addCaptions() {
    const band = new Part(document.getElementById("captions"), 0, this.length);
    for (const { text, start, end } of DATA.timeline.scenes.flatMap((s) => s.captions)) {
      const html = text.replace(/(\w)-(\w)/g, "$1&#8209;$2"); // no line ends behind a hyphen
      const caption = add(band.root, "caption", { html });
      band.show(caption, start - 0.1, FADE, 0.2);
      band.hide(caption, end + 0.1);
    }
    this.parts.push(band);
  },

  /** Show the film as it is after t seconds. */
  seek(t) {
    for (const part of this.parts) part.seek(t);
  },

  /** The begin and end of every movement that can be seen. */
  spans() {
    return this.parts.flatMap((part) => part.spans.filter(([, end]) => end >= part.start));
  },
};
