// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// What the estimates leave out, and the command that measures on a board.
"use strict";
{
  const scene = new Scene("limits");
  scene.title("What only a board can tell");

  function addSpans(name, y, begin, spans) {
    scene.show(add(scene.root, "side strong", { html: name, x: LEFT, y: y + 20 }), begin, FADE);
    spans.forEach(([html, x, row, w, className], i) => {
      const span = add(scene.root, `span ${className}`, { html, x: 460 + x, y: y + row, w, h: 80 });
      scene.show(span, begin + 0.2 * i, FADE);
    });
  }

  addSpans("the estimate", 200, scene.at("unknown"), [
    ["loads", 0, 0, 360, "neutral"],
    ["arithmetic", 370, 0, 460, "neutral"],
    ["stores", 840, 0, 260, "neutral"],
  ]);
  addSpans("a real core", 350, scene.at("overlap", -0.6), [
    ["loads", 0, 0, 360, "blue"],
    ["arithmetic", 130, 90, 460, "blue"],
    ["stores", 390, 180, 260, "blue"],
  ]);
  const place = { x: 1130, w: 430 };
  const wait = { html: "waits for memory?", ...place, y: 350, h: 260 };
  scene.show(add(scene.root, "span waiting", wait), scene.at("memory", -0.5), FADE);
  const longer = { html: "longer for large chunks", ...place, y: 510, h: 50 };
  scene.show(add(scene.root, "between", longer), scene.at("large"), FADE);

  const html = '<span class="prompt">$ </span>python3 bench/board.py --core x60 --cpu 2';
  const command = add(scene.root, "terminal command", { html, x: LEFT, y: 700, w: 1728, h: 150 });
  scene.show(command, scene.at("command", -0.2));
}
