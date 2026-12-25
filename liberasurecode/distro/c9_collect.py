#!/usr/bin/env python3
"""C9: turn the per-situation outputs of run_distro_swift.sh / run_swift_layer.sh into the result CSVs.

    c9_collect.py pyeclib <sysroot> <logdir>    -> results/ubuntu_liberasurecode.csv, results/ubuntu_instructions.csv
    c9_collect.py swift   <sysroot> <logdir>    -> results/ubuntu_swift_layer.csv,  results/ubuntu_swift_layer_instructions.csv

Runs on the host. The situations come from $C9_SITS (liberasurecode/distro/common.sh). Nothing is computed
here except differences and ratios of the measured instruction counts; a situation is PASS only if its
process exited 0, the mapped libgf_complete is the expected file, every other library of the stack is the
distribution's file bit for bit, nothing failed to decode, the fragment hash equals the stock one, and
gf-complete's dispatch flag is what the CPU and the environment call for. Prints the text for the run log
on stdout; exit status 0 iff every situation is PASS.
"""
import csv
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RES = os.path.join(REPO, 'results')
MA = 'usr/lib/riscv64-linux-gnu/'
GF = MA + 'libgf_complete.so.1.0.0'
OTHERS = [('libJerasure', MA + 'libJerasure.so.2.0.0'), ('liberasurecode.so', MA + 'liberasurecode.so.1.6.3'),
          ('pyeclib_c', 'usr/lib/python3/dist-packages/pyeclib_c.abi3.so'), ('libc.so', MA + 'libc.so.6')]


def read_counts(logd, sits, out_csv, reps):
    """counts.raw lines: situation op ec_type k m bytes reps total_insns COUNT-line -> {key: insns per byte}"""
    raw = {}
    for line in open(os.path.join(logd, 'counts.raw')):
        f = line.split()
        key = (f[0], f[1], f[2], int(f[3]), int(f[4]), int(f[5]))
        raw.setdefault(key, {})[int(f[6])] = (int(f[7]) if f[7].isdigit() else None, f[-1].endswith(',OK'))
    order = [s[0] for s in sits]
    per_byte = {}
    lo, mid, hi = reps
    with open(out_csv, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['situation', 'op', 'ec_type', 'k', 'm', 'bytes'] + ['insns_reps%d' % r for r in reps] +
                   ['insns_per_call', 'insns_per_data_byte', 'halves_differ_insns_per_call',
                    'halves_differ_insns_per_data_byte', 'status'])
        for key in sorted(raw, key=lambda x: (order.index(x[0]), x[2], x[3], x[1])):
            c = [raw[key].get(r, (None, False)) for r in reps]
            if all(x[0] is not None and x[1] for x in c):
                c1, c2, c3 = (x[0] for x in c)
                per = (c3 - c1) / (hi - lo)                                   # cost of one call
                dev = abs((c3 - c2) / (hi - mid) - (c2 - c1) / (mid - lo))    # the two halves, compared
                per_byte[key] = per / key[5]
                w.writerow(list(key) + [c1, c2, c3, '%.1f' % per, '%.4f' % (per / key[5]), '%.1f' % dev,
                                        '%.5f' % (dev / key[5]), 'OK'])
            else:
                w.writerow(list(key) + [x[0] if x[0] is not None else '' for x in c] + ['', '', '', '', 'FAIL'])
    return per_byte


def parse_out(path):
    lines = open(path).read().splitlines() if os.path.exists(path) else []
    libs = {l.split()[1]: l.split()[2:4] for l in lines if l.startswith('LIB ')}
    kv = lambda prefix: next((dict(x.split('=', 1) for x in l.split()[1:]) for l in lines if l.startswith(prefix)), {})
    return lines, libs, kv


def main():
    mode, sysroot, logd = sys.argv[1:4]
    reps = [int(x) for x in os.environ['C9_REPS'].split()]
    sits = [l.split('|') for l in os.environ['C9_SITS'].split('\n') if l]
    pk = list(csv.DictReader(open(os.path.join(RES, 'ubuntu_packages.csv'))))
    deb_sha = {r['file']: r['sha256'] for r in pk if r['kind'] == 'file'}

    def rel(p):
        for base, tag in ((sysroot + '/', '<sysroot>/'), (REPO + '/', '')):
            if p.startswith(base):
                return tag + p[len(base):]
        return p

    if mode == 'pyeclib':
        counts = read_counts(logd, sits, os.path.join(RES, 'ubuntu_instructions.csv'), reps)
        measures = [('enc_vand_10_4', 'enc', 'jerasure_rs_vand', 10, 4), ('dec_vand_10_4', 'dec', 'jerasure_rs_vand', 10, 4),
                    ('enc_vand_4_2', 'enc', 'jerasure_rs_vand', 4, 2), ('enc_vand_8_4', 'enc', 'jerasure_rs_vand', 8, 4),
                    ('enc_cauchy_10_4', 'enc', 'jerasure_rs_cauchy', 10, 4), ('dec_cauchy_10_4', 'dec', 'jerasure_rs_cauchy', 10, 4)]
        ratio_of = ('enc_vand_10_4', 'dec_vand_10_4', 'enc_cauchy_10_4')
        out_csv, kinds, hash_key = os.path.join(RES, 'ubuntu_liberasurecode.csv'), ('info', 'check'), 'fragments_sha256'
    else:
        counts = read_counts(logd, sits, os.path.join(RES, 'ubuntu_swift_layer_instructions.csv'), reps)
        measures = [('put_vand_10_4', 'put', 'jerasure_rs_vand', 10, 4), ('get_vand_10_4', 'get', 'jerasure_rs_vand', 10, 4),
                    ('put_cauchy_10_4', 'put', 'jerasure_rs_cauchy', 10, 4), ('get_cauchy_10_4', 'get', 'jerasure_rs_cauchy', 10, 4)]
        ratio_of = ('put_vand_10_4', 'get_vand_10_4', 'put_cauchy_10_4')
        out_csv, kinds, hash_key = os.path.join(RES, 'ubuntu_swift_layer.csv'), ('check',), 'archives_sha256'
    nbytes = {(k[1], k[2], k[3], k[4]): k[5] for k in counts}

    rows = []
    for name, lib, cpu, d, env in sits:
        lines, libs, kv = parse_out(os.path.join(logd, name + '.check.txt'))
        s = kv('SUMMARY ')
        exit_ok = 'EXIT 0' in lines
        disp = {'gf_cpu_supports_riscv_rvv': s.get('rvv', '?'), 'vlen': s.get('vlen', '?')}
        if mode == 'pyeclib':
            ilines, libs, ikv = parse_out(os.path.join(logd, name + '.info.txt'))
            exit_ok = exit_ok and 'EXIT 0' in ilines
            disp = ikv('DISPATCH ')
        gf_path, gf_sha = libs.get('libgf_complete', ['-', '-'])
        if d == '-':
            loaded_ok = gf_path == os.path.join(sysroot, GF) and gf_sha == deb_sha.get(GF)
        else:
            loaded_ok = gf_path == os.path.join(d, 'libgf_complete.so.1') and gf_sha == deb_sha.get(rel(gf_path))
        others_ok = all(libs.get(n, ['', ''])[0] == os.path.join(sysroot, p) and libs[n][1] == deb_sha.get(p)
                        for n, p in OTHERS)
        want_rvv = 'n/a' if lib == 'ubuntu' else ('1' if cpu.isdigit() and env == '-' else '0')
        bad_keys = ('decode_bad', 'recon_bad', 'meta_bad') if mode == 'pyeclib' else ('get_bad', 'rebuild_bad')
        bad = sum(int(s.get(k, 1)) for k in bad_keys) if s else -1
        c = {m[0]: counts.get((name,) + m[1:] + (nbytes.get(m[1:]),)) for m in measures}
        row = {'situation': name, 'libgf_complete': lib, 'cpu': cpu, 'env': env,
               'libgf_loaded_from': rel(gf_path), 'libgf_sha256': gf_sha,
               'libgf_is_expected_file': 'yes' if loaded_ok else 'no',
               'rest_of_stack_is_ubuntu': 'yes' if others_ok else 'no',
               'rvv_dispatch': disp.get('gf_cpu_supports_riscv_rvv', '?'), 'vlen': disp.get('vlen', '?')}
        if mode == 'pyeclib':
            for k in ('cases', 'patterns', 'max_erasures', 'decode_bad', 'recon_bad', 'bytes_encoded'):
                row[k] = s.get(k, '')
        else:
            sw = next((l.split() for l in lines if l.startswith('SWIFT ')), ['', '', ''])
            row['swift_version'] = sw[1]
            row['swift_from_ubuntu_package'] = 'yes' if sw[2] == os.path.join(sysroot, 'usr/lib/python3/dist-packages/swift') else 'no'
            for k in ('policies', 'object_bytes', 'gets', 'get_bad', 'rebuilds', 'rebuild_bad'):
                row[k] = s.get(k, '')
            exit_ok = exit_ok and row['swift_from_ubuntu_package'] == 'yes'
        row[hash_key] = s.get(hash_key, '')
        row['_c'], row['_ok'] = c, (exit_ok and loaded_ok and others_ok and bad == 0
                                    and row['rvv_dispatch'] == want_rvv and all(v is not None for v in c.values()))
        rows.append(row)

    ref_hash = rows[0][hash_key]
    ref_ubuntu = rows[0]['_c']                                                    # ubuntu-nov
    ref_scalar = next((r['_c'] for r in rows if r['situation'] == 'rvv-nov'), {})  # our library, scalar paths
    for row in rows:
        c = row.pop('_c')
        same = bool(row[hash_key]) and row[hash_key] == ref_hash
        row['same_as_ubuntu'] = 'yes' if same else 'no'
        for k, v in c.items():
            row[k + '_insns_per_byte'] = '' if v is None else '%.4f' % v
        for k in ratio_of:
            row['fewer_than_ubuntu_' + k] = '' if not (c[k] and ref_ubuntu.get(k)) else '%.2f' % (ref_ubuntu[k] / c[k])
        k = ratio_of[0]
        row['fewer_than_own_scalar_' + k] = '' if not (c[k] and ref_scalar.get(k)) else '%.2f' % (ref_scalar[k] / c[k])
        row['status'] = 'PASS' if (row.pop('_ok') and same) else 'FAIL'
    with open(out_csv, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print('\n## per-situation outputs (%s)' % mode)
    for name, *_ in sits:
        for kind in kinds:
            print('# %s %s' % (name, kind))
            print(open(os.path.join(logd, '%s.%s.txt' % (name, kind))).read().replace(sysroot, '<sysroot>').replace(REPO + '/', ''), end='')
    print('\n## raw instruction counts: situation op ec_type k m bytes reps total_insns COUNT-line')
    print(open(os.path.join(logd, 'counts.raw')).read(), end='')
    w = max(len(r['situation']) for r in rows)
    for r in rows:
        print('%-*s  rvv=%-3s vlen=%-4s hash=%s.. same=%-3s %s  %s' % (
            w, r['situation'], r['rvv_dispatch'], r['vlen'], r[hash_key][:12], r['same_as_ubuntu'],
            ' '.join('%s=%s' % (m[0], r[m[0] + '_insns_per_byte']) for m in measures[:2]), r['status']), file=sys.stderr)
    return 0 if all(r['status'] == 'PASS' for r in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
