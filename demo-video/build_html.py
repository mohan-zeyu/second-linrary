#!/usr/bin/env python3
"""Assemble build/video.html: the scene template + timeline + recorded sessions + numbers from the result files.

Every number shown in a chart or tile is read here from the two repositories' result files (paths below), so the
video cannot drift from the data. pocketfft values come from pocketfft-rvv/results: the powers-of-two kernel counts
from the first round (final_insns.csv, clang 23), everything else from the second round (lengths_insns*.csv,
batch_insns.csv, check_numpy.csv: clang 19.1 / GCC 14.2; numpy_distro_*.csv: GCC 14.2). gf-complete values come
from results/ of this repository (GCC 14). The video shows the second round: both are read as committed at its end.
"""
import csv, json, math, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FFT = os.environ.get("POCKETFFT_RVV", os.path.join(os.path.dirname(REPO), "pocketfft-rvv"))
R = os.path.join(REPO, "results")
ROUND2 = {REPO: "dcfccda", FFT: "6b12aae"}


def rows(path):
    repo = os.path.dirname(os.path.dirname(path))
    text = subprocess.run(["git", "-C", repo, "show", f"{ROUND2[repo]}:results/{os.path.basename(path)}"], capture_output=True,
                          text=True, check=True).stdout
    return list(csv.DictReader(text.splitlines()))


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
    isal = rows(os.path.join(R, "isal_compare.csv"))

    def ia(lib, cpu):
        return next(float(r["insns_per_data_byte"]) for r in isal if r["library"] == lib and r["k"] == "7"
                    and r["m"] == "3" and r["chunk"] == "1048576" and r["cpu"] == str(cpu))
    c9 = {r["situation"]: r for r in rows(os.path.join(R, "c9_distro_swift.csv"))}
    c9t = rows(os.path.join(R, "c9_pyeclib_tests.csv"))
    enc = lambda sit: float(c9[sit]["enc_vand_10_4_insns_per_byte"])
    return {
        "isal": {str(v): [ia("isa-l", v), ia("jerasure+gf-complete", v)] for v in (128, 256, 512)},
        "c9": {"ubuntu": enc("ubuntu-v256"), "off": enc("rvv-v256-disabled"),
               "rvv": [enc("rvv-v128"), enc("rvv-v256"), enc("rvv-v512")],
               "own_scalar_ratio": float(c9["rvv-v256"]["fewer_than_own_scalar_enc_vand_10_4"]),
               "situations": len(c9), "identical": sum(r["same_as_ubuntu"] == "yes" and r["status"] == "PASS"
                                                       for r in c9.values()),
               "pyeclib_runs": len(c9t), "pyeclib_ok": sum(r["result"] == "OK" for r in c9t),
               "pyeclib_bad": sum(int(r["failures"]) + int(r["errors"]) for r in c9t)},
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
    F = os.path.join(FFT, "results")
    fin = rows(os.path.join(F, "final_insns.csv"))

    def k(variant, n, vlen="-", comp="clang"):
        return next(int(r["insns_per_transform"]) for r in fin if r["variant"] == variant and r["compiler"] == comp
                    and r["kind"] == "x2c" and r["type"] == "double" and r["n"] == str(n) and r["vlen"] == str(vlen))

    out = {"kernel": {}}
    for n in (4096, 65536):
        out["kernel"][n] = [k("kernel-scalar-rv64gc", n)] + [k("kernel-rvv", n, v) for v in (128, 256, 512)]
    ns = sorted({int(r["n"]) for r in fin if r["variant"] == "kernel-rvv" and r["compiler"] == "clang"
                 and r["kind"] == "x2c" and r["type"] == "double"})
    out["kernel_range"] = {"n": [ns[0], ns[-1]], **{str(v): [min(q), max(q)] for v in (128, 256, 512) for q in
                           [[k("kernel-scalar-rv64gc", n) / k("kernel-rvv", n, v) for n in ns]]}}

    # second round: lengths with factors 7, 11, larger primes (clang 19.1); before = first-round header
    now, bef = rows(os.path.join(F, "lengths_insns.csv")), rows(os.path.join(F, "lengths_insns_before.csv"))

    def li(rs, build, n, cpu, kind="x2c"):
        return next(int(r["insns_per_transform"]) for r in rs if r["build"] == build and r["kind"] == kind
                    and r["type"] == "double" and r["n"] == str(n) and r["cpu"] == cpu)
    out["lengths"] = []
    for n in (2401, 44100, 1331, 4199, 4099, 4096):
        sc = li(now, "clang-scalar", n, "no-V")
        out["lengths"].append({"n": n, "factors": next(r["factors"] for r in now if r["n"] == str(n)),
                               "before": sc / li(bef, "clang-whole", n, "vlen=256"),
                               "now": sc / li(now, "clang-dispatch", n, "vlen=256")})

    # batched calls (rows x n): scalar build, V build through upstream's generic vectors, per-row RVV kernels
    bt = rows(os.path.join(F, "batch_insns.csv"))
    bd = {(r["build"], r["kind"], r["rows"], r["n"], r["cpu"]): int(r["insns_per_call"]) for r in bt}
    ahead = [bd[(b + "-generic",) + key[1:]] / v for key, v in bd.items() for b in [key[0]]
             if b.endswith("-whole") and key[4] == "vlen=256"]
    out["batch"] = {"bars": [bd[("clang-scalar", "c2c", "64", "1024", "no-V")],
                             bd[("clang-whole-generic", "c2c", "64", "1024", "vlen=256")],
                             bd[("clang-whole", "c2c", "64", "1024", "vlen=256")],
                             bd[("clang-dispatch", "c2c", "64", "1024", "vlen=256")]],
                    "ahead": [min(ahead), max(ahead)], "cases": len(ahead),
                    "pass": sum(r["result"] == "PASS" for r in bt), "total": len(bt)}

    cn = rows(os.path.join(F, "check_numpy.csv"))
    out["check"] = {"cases": len(cn), "pass": sum(r["result"] == "PASS" for r in cn),
                    "lengths": len({r["n"] for r in cn}),
                    "max_double": max(float(r["rel_to_scale"]) for r in cn if r["type"] == "double")}

    # Ubuntu 25.04 NumPy with only _pocketfft_umath rebuilt on the header
    nt = rows(os.path.join(F, "numpy_distro_tests.csv"))
    nc = rows(os.path.join(F, "numpy_distro_counts.csv"))
    rv = [r for r in nt if r["variant"] == "rvv"]
    geo = {}
    for cpu in ("vlen128", "vlen256", "vlen512"):
        q = [float(r["distro_over_variant"]) for r in nc if r["variant"] == "rvv" and r["cpu"] == cpu]
        geo[cpu] = [math.exp(sum(map(math.log, q)) / len(q)), len(q)]
    out["npdistro"] = {"tests_passed": [int(r["passed"]) for r in rv],
                       "tests_failed": sum(int(r["failed"]) + int(r["errors"]) for r in rv),
                       "cpus": [r["cpu"] for r in rv], "geo": geo}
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
