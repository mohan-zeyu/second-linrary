// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Estimated speed of whole calls of NumPy, SciPy and PyTorch relative to scalar code.
"use strict";
{
  const scene = new Scene("fft_results");
  const scale = 44; // pixels for a factor of 1

  function addLibraries() {
    const begin = scene.at("chart", -0.6);
    addCoreNames(scene, scene.root, 186, begin);
    const line = { y: 296, h: 340, scale, begin, name: "scalar code = 1" };
    addReference(scene, scene.root, line);
    [
      ["numpy", "NumPy", "arrays, mostly float64"],
      ["scipy", "SciPy", "mostly float64"],
      ["torch", "PyTorch", "mostly float32"],
    ].forEach(([library, name, type], i) => {
      addBars(scene, scene.root, {
        name: `${name}<span>${type}</span>`,
        values: DATA.fft[library],
        y: 330 + i * 116,
        scale,
        begin: scene.at(library),
      });
    });
  }

  function addLayer() {
    const y = 712;
    const begin = scene.at("layer");
    scene.show(add(scene.root, "rule", { x: LEFT, y: y - 22, w: 1728, h: 3 }), begin, FADE);
    const html = "one layer of a<br>vision model<span>in Ubuntu's PyTorch</span>";
    scene.show(add(scene.root, "row-name", { html, x: LEFT, y, h: 170 }), begin, FADE);
    DATA.layer.forEach((value, i) => {
      const number = { html: value.toFixed(1), x: CORE_X[i], y, h: 170 };
      scene.show(add(scene.root, "headline", number), begin + 0.3 + 0.12 * i, FADE);
    });
  }

  scene.title("Complete calls: how many times as fast as scalar code");
  addLibraries();
  addLayer();
}
