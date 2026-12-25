// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The two terminal scenes. capture/record.py has recorded them; only the waiting time is cut.
"use strict";
{
  const HEAD = "recorded in the emulator QEMU, waiting time cut";
  const LARGE = 46; // pixels, for lines of up to 72 characters
  const SMALL = 34; // up to 97 characters

  function addPyTorch() {
    const scene = new Scene("fft_demo");
    scene.title("Ubuntu's PyTorch for RISC-V, with the extension");
    const terminal = addTerminal(scene, HEAD);
    const session = DATA.sessions.fft;
    const numbers = /\d\.\d+e-\d+/g;
    const first = { begin: scene.at(0.2), end: scene.at("tag", -0.5), size: LARGE };
    addTerminalPage(scene, terminal, session, first, [
      { key: "start", begin: scene.at(0.4) },
      { key: "import", begin: scene.at("start") },
      { key: "version", begin: scene.at("start"), mark: /'.*'/g },
      { key: "load", begin: scene.at("load", -0.3) },
      { key: "input", begin: scene.at("call", -0.8) },
      { key: "call", begin: scene.at("call") },
      { key: "reference", begin: scene.at("agree", -1.2) },
      { key: "difference", begin: scene.at("agree"), mark: numbers },
    ]);
    const second = { begin: scene.at("tag", -0.3), size: SMALL + 2 };
    addTerminalPage(scene, terminal, session, second, [
      { key: "tag", begin: scene.at("tag", -0.2), mark: /rv64\w*/g },
      { key: "processors", begin: scene.at("loop", -0.2), mark: numbers },
    ]);
  }

  function addEncoder() {
    const scene = new Scene("ec_demo");
    scene.title("The same bytes, in fewer cycles");
    const terminal = addTerminal(scene, HEAD);
    const session = DATA.sessions.ec;
    const first = { begin: scene.at(0.2), end: scene.at("lengths", -0.5), size: LARGE - 2 };
    addTerminalPage(scene, terminal, session, first, [
      { key: "encode", begin: scene.at(0.5) },
      { key: "size", begin: scene.at("encode", 1.4), mark: /\d+(?= [rp])/g },
    ]);
    const mark = /^[0-9a-f]{64}/g;
    const ways = { begin: scene.at("lengths", -0.3), end: scene.at("costs", -0.5), size: SMALL };
    addTerminalPage(scene, terminal, session, ways, [
      { key: "lengths", begin: scene.at("lengths", -0.2), stress: /vlen=\$bits/, mark },
      { key: "no_v", begin: scene.at("no_v"), stress: /v=false/, mark },
      { key: "off", begin: scene.at("off"), stress: /GF_COMPLETE_DISABLE_RVV=1/, mark },
      { key: "original", begin: scene.at("original"), stress: /encode-original/, mark },
    ]);
    const last = { begin: scene.at("costs", -0.3), size: LARGE };
    addTerminalPage(scene, terminal, session, last, [
      { key: "cycles", begin: scene.at("costs", -0.2), mark: /\d+\.\d\d$/g },
    ]);
  }

  addPyTorch();
  addEncoder();
}
