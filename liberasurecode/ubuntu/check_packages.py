#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Swift's erasure coding from Ubuntu's riscv64 packages, with one library replaced.

The packages that fetch_sysroot.sh has unpacked run in QEMU as they are, and then with
LD_LIBRARY_PATH pointing to a directory that holds nothing but libgf_complete.so.1 of this
repository. Python, PyECLib, liberasurecode, libJerasure and Swift stay Ubuntu's. The fragments have
to be the same in every situation. Without names all parts run (an hour):

  packages   the files of the stack are those of the packages
  abi        the replaced library has every symbol that Ubuntu's has
  pyeclib    encode, decode and rebuild through PyECLib; executed instructions
  swift      the code of Swift for PUT, GET and rebuilding; executed instructions
  tests      PyECLib's own unit tests

Needs `liberasurecode/ubuntu/fetch_sysroot.sh --with-swift` and plugins/build.sh. Results go to
build/results/, the output of failed runs to build/logs/. Exit status 1 if anything is wrong.

environment variables:
  UBUNTU_SYSROOT   where the packages are unpacked, build/ubuntu/sysroot
  UBUNTU_DEBS      where fetch_sysroot.sh keeps the packages, build/ubuntu/debs
"""

import argparse
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import result_files
import toolchain
from abi import Comparison, Interface, undefined_symbols
from toolchain import BUILD, DISABLE_RVV, REPO, Run, relative

HERE = Path(__file__).resolve().parent
WORK = BUILD / "ubuntu"
SYSROOT = Path(os.environ.get("UBUNTU_SYSROOT", WORK / "sysroot")).resolve()
DEBS = Path(os.environ.get("UBUNTU_DEBS", WORK / "debs")).resolve()
PYTHON = SYSROOT / "usr/bin/python3.13"
LIB, PACKAGES = "usr/lib/riscv64-linux-gnu", "usr/lib/python3/dist-packages"
LIBGF = f"{LIB}/libgf_complete.so.1.0.0"

Row = list[object]

# ---- the packages --------------------------------------------------------------------------------

STACK_FILES = [  # package, file; compared with the contents of the .deb
    ("libgf-complete1t64", LIBGF),
    ("libjerasure2", f"{LIB}/libJerasure.so.2.0.0"),
    ("liberasurecode1", f"{LIB}/liberasurecode.so.1.6.3"),
    ("python3-pyeclib", f"{PACKAGES}/pyeclib_c.abi3.so"),
    ("python3-pyeclib", f"{PACKAGES}/pyeclib/ec_iface.py"),
    ("python3.13-minimal", "usr/bin/python3.13"),
    ("libc6", f"{LIB}/libc.so.6"),
    ("libc6", f"{LIB}/ld-linux-riscv64-lp64d.so.1"),
    ("python3-swift", f"{PACKAGES}/swift/proxy/controllers/obj.py"),
    ("python3-swift", f"{PACKAGES}/swift/obj/reconstructor.py"),
    ("python3-swift", f"{PACKAGES}/swift/common/storage_policy.py"),
]
UBUNTU_LIBRARIES = {  # as guest_pyeclib.py names them, except libgf_complete
    "libJerasure": f"{LIB}/libJerasure.so.2.0.0",
    "liberasurecode.so": f"{LIB}/liberasurecode.so.1.6.3",
    "pyeclib_c": f"{PACKAGES}/pyeclib_c.abi3.so",
    "libc.so": f"{LIB}/libc.so.6",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@functools.cache
def manifest() -> dict[str, dict[str, str]]:
    """The packages of the sysroot by name."""
    rows = result_files.read(SYSROOT / "MANIFEST.csv")
    return {r["package"]: r for r in rows}


def sha256_in_package(package: str, path: str) -> str:
    """The SHA-256 of a file as the .deb contains it."""
    deb = DEBS / manifest()[package]["deb"]
    command = ["dpkg-deb", "--fsys-tarfile", str(deb)]
    digest = ""
    with (
        subprocess.Popen(command, stdout=subprocess.PIPE) as p,
        tarfile.open(fileobj=p.stdout, mode="r|") as archive,
    ):
        for member in archive:
            if member.name == f"./{path}":
                digest = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    if not digest:
        raise RuntimeError(f"{relative(deb)} has no file {path}")
    return digest


def packages(_: list, __: int) -> dict[str, list[Row]]:
    """Every package, and the files of the stack, which have to be those of the packages."""
    toolchain.find_tool("dpkg-deb", "dpkg")
    rows: list[Row] = [
        ["package", r["package"], r["version"], r["sha256"], r["deb"]] for r in manifest().values()
    ]
    for package, path in STACK_FILES:
        found = sha256(SYSROOT / path)
        if found != sha256_in_package(package, path):
            raise RuntimeError(f"{relative(SYSROOT / path)} is not the file of {package}")
        rows.append(["file", package, manifest()[package]["version"], found, path])
    for name in LIBRARIES:
        library = directory_of(name) / "libgf_complete.so.1"
        rows.append(["file", "(this repository)", name, sha256(library), relative(library)])
    return {"ubuntu_packages.csv": rows}


# ---- the library that is replaced ----------------------------------------------------------------

LIBRARIES = {  # name in the results: variant of scripts/build.sh
    "rvv-rv64gc": "rv-rvv-gcc-rv64gc",  # the baseline of Ubuntu's port
    "rvv-debO1": "rv-rvv-gcc-debian",  # with the flags of the package, among them -O1
    "rvv-zb": "rv-rvv-gcc",  # as in the other checks, for processors with Zba, Zbb, Zbs
}


def directory_of(library: str) -> Path:
    """What LD_LIBRARY_PATH is set to: it must not hide any other library of Ubuntu."""
    return WORK / "libraries" / library


def build_libraries(jobs: int) -> None:
    script = [str(REPO / "scripts/build.sh"), "-j", str(jobs), "--libraries", *LIBRARIES.values()]
    r = toolchain.run(script, merge=True)
    if r.status:
        raise RuntimeError(f"{toolchain.quote(script)}: {r.output}")
    for name, variant in LIBRARIES.items():
        directory_of(name).mkdir(parents=True, exist_ok=True)
        library = BUILD / variant / "lib/libgf_complete.so.1"
        shutil.copyfile(library, directory_of(name) / library.name)


def abi(_: list, __: int) -> dict[str, list[Row]]:
    """Each library beside Ubuntu's, and what Ubuntu's libJerasure expects from it."""
    old = Interface.of(SYSROOT / LIBGF)
    symbols = undefined_symbols(SYSROOT / UBUNTU_LIBRARIES["libJerasure"])
    imported = [name for name in symbols if name.startswith(("gf_", "galois_"))]
    rows = []
    for name in LIBRARIES:
        new = Interface.of(directory_of(name) / "libgf_complete.so.1")
        c = Comparison(new, old)
        missing = [s for s in imported if s not in new.names()]
        passed = c.compatible and imported and not missing
        removed, added = (" ".join(x) or "none" for x in (c.removed, c.added))
        detail = f"removed: {removed}; added: {added}; "
        detail += f"libJerasure.so.2 imports: {' '.join(imported)}"
        rows.append(
            [
                "libgf_complete.so.1",
                name,
                "ubuntu-plucky",
                *(new.soname, old.soname),
                *(" ".join(new.needed), " ".join(old.needed)),
                *(new.glibc, old.glibc),
                *(len(new.symbols), len(old.symbols)),
                *(len(c.removed), len(c.added)),
                *(len(imported), len(missing)),
                "PASS" if passed else "FAIL",
                detail,
            ]
        )
    return {"ubuntu_abi.csv": rows}


# ---- situations ----------------------------------------------------------------------------------

UBUNTU = "ubuntu"  # the library as shipped
WITHOUT_ZB = "rv64,v=false,zba=false,zbb=false,zbs=false"


@dataclass(frozen=True)
class Situation:
    """A library and a processor for Ubuntu's Python."""

    name: str
    library: str
    cpu: str  # bits of a vector register, "nov", or "nov-nozb": also without Zba, Zbb and Zbs
    environment: str = "-"

    def command(self, script: str, *arguments: object, qemu_options: Iterable[str] = ()) -> list:
        """A guest program of this directory in Ubuntu's Python."""
        cpu = WITHOUT_ZB
        if self.cpu != "nov-nozb":
            cpu = toolchain.riscv_cpu(0 if self.cpu == "nov" else int(self.cpu))
        # the byte code goes to another place: the unpacked packages stay as they are
        variables = ["PYTHONHASHSEED=0", f"PYTHONPYCACHEPREFIX={WORK}/pycache"]
        if self.library != UBUNTU:
            variables.append(f"LD_LIBRARY_PATH={directory_of(self.library)}")
        if self.environment != "-":
            variables.append(self.environment)
        qemu = [*fixed_addresses(), toolchain.emulator("riscv64"), "-cpu", cpu, "-L", str(SYSROOT)]
        for variable in variables:
            qemu += ["-E", variable]
        # PyECLib warns that it will give up its jerasure backend
        python = [str(PYTHON), "-W", "ignore::FutureWarning", str(HERE / script)]
        return [*qemu, *qemu_options, *python, *map(str, arguments)]


@functools.cache
def fixed_addresses() -> list[str]:
    """The command without randomised addresses, where it is allowed: the counts vary less."""
    setarch = ["setarch", "-R"]
    return setarch if toolchain.run([*setarch, "true"]).status == 0 else []


SITUATIONS = [
    Situation("ubuntu-nov", UBUNTU, "nov"),  # the reference
    Situation("ubuntu-v256", UBUNTU, "256"),
    *(Situation(f"rvv-v{vlen}", "rvv-rv64gc", str(vlen)) for vlen in (128, 256, 512, 1024)),
    Situation("rvv-nov", "rvv-rv64gc", "nov"),
    Situation("rvv-nov-nozb", "rvv-rv64gc", "nov-nozb"),
    Situation("rvv-v256-disabled", "rvv-rv64gc", "256", DISABLE_RVV),
    Situation("rvvO1-v256", "rvv-debO1", "256"),
    Situation("rvvO1-nov", "rvv-debO1", "nov"),
    Situation("rvvzb-v256", "rvv-zb", "256"),
]


def report_of(r: Run) -> dict:
    """The JSON object in the last line of a guest program; empty if there is none."""
    try:
        report = json.loads(r.output.strip().splitlines()[-1])
    except (IndexError, ValueError):
        return {}
    return report if isinstance(report, dict) else {}


def call(s: Situation, script: str, *arguments: object) -> tuple[dict, bool]:
    """Run a guest program; returns its report, and whether it was content with everything."""
    r = toolchain.run(s.command(script, *arguments), timeout=4 * 3600)
    report = report_of(r)
    passed = r.status == 0 and report.get("ok") is True
    if not passed:
        log = BUILD / "logs/ubuntu" / f"{s.name}-{Path(script).stem}-{arguments[0]}.txt"
        log.parent.mkdir(parents=True, exist_ok=True)
        text = f"{toolchain.quote(r.command)}\nexit status {r.status}\n\n{r.output}\n{r.errors}"
        log.write_text(text, errors="surrogateescape")
        print(f"        {s.name}: {script} {arguments[0]} failed, see {relative(log)}")
    return report, passed


def libraries_in_use(s: Situation, report: dict) -> tuple[Row, bool]:
    """Four columns: the library that was loaded, and whether everything is as it should be."""
    loaded = report.get("libraries", {})
    path, digest = loaded.get("libgf_complete", ["-", "-"])
    if s.library == UBUNTU:
        expected = SYSROOT / LIBGF
    else:
        expected = directory_of(s.library) / "libgf_complete.so.1"
    is_expected = [path, digest] == [str(expected), sha256(expected)]
    others = {name: [str(SYSROOT / p), sha256(SYSROOT / p)] for name, p in UBUNTU_LIBRARIES.items()}
    is_ubuntu = all(loaded.get(name) == file for name, file in others.items())
    shown = path.replace(f"{SYSROOT}/", "<sysroot>/").replace(f"{REPO}/", "")
    return [shown, digest, yes(is_expected), yes(is_ubuntu)], is_expected and is_ubuntu


def expected_dispatch(s: Situation) -> str:
    """What gf-complete has to decide: 1 for its RVV kernels, 0, or n/a if it has none."""
    if s.library == UBUNTU:
        return "n/a"
    return "1" if s.cpu.isdigit() and s.environment == "-" else "0"


def yes(answer: object) -> str:
    return "yes" if answer else "no"


# ---- a guest program in every situation, and its instructions ------------------------------------


@dataclass(frozen=True)
class Layer:
    """What a guest program is asked for, and the files with its results."""

    script: str
    file: str
    counts_file: str
    numbers: tuple[str, ...]  # columns that stand in its report
    digest: str  # the column for the digest of all fragments
    calls: dict[str, tuple[str, str, int, int]]  # whose instructions are counted, by name
    compared: tuple[str, ...]  # those that are divided by the numbers of Ubuntu's library
    nbytes: int  # of the object
    repetitions: tuple[int, int, int]  # of the three runs of which the differences are taken


PYECLIB = Layer(
    script="guest_pyeclib.py",
    file="ubuntu_liberasurecode.csv",
    counts_file="ubuntu_instructions.csv",
    numbers=("cases", "patterns", "max_erasures", "decode_bad", "recon_bad", "bytes_encoded"),
    digest="fragments_sha256",
    calls={
        "enc_vand_10_4": ("enc", "jerasure_rs_vand", 10, 4),
        "dec_vand_10_4": ("dec", "jerasure_rs_vand", 10, 4),
        "enc_vand_4_2": ("enc", "jerasure_rs_vand", 4, 2),
        "enc_vand_8_4": ("enc", "jerasure_rs_vand", 8, 4),
        "enc_cauchy_10_4": ("enc", "jerasure_rs_cauchy", 10, 4),
        "dec_cauchy_10_4": ("dec", "jerasure_rs_cauchy", 10, 4),
    },
    compared=("enc_vand_10_4", "dec_vand_10_4", "enc_cauchy_10_4"),
    nbytes=1 << 20,
    repetitions=(1, 17, 33),
)
SWIFT = Layer(
    script="guest_swift.py",
    file="ubuntu_swift_layer.csv",
    counts_file="ubuntu_swift_layer_instructions.csv",
    numbers=(
        *("swift_version", "swift_from_ubuntu_package", "policies", "object_bytes"),
        *("gets", "get_bad", "rebuilds", "rebuild_bad"),
    ),
    digest="archives_sha256",
    calls={
        "put_vand_10_4": ("put", "jerasure_rs_vand", 10, 4),
        "get_vand_10_4": ("get", "jerasure_rs_vand", 10, 4),
        "put_cauchy_10_4": ("put", "jerasure_rs_cauchy", 10, 4),
        "get_cauchy_10_4": ("get", "jerasure_rs_cauchy", 10, 4),
    },
    compared=("put_vand_10_4", "get_vand_10_4", "put_cauchy_10_4"),
    nbytes=4 << 20,
    repetitions=(1, 5, 9),
)


def count_calls(
    layer: Layer, situations: list[Situation], jobs: int
) -> tuple[list[Row], dict[tuple[str, str], float]]:
    """The rows of the file with the counts, and instructions per byte by situation and call."""
    low, middle, high = layer.repetitions

    def total(s: Situation, call_: tuple, repetitions: int) -> int:
        """The instructions of a run, which ends with status 1 if it computes something wrong."""
        arguments = ("count", *call_, layer.nbytes, repetitions)
        counts, _ = toolchain.count(
            lambda options: s.command(layer.script, *arguments, qemu_options=options)
        )
        return counts["total"]

    def one(job: tuple) -> Row:
        s, call_ = job
        key = [s.name, *call_, layer.nbytes]
        try:
            a, b, c = (total(s, call_, n) for n in layer.repetitions)
        except RuntimeError as e:
            print(f"        {e}")
            return [*key, "", "", "", "", "", "", "", "FAIL"]
        per_call = (c - a) / (high - low)
        # how much the first half of the repetitions costs more or less than the second one
        deviation = abs((c - b) / (high - middle) - (b - a) / (middle - low))
        numbers = [f"{per_call:.1f}", f"{per_call / layer.nbytes:.4f}"]
        numbers += [f"{deviation:.1f}", f"{deviation / layer.nbytes:.5f}"]
        return [*key, a, b, c, *numbers, "OK"]

    work = [(s, call_) for s in situations for call_ in layer.calls.values()]
    rows = list(toolchain.in_parallel(one, work, jobs))
    names = {call_: name for name, call_ in layer.calls.items()}
    per_byte = {(row[0], names[tuple(row[1:5])]): float(row[10]) for row in rows if row[-1] == "OK"}
    return rows, per_byte


def run_layer(layer: Layer, situations: list[Situation], jobs: int) -> dict[str, list[Row]]:
    """The checks and the counts of a guest program; the first situation is the reference."""

    def one(s: Situation) -> tuple[dict, bool]:
        return call(s, layer.script, "check")

    reports = list(toolchain.in_parallel(one, situations, jobs))
    count_rows, per_byte = count_calls(layer, situations, jobs)
    reference = reports[0][0].get("digest", "")
    rows = []
    for s, (report, passed) in zip(situations, reports, strict=True):
        if "swift" in report:  # the directory of the module
            from_package = report.get("swift") == str(SYSROOT / PACKAGES / "swift")
            report["swift_from_ubuntu_package"] = yes(from_package)
            passed = passed and from_package
        libraries, as_expected = libraries_in_use(s, report)
        same = bool(reference) and report.get("digest") == reference
        dispatch = report.get("rvv_dispatch", "?")
        costs = [per_byte.get((s.name, name)) for name in layer.calls]
        passed = passed and as_expected and same and None not in costs
        passed = passed and dispatch == expected_dispatch(s)
        first = [s.name, s.library, s.cpu, s.environment, *libraries, dispatch]
        rows.append(
            [
                *first,
                report.get("vlen", "?"),
                *(report.get(name, "") for name in layer.numbers),
                report.get("digest", ""),
                yes(same),
                *("" if cost is None else f"{cost:.4f}" for cost in costs),
                *ratios(layer, s.name, per_byte),
                "PASS" if passed else "FAIL",
            ]
        )
    return {layer.file: rows, layer.counts_file: count_rows}


def ratios(layer: Layer, situation: str, per_byte: dict[tuple[str, str], float]) -> Iterator[str]:
    """How many times fewer instructions than with Ubuntu's library, and than our scalar code."""
    pairs = [("ubuntu-nov", name) for name in layer.compared]
    for reference, name in [*pairs, ("rvv-nov", layer.compared[0])]:
        ours, other = per_byte.get((situation, name)), per_byte.get((reference, name))
        yield f"{other / ours:.2f}" if ours and other else ""


# ---- PyECLib's own tests -------------------------------------------------------------------------

SOURCE_PACKAGE = "pyeclib-1.6.1.tar.gz"  # the version that Ubuntu 25.04 packages
SOURCE_URL = (
    "https://files.pythonhosted.org/packages/c8/9a/"
    f"3c4362db5f46d5b1391b5fe827d070fe247674d503f98938aef0805f249d/{SOURCE_PACKAGE}"
)
SOURCE_SHA256 = "3a364cefb59c06d0b57e87f0ab7a184b28828220d1c218c4c1c594d5af6ceb9d"
TEST_MODULES = ("test.test_pyeclib_api", "test.test_pyeclib_c")
SEEDS = ("none", "7")  # the tests draw their inputs without a seed; with one all runs are alike


def test_directory() -> Path:
    """A directory with nothing but the test/ package of PyECLib's source package."""
    archive, directory = WORK / SOURCE_PACKAGE, WORK / "pyeclib-tests"
    if not archive.exists():
        curl = toolchain.find_tool("curl", "curl")
        r = toolchain.run([curl, "-fsSL", "--retry", "3", "-o", str(archive), SOURCE_URL])
        if r.status:
            raise toolchain.Missing(f"cannot download {SOURCE_URL}: {r.last_line()}")
    if sha256(archive) != SOURCE_SHA256:
        raise toolchain.Missing(f"{relative(archive)} does not have the expected SHA-256")
    shutil.rmtree(directory, ignore_errors=True)
    with tarfile.open(archive) as tar:
        prefix = f"{archive.name.removesuffix('.tar.gz')}/test/"
        members = [m for m in tar.getmembers() if m.name.startswith(prefix)]
        tar.extractall(directory, members, filter="data")
    return directory / archive.name.removesuffix(".tar.gz")


def pyeclib_tests(situations: list[Situation], jobs: int) -> dict[str, list[Row]]:
    """The unit tests, twice in three situations, and the byte range on which they can fail."""
    directory = test_directory()
    situations = [s for s in situations if s.name in ("ubuntu-v256", "rvv-v256", "rvv-nov")]
    work = [(seed, s) for seed in SEEDS for s in situations]
    script = PYECLIB.script

    def one(job: tuple) -> tuple[dict, bool]:
        seed, s = job
        arguments = ("tests", directory, *TEST_MODULES)
        return call(s, script, *arguments, *(("--seed", seed) if seed != "none" else ()))

    ranges = [call(s, script, "range")[1] for s in situations]
    rows = []
    for (seed, s), (report, passed) in zip(
        work, toolchain.in_parallel(one, work, jobs), strict=True
    ):
        libraries, as_expected = libraries_in_use(s, report)
        from_package = report.get("pyeclib") == str(SYSROOT / PACKAGES / "pyeclib/__init__.py")
        good = passed and as_expected and from_package and all(ranges)
        modules = report.get("modules") or [{"module": name} for name in TEST_MODULES]
        for module in modules:
            numbers = [
                module.get(c, "") for c in ("ran", "passed", "failures", "errors", "skipped")
            ]
            result = module.get("result", "FAILED") if good else "FAILED"
            first = [s.name, s.library, s.cpu, s.environment, seed, module["module"], *numbers]
            dispatch = [report.get("rvv_dispatch", "?"), report.get("vlen", "?")]
            rows.append([*first, result, *dispatch, *libraries[:2], yes(from_package)])
    return {"ubuntu_pyeclib_tests.csv": rows}


# ---- command line --------------------------------------------------------------------------------

LAYER_COLUMNS = (
    "situation,libgf_complete,cpu,env,libgf_loaded_from,libgf_sha256,libgf_is_expected_file,"
    "rest_of_stack_is_ubuntu,rvv_dispatch,vlen"
)


def layer_header(layer: Layer) -> str:
    columns = [LAYER_COLUMNS, *layer.numbers, layer.digest, "same_as_ubuntu"]
    columns += [f"{name}_insns_per_byte" for name in layer.calls]
    columns += [f"fewer_than_ubuntu_{name}" for name in layer.compared]
    return ",".join([*columns, f"fewer_than_own_scalar_{layer.compared[0]}", "status"])


def counts_header(layer: Layer) -> str:
    columns = ["situation,op,ec_type,k,m,bytes", *(f"insns_reps{n}" for n in layer.repetitions)]
    columns += ["insns_per_call", "insns_per_data_byte", "halves_differ_insns_per_call"]
    return ",".join([*columns, "halves_differ_insns_per_data_byte", "status"])


HEADERS = {
    "ubuntu_packages.csv": "kind,package,version,sha256,file",
    "ubuntu_abi.csv": "library,new,ref,soname_new,soname_ref,needed_new,needed_ref,max_glibc_new,"
    "max_glibc_ref,symbols_new,symbols_ref,removed,added,jerasure_imports,"
    "jerasure_imports_missing,status,detail",
    **{layer.file: layer_header(layer) for layer in (PYECLIB, SWIFT)},
    **{layer.counts_file: counts_header(layer) for layer in (PYECLIB, SWIFT)},
    "ubuntu_pyeclib_tests.csv": "situation,libgf_complete,cpu,env,seed,module,ran,passed,failures,"
    "errors,skipped,result,rvv_dispatch,vlen,libgf_loaded_from,libgf_sha256,"
    "pyeclib_from_ubuntu_package",
}
PARTS: dict[str, Callable[[list[Situation], int], dict[str, list[Row]]]] = {
    "packages": packages,
    "abi": abi,
    "pyeclib": functools.partial(run_layer, PYECLIB),
    "swift": functools.partial(run_layer, SWIFT),
    "tests": pyeclib_tests,
}


def check(part: str, situations: list[Situation], jobs: int) -> tuple[list[str], bool]:
    """Run a part and write its files; returns their names, and whether all is well."""
    files = PARTS[part](situations, jobs)
    all_passed = True
    for name, rows in files.items():
        header = HEADERS[name].split(",")
        result_files.write(name, header, rows)
        judged = [i for i, column in enumerate(header) if column in ("status", "result")]
        failed = [row for row in rows if any(row[i] not in ("PASS", "OK") for i in judged)]
        for row in failed:
            print(f"        {','.join(map(str, row))}")
        passed = bool(rows) and not failed
        print(f"{'ok    ' if passed else 'FAILED'}  {name}: {len(rows)} rows", flush=True)
        all_passed = all_passed and passed
    return list(files), all_passed


def parse_arguments() -> argparse.Namespace:
    parser = toolchain.argument_parser(__doc__)
    parser.add_argument("parts", nargs="*", metavar="part", help="what to check; default: all")
    parser.add_argument(
        "--situations",
        type=lambda text: text.split(","),
        metavar="PATTERN,...",
        help="only these, such as 'rvv-*', and ubuntu-nov as the reference",
    )
    parser.add_argument(
        "--update", action="store_true", help="copy the results to results/ if all is well"
    )
    parser.add_argument("-j", "--jobs", type=int, default=os.cpu_count(), help="runs at a time")
    args = parser.parse_args()
    if unknown := [name for name in args.parts if name not in PARTS]:
        parser.error(f"unknown part {', '.join(unknown)}; there are {', '.join(PARTS)}")
    if args.update and args.situations:
        parser.error("--update needs all situations")
    return args


def main() -> int:
    args = parse_arguments()
    if not PYTHON.exists():
        script = "liberasurecode/ubuntu/fetch_sysroot.sh --with-swift"
        raise toolchain.Missing(f"{relative(PYTHON)} does not exist: run {script}")
    reference, *others = SITUATIONS
    if args.situations:
        others = [s for s in others if any(fnmatch(s.name, p) for p in args.situations)]
    WORK.mkdir(parents=True, exist_ok=True)
    build_libraries(args.jobs)
    situations = [reference, *others]
    outcomes = {part: check(part, situations, args.jobs) for part in args.parts or PARTS}
    failed = [part for part, (_, passed) in outcomes.items() if not passed]
    if failed:
        print(f"failed: {', '.join(failed)}")
        return 1
    if args.update:
        result_files.publish(name for names, _ in outcomes.values() for name in names)
    return 0


if __name__ == "__main__":
    toolchain.exit_with(main)
