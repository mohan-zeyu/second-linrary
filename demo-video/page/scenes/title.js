// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The title: many programs stand on a few libraries, and two of these get names.
"use strict";
{
  const scene = new Scene("title", "dark");
  const heading = add(scene.root, "film-title", {
    html: "Fourier transforms and erasure&nbsp;codes on RISC&#8209;V vectors",
  });
  scene.show(heading, scene.at(0.2));

  const width = 405;
  const step = 441;
  for (let i = 0; i < 24; i++) {
    const x = LEFT + Math.floor((i % 12) / 3) * step + ((i % 12) % 3) * 141;
    const program = add(scene.root, "program", { x, y: 600 + Math.floor(i / 12) * 72, w: 123, h: 54 });
    scene.show(program, scene.at(0.9 + ((i * 7) % 24) * 0.07), FADE, 0.4);
  }
  for (let i = 0; i < 4; i++) {
    const library = add(scene.root, "library", { x: LEFT + i * step, y: 744, w: width, h: 96 });
    scene.show(library, scene.at("libraries", 0.1 * i));
  }
  ["pocketfft", "gf-complete, jerasure"].forEach((name, i) => {
    const library = add(scene.root, "library named center", {
      html: name,
      x: LEFT + (1 + i) * step,
      y: 744,
      w: width,
      h: 96,
    });
    scene.show(library, scene.at("names", 0.4 * i), FADE);
  });
}
