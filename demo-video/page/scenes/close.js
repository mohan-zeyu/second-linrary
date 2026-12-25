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
    ["results/", "every number"],
  ];
  const rows = places.map(
    ([path, what]) => `<tr><td class="code">${path}</td><td>${what}</td></tr>`,
  );
  ["pocketfft-rvv", "gf-complete-rvv"].forEach((name, i) => {
    const html = `<div class="name">${name}</div><table>${rows.join("")}</table>`;
    const card = add(scene.root, "repository", { html, x: LEFT + i * 900, y: 400, w: 828 });
    scene.show(card, scene.at("places", 0.3 * i));
  });
}
