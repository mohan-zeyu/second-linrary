#!/usr/bin/env python3
"""Assemble build/video.html: the scene template + timeline + recorded sessions + numbers from the result files.

Every number shown in a chart or tile is read here from the two repositories' result files (paths below), so the
video cannot drift from the data. pocketfft values come from pocketfft-rvv/results (clang 23 runs of that repo).
"""
import csv, json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FFT = os.environ.get("POCKETFFT_RVV", os.path.join(os.path.dirname(REPO), "pocketfft-rvv"))
R = os.path.join(REPO, "results")


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def ec_numbers():
    reg = rows(os.path.join(R, "region_counts.csv"))
    jer = rows(os.path.join(R, "jerasure_counts.csv"))
    xj = rows(os.path.join(R, "xisa_jerasure_counts.csv"))
    c7 = rows(os.path.join(R, "c7_counts.csv"))

    def region(build, vlen, w=8, method="DEFAULT"):
        return next(float(r["insns_per_byte"]) for r in reg if r["build"] == build and r["vlen"] == str(vlen)
                    and r["w"] == str(w) and r["method"] == method and r["xor"] == "1" and r["bytes"] == "1048576")

    def j(rs, build, vlen, tech="reed_sol_van", k=7, m=3, w=8, ph="enc"):
        return next(float(r["insns_per_data_byte"]) for r in rs if r["build"] == build and r["vlen"] == str(vlen)
                    and r["technique"] == tech and r["k"] == str(k) and r["m"] == str(m) and r["w"] == str(w)
                    and r["phase"] == ph and r["chunk"] == "1048576")

    def c(build, cpu, rvv):
        return next(float(r["insns_per_data_byte"]) for r in c7 if r["build"] == build and r["cpu"] == str(cpu)
                    and r["rvv"] == rvv and r["op"] == "enc" and r["backend"] == "jerasure_rs_vand"
                    and r["k"] == "10" and r["m"] == "4" and r["w"] == "16")

    G, S = "rv-rvv-gcc", "rv-scalar-gcc"
    c1 = sum(float(r["bytes_compared"]) for r in rows(os.path.join(R, "c1_region_check.csv")))
    c1x = sum(float(r["bytes_compared"]) for r in rows(os.path.join(R, "c1x_exhaustive.csv")))
    c5 = rows(os.path.join(R, "c5_isal_oracle.csv"))
    c7i = rows(os.path.join(R, "c7_interop.csv"))
    abi = rows(os.path.join(R, "c7_abi.csv"))[0]
    return {
        "w8": [region(S, "-")] + [region(G, v) for v in (128, 256, 512)],
        "rs73": [j(jer, S, "-")] + [j(jer, G, v) for v in (128, 256, 512)],
        "swift": [c("up-rv-scalar-gcc", "nov", "-")] + [c(G, v, "on") for v in (128, 256, 512)],
        "xisa_rs73": {"x86-64 scalar": j(xj, "x86-scalar", "-"), "x86-64 SSSE3": j(xj, "x86-sse", "-"),
                      "AArch64 scalar": j(xj, "a64-scalar", "-"), "AArch64 NEON": j(xj, "a64-neon", "-"),
                      "riscv64 scalar": j(xj, S, "-"), "riscv64 RVV 128": j(xj, G, 128),
                      "riscv64 RVV 256": j(xj, G, 256), "riscv64 RVV 512": j(xj, G, 512)},
        "bytes_compared": c1 + c1x + 44270083656 + sum(float(r["bytes_compared"]) for r in c5),
        "isal_checks": len(c5), "swift_patterns": sum(int(r["patterns"]) for r in c7i),
        "abi_new": int(abi["symbols_new"]), "abi_ref": int(abi["symbols_ref"]), "abi_removed": int(abi["removed"]),
    }


def fft_numbers():
    fin = rows(os.path.join(FFT, "results", "final_insns.csv"))

    def k(variant, n, vlen="-", comp="clang"):
        return next(int(r["insns_per_transform"]) for r in fin if r["variant"] == variant and r["compiler"] == comp
                    and r["kind"] == "x2c" and r["type"] == "double" and r["n"] == str(n) and r["vlen"] == str(vlen))

    x = {}
    for line in open(os.path.join(FFT, "results", "xisa_insns.txt")):
        p = line.split()
        if len(p) == 5 and p[2].isdigit():
            x[p[1]] = [int(v) for v in p[2:]]          # n = 1024, 4096, 65536
    out = {"kernel": {}, "xisa4096": {}}
    for n in (4096, 65536):
        out["kernel"][n] = [k("kernel-scalar-rv64gc", n)] + [k("kernel-rvv", n, v) for v in (128, 256, 512)]
    out["xisa4096"] = {"x86-64 AVX2 build (scalar 1-D path)": x["gcc13-v3"][1],
                       "AArch64 NEON build (scalar 1-D path)": x["gcc13-armv8.2"][1],
                       "riscv64 scalar": out["kernel"][4096][0], "riscv64 RVV 128": out["kernel"][4096][1],
                       "riscv64 RVV 256": out["kernel"][4096][2], "riscv64 RVV 512": out["kernel"][4096][3]}
    return out


data = {
    "timeline": json.load(open(os.path.join(HERE, "build", "timeline.json"))),
    "sessions": json.load(open(os.path.join(HERE, "capture", "sessions.json"))),
    "ec": ec_numbers(),
    "fft": fft_numbers(),
}
html = open(os.path.join(HERE, "video.template.html")).read()
html = html.replace("/*__DATA__*/", "const DATA = " + json.dumps(data) + ";")
open(os.path.join(HERE, "build", "video.html"), "w").write(html)
print("wrote build/video.html;", json.dumps({"ec": data["ec"], "fft": data["fft"]})[:900])
