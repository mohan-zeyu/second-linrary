#!/usr/bin/env python3
"""C9: OpenStack Swift's erasure-coding calls, made through the distribution's PyECLib.

Runs INSIDE the riscv64 Python of the distribution sysroot (see run_distro_swift.sh); uses only the standard
library and pyeclib. It does what Swift's ECStoragePolicy does with an object segment:

    driver = ECDriver(k=ec_ndata, m=ec_nparity, ec_type=ec_type)      # swift/common/storage_policy.py
    fragments = driver.encode(segment)                                # proxy, PUT
    segment = driver.decode(k_fragments)                              # proxy, GET
    fragment = driver.reconstruct(k_fragments, [missing_index])[0]    # object reconstructor

Modes
  info
      print the PyECLib / liberasurecode versions, the shared objects of the EC stack that are really mapped
      into this process (from /proc/self/maps, with the SHA-256 of each file) and gf-complete's dispatch flag.
  check [ec_type:k:m ...] [--sizes n,n,...] [--seed s]
      for every policy and object size: encode a deterministic pseudo-random object (SHAKE-256 stream), hash
      all k+m fragments, then for erasure patterns of 1..m fragments (all patterns of 1 and 2 erasures, about
      48 evenly spread patterns of each larger size, always including "the first m data fragments" and "all
      parities") decode from all survivors, decode from exactly k survivors, and reconstruct every missing
      fragment; everything is compared byte for byte with the original. One RESULT line per case, one SUMMARY.
  count enc|dec <ec_type> <k> <m> <bytes> <reps> [--seed s]
      instruction-count mode. Run it under QEMU's insn plugin with two values of reps and difference:
      (count(N) - count(1)) / (N - 1) is the cost of one driver.encode() (or one driver.decode() with the
      first min(m, k) data fragments missing), Python and liberasurecode overhead included.
  tests <dir> [--seed n] <module> [...]
      run PyECLib's own unittest modules (e.g. test.test_pyeclib_api) found under <dir>, which must hold
      nothing but the sdist's test/ package, so that pyeclib itself is imported from the distribution's
      dist-packages; print one TESTS line per module and, afterwards, the mapped EC stack as in `info`.
      The test files are not modified. They draw their inputs from the global `random` generator without
      seeding it; --seed seeds that generator before the tests are loaded, so that every situation gets the
      same inputs.
  rangeprobe
      decode with a byte range that ends at the last byte, and with one that ends one past it (what
      test_pyeclib_c.time_range_decode asks for when its inclusive randint() draws the object length).

Exit status 0 iff every comparison succeeded.
"""
import hashlib
import itertools
import math
import os
import sys

from pyeclib.ec_iface import ECDriver, LIBERASURECODE_VERSION

# Swift's documented example policy is 10+4; 4+2 and 8+4 are the other shapes used here.
DEFAULT_POLICIES = ['jerasure_rs_vand:10:4', 'jerasure_rs_vand:4:2', 'jerasure_rs_vand:8:4',
                    'jerasure_rs_cauchy:10:4', 'jerasure_rs_cauchy:4:2']
DEFAULT_SIZES = [1048576, 65543, 4096, 1]      # Swift's default segment size, an odd size, 4 KiB, one byte
STACK = ('libgf_complete', 'libJerasure', 'liberasurecode.so', 'pyeclib_c', 'libc.so')


def gen(nbytes, seed):
    """Deterministic pseudo-random object: the SHAKE-256 output stream of a fixed label."""
    return hashlib.shake_256(b'c9-distro-swift/%d' % seed).digest(nbytes)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def mapped_stack():
    """{name: path} of the EC-stack shared objects mapped into this process (first mapping of each)."""
    found = {}
    with open('/proc/self/maps') as f:
        for line in f:
            parts = line.split(None, 5)
            if len(parts) < 6 or not parts[5].startswith('/'):
                continue
            path = parts[5].strip()
            base = os.path.basename(path)
            for name in STACK:
                if base.startswith(name) and name not in found:
                    found[name] = path
    return found


def file_sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def dispatch(stack):
    """gf-complete's run-time decision, read from the library that is actually loaded.

    Returns (flag, vlen_bits): flag is 'n/a' for a library without the symbol (the distribution's), else
    '1' / '0' = gf_cpu_supports_riscv_rvv after gf_cpu_identify() ran. VLEN is only queried when the flag is
    set (gf_rvv_vlenb executes a V instruction)."""
    import ctypes
    path = stack.get('libgf_complete')
    if not path:
        return 'not-loaded', '-'
    lib = ctypes.CDLL(path)          # same path as the mapped object: dlopen returns the loaded instance
    try:
        flag = ctypes.c_int.in_dll(lib, 'gf_cpu_supports_riscv_rvv').value
    except ValueError:
        return 'n/a', '-'
    if not flag:
        return '0', '-'
    lib.gf_rvv_vlenb.restype = ctypes.c_ulong
    return '1', str(lib.gf_rvv_vlenb() * 8)


def parse_policy(spec):
    ec_type, k, m = spec.split(':')
    return ec_type, int(k), int(m)


def erasure_patterns(n, k, m):
    """All patterns of 1 and 2 missing fragments; for 3..m missing, every stride-th pattern in lexicographic
    order (about 48 per size) plus the two extreme ones: the first r data fragments, and the last r fragments
    (all parities when r == m)."""
    for r in range(1, m + 1):
        total = math.comb(n, r)
        stride = 1 if (r <= 2 or total <= 48) else total // 48
        seen = set()
        for i, c in enumerate(itertools.combinations(range(n), r)):
            if i % stride == 0:
                seen.add(c)
                yield c
        for c in (tuple(range(r)), tuple(range(n - r, n))):
            if c not in seen:
                seen.add(c)
                yield c


def check_case(ec_type, k, m, nbytes, seed):
    n = k + m
    drv = ECDriver(k=k, m=m, ec_type=ec_type)
    obj = gen(nbytes, seed)
    frags = drv.encode(obj)
    assert len(frags) == n, 'encode returned %d fragments' % len(frags)
    flen = len(frags[0])
    frag_hash = sha(b''.join(frags))
    # payload without liberasurecode's fragment header (the header carries library version numbers)
    hdr = flen - drv.get_metadata(frags[0], formatted=True)['size']
    payload_hash = sha(b''.join(f[hdr:] for f in frags))
    meta_bad = sum(1 for i, f in enumerate(frags) if drv.get_metadata(f, formatted=True)['index'] != i)
    patterns = decode_bad = recon_bad = max_r = 0
    for missing in erasure_patterns(n, k, m):
        patterns += 1
        max_r = max(max_r, len(missing))
        gone = set(missing)
        alive = [frags[i] for i in range(n) if i not in gone]
        # GET path: all survivors, then exactly k of them (what the proxy does: the LAST k survivors here, so
        # that parity fragments are used whenever possible)
        if drv.decode(alive) != obj:
            decode_bad += 1
        if drv.decode(alive[-k:]) != obj:
            decode_bad += 1
        # reconstructor path: rebuild every missing fragment from k survivors
        try:
            rebuilt = drv.reconstruct(alive[:k], list(missing))
            if len(rebuilt) != len(missing) or any(rebuilt[j] != frags[i] for j, i in enumerate(missing)):
                recon_bad += 1
        except Exception as e:                       # report, never hide
            recon_bad += 1
            print('EXC reconstruct %s %r: %s' % (ec_type, missing, e))
    row = (ec_type, k, m, nbytes, flen, hdr, frag_hash, payload_hash, patterns, max_r, decode_bad, recon_bad, meta_bad)
    print('RESULT ' + ','.join(str(x) for x in row))
    sys.stdout.flush()
    return row


def cmd_info():
    drv = ECDriver(k=10, m=4, ec_type='jerasure_rs_vand')
    drv.encode(gen(4096, 1))                 # forces dlopen(libJerasure.so.2) and gf_cpu_identify()
    from importlib import metadata
    stack = mapped_stack()
    print('PYTHON %s' % sys.version.split()[0])
    print('PYECLIB %s' % metadata.version('pyeclib'))
    print('LIBERASURECODE %s' % LIBERASURECODE_VERSION)
    for name in STACK:
        p = stack.get(name)
        print('LIB %s %s %s' % (name, p or '-', file_sha(p) if p else '-'))
    flag, vlen = dispatch(stack)
    print('DISPATCH gf_cpu_supports_riscv_rvv=%s vlen=%s GF_COMPLETE_DISABLE_RVV=%s' % (
        flag, vlen, 'set' if 'GF_COMPLETE_DISABLE_RVV' in os.environ else 'unset'))
    return 0


def cmd_check(argv):
    seed, sizes, policies = 7, DEFAULT_SIZES, []
    it = iter(argv)
    for a in it:
        if a == '--sizes':
            sizes = [int(x) for x in next(it).split(',')]
        elif a == '--seed':
            seed = int(next(it))
        else:
            policies.append(a)
    rows = [check_case(*parse_policy(p), nbytes, seed) for p in (policies or DEFAULT_POLICIES) for nbytes in sizes]
    # one digest over every fragment hash of the run, in order: the single value compared between situations
    all_hash = sha('\n'.join(r[6] for r in rows).encode())
    payload_all = sha('\n'.join(r[7] for r in rows).encode())
    bad = sum(r[10] + r[11] + r[12] for r in rows)
    stack = mapped_stack()
    flag, vlen = dispatch(stack)
    print('SUMMARY cases=%d patterns=%d max_erasures=%d decode_bad=%d recon_bad=%d meta_bad=%d bytes_encoded=%d '
          'fragments_sha256=%s payloads_sha256=%s rvv=%s vlen=%s libgf=%s' % (
              len(rows), sum(r[8] for r in rows), max(r[9] for r in rows), sum(r[10] for r in rows),
              sum(r[11] for r in rows), sum(r[12] for r in rows), sum(r[3] for r in rows), all_hash, payload_all,
              flag, vlen, stack.get('libgf_complete', '-')))
    return 0 if bad == 0 else 1


def cmd_count(argv):
    seed = 7
    if '--seed' in argv:
        i = argv.index('--seed')
        seed = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    op, ec_type, k, m, nbytes, reps = argv[0], argv[1], int(argv[2]), int(argv[3]), int(argv[4]), int(argv[5])
    drv = ECDriver(k=k, m=m, ec_type=ec_type)
    obj = gen(nbytes, seed)
    if op == 'enc':
        for _ in range(reps):
            frags = drv.encode(obj)
        ok = len(frags) == k + m
    elif op == 'dec':
        frags = drv.encode(obj)
        alive = frags[min(m, k):]            # the first min(m, k) data fragments are missing
        ok = True
        for _ in range(reps):
            ok = (drv.decode(alive) == obj) and ok
    else:
        raise SystemExit('count: op must be enc or dec')
    print('COUNT %s,%s,%d,%d,%d,%d,%s,%s' % (op, ec_type, k, m, nbytes, reps, sha(b''.join(frags)),
                                             'OK' if ok else 'BAD'))
    return 0 if ok else 1


def cmd_tests(argv):
    import random
    import unittest
    import pyeclib
    sys.path.insert(0, os.path.abspath(argv[0]))
    mods = argv[1:]
    if mods and mods[0] == '--seed':
        random.seed(int(mods[1]))
        print('TESTSEED %s' % mods[1])
        mods = mods[2:]
    all_ok = True
    for mod in mods:
        suite = unittest.defaultTestLoader.loadTestsFromName(mod)
        res = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
        bad = len(res.failures) + len(res.errors) + len(res.unexpectedSuccesses)
        skipped = len(res.skipped)
        print('TESTS module=%s ran=%d passed=%d failures=%d errors=%d skipped=%d result=%s' % (
            mod, res.testsRun, res.testsRun - bad - skipped - len(res.expectedFailures), len(res.failures),
            len(res.errors), skipped, 'OK' if res.wasSuccessful() else 'FAILED'))
        for kind, items in (('FAIL', res.failures), ('ERROR', res.errors), ('SKIP', res.skipped)):
            for test, why in items:
                print('TESTDETAIL %s %s %s' % (kind, test.id(), str(why).strip().splitlines()[-1] if str(why).strip() else ''))
        all_ok = all_ok and res.wasSuccessful()
        sys.stdout.flush()
    stack = mapped_stack()
    print('PYECLIB_FILE %s' % pyeclib.__file__)
    for name in STACK:
        p = stack.get(name)
        print('LIB %s %s %s' % (name, p or '-', file_sha(p) if p else '-'))
    flag, vlen = dispatch(stack)
    print('DISPATCH gf_cpu_supports_riscv_rvv=%s vlen=%s GF_COMPLETE_DISABLE_RVV=%s' % (
        flag, vlen, 'set' if 'GF_COMPLETE_DISABLE_RVV' in os.environ else 'unset'))
    return 0 if all_ok else 1


def cmd_rangeprobe():
    from pyeclib.ec_iface import ECDriverError
    drv = ECDriver(k=12, m=2, ec_type='jerasure_rs_vand')
    obj = gen(101000, 7)
    frags = drv.encode(obj)
    ok = True
    for name, end, want_error in (('last_byte', len(obj) - 1, False), ('one_past_last_byte', len(obj), True)):
        try:
            got = drv.decode(frags[2:], ranges=[(0, end)])
            res = 'returned %d bytes, equal to object: %s' % (len(got[0]), got[0] == obj)
            ok = ok and not want_error and got[0] == obj
        except ECDriverError as e:
            res = 'raised %s: %s' % (type(e).__name__, e)
            ok = ok and want_error
        print('RANGEPROBE object=%d range=(0,%d) %s -> %s' % (len(obj), end, name, res))
    stack = mapped_stack()
    print('RANGEPROBE libgf=%s rvv=%s' % (stack.get('libgf_complete', '-'), dispatch(stack)[0]))
    return 0 if ok else 1


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return 2
    if argv[0] == 'info':
        return cmd_info()
    if argv[0] == 'check':
        return cmd_check(argv[1:])
    if argv[0] == 'count':
        return cmd_count(argv[1:])
    if argv[0] == 'tests':
        return cmd_tests(argv[1:])
    if argv[0] == 'rangeprobe':
        return cmd_rangeprobe()
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
