#!/usr/bin/env python3
"""Regenerate the C7 tables in docs/sections/c7-*.md from results/c7_*.csv.

    liberasurecode/gen_c7_tables.py            rewrite the blocks between <!-- BEGIN c7:NAME --> / <!-- END c7:NAME -->
    liberasurecode/gen_c7_tables.py --check    exit 1 if any block is out of date (nothing written)

Every number in those blocks comes from a results/ file written by tests/run_c7_liberasurecode.sh or
liberasurecode/abi_check.sh.
"""
import csv, collections, math, os, re, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
R = os.path.join(REPO, 'results')
DOCS = [os.path.join(REPO, 'docs', 'sections', f) for f in ('c7-correctness.md', 'c7-integration.md')]


def rows(name):
    p = os.path.join(R, name)
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


def run_label(r):
    cpu = r['cpu']
    where = {'native': 'x86-64 native', 'nov': 'rv64, no V'}.get(cpu, f'rv64 V, VLEN {cpu}')
    rvv = {'on': 'RVV', 'off': 'GF_COMPLETE_DISABLE_RVV=1'}.get(r['rvv'])
    if rvv is None:
        rvv = ('upstream scalar' if r['build'].startswith('up-') else
               'auto: no V → scalar' if 'rvv' in r['build'] else 'SSE' if r['build'] == 'x86-sse' else 'scalar build')
    return f"`{r['build']}` | {where} | {rvv}"


RUN_ORDER = ['rv-rvv-gcc', 'rv-rvv-clang', 'rv-scalar-gcc', 'rv-scalar-clang', 'up-rv-scalar-gcc', 'x86-sse', 'x86-scalar']
def run_key(r):
    cpu = {'native': 9999, 'nov': 0}.get(r['cpu'], None)
    cpu = int(r['cpu']) if cpu is None else cpu
    return (RUN_ORDER.index(r['build']) if r['build'] in RUN_ORDER else 99, {'on': 0, 'off': 1, '-': 2}[r['rvv']], cpu)


def patterns_and_bytes(k, m, nbytes, flen):
    """Same enumeration as lec_interop.c: all patterns of 1 and 2 erasures, <= ~48 spread patterns of each
    larger size up to m. Returns (patterns, bytes compared by decode + reconstruct)."""
    n = k + m
    pats = cmp = 0
    for r in range(1, min(m, n - k) + 1):
        total = math.comb(n, r)
        stride = 1 if (r <= 2 or total <= 48) else total // 48
        cnt = (total + stride - 1) // stride
        pats += cnt
        cmp += cnt * (nbytes + r * flen)
    return pats, cmp


def t_suite():
    s = rows('swift_liberasurecode_suite.csv')
    if not s: return '(no results/swift_liberasurecode_suite.csv yet)'
    runs = collections.OrderedDict()
    for r in sorted(s, key=run_key):
        runs.setdefault((r['build'], r['cpu'], r['rvv']), []).append(r)
    out = ['| build | CPU | dispatch | jerasure_rs_vand | jerasure_rs_cauchy | liberasurecode_rs_vand (control) | other backends pass / n.a. | threaded test | builtin tests | status |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for key, rs in runs.items():
        lec = {r['backend']: r for r in rs if r['program'] == 'liberasurecode_test'}
        def p(be): return lec[be]['pass'] if be in lec else '-'
        other = [r for b, r in lec.items() if b not in ('jerasure_rs_vand', 'jerasure_rs_cauchy', 'liberasurecode_rs_vand')]
        op = sum(int(r['pass']) for r in other); ona = sum(int(r['not_available']) for r in other)
        thr = [r for r in rs if r['program'] == 'liberasurecode_threaded_test']
        thr = f"{thr[0]['pass']} ok, {thr[0]['not_available']} skip" if thr else '-'
        bi = [r for r in rs if r['backend'] == '(builtin)']
        bi = f"{sum(r['status'] == 'PASS' for r in bi)}/{len(bi)}"
        st = 'PASS' if all(r['status'] == 'PASS' for r in rs) else 'FAIL'
        out.append(f"| {run_label(rs[0])} | {p('jerasure_rs_vand')} | {p('jerasure_rs_cauchy')} | {p('liberasurecode_rs_vand')} | {op} / {ona} | {thr} | {bi} | {st} |")
    jer = [r for r in s if r['backend'] in ('jerasure_rs_vand', 'jerasure_rs_cauchy')]
    out.append('')
    out.append(f"{len(runs)} runs; {sum(int(r['pass']) for r in jer)} jerasure-backend test cases passed, "
               f"{sum(r['status'] != 'PASS' for r in s)} failing rows. \"n.a.\" = backend library not built "
               f"(ISA-L, SHSS, libphazr): those cases return early with \"Backend library not available!\", as upstream's own CI does without them.")
    return '\n'.join(out)


def t_interop():
    i = rows('swift_interoperability.csv')
    if not i: return '(no results/swift_interoperability.csv yet)'
    g = collections.OrderedDict()
    bad_pat = 0; total_cmp = 0; total_frag = 0
    for r in i:
        k, m, nb, fl = int(r['k']), int(r['m']), int(r['bytes']), int(r['frag_len'] or 0)
        pats, cmp = patterns_and_bytes(k, m, nb, fl)
        if str(pats) != r['patterns']: bad_pat += 1
        total_cmp += cmp; total_frag += (k + m) * fl
        key = (r['backend'], r['k'], r['m'], r['w'])
        e = g.setdefault(key, {'rows': 0, 'runs': set(), 'sizes': set(), 'pat': 0, 'bad': 0, 'hash': collections.defaultdict(set)})
        e['rows'] += 1; e['runs'].add((r['build'], r['cpu'], r['rvv'])); e['sizes'].add(nb)
        e['pat'] += int(r['patterns'] or 0)
        e['bad'] += (r['status'] != 'PASS') + int(r['decode_bad'] or 0) + int(r['recon_bad'] or 0)
        e['hash'][nb].add(r['frag_hash'])
    out = ['| backend | k | m | w | runs | object sizes (bytes) | checks | erasure patterns | failures | distinct fragment hashes per size |',
           '|---|---|---|---|---|---|---|---|---|---|']
    for (be, k, m, w), e in g.items():
        dh = max(len(v) for v in e['hash'].values())
        out.append(f"| {be} | {k} | {m} | {w} | {len(e['runs'])} | {', '.join(str(x) for x in sorted(e['sizes'], reverse=True))} | {e['rows']} | {e['pat']} | {e['bad']} | {dh} |")
    out.append('')
    out.append(f"{len(i)} checks, {sum(int(r['patterns'] or 0) for r in i)} erasure patterns, "
               f"{sum(e['bad'] for e in g.values())} failures. Bytes compared: {total_cmp:,} by decode/reconstruct "
               f"plus {total_frag:,} fragment bytes hashed for the cross-run identity check "
               f"(pattern counts re-derived from lec_interop's enumeration: {len(i) - bad_pat}/{len(i)} rows agree).")
    return '\n'.join(out)


def t_xbuild():
    x = rows('swift_cross_builds.csv')
    if not x: return '(no results/swift_cross_builds.csv yet)'
    g = collections.OrderedDict()
    for r in x:
        e = g.setdefault((r['writer'], r['reader']), {'n': 0, 'ok': 0, 'pat': 0})
        e['n'] += 1; e['ok'] += r['status'] == 'PASS'; e['pat'] += int(r['patterns'] or 0)
    def lab(s):
        b, c, v = s.split(':')
        return run_label({'build': b, 'cpu': c, 'rvv': v}).replace(' | ', ', ')
    out = ['| fragments written by | decoded / reconstructed by | policies | pass | erasure patterns |', '|---|---|---|---|---|']
    for (w, rd), e in g.items():
        out.append(f"| {lab(w)} | {lab(rd)} | {e['n']} | {e['ok']}/{e['n']} | {e['pat']} |")
    return '\n'.join(out)


def t_counts():
    c = rows('swift_instructions.csv')
    if not c: return '(no results/swift_instructions.csv yet)'
    cols = [('up-rv-scalar-gcc', 'nov', '-', 'upstream scalar'), ('rv-rvv-gcc', '256', 'off', 'GCC, RVV disabled'),
            ('rv-rvv-gcc', '128', 'on', 'GCC V128'), ('rv-rvv-gcc', '256', 'on', 'GCC V256'), ('rv-rvv-gcc', '512', 'on', 'GCC V512'),
            ('rv-rvv-clang', '256', 'off', 'clang, RVV disabled'),
            ('rv-rvv-clang', '128', 'on', 'clang V128'), ('rv-rvv-clang', '256', 'on', 'clang V256'), ('rv-rvv-clang', '512', 'on', 'clang V512')]
    v = {}
    keys = []
    for r in c:
        k = (r['op'], r['backend'], r['k'], r['m'], r['w'])
        if k not in keys: keys.append(k)
        v[k + (r['build'], r['cpu'], r['rvv'])] = float(r['insns_per_data_byte'])
    out = ['| op | backend | k | m | w | ' + ' | '.join(x[3] for x in cols) + ' | upstream / GCC V256 |',
           '|' + '---|' * (6 + len(cols))]
    for k in keys:
        cells = [v.get(k + x[:3]) for x in cols]
        up, g256 = v.get(k + cols[0][:3]), v.get(k + cols[3][:3])
        ratio = f"{up / g256:.1f}×" if up and g256 else '-'
        out.append('| ' + ' | '.join(k) + ' | ' + ' | '.join('-' if x is None else f'{x:.3f}' for x in cells) + f' | {ratio} |')
    out.append('')
    out.append('Dynamic instructions per byte of object data for one `liberasurecode_encode` (enc) or one '
               '`liberasurecode_decode` with the first m data fragments missing (dec), 1 MiB object, '
               '(I(4 reps) − I(1 rep)) / 3 with QEMU\'s libinsn plugin. Includes all liberasurecode overhead '
               '(fragment headers, memcpy into fragments, checksums off). liberasurecode_rs_vand does not use gf-complete (control row). '
               'liberasurecode calls getenv() once per fragment (src/erasurecode_helpers.c:481, src/erasurecode_postprocessing.c:61), '
               'so its per-call overhead grows with the number of environment variables. These rows were taken in the driver\'s '
               'environment; results/swift_environment_size.txt has the same row (enc jerasure_rs_vand 10 4 16, GCC V256) at '
               + env_note() + '. The effect is liberasurecode\'s, the same for scalar and RVV builds, and below 1%.')
    return '\n'.join(out)


def env_note():
    p = os.path.join(R, 'swift_environment_size.txt')
    if not os.path.exists(p): return '(log missing)'
    t = open(p).read()
    drv = re.search(r'environment of swift_instructions.csv: ([0-9.]+)', t); mn = re.search(r'minimal environment: .*=([0-9.]+)', t)
    if not (drv and mn): return '(log unparsable)'
    d, m = float(drv.group(1)), float(mn.group(1))
    return f"{m:.4f} in a minimal environment versus {d:.4f} here ({(m - d) / d * 100:+.1f}%)"


def t_abi():
    a = rows('swift_abi.csv')
    if not a: return '(no results/swift_abi.csv yet)'
    out = ['| library | SONAME | exported symbols (RVV / upstream) | removed | added | status |', '|---|---|---|---|---|---|']
    for r in a:
        add = r['detail'].split('added: ')[-1]
        out.append(f"| {r['library']} | {r['soname_new']} | {r['symbols_new']} / {r['symbols_ref']} | {r['removed']} | "
                   f"{r['added']}{' (' + add + ')' if add != 'none' else ''} | {r['status']} |")
    return '\n'.join(out)


TABLES = {'suite': t_suite, 'interop': t_interop, 'xbuild': t_xbuild, 'counts': t_counts, 'abi': t_abi}


def main():
    check = '--check' in sys.argv
    stale = 0
    for p in DOCS:
        if not os.path.exists(p): continue
        s = open(p).read()
        def rep(mm):
            return f"<!-- BEGIN c7:{mm.group(1)} -->\n{TABLES[mm.group(1)]()}\n<!-- END c7:{mm.group(1)} -->"
        new = re.sub(r'<!-- BEGIN c7:(\w+) -->.*?<!-- END c7:\1 -->', rep, s, flags=re.S)
        if new != s:
            stale += 1
            if not check: open(p, 'w').write(new)
            print(('stale: ' if check else 'updated: ') + os.path.relpath(p, REPO))
    sys.exit(1 if (check and stale) else 0)


if __name__ == '__main__':
    main()
