// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The title: many programs stand on a few libraries, and two of these get names.
"use strict";
{
  const scene = new Scene("title", "dark");
  const lines = ["Fast Fourier transforms", "and erasure codes", "on RISC&#8209;V vectors"];
  scene.show(add(scene.root, "film-title", { html: lines.join("<br>") }), scene.at(0.2));

  const library = { y: 748, w: 414, h: 100 };
  const step = library.w + 24;
  for (let i = 0; i < 24; i++) {
    const column = i % 12;
    const x = LEFT + Math.floor(column / 3) * step + (column % 3) * 143;
    const y = 604 + Math.floor(i / 12) * 72;
    const program = add(scene.root, "program", { x, y, w: 128, h: 56 });
    scene.show(program, scene.at(0.9 + ((i * 7) % 24) * 0.07), FADE, 0.4);
  }
  for (let i = 0; i < 4; i++) {
    const box = add(scene.root, "library", { x: LEFT + i * step, ...library });
    scene.show(box, scene.at("libraries", 0.1 * i));
  }
  ["pocketfft", "gf-complete, jerasure"].forEach((html, i) => {
    const box = add(scene.root, "library named", { html, x: LEFT + (1 + i) * step, ...library });
    scene.show(box, scene.at("names", 0.4 * i), FADE);
  });
}
