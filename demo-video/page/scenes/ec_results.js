// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Estimated speed of the codes of Ceph and Swift relative to scalar code.
"use strict";
{
  const scene = new Scene("ec_results");
  scene.title("How many times as fast as scalar code");
  const scale = 17; // pixels for a factor of 1
  addCoreNames(scene, scene.root, 180, scene.at("chart", -0.3));
  addReference(scene, scene.root, { y: 286, h: 560, scale, begin: scene.at("chart") });
  const note = "<i></i> scalar code = 1";
  scene.show(add(scene.root, "key", { html: note, x: LEFT, y: 200 }), scene.at("chart"), FADE);
  [
    ["reed_solomon", "Reed-Solomon 7+3", "Ceph, blocks of 4 KiB"],
    ["raid6", "RAID-6, 4+2", "Ceph, blocks of 4 KiB"],
    ["cauchy", "Cauchy 7+3", "Ceph, blocks of 1 MiB"],
    ["swift", "Reed-Solomon 10+4", "Swift, 16-bit numbers"],
    ["repair", "one lost block", "Swift, 10+4"],
  ].forEach(([code, name, note], i) => {
    addBars(scene, scene.root, {
      name: `${name}<span>${note}</span>`,
      values: DATA.codes[code],
      y: 310 + i * 112,
      scale,
      begin: scene.at(code),
    });
  });
}
