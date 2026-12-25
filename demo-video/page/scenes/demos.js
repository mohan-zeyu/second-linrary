// SPDX-License-Identifier: BSD-3-Clause
// Copyright (C) 2026 the gf-complete-rvv authors
//
// The two terminal scenes. capture/record.py has recorded them; only the waiting time is cut.
"use strict";
{
  const HEAD = "recorded in the emulator QEMU, waiting time cut";

  function addFftDemo() {
    const scene = new Scene("fft_demo");
    scene.title("Ubuntu's PyTorch for RISC-V, with the extension");
    const terminal = addTerminal(scene, HEAD);
    const numbers = /\d\.\d+e-\d+/g;
    addTerminalPage(scene, terminal, DATA.sessions.fft, { begin: scene.at(0.2), end: scene.at("tag", -0.5) }, [
      { key: "start", begin: scene.at(0.4) },
      { key: "import", begin: scene.at("start") },
      { key: "version", begin: scene.at("start"), mark: /'.*'/g },
      { key: "load", begin: scene.at("load", -0.3) },
      { key: "input", begin: scene.at("call", -0.8) },
      { key: "call", begin: scene.at("call") },
      { key: "reference", begin: scene.at("agree", -1.2) },
      { key: "difference", begin: scene.at("agree"), mark: numbers },
    ]);
    addTerminalPage(scene, terminal, DATA.sessions.fft, { begin: scene.at("tag", -0.3) }, [
      { key: "tag", begin: scene.at("tag", -0.2), mark: /rv64\w*/g },
      { key: "processors", begin: scene.at("loop", -0.2), mark: numbers },
    ]);
  }

  function addEcDemo() {
    const scene = new Scene("ec_demo");
    scene.title("Seven blocks and their parity, in seven ways");
    const terminal = addTerminal(scene, HEAD);
    const checksum = /^[0-9a-f]{64}/g;
    addTerminalPage(scene, terminal, DATA.sessions.ec, { begin: scene.at(0.2), end: scene.at("lengths", -0.6) }, [
      { key: "encode", begin: scene.at(0.5) },
      { key: "size", begin: scene.at("encode", 1.4) },
    ]);
    addTerminalPage(
      scene,
      terminal,
      DATA.sessions.ec,
      { begin: scene.at("lengths", -0.4), end: scene.at("costs", -0.5) },
      [
        { key: "lengths", begin: scene.at("lengths", -0.3), stress: /vlen=\$bits/, mark: checksum },
        { key: "no_v", begin: scene.at("no_v"), stress: /v=false/, mark: checksum },
        { key: "off", begin: scene.at("off"), stress: /GF_COMPLETE_DISABLE_RVV=1/, mark: checksum },
        { key: "original", begin: scene.at("original"), stress: /encode-original/, mark: checksum },
      ],
    );
    addTerminalPage(scene, terminal, DATA.sessions.ec, { begin: scene.at("costs", -0.3) }, [
      { key: "cycles", begin: scene.at("costs", -0.2), mark: /\d+\.\d\d$/g },
    ]);
  }

  addFftDemo();
  addEcDemo();
}
