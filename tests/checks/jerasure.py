# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Checks of jerasure: against upstream's version, its example programs, threads."""

import functools
import hashlib
import random
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from toolchain import BUILD, Run, Situation, quote, run

from .base import (
    CLANG,
    GCC,
    NO_VECTORS,
    OTHER_ARCHITECTURES,
    SCALAR_GCC,
    SSE,
    X86_SCALAR,
    Check,
    Job,
    RandomCases,
    Row,
    Verdict,
)


class JerasureUpstream(RandomCases):
    name = "jerasure-upstream"
    about = "every region function of jerasure against upstream's jerasure on scalar code"
    results = "jerasure_upstream.csv"
    program = "jerasure_check"
    arguments = "{seed} {cases}"
    cases_for_riscv = 120
    cases_for_others = 300
    complete_cases = 1500


# ---- example programs ----------------------------------------------------------------------------

EXAMPLES = """
    jerasure_01 3 15 8           jerasure_02 3 15 8           jerasure_03 4 8
    jerasure_04 4 8              jerasure_05 3 2 8 8 1        jerasure_05 7 3 16 64 2
    jerasure_05 4 2 32 64 3      jerasure_06 3 2 8 8 1        jerasure_06 7 3 8 32 2
    jerasure_07 7 3 8 1          jerasure_08 6 8 1            reed_sol_01 7 7 8 1
    reed_sol_01 6 4 16 2         reed_sol_01 6 4 32 3         reed_sol_02 6 4 8
    reed_sol_03 7 8 1            reed_sol_03 7 16 2           reed_sol_04 8 1
    reed_sol_04 16 2             reed_sol_04 32 3             cauchy_01 255 8
    cauchy_02 7 3 8 1            cauchy_03 7 3 8 1            cauchy_04 7 3 8 1
    liberation_01 7 7 1          reed_sol_test_gf 4 2 8 1 -   reed_sol_test_gf 7 3 8 2 -
    reed_sol_test_gf 10 4 16 3 -                 reed_sol_test_gf 6 3 32 4 -
    reed_sol_test_gf 8 3 8 5 -m SPLIT 8 4 -      reed_sol_test_gf 8 3 16 6 -m SPLIT 16 4 -
    reed_sol_test_gf 8 3 32 7 -m SPLIT 32 4 -    test_round_trip
    """


class JerasureExamples(Check):
    name = "jerasure-examples"
    about = "jerasure's example programs: the same output as with scalar code"
    results = "jerasure_examples.csv"
    header = "example,args,build,vlen,rc,stdout_sha256,identical_to_scalar,success_line"

    def __init__(self) -> None:
        self.references: dict[tuple[str, str], str] = {}  # hash of the output of scalar code

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        if quick:
            return []
        situations = [
            SCALAR_GCC,  # examined first
            *(Situation(GCC, vlen) for vlen in (128, 256, 512)),
            *(Situation(CLANG, vlen) for vlen in (256, 1024)),
        ]
        examples = [example.split() for example in re.split(r"\s{2,}", EXAMPLES.strip())]
        return [
            Job(s, program, tuple(arguments), merge=True)
            for program, *arguments in examples
            for s in situations
        ]

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        s = job.situation
        digest = hashlib.sha256(r.output_bytes()).hexdigest()[:16]
        example = (job.program, " ".join(map(str, job.arguments)))
        if s == SCALAR_GCC:
            self.references[example] = digest
            row = [*example, s.build, "-", r.status, digest, "reference", ""]
            return [row], "" if r.output else "no output"
        same = digest == self.references.get(example)
        success = sum("success" in line.lower() for line in r.output.splitlines())
        row = [*example, s.build, s.vlen, r.status, digest, "yes" if same else "NO", success]
        if example not in self.references:
            return [row], f"no run of {SCALAR_GCC.build} to compare with"
        return [row], "" if same else f"output differs from that of {SCALAR_GCC.build}"

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        compared = sum(row[6] != "reference" for row in rows)
        return f"{compared} outputs equal to those of {len(rows) - compared} scalar runs", []


# ---- round trips ---------------------------------------------------------------------------------


@dataclass
class FileRoundTrip(Job):
    """Encode a file with jerasure's encoder, delete fragments, restore it with the decoder."""

    erased: tuple[str, ...] = ()
    SIZE = 3_000_017  # an odd number, so that the last stripe is incomplete

    def needs(self) -> list[tuple[str, str]]:
        return [(self.situation.build, program) for program in ("encoder", "decoder")]

    def decoder(self) -> list[str]:
        return self.situation.command("decoder", "input.bin")

    def repeat(self) -> str:
        fragments = " ".join(f"Coding/input_{fragment}.bin" for fragment in self.erased)
        parts = [quote(self.command()), f"rm {fragments}", quote(self.decoder())]
        return f"{' && '.join(parts)}   (with a file input.bin)"

    @classmethod
    @functools.cache
    def content(cls) -> bytes:
        return random.Random(1).randbytes(cls.SIZE)

    def execute(self) -> Run:
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            (directory / "input.bin").write_bytes(self.content())
            r = run(self.command(), self.timeout, merge=True, directory=directory)
            if r.status:
                return r
            for fragment in self.erased:
                (directory / f"Coding/input_{fragment}.bin").unlink(missing_ok=True)
            second = run(self.decoder(), self.timeout, merge=True, directory=directory)
            restored = directory / "Coding/input_decoded.bin"
            same = restored.exists() and restored.read_bytes() == self.content()
        output = "restored" if same else f"not restored: {second.output}"
        return Run(second.command, second.status, output, "", r.seconds + second.seconds)


CODES_FOR_FILES = [  # technique, k, m, w, packet size
    ("reed_sol_van", 7, 3, 8, 0),
    ("reed_sol_van", 4, 2, 16, 0),
    ("reed_sol_van", 6, 3, 32, 0),
    ("reed_sol_r6_op", 6, 2, 8, 0),
    ("cauchy_orig", 7, 3, 8, 2048),
    ("cauchy_good", 7, 3, 8, 2048),
    ("cauchy_good", 4, 2, 8, 8),
    ("liberation", 7, 2, 7, 2048),
    ("blaum_roth", 6, 2, 6, 2048),
    ("liber8tion", 6, 2, 8, 2048),
]
BENCHMARKS = [  # of jerasure_bench, which verifies its result: technique, k, m, w, chunk, rounds
    ("reed_sol_van", 7, 3, 8, 65536, 2),
    ("reed_sol_van", 10, 4, 16, 65536, 2),
    ("reed_sol_van", 4, 2, 32, 65536, 2),
    ("reed_sol_r6_op", 4, 2, 8, 65536, 2),
    ("cauchy_good", 7, 3, 8, 65536, 2),
]


class EncoderDecoder(Check):
    name = "encoder-decoder"
    about = "encode, lose devices, decode: files with jerasure's programs, or --quick in memory"
    results = "encoder_decoder.csv"
    header = "build,vlen,technique,k,m,w,packetsize,erased,restored_sha256_matches"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        if quick:
            situations = [Situation(GCC, vlen) for vlen in (128, 256, 512)]
            return [Job(s, "jerasure_bench", ("count", *b)) for b in BENCHMARKS for s in situations]
        jobs: list[Job] = []
        for s in (SCALAR_GCC, Situation(GCC, 128), Situation(GCC, 256), Situation(CLANG, 512)):
            for technique, k, m, w, packet in CODES_FOR_FILES:
                arguments = ("input.bin", k, m, technique, w, packet, 65536)
                for erased in (tuple(f"k{i + 1}" for i in range(m)), ("k1", "m1")):
                    jobs.append(FileRoundTrip(s, "encoder", arguments, erased=erased))
        return jobs

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        first = [job.situation.build, job.situation.vlen or "-"]
        if isinstance(job, FileRoundTrip):
            _, k, m, technique, w, packet, _ = job.arguments
            code, erased = [technique, k, m, w, packet], " ".join(job.erased)
            restored = r.output == "restored"
        else:
            _, technique, k, m, w, *_ = job.arguments
            code, erased = [technique, k, m, w, "-"], f"first {m}"
            restored = "verify=OK" in r.output
        row = [*first, *code, erased, "yes" if restored else "NO"]
        return [row], "" if restored else f"exit status {r.status}: {r.last_line()}"

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        return f"{len(rows)} round trips", []


# ---- another version of libJerasure --------------------------------------------------------------


@dataclass
class SharedLibraries(Job):
    """A program of a build with shared libraries from these directories."""

    libraries: tuple[Path, ...] = ()

    def command(self) -> list[str]:
        program = self.situation.program(self.program)
        return self.situation.shared_command(self.libraries, program, *self.arguments)


class MixedVersions(Check):
    name = "mixed-versions"
    about = "upstream's libJerasure.so.2 with this libgf_complete.so.1"
    results = "mixed_versions.csv"
    header = "build,situation,libJerasure,technique,k,m,w,verified,coding_hash"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        jobs: list[Job] = []
        for s in (SSE, Situation(GCC, 256), NO_VECTORS):
            present = BUILD / s.build / "lib"
            versions = {"present": (present,), "upstream": (present / "upstream", present)}
            for benchmark in BENCHMARKS:
                command = ("jerasure_bench_shared", ("count", *benchmark))
                for label, libraries in versions.items():
                    jobs.append(SharedLibraries(s, *command, label, libraries=libraries))
        return jobs

    def examine(self, job: Job, r: Run) -> tuple[list[Row], str]:
        verified = re.search(r"verify=(\w+) coding_hash=(\w+)", r.output)
        if not verified:
            return [], f"exit status {r.status}: {r.last_line()}"
        first = [job.situation.build, job.situation, job.label]
        code = job.arguments[1:5]
        return [[*first, *code, *verified.groups()]], "" if verified[1] == "OK" else r.last_line()

    def conclude(self, rows: list[Row]) -> tuple[str, list[str]]:
        hashes = defaultdict(set)
        for _, _, _, *code, _, digest in rows:
            hashes[tuple(code)].add(digest)
        different = [f"{code}: coding regions differ" for code, h in hashes.items() if len(h) > 1]
        return f"{len(hashes)} codes, the same coding regions with both versions", different


# ---- threads -------------------------------------------------------------------------------------

PRESENT, UPSTREAM = "present", "upstream's jerasure"
THREAD_PROGRAMS = {PRESENT: "jerasure_threads", UPSTREAM: "jerasure_threads_upstream"}
THREADS_LIMIT = 300  # seconds; upstream's jerasure can hang
SANITIZER = "TSAN_OPTIONS=exitcode=66"
SSE_TSAN = Situation("x86-sse-tsan", environment=SANITIZER)
SCALAR_TSAN = Situation("x86-scalar-tsan", environment=SANITIZER)

# A race shows itself only now and then, so there are many processes: situation, threads, processes.
THREADS_COMPLETE = [
    (Situation(GCC, 256), 1, 3),
    (Situation(GCC, 256), 4, 60),
    (NO_VECTORS, 4, 60),
    (SSE, 1, 3),
    (SSE, 4, 300),
    (SSE_TSAN, 4, 10),
    (X86_SCALAR, 1, 3),
    (X86_SCALAR, 4, 300),
    (SCALAR_TSAN, 4, 10),
]
THREADS_QUICK = [
    *((s, 4, 6) for s in (Situation(GCC, 128), Situation(GCC, 256), NO_VECTORS)),
    *((s, 4, 5) for s in OTHER_ARCHITECTURES),
    (SSE_TSAN, 4, 2),
    (SCALAR_TSAN, 4, 1),
]


class Threads(Check):
    name = "threads"
    about = "four threads whose first calls coincide; upstream's jerasure has to fail this test"
    results = "threads.csv"
    header = "code,build,check,processes,failing"

    def jobs(self, quick: bool, cases: int | None) -> list[Job]:
        groups = [(PRESENT, *group) for group in (THREADS_QUICK if quick else THREADS_COMPLETE)]
        if not quick:
            groups = [(UPSTREAM, *group) for group in THREADS_COMPLETE] + groups
        return [
            Job(s, THREAD_PROGRAMS[code], (threads, 2), code, THREADS_LIMIT)
            for code, s, threads, processes in groups
            for _ in range(processes)
        ]

    @staticmethod
    def names(job: Job) -> tuple[str, str]:
        """The columns build and check."""
        s, threads = job.situation, job.arguments[0]
        check = f"{threads} thread{'s' if threads > 1 else ''}"
        if s.architecture == "riscv64":
            return s.build, f"{check}, {s}"
        if s.architecture == "aarch64":
            return s.build, check
        simd = "SSE" if "sse" in s.build else "scalar"
        return f"x86-64 {simd} {'ThreadSanitizer' if 'tsan' in s.build else 'native'}", check

    def judge(self, finished: Iterable[tuple[Job, Run]]) -> Verdict:
        """A row for each group of processes; those with upstream's jerasure are the control."""
        verdict = Verdict()
        processes: Counter[tuple[str, str, str]] = Counter()
        failing: Counter[tuple[str, str, str]] = Counter()
        for job, r in finished:
            group = (job.label, *self.names(job))
            passed = r.status == 0 and re.search(r"\b0 failed", r.last_line()) is not None
            processes[group] += 1
            failing[group] += not passed
            if job.label == PRESENT and not passed:
                problem = f"exit status {r.status}: {r.last_line()}"
                verdict.failures.append((job, r, problem))
        verdict.rows = [[*group, n, failing[group]] for group, n in processes.items()]
        controls = [group for group in processes if group[0] == UPSTREAM and "4 th" in group[2]]
        for group in controls:
            if not failing[group]:
                problem = f"{', '.join(group)}: no process fails, so the test sees nothing"
                verdict.failures.append((None, None, problem))
        if not processes:
            verdict.failures.append((None, None, "no results"))
        verdict.summary = f"{sum(n for g, n in processes.items() if g[0] == PRESENT)} processes"
        if controls:
            caught, total = (sum(c[group] for group in controls) for c in (failing, processes))
            verdict.summary += f"; with upstream's jerasure {caught} of {total} fail"
        return verdict
