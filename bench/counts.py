#!/usr/bin/env python3
"""Dynamic-instruction-count measurements under QEMU (the plan's P1-P3, P6 inputs).  What the counts cannot show: bench/cycles.py.

    bench/counts.py region    -> results/instructions_regions.csv    (T1, T1b, T7)
    bench/counts.py jerasure  -> results/instructions_jerasure.csv  (T2)
    bench/counts.py xisa      -> results/xisa_counts.csv      (T4: x86 / aarch64 / riscv, same benches)
    bench/counts.py rvvclass  -> results/instruction_classes.csv         (T6)
    bench/counts.py upstream  -> results/instructions_upstream.csv  (T14: calls on x86-64 and AArch64, this library against upstream's)
    bench/counts.py all

Method: count(N) - count(1) over N-1 repetitions with QEMU's libinsn plugin (exact, deterministic),
normalised per processed byte (region) or per data byte, i.e. k * chunk (jerasure).  Start-up,
table construction done once and argument parsing cancel out.  Every job also records the program's
output hash/verify line so a wrong result can never produce a "fast" number.
Builds come from scripts/build.sh; QEMU paths from scripts/env.sh (read via a bash subshell).
"""
import concurrent.futures as cf
import csv
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS = int(os.environ.get("JOBS", "3"))


def env():
    out = subprocess.run(["bash", "-c", f". {REPO}/scripts/env.sh; env"], capture_output=True, text=True, check=True).stdout
    return dict(l.split("=", 1) for l in out.splitlines() if "=" in l)


E = env()
QEMU = {"rv": E["Q_RV"], "a64": E["Q_A64"], "x86": E["Q_X86"]}


def rv_cpu(vlen):
    return f"rv64,v=true,vlen={vlen},elen=64,zba=true,zbb=true,zbs=true"


def run_counted(isa, cpu, argv, plugin=None):
    plugin = plugin or E["PL_INSN"]
    with tempfile.NamedTemporaryFile("r", suffix=".txt") as t:
        cmd = [QEMU[isa]] + (["-cpu", cpu] if cpu else []) + ["-plugin", plugin, "-d", "plugin", "-D", t.name] + argv
        p = subprocess.run(cmd, capture_output=True, text=True)
        log = open(t.name).read()
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed rc={p.returncode}: {p.stderr[-400:]}")
    if "instruction_classes" in plugin:
        return dict((k, int(v)) for k, v in re.findall(r"(\w+)=(\d+)", log)), p.stdout.strip()
    m = re.search(r"total insns: *(\d+)", log)
    return int(m.group(1)), p.stdout.strip()


def diff_count(isa, cpu, mk_argv, reps, norm, plugin=None):
    a, out1 = run_counted(isa, cpu, mk_argv(1), plugin)
    b, outn = run_counted(isa, cpu, mk_argv(reps), plugin)
    if isinstance(a, dict):
        return {k: (b[k] - a[k]) / ((reps - 1) * norm) for k in a}, outn
    return (b - a) / ((reps - 1) * norm), outn


def build_info(build):
    isa = build.split("-")[0]
    comp = "clang18" if "clang" in build else ("gcc13" if isa == "x86" else "gcc14")
    kind = {"rv-scalar": "scalar", "rv-rvv": "rvv", "x86-sse": "sse", "x86-scalar": "scalar",
            "a64-neon": "neon", "a64-scalar": "scalar"}["-".join(build.split("-")[:2])]
    return isa, comp, kind


def reps_for(nbytes, target=8 << 20, lo=3, hi=4097):
    return max(lo, min(hi, target // nbytes + 1))


def run_jobs(jobs, out_csv, header):
    """ONLY=<substring>: re-measure only jobs whose key contains it, keep the other rows of the existing CSV."""
    only = os.environ.get("ONLY")
    keep = []
    if only:
        jobs = [j for j in jobs if any(only == str(x) for x in j[1])]
        path = os.path.join(REPO, "results", out_csv)
        if os.path.exists(path):
            old = list(csv.reader(open(path)))[1:]
            keep = [r for r in old if only not in r]
        if not jobs:
            return
    rows = list(keep)
    with cf.ThreadPoolExecutor(JOBS) as ex:
        futs = {ex.submit(j[0]): j[1] for j in jobs}
        for i, f in enumerate(cf.as_completed(futs), 1):
            try:
                rows.append(f.result())
            except Exception as e:  # keep going, record the failure
                print("FAILED", futs[f], e, file=sys.stderr)
                rows.append(futs[f] + ["FAILED"])
            if i % 25 == 0 or i == len(jobs):
                print(f"  {out_csv}: {i}/{len(jobs)}", file=sys.stderr)
    rows.sort(key=lambda r: [str(x) for x in r])
    os.makedirs(os.path.join(REPO, "results"), exist_ok=True)
    with open(os.path.join(REPO, "results", out_csv), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"wrote results/{out_csv} ({len(rows)} rows)", file=sys.stderr)


REGION_HDR = ["build", "isa", "compiler", "kind", "vlen", "w", "method", "xor", "bytes", "reps",
              "insns_per_byte", "output"]


def region_job(build, vlen, w, method, xr, nbytes):
    isa, comp, kind = build_info(build)
    exe = f"{REPO}/build/{build}/bin/gf_region_bench"
    reps = reps_for(nbytes)
    cpu = rv_cpu(vlen) if isa == "rv" else "max"
    key = [build, isa, comp, kind, vlen if isa == "rv" and kind == "rvv" else "-", w, method, xr, nbytes, reps]

    def go():
        v, out = diff_count(isa, cpu, lambda r: [exe, "count", str(w), method, str(nbytes), str(r), str(xr)], reps, nbytes)
        return key + [f"{v:.4f}", out.split("hash=")[-1]]
    return go, key


def region_jobs():
    jobs = []
    sizes = [4096, 65536, 1 << 20]
    for b in ["rv-scalar-gcc", "rv-scalar-clang"]:
        for w in (4, 8, 16, 32):
            for m in ("DEFAULT", "NOSIMD"):
                if w == 4 and m == "NOSIMD":
                    continue  # w=4 has no split method
                for xr in (0, 1):
                    for n in sizes:
                        jobs.append(region_job(b, 128, w, m, xr, n))
        for n in sizes:
            jobs.append(region_job(b, 128, 8, "XOR", 1, n))
    for b in ("rv-rvv-clang", "rv-rvv-gcc"):
        for vlen in (128, 256, 512, 1024):
            for w in (4, 8, 16, 32):
                for xr in (0, 1):
                    for n in sizes:
                        jobs.append(region_job(b, vlen, w, "DEFAULT", xr, n))
            for n in sizes:
                jobs.append(region_job(b, vlen, 8, "XOR", 1, n))
    return jobs


JER_HDR = ["build", "isa", "compiler", "kind", "vlen", "technique", "k", "m", "w", "chunk", "packetsize", "phase",
           "iters", "insns_per_data_byte", "output"]


def jer_job(build, vlen, tech, k, m, w, chunk, phase, ps=2048):
    isa, comp, kind = build_info(build)
    exe = f"{REPO}/build/{build}/bin/jerasure_bench"
    norm = k * chunk
    reps = reps_for(norm, target=8 << 20, lo=3, hi=513)
    cpu = rv_cpu(vlen) if isa == "rv" else "max"
    if tech == "cauchy_good":
        ps = min(ps, chunk // w)
    key = [build, isa, comp, kind, vlen if isa == "rv" and kind == "rvv" else "-", tech, k, m, w, chunk,
           ps if tech == "cauchy_good" else "-", phase, reps]

    def go():
        v, out = diff_count(isa, cpu, lambda r: [exe, "count", f"{tech}:{phase}", str(k), str(m), str(w), str(chunk), str(r), str(ps)], reps, norm)
        if "verify=OK" not in out:
            raise RuntimeError("verify failed: " + out)
        return key + [f"{v:.4f}", out.split("coding_hash=")[-1]]
    return go, key


def jerasure_jobs():
    jobs = []
    shapes = [(2, 2), (4, 2), (7, 3), (8, 3), (10, 4)]
    for b in ["rv-scalar-gcc", "rv-scalar-clang", "rv-rvv-gcc", "rv-rvv-clang"]:
        vlens = (128, 256, 512) if "rvv" in b else (128,)
        for vlen in vlens:
            for (k, m) in shapes:
                for chunk in (4096, 65536, 1 << 20):
                    for phase in ("enc", "dec"):
                        jobs.append(jer_job(b, vlen, "reed_sol_van", k, m, 8, chunk, phase))
                        if chunk >= 8 * 512:
                            jobs.append(jer_job(b, vlen, "cauchy_good", k, m, 8, chunk, phase))
            for (k, m) in [(4, 2), (7, 3)]:
                for w in (16, 32):
                    for phase in ("enc", "dec"):
                        jobs.append(jer_job(b, vlen, "reed_sol_van", k, m, w, 1 << 20, phase))
            for phase in ("enc", "dec"):
                jobs.append(jer_job(b, vlen, "reed_sol_r6_op", 4, 2, 8, 1 << 20, phase))
    return jobs


def xisa_jobs():
    jobs = []
    builds = ["x86-sse", "x86-scalar", "a64-neon", "a64-scalar", "rv-scalar-gcc", "rv-rvv-gcc"]
    for b in builds:
        vlens = (128, 256, 512) if "rvv" in b else (128,)
        for vlen in vlens:
            for w in (8, 16, 32):
                for xr in (0, 1):
                    jobs.append(region_job(b, vlen, w, "DEFAULT", xr, 1 << 20))
            jobs.append(region_job(b, vlen, 8, "XOR", 1, 1 << 20))
            for (k, m) in [(4, 2), (7, 3)]:
                for phase in ("enc", "dec"):
                    jobs.append(jer_job(b, vlen, "reed_sol_van", k, m, 8, 1 << 20, phase))
                    jobs.append(jer_job(b, vlen, "cauchy_good", k, m, 8, 1 << 20, phase))
    return jobs


CLASS_HDR = ["build", "vlen", "bench", "bytes", "per_byte_total", "scalar", "vsetvl", "vload", "vstore", "vgather", "valu"]


def class_jobs():
    jobs = []
    pl = E["PL_RVVCLASS"]
    for b in ["rv-rvv-clang", "rv-rvv-gcc"]:
        for vlen in (128, 256, 512):
            for (w, meth, xr) in [(8, "DEFAULT", 0), (8, "DEFAULT", 1), (4, "DEFAULT", 1), (16, "DEFAULT", 1),
                                  (32, "DEFAULT", 1), (8, "XOR", 1)]:
                n = 1 << 20
                exe = f"{REPO}/build/{b}/bin/gf_region_bench"
                key = [b, vlen, f"w{w}-{meth}-xor{xr}", n]

                def go(exe=exe, w=w, meth=meth, xr=xr, n=n, vlen=vlen, key=key):
                    v, _ = diff_count("rv", rv_cpu(vlen), lambda r: [exe, "count", str(w), meth, str(n), str(r), str(xr)],
                                      9, n, plugin=pl)
                    return key + [f"{v['total']:.4f}"] + [f"{v[c]:.4f}" for c in CLASS_HDR[5:]]
                jobs.append((go, key))
    return jobs


UPSTREAM_HDR = ["isa", "program", "arguments", "reps", "upstream", "now", "output"]
# program, arguments without the number of repetitions: what programs call often, first with data, then to prepare for that
UPSTREAM = [("ec_shapes", a) for a in (
    "encode 2 1 8 4096 R", "encode 2 2 8 256 R", "encode 4 2 8 4096 R", "encode 7 3 8 4096 R", "encode 7 3 8 65536 R", "encode 10 4 16 104832 R", "encode 7 3 32 65536 R",
    "decode 2 1 8 1024 R 0", "decode 4 2 8 1024 R 0", "decode 7 3 8 4096 R 0", "decode 7 3 8 4096 R 0,1", "decode 7 3 8 4096 R 0,8,9", "decode 7 3 8 65536 R 0,1,2",
    "raid6 8 2 8 4096 R", "schedule 7 3 8 16384 R 0 2048", "unschedule 7 3 8 16384 R 0 2048", "unschedule 7 3 8 16384 R 0,1 2048", "unschedule 7 3 8 1048576 R 0,1 2048",
    "bits 10 4 4 106496 R 0 1024", "unbits 10 4 4 106496 R 0,1 1024", "multiply 1 1 8 64 R", "multiply 1 1 8 4096 R", "multiply 1 1 16 4096 R", "multiply 1 1 32 4096 R",
    "xor 1 1 8 64 R", "xor 1 1 8 4096 R")]
UPSTREAM += [("ec_setup", a) for a in (
    "parity 2 1 8 64 R", "parity 7 3 8 4096 R", "double 1 1 8 64 R", "double 1 1 8 4096 R", "vandermonde 7 3 8 64 R", "vandermonde 10 4 16 64 R", "cauchy 7 3 8 64 R",
    "invert 7 3 8 64 R", "smart 4 2 4 64 R", "smart 7 3 8 64 R", "dumb 4 2 4 64 R", "dumb 7 3 8 64 R", "cache 6 2 8 64 R")]


def upstream_jobs():
    jobs = []
    for isa, build in (("x86", "x86-sse"), ("a64", "a64-neon")):
        for program, args in UPSTREAM:
            nbytes = int(args.split()[4]) * int(args.split()[1])
            reps = 3 if program == "ec_setup" and args.split()[0] in ("vandermonde", "cauchy", "cache") else reps_for(nbytes, 2 << 20, 3, 1025)
            key = [isa, program, args, reps]

            def go(isa=isa, build=build, program=program, args=args, reps=reps, key=key):
                counts, outputs = [], []
                for b in (f"up-{build}", build):
                    v, out = diff_count(isa, "max", lambda r: [f"{REPO}/build/{b}/bin/{program}"] + args.replace("R", str(r)).split(), reps, 1)
                    counts.append(f"{v:.0f}")
                    outputs.append(out.split(", ")[0])
                if outputs[0] != outputs[1]:
                    raise RuntimeError(f"different results: {outputs}")
                return key + counts + [outputs[1]]
            jobs.append((go, key))
    return jobs


def main():
    what = sys.argv[1:] or ["all"]
    if "all" in what:
        what = ["region", "jerasure", "xisa", "rvvclass", "upstream"]
    for w in what:
        if w == "region":
            run_jobs(region_jobs(), "instructions_regions.csv", REGION_HDR)
        elif w == "jerasure":
            run_jobs(jerasure_jobs(), "instructions_jerasure.csv", JER_HDR)
        elif w == "xisa":
            jobs = xisa_jobs()
            run_jobs([j for j in jobs if len(j[1]) == len(REGION_HDR) - 2], "instructions_regions_other_isa.csv", REGION_HDR)
            run_jobs([j for j in jobs if len(j[1]) == len(JER_HDR) - 2], "instructions_jerasure_other_isa.csv", JER_HDR)
        elif w == "rvvclass":
            run_jobs(class_jobs(), "instruction_classes.csv", CLASS_HDR)
        elif w == "upstream":
            run_jobs(upstream_jobs(), "instructions_upstream.csv", UPSTREAM_HDR)
        else:
            sys.exit(f"unknown target {w}")


if __name__ == "__main__":
    main()
