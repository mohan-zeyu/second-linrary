#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""OpenStack Swift's erasure-coding calls, through PyECLib. Runs inside Ubuntu's Python for riscv64.

check_packages.py starts it in the emulator. It uses only the standard library and PyECLib, and does
what Swift's ECStoragePolicy does with a segment of an object:

    driver = ECDriver(k=ec_ndata, m=ec_nparity, ec_type=ec_type)
    fragments = driver.encode(segment)                                # proxy, PUT
    segment = driver.decode(k_fragments)                              # proxy, GET
    fragment = driver.reconstruct(k_fragments, [missing_index])[0]    # object reconstructor

  check   for every policy and size: encode, then for many patterns of lost fragments decode from
          all that are left and from exactly k, and rebuild every lost one
  count   repeat driver.encode() or driver.decode(), to count instructions
  tests   PyECLib's own unit tests from a directory that holds nothing but its test/ package
  range   decode a range of bytes that ends with the object, and one that ends one byte later

The last line of the output is a report in JSON. Exit status 1 if a comparison failed.
"""

import argparse
import ctypes
import hashlib
import itertools
import json
import math
import os
import random
import sys
import unittest

import pyeclib
from pyeclib.ec_iface import ECDriver, ECDriverError

POLICIES = [  # ec_type, k, m
    ("jerasure_rs_vand", 10, 4),
    ("jerasure_rs_vand", 4, 2),
    ("jerasure_rs_vand", 8, 4),
    ("jerasure_rs_cauchy", 10, 4),
    ("jerasure_rs_cauchy", 4, 2),
]
SIZES = [1048576, 65543, 4096, 1]  # Swift's segment, an odd size, a small one, one byte
PATTERNS_OF_EACH_SIZE = 48
STACK = ("libgf_complete", "libJerasure", "liberasurecode.so", "pyeclib_c", "libc.so")
SEED = 7


def make_object(nbytes: int) -> bytes:
    """The same pseudo-random bytes in every run; the digests in results/ depend on the label."""
    return hashlib.shake_256(b"c9-distro-swift/%d" % SEED).digest(nbytes)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_of_digests(digests: list[str]) -> str:
    return digest("\n".join(digests).encode())


# ---- which libraries are in use ------------------------------------------------------------------


def mapped_libraries() -> dict[str, str]:
    """The paths of the stack's libraries that are mapped into this process."""
    found: dict[str, str] = {}
    with open("/proc/self/maps") as f:
        for line in f:
            path = line.split(maxsplit=5)[5].strip() if line.count("/") else ""
            for name in STACK:
                if os.path.basename(path).startswith(name):
                    found.setdefault(name, path)
    return found


def dispatch(library: str) -> tuple[str, str]:
    """What gf-complete has decided: "1" for RVV or "0", and the vector length in bits.

    ("n/a", "-") for a library that has no RVV kernels.
    """
    loaded = ctypes.CDLL(library)  # the path is mapped already: this is the library in use
    try:
        flag = ctypes.c_int.in_dll(loaded, "gf_cpu_supports_riscv_rvv").value
    except ValueError:
        return "n/a", "-"
    if not flag:
        return "0", "-"
    loaded.gf_rvv_vlenb.restype = ctypes.c_ulong
    return "1", str(loaded.gf_rvv_vlenb() * 8)


def stack_report() -> dict:
    """The libraries with their SHA-256, and what gf-complete has decided."""
    libraries = {}
    for name, path in mapped_libraries().items():
        with open(path, "rb") as f:
            libraries[name] = [path, digest(f.read())]
    flag, vlen = dispatch(libraries["libgf_complete"][0])
    return {"libraries": libraries, "rvv_dispatch": flag, "vlen": vlen}


# ---- check ---------------------------------------------------------------------------------------


def loss_patterns(n: int, m: int):
    """Every loss of one and of two fragments, and about 48 of each larger number up to m.

    The first and the last fragments, the data and the parities, are always among them.
    """
    for lost in range(1, m + 1):
        choices = math.comb(n, lost)
        stride = 1 if lost <= 2 else max(1, choices // PATTERNS_OF_EACH_SIZE)
        patterns = dict.fromkeys(
            itertools.islice(itertools.combinations(range(n), lost), 0, None, stride)
        )
        patterns.update(dict.fromkeys([tuple(range(lost)), tuple(range(n - lost, n))]))
        yield from patterns


def rebuilds(driver: ECDriver, left: list[bytes], lost: tuple, fragments: list[bytes]) -> bool:
    try:
        return driver.reconstruct(left, list(lost)) == [fragments[i] for i in lost]
    except ECDriverError as e:
        print(f"reconstruct {lost}: {e}")
        return False


def check_case(ec_type: str, k: int, m: int, nbytes: int) -> dict:
    driver = ECDriver(k=k, m=m, ec_type=ec_type)
    data = make_object(nbytes)
    fragments = driver.encode(data)
    indices = [driver.get_metadata(f, formatted=True)["index"] for f in fragments]
    result = {
        "patterns": 0,
        "max_erasures": 0,
        "decode_bad": 0,
        "recon_bad": 0,
        "meta_bad": sum(i != index for i, index in enumerate(indices)),
    }
    for lost in loss_patterns(k + m, m):
        left = [f for i, f in enumerate(fragments) if i not in lost]
        # the last k: parities are used wherever that is possible
        result["decode_bad"] += (driver.decode(left) != data) + (driver.decode(left[-k:]) != data)
        result["recon_bad"] += not rebuilds(driver, left[:k], lost, fragments)
        result["patterns"] += 1
        result["max_erasures"] = max(result["max_erasures"], len(lost))
    print(ec_type, k, m, nbytes, result, flush=True)
    return {**result, "digest": digest(b"".join(fragments)), "bytes": nbytes}


def check(args: argparse.Namespace) -> dict:
    cases = [check_case(*policy, nbytes) for policy in POLICIES for nbytes in args.sizes]
    report = {
        name: sum(case[name] for case in cases)
        for name in ("patterns", "decode_bad", "recon_bad", "meta_bad")
    }
    return {
        **report,
        "ok": not (report["decode_bad"] or report["recon_bad"] or report["meta_bad"]),
        "cases": len(cases),
        "max_erasures": max(case["max_erasures"] for case in cases),
        "bytes_encoded": sum(case["bytes"] for case in cases),
        "digest": digest_of_digests([case["digest"] for case in cases]),
        **stack_report(),
    }


# ---- the other modes -----------------------------------------------------------------------------


def count(args: argparse.Namespace) -> dict:
    driver = ECDriver(k=args.k, m=args.m, ec_type=args.ec_type)
    data = make_object(args.bytes)
    ok = True
    if args.operation == "enc":
        for _ in range(args.repetitions):
            fragments = driver.encode(data)
        ok = len(fragments) == args.k + args.m
    else:
        left = driver.encode(data)[min(args.m, args.k) :]  # without the first data fragments
        for _ in range(args.repetitions):
            ok = driver.decode(left) == data and ok
    return {"ok": ok}


def tests(args: argparse.Namespace) -> dict:
    """The tests draw their inputs from `random`; a seed gives every run the same ones."""
    sys.path.insert(0, os.path.abspath(args.directory))
    if args.seed is not None:
        random.seed(args.seed)
    modules = []
    for name in args.modules:
        suite = unittest.defaultTestLoader.loadTestsFromName(name)
        r = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
        bad = len(r.failures) + len(r.errors) + len(r.unexpectedSuccesses)
        modules.append(
            {
                "module": name,
                "ran": r.testsRun,
                "passed": r.testsRun - bad - len(r.skipped) - len(r.expectedFailures),
                "failures": len(r.failures),
                "errors": len(r.errors),
                "skipped": len(r.skipped),
                "result": "OK" if r.wasSuccessful() else "FAILED",
            }
        )
    ok = all(module["result"] == "OK" for module in modules)
    return {"ok": ok, "modules": modules, "pyeclib": pyeclib.__file__, **stack_report()}


def byte_range(args: argparse.Namespace) -> dict:
    """What test_pyeclib_c.time_range_decode() asks for when its randint() draws the length."""
    data = make_object(args.bytes)
    driver = ECDriver(k=12, m=2, ec_type="jerasure_rs_vand")
    left = driver.encode(data)[2:]
    last_byte = driver.decode(left, ranges=[(0, len(data) - 1)])[0] == data
    try:
        driver.decode(left, ranges=[(0, len(data))])
        one_more = "no error"
    except ECDriverError as e:
        one_more = str(e)
    refused = one_more != "no error"
    return {"ok": last_byte and refused, "last byte": last_byte, "one more": one_more}


def finish(report: dict) -> int:
    print(json.dumps(report), flush=True)
    return 0 if report["ok"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    modes = parser.add_subparsers(required=True)
    mode = modes.add_parser("check")
    mode.add_argument("--sizes", type=int, nargs="+", default=SIZES)
    mode.set_defaults(function=check)
    mode = modes.add_parser("count")
    mode.add_argument("operation", choices=["enc", "dec"])
    mode.add_argument("ec_type")
    for name in ("k", "m", "bytes", "repetitions"):
        mode.add_argument(name, type=int)
    mode.set_defaults(function=count)
    mode = modes.add_parser("tests")
    mode.add_argument("directory")
    mode.add_argument("modules", nargs="+")
    mode.add_argument("--seed", type=int)
    mode.set_defaults(function=tests)
    mode = modes.add_parser("range")
    mode.add_argument("--bytes", type=int, default=101000)
    mode.set_defaults(function=byte_range)
    args = parser.parse_args()
    return finish(args.function(args))


if __name__ == "__main__":
    sys.exit(main())
