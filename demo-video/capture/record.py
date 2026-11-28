#!/usr/bin/env python3
"""Run the demo commands for real and record their output for the video's terminal scenes.

Every command is executed exactly as shown (bash, with demo/env.sh sourced, in the repository named by the
session); stdout+stderr and the wall time are stored in capture/sessions.json.
"""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FFT = os.environ.get("POCKETFFT_RVV", os.path.join(os.path.dirname(REPO), "pocketfft-rvv"))
SCR = os.environ.get("SCRATCH", "/tmp")

SESSIONS = {
    "fft": {"cwd": FFT, "steps": [
        ["build", "clang++-19 --target=riscv64-linux-gnu -O3 -std=c++17 -static -march=rv64gc_zba_zbb_zbs -I. tests/fftdump.cpp -o build/fftdump && riscv64-linux-gnu-readelf -A build/fftdump | grep arch"],
        ["numpy", "demo/fft_numpy.sh c2c double 44100"],
        ["numpy2", "demo/fft_numpy.sh r2c double 4099"],
        ["kernel", "demo/fft_counts.sh x2c 44100"],
        ["r2c", "demo/fft_counts.sh r2c 44100"],
    ]},
    "ec": {"cwd": REPO, "steps": [
        ["detect", "rv 256 build/rv-rvv-gcc-dbg/bin/gf_unit 8 A 1 - | grep -m1 riscv"],
        ["detect_off", "GF_COMPLETE_DISABLE_RVV=1 rv 256 build/rv-rvv-gcc-dbg/bin/gf_unit 8 A 1 - | grep -c riscv"],
        ["detect_nov", "norv build/rv-rvv-gcc-dbg/bin/gf_unit 8 A 1 - | grep -c riscv"],
        ["check", "demo-video/demo/ec_check.sh 8"],
        ["check16", "demo-video/demo/ec_check.sh 16"],
        ["ab", "demo-video/demo/ec_ab.sh 7 3 8"],
        ["swift", "lec rv-rvv-gcc 256 check jerasure_rs_vand 10 4 16 1048579 20261108"],
        ["swift_up", "lec up-rv-scalar-gcc nov check jerasure_rs_vand 10 4 16 1048579 20261108"],
    ]},
}

# not shown in the video: the scalar pocketfft baseline (same compiler and flags, RVV compiled out) and the demo/
# link the fft session's commands use
subprocess.run(["bash", "-c", f"mkdir -p build && ln -sfn {HERE}/../demo demo && "
                "clang++-19 --target=riscv64-linux-gnu -O3 -std=c++17 -static "
                "-march=rv64gc_zba_zbb_zbs -DPOCKETFFT_NO_RVV -I. tests/fftdump.cpp -o build/fftdump_scalar"],
               cwd=FFT, check=True)
# python3 capture/record.py [session ...]: re-record only the named sessions, keep the others from sessions.json
only = sys.argv[1:] or list(SESSIONS)
path = os.path.join(HERE, "sessions.json")
out = json.load(open(path)) if os.path.exists(path) else {}
for name, s in SESSIONS.items():
    if name not in only:
        continue
    env = dict(os.environ, T=SCR)
    res = []
    for key, cmd in s["steps"]:
        t0 = time.time()
        p = subprocess.run(["bash", "-c", f". {HERE}/../demo/env.sh; {cmd}"], cwd=s["cwd"], env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        dt = time.time() - t0
        res.append({"key": key, "cmd": cmd, "rc": p.returncode, "seconds": round(dt, 2),
                    "output": p.stdout.rstrip("\n").split("\n")})
        print(f"[{name}/{key}] rc={p.returncode} {dt:.1f}s\n$ {cmd}\n{p.stdout}", flush=True)
    out[name] = {"cwd": s["cwd"], "steps": res}
json.dump({k: out[k] for k in SESSIONS if k in out}, open(path, "w"), indent=1)
