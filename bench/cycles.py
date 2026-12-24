#!/usr/bin/env python3
"""Estimated cycles of the calls Ceph and liberasurecode make: scalar code, second round, this version, ISA-L.

    scripts/build.sh rv-scalar-gcc r2-rv-rvv-gcc rv-rvv-gcc rv-rvv-clang && plugins/build.sh && bench/run_isal_compare.sh build
    python3 bench/cycles.py            -> results/cycles.csv     (JOBS=3 processes; about 25 minutes)
    python3 bench/cycles.py --show     prints results/cycles.csv as a table of ratios
    ONLY=raid6 python3 bench/cycles.py  measures only the operations with that name and keeps the other rows
    CODES="now;now, clang" python3 bench/cycles.py  the same for versions of the code

An instruction count cannot tell vle8.v from vlseg4e8.v, nor a loop that reads a region once from one that reads it four times.
plugins/rvvcost.c charges each vector instruction its measured throughput cost on four cores and simulates their caches; bench/ec_shapes.c
makes the calls.  Numbers are per call: the difference of two runs with different numbers of repetitions.
"""
import concurrent.futures as cf
import csv
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(REPO, "plugins"), os.path.join(REPO, "bench")]
import clay_calls  # noqa: E402
import rvvcost  # noqa: E402

OUT = os.path.join(REPO, "results", "cycles.csv")
BUILDS = {"scalar": "rv-scalar-gcc", "round 2": "r2-rv-rvv-gcc", "now": "rv-rvv-gcc", "now, clang": "rv-rvv-clang"}
MIB = 1 << 20
SWIFT = (MIB + 9) // 10                        # Swift's 1 MiB segment over 10 data fragments, 2-byte words
SWIFT4 = -(-MIB // (10 * 4 * 1024)) * 4096     # the same for w = 4 and 1024-byte packets
#        operation, k, m, w, bytes, devices, packet, offset
SHAPES = [("encode", k, m, 8, 4096, "-", 0, 0) for k, m in ((2, 2), (4, 2), (7, 3), (8, 3), (8, 4), (10, 4))]
SHAPES += [("encode", 7, 3, 8, n, "-", 0, 0) for n in (128, 512, 65536, MIB)]
SHAPES += [("encode", 10, 4, 8, n, "-", 0, 0) for n in (65536, MIB)]
SHAPES += [("decode", 7, 3, 8, 4096, d, 0, 0) for d in ("0", "0,1", "0,1,2", "0,8", "0,8,9", "7,8")] + [("decode", 10, 4, 8, 4096, "0,1,2,3", 0, 0)]
SHAPES += [("repair", 7, 3, 8, 4096, "0,8,9", 0, 0), ("repair", 10, 4, 8, 4096, "0,11,12,13", 0, 0), ("repair", 7, 3, 8, 4096, "9,0,1", 0, 0),
           ("repair", 10, 4, 16, SWIFT, "2,11,12,13", 0, 80)]
SHAPES += [("delta", 7, 3, 8, 4096, "3", 0, 0), ("delta", 7, 3, 8, 65536, "3", 0, 0)]
SHAPES += [("raid6", k, 2, w, 4096, "-", 0, 0) for k, w in ((4, 8), (6, 8), (8, 8), (8, 16), (8, 32))] + [("raid6", 8, 2, 8, 65536, "-", 0, 0)]
SHAPES += [("schedule", 7, 3, 8, 16384, "-", 2048, 0), ("schedule", 7, 3, 8, MIB, "-", 2048, 0),
           ("unschedule", 7, 3, 8, 16384, "0", 2048, 0), ("unschedule", 7, 3, 8, 16384, "0,1", 2048, 0), ("unschedule", 7, 3, 8, MIB, "0,1", 2048, 0)]
SHAPES += [("encode", 4, 2, 16, 4096, "-", 0, 0), ("encode", 10, 4, 16, 4096, "-", 0, 0), ("encode", 10, 4, 16, SWIFT, "-", 0, 80),
           ("reconstruct", 10, 4, 16, SWIFT, "2", 0, 80), ("decode", 10, 4, 16, SWIFT, "0,1", 0, 80)]
SHAPES += [("bits", 10, 4, 4, SWIFT4, "-", 1024, 80), ("unbits", 10, 4, 4, 4096, "0,1", 1024, 80), ("unbits", 10, 4, 4, SWIFT4, "0,1", 1024, 80)]
SHAPES += [("encode", 7, 3, 32, 4096, "-", 0, 0), ("encode", 7, 3, 32, 65536, "-", 0, 0)]
SHAPES += [("decode", 20, 4, 8, 1400, "3,7", 0, 0)]                                    # a video frame in network packets
SHAPES += [("decode", k, m, 8, n, "0", 0, 0) for k, m in ((2, 1), (4, 2), (7, 3)) for n in (64, 256, 1024)]     # is the set-up in proportion?
SHAPES += [("decode", 2, 1, 8, 256, "2", 0, 0), ("encode", 2, 1, 8, 128, "-", 0, 0), ("encode", 2, 2, 8, 512, "-", 0, 0), ("encode", 2, 2, 16, 4096, "-", 0, 0)]
SHAPES += [("decode", 2, 2, 8, 512, "3", 0, 0)] + [("clay", k, m, 8, n, d, 0, 0) for k, m, d, n in clay_calls.shapes()]
SHAPES += [("local", 12, 4, w, n, "-", 0, 0) for w, n in ((8, 4096), (16, 65536))] + [("unlocal", 12, 4, w, n, "0,3", 0, 0) for w, n in ((8, 4096), (16, 65536))]
SHAPES += [("multiply", 2, 1, 8, n, "-", 0, 0) for n in (16, 160)]
SHAPES += [("multiply", 2, 1, w, n, "-", 0, 0) for w in (8, 16, 32) for n in (4096, 65536)] + [("xor", 2, 1, 8, n, "-", 0, 0) for n in (4096, 65536)]

HEADER = ["operation", "k", "m", "w", "bytes", "devices", "packet", "offset", "code", "core", "vlen", "cycles", "cycles_overlapped",
          "vload", "vstore", "varith", "scalar_memory", "scalar_other", "instructions", "l1_misses", "l2_misses", "dram_bytes"]


def measure(shape, code, core):
    op, k, m, w, n, devices, packet, offset = shape
    if code == "isa-l":
        def argv(r):
            return [f"{REPO}/build/isal-bench/isal_bench", k, m, n, r]
    else:
        def argv(r):
            return [f"{REPO}/build/{BUILDS[code]}/bin/ec_shapes", op, k, m, w, n, r, "0" if devices == "-" else devices, packet or 2048, offset]
    more = max(1 if code == "scalar" else 2, min(1000, (2 * MIB if code != "scalar" else MIB // 2) // (k * n)))
    r = rvvcost.per_call(core, argv, 1, 1 + more)
    if code != "isa-l" and ": ok" not in r["output"]:
        raise RuntimeError(r["output"])
    if r["warnings"]:
        print("warning:", shape, code, core, r["warnings"], file=sys.stderr)
    c = [r["cycles.serial"], r["cycles.overlapped"], r["cycles.vload"], r["cycles.vstore"], r["cycles.varith"],
         r["cycles.smem"], r["cycles.salu"] + r["cycles.vset"], r["insns.total"], r["mem.l1miss"], r["mem.l2miss"], r["mem.dram"]]
    return [*map(str, shape), code, core, str(rvvcost.CORES[core][1])] + [f"{x:.0f}" for x in c]


def show():
    rows = {(tuple(r[:8]), r[8], r[9]): r for r in csv.reader(open(OUT)) if r[0] != HEADER[0]}
    print("per shape and core: cycles per byte of data now; second round / now, one instruction after the other | overlapped; "
          "scalar / now; clang / GCC; ISA-L / now")
    for shape in dict.fromkeys(k[0] for k in rows):
        k, n = int(shape[1]), int(shape[4])
        print(f"{shape[0]:11s} {shape[1]}+{shape[2]:2s} w={shape[3]:2s} {n:7d} {shape[5]:12s}", end="")
        for core in rvvcost.CORES:
            g = {c: rows.get((shape, c, core)) for c in [*BUILDS, "isa-l"]}
            now = g["now"]
            if not now:
                continue

            def q(c, i):
                return float(g[c][i]) / float(now[i]) if g[c] else float("nan")
            print(f" | {core} {float(now[11]) / (k * n):6.3f} {q('round 2', 11):5.2f}|{q('round 2', 12):4.2f}"
                  f" s{q('scalar', 11):5.1f} c{q('now, clang', 11):4.2f}" + (f" I{q('isa-l', 11):4.2f}" if g["isa-l"] else ""), end="")
        print()


def main():
    if "--show" in sys.argv:
        return show()
    only, codes = os.environ.get("ONLY"), os.environ.get("CODES")
    every = [(s, c, core) for s in SHAPES for core in rvvcost.CORES for c in [*BUILDS, "isa-l"] if c != "isa-l" or (s[0], s[3]) == ("encode", 8)]
    jobs = [j for j in every if (not only or j[0][0] == only) and (not codes or j[1] in codes.split(";"))]
    order = {(tuple(map(str, s)), c, core): i for i, (s, c, core) in enumerate(every)}
    rows, failed = [], 0
    if (only or codes) and os.path.exists(OUT):
        keep = set(order) - {(tuple(map(str, s)), c, core) for s, c, core in jobs}
        rows = [r for r in csv.reader(open(OUT)) if (tuple(r[:8]), r[8], r[9]) in keep]
    with cf.ThreadPoolExecutor(int(os.environ.get("JOBS", "3"))) as ex:
        futures = {ex.submit(measure, *j): j for j in jobs}
        for i, f in enumerate(cf.as_completed(futures), 1):
            try:
                rows.append(f.result())
            except Exception as e:  # noqa: BLE001  keep going, report at the end
                failed += 1
                print("FAILED", futures[f], e, file=sys.stderr)
            if i % 50 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)}", file=sys.stderr, flush=True)
    rows.sort(key=lambda r: order.get((tuple(r[:8]), r[8], r[9]), 1 << 30))
    with open(OUT, "w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows([HEADER] + rows)
    print(f"wrote {OUT}: {len(rows)} rows, {failed} failed")
    sys.exit(failed != 0)


if __name__ == "__main__":
    main()
