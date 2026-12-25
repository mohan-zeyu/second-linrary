#!/usr/bin/env python3
"""Regenerate the tables of docs/sections/c9-distro-swift.md from results/c9_*.csv.

    liberasurecode/distro/gen_c9_tables.py            rewrite the blocks between <!-- BEGIN c9:NAME --> / <!-- END c9:NAME -->
    liberasurecode/distro/gen_c9_tables.py --check    exit 1 if any block is out of date (nothing written)

Every number in those blocks is read from a results/ file written by run_distro_swift.sh, run_swift_layer.sh
or run_pyeclib_tests.sh; nothing is computed here except sums of counts and the selection of rows.
"""
import csv
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
R = os.path.join(REPO, 'results')
DOC = os.path.join(REPO, 'docs', 'sections', 'c9-distro-swift.md')

LIBNAME = {'ubuntu': 'Ubuntu package', 'rvv-rv64gc': 'ours, `-O3`', 'rvv-debO1': 'ours, `-O1` (package level)',
           'rvv-zb': 'ours, C7 build (Zb* hooks)'}
CPU = {'nov': 'no V', 'nov-nozb': 'no V, no Zba/Zbb/Zbs'}
MAIN = ['libgf-complete1t64', 'libjerasure2', 'liberasurecode1', 'python3-pyeclib', 'python3-swift',
        'python3.13-minimal', 'libpython3.13-stdlib', 'libc6']


def rows(name):
    p = os.path.join(R, name)
    return list(csv.DictReader(open(p))) if os.path.exists(p) else []


def cpu(r):
    c = CPU.get(r['cpu'], 'V, VLEN %s' % r['cpu'])
    return c + (', `%s`' % r['env'] if r.get('env', '-') != '-' else '')


def disp(r):
    return {'n/a': 'no RVV code', '0': 'scalar', '1': 'RVV, VLEN %s' % r['vlen']}.get(r['rvv_dispatch'], '?')


def x(v):
    return (v + '×') if v else '-'


def t_packages():
    pk = rows('ubuntu_packages.csv')
    if not pk: return '(no results/ubuntu_packages.csv yet)'
    p = {r['package']: r for r in pk if r['kind'] == 'package'}
    out = ['| package | version | SHA256 of the .deb |', '|---|---|---|']
    for name in MAIN:
        if name in p:
            out.append('| %s | %s | `%s` |' % (name, p[name]['version'], p[name]['sha256']))
    out.append('')
    out.append('%d packages are unpacked in all (the rest: Python\'s and Swift\'s dependencies); every name, version '
               'and SHA256 is in `results/ubuntu_packages.csv`.' % len(p))
    return '\n'.join(out)


def t_files():
    pk = rows('ubuntu_packages.csv')
    if not pk: return '(no results/ubuntu_packages.csv yet)'
    out = ['| file | from | SHA256 |', '|---|---|---|']
    for r in pk:
        if r['kind'] == 'file':
            src = ('this repository, `%s`' % r['version']) if r['package'].startswith('(') else '%s %s' % (r['package'], r['version'])
            out.append('| `%s` | %s | `%s` |' % (r['file'], src, r['sha256']))
    return '\n'.join(out)


def t_abi():
    a = rows('ubuntu_abi.csv')
    if not a: return '(no results/ubuntu_abi.csv yet)'
    out = ['| our build | SONAME (ours / Ubuntu) | highest glibc symbol version (ours / Ubuntu) | exported symbols (ours / Ubuntu) | removed | added | symbols Ubuntu\'s libJerasure.so.2 imports / missing in ours | status |',
           '|---|---|---|---|---|---|---|---|']
    for r in a:
        out.append('| `%s` | %s / %s | %s / %s | %s / %s | %s | %s | %s / %s | %s |' % (
            r['new'], r['soname_new'], r['soname_ref'], r['max_glibc_new'], r['max_glibc_ref'], r['symbols_new'],
            r['symbols_ref'], r['removed'], r['added'], r['jerasure_imports'], r['jerasure_imports_missing'], r['status']))
    d = a[0]['detail']
    out.append('')
    out.append('Added symbols: ' + ', '.join('`%s`' % s for s in d.split('added: ')[1].split(';')[0].split()) + '. '
               'Imported by Ubuntu\'s `libJerasure.so.2`: ' + ', '.join('`%s`' % s for s in d.split('imports: ')[1].split()) + '.')
    return '\n'.join(out)


def t_results():
    s = rows('ubuntu_liberasurecode.csv')
    if not s: return '(no results/ubuntu_liberasurecode.csv yet)'
    out = ['| situation | CPU | `libgf_complete.so.1` | mapped from | rest of the stack is Ubuntu\'s | gf-complete dispatch | SHA-256 over all fragments | equal to stock | cases / erasure patterns | decode / reconstruct failures | status |',
           '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in s:
        out.append('| `%s` | %s | %s | `%s` | %s | %s | `%s…` | %s | %s / %s | %s / %s | %s |' % (
            r['situation'], cpu(r), LIBNAME.get(r['libgf_complete'], r['libgf_complete']), r['libgf_loaded_from'],
            r['rest_of_stack_is_ubuntu'], disp(r), r['fragments_sha256'][:16], r['same_as_ubuntu'], r['cases'],
            r['patterns'], r['decode_bad'], r['recon_bad'], r['status']))
    hashes = sorted(set(r['fragments_sha256'] for r in s))
    out.append('')
    out.append('%d situations, %d distinct fragment digest%s (`%s`); %s erasure patterns of up to %s missing fragments per '
               'situation, %s object bytes encoded per situation.' % (
                   len(s), len(hashes), '' if len(hashes) == 1 else 's', '`, `'.join(hashes), s[0]['patterns'],
                   s[0]['max_erasures'], s[0]['bytes_encoded']))
    return '\n'.join(out)


def t_counts():
    s = rows('ubuntu_liberasurecode.csv')
    if not s: return '(no results/ubuntu_liberasurecode.csv yet)'
    out = ['| situation | CPU | library | RS-Vand 10+4 encode | RS-Vand 10+4 decode | RS-Vand 4+2 encode | RS-Vand 8+4 encode | Cauchy 10+4 encode | Cauchy 10+4 decode | fewer than Ubuntu: Vand 10+4 enc / dec, Cauchy enc | fewer than our own scalar path: Vand 10+4 enc |',
           '|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|']
    f = lambda r, k: r[k + '_insns_per_byte'] or '-'
    for r in s:
        out.append('| `%s` | %s | %s | %s | %s | %s | %s | %s | %s | %s / %s / %s | %s |' % (
            r['situation'], cpu(r), LIBNAME.get(r['libgf_complete'], r['libgf_complete']), f(r, 'enc_vand_10_4'),
            f(r, 'dec_vand_10_4'), f(r, 'enc_vand_4_2'), f(r, 'enc_vand_8_4'), f(r, 'enc_cauchy_10_4'), f(r, 'dec_cauchy_10_4'),
            x(r['fewer_than_ubuntu_enc_vand_10_4']), x(r['fewer_than_ubuntu_dec_vand_10_4']),
            x(r['fewer_than_ubuntu_enc_cauchy_10_4']), x(r['fewer_than_own_scalar_enc_vand_10_4'])))
    c = rows('ubuntu_instructions.csv')
    if c:
        ok = [r for r in c if r['status'] == 'OK']
        dev = max((r['halves_differ_insns_per_data_byte'] for r in ok), key=float)
        reps = [k[len('insns_reps'):] for k in c[0] if k.startswith('insns_reps')]
        out.append('')
        out.append('%d measurements, each from runs with %s repetitions; %d failed. Repeatability: the cost per call '
                   'from the first half of the repetitions and from the second half differ by at most %s instructions '
                   'per data byte (`halves_differ_insns_per_data_byte` in `results/ubuntu_instructions.csv`).' % (
                       len(c), ', '.join(reps[:-1]) + ' and ' + reps[-1], len(c) - len(ok), dev))
    return '\n'.join(out)


def t_swift():
    s = rows('ubuntu_swift_layer.csv')
    if not s: return '(not run: no results/ubuntu_swift_layer.csv)'
    out = ['| situation | CPU | library | dispatch | Swift | SHA-256 over all fragment archives | equal to stock | GETs / failed | rebuilds / failed | PUT, RS-Vand 10+4 | GET, RS-Vand 10+4 | PUT, Cauchy 10+4 | GET, Cauchy 10+4 | fewer than Ubuntu: Vand PUT / GET | status |',
           '|---|---|---|---|---|---|---|---|---|---:|---:|---:|---:|---|---|']
    f = lambda r, k: r[k + '_insns_per_byte'] or '-'
    for r in s:
        out.append('| `%s` | %s | %s | %s | %s, from the package: %s | `%s…` | %s | %s / %s | %s / %s | %s | %s | %s | %s | %s / %s | %s |' % (
            r['situation'], cpu(r), LIBNAME.get(r['libgf_complete'], r['libgf_complete']), disp(r), r['swift_version'],
            r['swift_from_ubuntu_package'], r['archives_sha256'][:16], r['same_as_ubuntu'], r['gets'], r['get_bad'],
            r['rebuilds'], r['rebuild_bad'], f(r, 'put_vand_10_4'), f(r, 'get_vand_10_4'), f(r, 'put_cauchy_10_4'),
            f(r, 'get_cauchy_10_4'), x(r['fewer_than_ubuntu_put_vand_10_4']), x(r['fewer_than_ubuntu_get_vand_10_4']), r['status']))
    c = rows('ubuntu_swift_layer_instructions.csv')
    out.append('')
    ok = [r for r in c if r['status'] == 'OK']
    out.append('Object of %s bytes for the checks (%s policies); the counts use an object of %s bytes, in instructions '
               'per object byte for the whole PUT transform or GET decode. %d count measurements, %d failed; the two '
               'halves of the repetitions differ by at most %s instructions per byte.' % (
                   s[0]['object_bytes'], s[0]['policies'], c[0]['bytes'] if c else '?', len(c), len(c) - len(ok),
                   max((r['halves_differ_insns_per_data_byte'] for r in ok), key=float) if ok else '?'))
    return '\n'.join(out)


def t_tests():
    t = rows('ubuntu_pyeclib_tests.csv')
    if not t: return '(not run: no results/ubuntu_pyeclib_tests.csv)'
    out = ['| situation | CPU | library | dispatch | `random` seed | test module | ran | passed | failures | errors | skipped | result |',
           '|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|']
    for r in t:
        out.append('| `%s` | %s | %s | %s | %s | `%s` | %s | %s | %s | %s | %s | %s |' % (
            r['situation'], cpu(r), LIBNAME.get(r['libgf_complete'], r['libgf_complete']), disp(r),
            'unseeded (as upstream)' if r['seed'] == 'none' else r['seed'], r['module'], r['ran'],
            r['passed'], r['failures'], r['errors'], r['skipped'], r['result']))
    tot = lambda k: sum(int(r[k]) for r in t)
    out.append('')
    out.append('Totals over the %d module runs: %d tests run, %d passed, %d failures, %d errors, %d skipped. PyECLib '
               'imported from the Ubuntu package in every run: %s.' % (
                   len(t), tot('ran'), tot('passed'), tot('failures'), tot('errors'), tot('skipped'),
                   'yes' if all(r['pyeclib_from_ubuntu_package'] == 'yes' for r in t) else 'NO'))
    return '\n'.join(out)


def t_headline():
    s = {r['situation']: r for r in rows('ubuntu_liberasurecode.csv')}
    if not s: return '(no results/ubuntu_liberasurecode.csv yet)'
    u = s['ubuntu-nov']
    out = []
    out.append('* Stock Ubuntu stack, `jerasure_rs_vand` 10+4, one 1 MiB segment: **%s** instructions per data byte to '
               'encode, %s to decode with four data fragments missing.' % (u['enc_vand_10_4_insns_per_byte'], u['dec_vand_10_4_insns_per_byte']))
    for name in ('rvv-v128', 'rvv-v256', 'rvv-v512', 'rvv-v1024'):
        if name in s:
            r = s[name]
            out.append('* Same stack with only `libgf_complete.so.1` replaced, VLEN %s: **%s** to encode (%s fewer), %s to '
                       'decode (%s fewer); fragments identical: %s.' % (
                           r['vlen'], r['enc_vand_10_4_insns_per_byte'], x(r['fewer_than_ubuntu_enc_vand_10_4']),
                           r['dec_vand_10_4_insns_per_byte'], x(r['fewer_than_ubuntu_dec_vand_10_4']), r['same_as_ubuntu']))
    for name, what in (('rvv-nov', 'on a CPU without V'), ('rvv-v256-disabled', 'with `GF_COMPLETE_DISABLE_RVV=1`')):
        if name in s:
            r = s[name]
            out.append('* Replaced library %s: dispatch %s, %s to encode, fragments identical: %s, status %s.' % (
                what, disp(r), r['enc_vand_10_4_insns_per_byte'], r['same_as_ubuntu'], r['status']))
    if 'rvvO1-v256' in s and 'rvvO1-nov' in s:
        a, b = s['rvvO1-v256'], s['rvvO1-nov']
        out.append('* Replaced library compiled at the package\'s `-O1`: %s to encode at VLEN 256 (%s fewer than Ubuntu), '
                   '%s on a CPU without V (Ubuntu\'s own library: %s).' % (
                       a['enc_vand_10_4_insns_per_byte'], x(a['fewer_than_ubuntu_enc_vand_10_4']),
                       b['enc_vand_10_4_insns_per_byte'], u['enc_vand_10_4_insns_per_byte']))
    n_pass = sum(1 for r in s.values() if r['status'] == 'PASS')
    out.append('* %d of %d situations PASS.' % (n_pass, len(s)))
    return '\n'.join(out)


BLOCKS = {'packages': t_packages, 'files': t_files, 'abi': t_abi, 'results': t_results, 'counts': t_counts,
          'swift': t_swift, 'tests': t_tests, 'headline': t_headline}


def main():
    check = '--check' in sys.argv
    src = open(DOC).read()
    new = src
    for name, fn in BLOCKS.items():
        pat = re.compile(r'(<!-- BEGIN c9:%s -->\n).*?(<!-- END c9:%s -->)' % (name, name), re.S)
        if not pat.search(new):
            print('missing block c9:%s in %s' % (name, DOC), file=sys.stderr)
            return 1
        body = fn()
        new = pat.sub(lambda m: m.group(1) + body + '\n' + m.group(2), new)
    if check:
        if new != src:
            print('%s is out of date' % DOC, file=sys.stderr)
            return 1
        print('c9 tables up to date')
        return 0
    if new != src:
        open(DOC, 'w').write(new)
    print('wrote %s' % DOC)
    return 0


if __name__ == '__main__':
    sys.exit(main())
