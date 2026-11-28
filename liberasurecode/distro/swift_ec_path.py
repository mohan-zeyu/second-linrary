#!/usr/bin/env python3
"""C9: the erasure-coding code of OpenStack Swift itself (Ubuntu's python3-swift), without a running cluster.

Runs INSIDE the riscv64 Python of the distribution sysroot. No proxy or object server is started and no
socket is opened: the three pieces of Swift that touch fragments are imported from the package and driven
with in-memory data, in the way their callers in Swift drive them:

  PUT    swift.proxy.controllers.obj.chunk_transformer(policy)      (ECObjectController._transfer_data)
         client chunks of 64 KiB go in, one fragment-archive piece per storage node comes out
  GET    swift.proxy.controllers.obj.ECAppIter                      (ECObjectController._get_or_head_response)
         k fragment archives (as the "document parts" iterators of k object-server responses) go in, the
         object body comes out; the fragments are fed and decoded on eventlet green threads, as in the proxy
  REPAIR swift.obj.reconstructor.ObjectReconstructor.make_rebuilt_fragment_iter
         k fragment archives go in (objects with .read(), like the reconstructor's backend responses), the
         missing node's fragment archive comes out

The policy is a swift.common.storage_policy.ECStoragePolicy, which creates the PyECLib driver the same way a
policy in swift.conf does.

Modes
  check [ec_type:k:m ...] [--size n] [--seed s]
      PUT an object of --size bytes (default 2.5 segments + 3 bytes), hash the k+m fragment archives, GET it
      back from several sets of k nodes (including "the first m data nodes are down"), rebuild every node's
      archive from k others; compare everything byte for byte. One RESULT line per policy, one SUMMARY.
  count put|get <ec_type> <k> <m> <bytes> <reps> [--seed s]
      instruction-count mode: reps x (whole PUT transform) or reps x (whole GET decode with the first
      min(m, k) data nodes down); difference two runs under QEMU's insn plugin.

Exit status 0 iff every comparison succeeded.
"""
import hashlib
import io
import logging
import os
import sys
import warnings

warnings.simplefilter('ignore', FutureWarning)      # PyECLib's "Jerasure support is deprecated" notice

from swift.common.storage_policy import ECStoragePolicy            # noqa: E402
from swift.common.swob import Request, Response                    # noqa: E402
from swift.common.utils.logs import SwiftLogAdapter                   # noqa: E402
from swift.proxy.controllers.obj import ECAppIter, chunk_transformer   # noqa: E402
from swift.obj.reconstructor import ObjectReconstructor            # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pyeclib_dropin as base                                      # noqa: E402

SEGMENT = 1048576                 # ec_object_segment_size default, and the value in Swift's documented example
CLIENT_CHUNK = 65536              # proxy-server.conf client_chunk_size default
DEFAULT_POLICIES = ['jerasure_rs_vand:10:4', 'jerasure_rs_vand:4:2', 'jerasure_rs_cauchy:10:4']
_pylog = logging.getLogger('c9')
_pylog.addHandler(logging.StreamHandler(sys.stdout))      # anything Swift logs (errors) lands in our output
LOG = SwiftLogAdapter(_pylog, 'c9')                       # Swift's logger interface, without syslog


def make_policy(ec_type, k, m):
    return ECStoragePolicy(1, 'c9-%s-%d-%d' % (ec_type.replace('_', '-'), k, m), ec_type=ec_type, ec_ndata=k, ec_nparity=m,
                           ec_segment_size=SEGMENT)


def put(policy, obj):
    """The loop of ECObjectController._transfer_data: returns the fragment archive of every node."""
    n = policy.ec_n_unique_fragments
    archives = [[] for _ in range(n)]
    transform = chunk_transformer(policy)
    transform.send(None)

    def send_chunk(chunk):
        backend_chunks = transform.send(chunk)
        if backend_chunks is None:              # not enough data for a segment yet
            return
        for i in range(n):
            archives[i].append(backend_chunks[i])

    for off in range(0, len(obj), CLIENT_CHUNK):
        send_chunk(obj[off:off + CLIENT_CHUNK])
    send_chunk(b'')                              # flush the last, short segment
    return [b''.join(a) for a in archives]


def get(policy, archives, nodes, obj_length):
    """ECAppIter over the fragment archives of the k given nodes; returns the object body."""
    fa_length = len(archives[nodes[0]])
    fsize = policy.fragment_size

    def parts_iter(fa):
        # what ECFragGetter.response_parts_iter yields for a 200 response: one part, fragment-sized pieces
        yield {'start_byte': 0, 'end_byte': fa_length - 1, 'entity_length': fa_length,
               'headers': {'Content-Type': 'application/octet-stream'},
               'part_iter': (fa[o:o + fsize] for o in range(0, fa_length, fsize))}

    req = Request.blank('/v1/a/c/o')
    app_iter = ECAppIter('/a/c/o', policy, [parts_iter(archives[i]) for i in nodes], [], fa_length, obj_length, LOG)
    resp = Response(request=req, conditional_response=True, app_iter=app_iter)
    app_iter.kickoff(req, resp)
    try:
        return b''.join(app_iter)
    finally:
        app_iter.close()


def rebuild(reconstructor, policy, archives, nodes, missing):
    responses = [io.BytesIO(archives[i]) for i in nodes]
    return b''.join(reconstructor.make_rebuilt_fragment_iter(responses, '/a/c/o', policy, missing))


def node_sets(k, m):
    """Sets of k nodes a GET may end up with: the k data nodes; the first m data nodes down; the last m data
    nodes down; every other node down from the start; and, for each single node, that node down."""
    n = k + m
    seen, out = set(), []

    def add(nodes):
        nodes = tuple(nodes[:k])
        if len(nodes) == k and nodes not in seen:
            seen.add(nodes)
            out.append(nodes)
    add(list(range(k)))
    add(list(range(min(m, k), n)))
    add([i for i in range(n) if not (k - m <= i < k)])
    add([i for i in range(n) if i % 2] + [i for i in range(n) if not i % 2])
    for down in range(n):
        add([i for i in range(n) if i != down])
        add([i for i in reversed(range(n)) if i != down][::-1][-k:])
    return out


def check_policy(spec, size, seed, reconstructor):
    ec_type, k, m = base.parse_policy(spec)
    n = k + m
    policy = make_policy(ec_type, k, m)
    obj = base.gen(size, seed)
    archives = put(policy, obj)
    assert len(archives) == n and len(set(map(len, archives))) == 1
    fa_hash = base.sha(b''.join(archives))
    gets = get_bad = rebuilds = rebuild_bad = 0
    for nodes in node_sets(k, m):
        gets += 1
        if get(policy, archives, list(nodes), len(obj)) != obj:
            get_bad += 1
    for missing in range(n):
        # the reconstructor asks the other nodes; it uses the first k responses it gets: once the
        # lowest-numbered and once the highest-numbered survivors
        others = [i for i in range(n) if i != missing]
        for nodes in (others[:k], others[-k:]):
            rebuilds += 1
            if rebuild(reconstructor, policy, archives, nodes, missing) != archives[missing]:
                rebuild_bad += 1
    row = (ec_type, k, m, size, -(-size // SEGMENT), len(archives[0]), fa_hash, gets, get_bad, rebuilds, rebuild_bad)
    print('RESULT ' + ','.join(str(x) for x in row))
    sys.stdout.flush()
    return row


def cmd_check(argv):
    seed, size, policies = 7, 2 * SEGMENT + SEGMENT // 2 + 3, []
    it = iter(argv)
    for a in it:
        if a == '--size':
            size = int(next(it))
        elif a == '--seed':
            seed = int(next(it))
        else:
            policies.append(a)
    reconstructor = ObjectReconstructor({}, logger=LOG)
    rows = [check_policy(p, size, seed, reconstructor) for p in (policies or DEFAULT_POLICIES)]
    from importlib import metadata
    stack = base.mapped_stack()
    flag, vlen = base.dispatch(stack)
    import swift
    print('SWIFT %s %s' % (metadata.version('swift'), os.path.dirname(swift.__file__)))
    for name in base.STACK:
        p = stack.get(name)
        print('LIB %s %s %s' % (name, p or '-', base.file_sha(p) if p else '-'))
    print('SUMMARY policies=%d object_bytes=%d gets=%d get_bad=%d rebuilds=%d rebuild_bad=%d '
          'archives_sha256=%s rvv=%s vlen=%s libgf=%s' % (
              len(rows), size, sum(r[7] for r in rows), sum(r[8] for r in rows), sum(r[9] for r in rows),
              sum(r[10] for r in rows), base.sha('\n'.join(r[6] for r in rows).encode()), flag, vlen,
              stack.get('libgf_complete', '-')))
    return 0 if sum(r[8] + r[10] for r in rows) == 0 else 1


def cmd_count(argv):
    seed = 7
    if '--seed' in argv:
        i = argv.index('--seed')
        seed = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    op, ec_type, k, m, nbytes, reps = argv[0], argv[1], int(argv[2]), int(argv[3]), int(argv[4]), int(argv[5])
    policy = make_policy(ec_type, k, m)
    obj = base.gen(nbytes, seed)
    ok = True
    if op == 'put':
        for _ in range(reps):
            archives = put(policy, obj)
    elif op == 'get':
        archives = put(policy, obj)
        nodes = list(range(min(m, k), k + m))
        for _ in range(reps):
            ok = (get(policy, archives, nodes, nbytes) == obj) and ok
    else:
        raise SystemExit('count: op must be put or get')
    print('COUNT %s,%s,%d,%d,%d,%d,%s,%s' % (op, ec_type, k, m, nbytes, reps, base.sha(b''.join(archives)),
                                             'OK' if ok else 'BAD'))
    return 0 if ok else 1


def main(argv):
    if argv and argv[0] == 'check':
        return cmd_check(argv[1:])
    if argv and argv[0] == 'count':
        return cmd_count(argv[1:])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
