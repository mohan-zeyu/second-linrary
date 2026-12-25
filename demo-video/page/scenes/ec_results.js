// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// Estimated speed of the codes of Ceph and Swift relative to scalar code.
"use strict";
{
  const scene = new Scene("ec_results");
  const scale = 16; // pixels for a factor of 1
  const begin = scene.at("chart", -0.3);
  scene.title("Erasure codes: how many times as fast as scalar code");
  addCoreNames(scene, scene.root, 186, begin);
  addReference(scene, scene.root, { y: 296, h: 588, scale, begin, name: "scalar code = 1" });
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
      y: 328 + i * 118,
      scale,
      begin: scene.at(code),
    });
  });
}
