#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Swift's own erasure-coding code, from Ubuntu's package python3-swift. Runs inside its Python.

check_packages.py starts it in the emulator. No service runs and no socket is opened: the three
parts of Swift that touch fragments are driven with data in memory, as their callers do it:

  PUT     swift.proxy.controllers.obj.chunk_transformer, as in ECObjectController._transfer_data:
          chunks of 64 KiB go in, a piece of the fragment archive of each storage node comes out
  GET     swift.proxy.controllers.obj.ECAppIter, as in ECObjectController._get_or_head_response:
          k fragment archives go in, as from k object servers, the object comes out
  rebuild swift.obj.reconstructor.ObjectReconstructor.make_rebuilt_fragment_iter:
          k fragment archives go in, that of the lost node comes out

  check   for some policies: PUT an object, GET it from several sets of k nodes, rebuild the
          archive of every node
  count   repeat PUT or GET, to count instructions

The last line of the output is a report in JSON. Exit status 1 if a comparison failed.
"""

import argparse
import io
import logging
import os
import sys
from collections.abc import Iterator
from importlib import metadata

import swift
from swift.common.storage_policy import ECStoragePolicy
from swift.common.swob import Request, Response
from swift.common.utils.logs import SwiftLogAdapter
from swift.obj.reconstructor import ObjectReconstructor
from swift.proxy.controllers.obj import ECAppIter, chunk_transformer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from guest_pyeclib import digest, digest_of_digests, finish, make_object, stack_report

SEGMENT = 1048576  # the default of ec_object_segment_size
CLIENT_CHUNK = 65536  # the default of client_chunk_size
POLICIES = [("jerasure_rs_vand", 10, 4), ("jerasure_rs_vand", 4, 2), ("jerasure_rs_cauchy", 10, 4)]
OBJECT = 2 * SEGMENT + SEGMENT // 2 + 3  # the last segment is short, and of an odd size

logging.getLogger("swift-check").addHandler(logging.StreamHandler(sys.stdout))
LOGGER = SwiftLogAdapter(logging.getLogger("swift-check"), "swift-check")


def make_policy(ec_type: str, k: int, m: int) -> ECStoragePolicy:
    name = f"{ec_type.replace('_', '-')}-{k}-{m}"
    return ECStoragePolicy(
        1, name, ec_type=ec_type, ec_ndata=k, ec_nparity=m, ec_segment_size=SEGMENT
    )


def put(policy: ECStoragePolicy, data: bytes) -> list[bytes]:
    """The fragment archive of every node."""
    archives = [[] for _ in range(policy.ec_n_unique_fragments)]
    transform = chunk_transformer(policy)
    transform.send(None)
    chunks = [data[at : at + CLIENT_CHUNK] for at in range(0, len(data), CLIENT_CHUNK)]
    for chunk in [*chunks, b""]:  # an empty chunk flushes the last segment
        pieces = transform.send(chunk)
        if pieces is not None:  # else there is not enough for a segment yet
            for i, archive in enumerate(archives):
                archive.append(pieces[i])
    return [b"".join(archive) for archive in archives]


def get(policy: ECStoragePolicy, archives: list[bytes], nodes: list[int], length: int) -> bytes:
    """The object, from the archives of k nodes."""
    size = len(archives[nodes[0]])

    def parts(archive: bytes) -> Iterator[dict]:
        """What ECFragGetter gives for a response with status 200: one part in pieces."""
        pieces = range(0, size, policy.fragment_size)
        yield {
            "start_byte": 0,
            "end_byte": size - 1,
            "entity_length": size,
            "headers": {"Content-Type": "application/octet-stream"},
            "part_iter": (archive[at : at + policy.fragment_size] for at in pieces),
        }

    sources = [parts(archives[i]) for i in nodes]
    body = ECAppIter("/a/c/o", policy, sources, [], size, length, LOGGER)
    request = Request.blank("/v1/a/c/o")
    body.kickoff(request, Response(request=request, conditional_response=True, app_iter=body))
    try:
        return b"".join(body)
    finally:
        body.close()


def node_sets(k: int, m: int) -> list[list[int]]:
    """Sets of k nodes that may answer a GET."""
    n = k + m
    sets = [
        range(k),  # the data
        range(min(m, k), n),  # without the first m data nodes
        [i for i in range(n) if not k - m <= i < k],  # without the last m of them
        [*range(1, n, 2), *range(0, n, 2)],  # every other node first
    ]
    for down in range(n):
        up = [i for i in range(n) if i != down]
        sets += [up, up[-k:]]
    return [list(nodes) for nodes in dict.fromkeys(tuple(s[:k]) for s in sets) if len(nodes) == k]


def check_policy(ec_type: str, k: int, m: int, reconstructor: ObjectReconstructor) -> dict:
    policy = make_policy(ec_type, k, m)
    data = make_object(OBJECT)
    archives = put(policy, data)
    sets = node_sets(k, m)
    get_bad = sum(get(policy, archives, nodes, len(data)) != data for nodes in sets)
    rebuilds = rebuild_bad = 0
    for lost in range(k + m):
        others = [i for i in range(k + m) if i != lost]
        for nodes in (others[:k], others[-k:]):
            responses = [io.BytesIO(archives[i]) for i in nodes]
            pieces = reconstructor.make_rebuilt_fragment_iter(responses, "/a/c/o", policy, lost)
            rebuilds += 1
            rebuild_bad += b"".join(pieces) != archives[lost]
    result = {"gets": len(sets), "get_bad": get_bad, "rebuilds": rebuilds}
    result["rebuild_bad"] = rebuild_bad
    print(ec_type, k, m, result, flush=True)
    return {**result, "digest": digest(b"".join(archives))}


def check(_: argparse.Namespace) -> dict:
    reconstructor = ObjectReconstructor({}, logger=LOGGER)
    results = [check_policy(*policy, reconstructor) for policy in POLICIES]
    numbers = ("gets", "get_bad", "rebuilds", "rebuild_bad")
    report = {name: sum(r[name] for r in results) for name in numbers}
    return {
        **report,
        "ok": not (report["get_bad"] or report["rebuild_bad"]),
        "policies": len(results),
        "object_bytes": OBJECT,
        "digest": digest_of_digests([r["digest"] for r in results]),
        "swift": os.path.dirname(swift.__file__),
        "swift_version": metadata.version("swift"),
        **stack_report(),
    }


def count(args: argparse.Namespace) -> dict:
    policy = make_policy(args.ec_type, args.k, args.m)
    data = make_object(args.bytes)
    ok = True
    if args.operation == "put":
        for _ in range(args.repetitions):
            put(policy, data)
    else:
        archives = put(policy, data)
        nodes = list(range(min(args.m, args.k), args.k + args.m))
        for _ in range(args.repetitions):
            ok = get(policy, archives, nodes, len(data)) == data and ok
    return {"ok": ok}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    modes = parser.add_subparsers(required=True)
    modes.add_parser("check").set_defaults(function=check)
    mode = modes.add_parser("count")
    mode.add_argument("operation", choices=["put", "get"])
    mode.add_argument("ec_type")
    for name in ("k", "m", "bytes", "repetitions"):
        mode.add_argument(name, type=int)
    mode.set_defaults(function=count)
    args = parser.parse_args()
    return finish(args.function(args))


if __name__ == "__main__":
    sys.exit(main())
