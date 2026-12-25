// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Where to find everything.
"use strict";
{
  const scene = new Scene("close", "dark");
  scene.show(add(scene.root, "film-title", { html: "Two repositories" }), scene.at(0.2));
  const places = [
    ["README.md", "how to build and use it"],
    ["docs/", "design, correctness, performance"],
    ["results/", "every number, and what makes it"],
  ];
  ["pocketfft-rvv", "gf-complete-rvv"].forEach((name, i) => {
    const x = LEFT + i * 900;
    const rows = places.map(([place, what]) => `<tr><td class="code">${place}</td><td>${what}</td></tr>`);
    const card = add(scene.root, "repository", {
      html: `<div class="name">${name}</div><table>${rows.join("")}</table>`,
      x,
      y: 400,
      w: 828,
    });
    scene.show(card, scene.at("end", 0.3 * i));
  });
}
