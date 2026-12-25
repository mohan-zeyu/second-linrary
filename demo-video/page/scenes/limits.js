// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What the estimates leave out, and the command that measures on a board.
"use strict";
{
  const scene = new Scene("limits");
  scene.title("What only a board can tell");

  function addTimeline(name, y, begin, parts) {
    scene.show(add(scene.root, "row-name", { html: name, x: LEFT, y, w: 390, h: 84 }), begin, FADE);
    parts.forEach(([html, x, w, className, row = 0], i) => {
      const at = { html, x: 500 + x, y: y + row * 52, w, h: row === undefined ? 84 : 84 };
      const part = add(scene.root, `span ${className}`, at);
      scene.show(part, begin + 0.15 * i, FADE);
    });
  }

  addTimeline("the estimate", 210, scene.at("unknown", 1.6), [
    ["loads", 0, 330, "neutral"],
    ["arithmetic", 338, 420, "neutral"],
    ["stores", 766, 230, "neutral"],
  ]);
  const overlap = scene.at("overlap", -0.6);
  scene.show(
    add(scene.root, "row-name", { html: "a real core", x: LEFT, y: 370, w: 390, h: 196 }),
    overlap,
    FADE,
  );
  [
    ["loads", 0, 330, 370, "blue"],
    ["arithmetic", 110, 420, 438, "blue"],
    ["stores", 330, 230, 506, "blue"],
  ].forEach(([html, x, w, y, className], i) => {
    const part = add(scene.root, `span ${className}`, { html, x: 500 + x, y, w, h: 60 });
    scene.show(part, overlap + 0.2 * i);
  });
  const wait = add(scene.root, "span waiting", { html: "waits for memory?", x: 1078, y: 370, w: 420, h: 196 });
  scene.show(wait, scene.at("memory", -0.5));

  const command = add(scene.root, "terminal command", {
    html: '<span class="prompt">$ </span>python3 bench/board.py --core x60 --cpu 2',
    x: LEFT,
    y: 680,
    w: 1728,
    h: 130,
  });
  scene.show(command, scene.at("command", -0.2));
}
