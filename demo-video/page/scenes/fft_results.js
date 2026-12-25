// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Estimated speed of whole calls of NumPy, SciPy and PyTorch relative to scalar code.
"use strict";
{
  const scene = new Scene("fft_results");
  scene.title("How many times as fast as scalar code");
  const scale = 48; // pixels for a factor of 1
  addCoreNames(scene, scene.root, 186, scene.at("chart", -0.6));
  addReference(scene, scene.root, {
    y: 296,
    h: 392,
    scale,
    begin: scene.at("scalar", -0.3),
    name: "scalar code = 1",
  });
  [
    ["numpy", "NumPy", "float64"],
    ["scipy", "SciPy", "mostly float64"],
    ["torch", "PyTorch", "mostly float32"],
  ].forEach(([library, name, type], i) => {
    addBars(scene, scene.root, {
      name: `${name}<span>${type}</span>`,
      values: DATA.fft[library],
      y: 326 + i * 112,
      scale,
      begin: scene.at(library),
    });
  });

  const y = 730;
  const begin = scene.at("layer");
  scene.show(add(scene.root, "rule", { x: LEFT, y: y - 14, w: 1728, h: 3 }), begin, FADE);
  const html = "one layer of a<br>vision model<span>in Ubuntu's PyTorch</span>";
  scene.show(add(scene.root, "row-name", { html, x: LEFT, y, w: 390, h: 150 }), begin, FADE);
  DATA.layer.forEach((value, i) => {
    const number = add(scene.root, "headline", { html: value.toFixed(1), x: CORE_X[i], y, h: 150 });
    scene.show(number, begin + 0.3 + 0.12 * i);
  });
}
