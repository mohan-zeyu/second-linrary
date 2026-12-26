# Work of others

[LICENSE](LICENSE) holds for the files of this project. This page lists the rest.

## In this repository

| Where | What | From | Licence |
|:---|:---|:---|:---|
| `gf-complete/` | gf-complete, changed by this project | <https://github.com/ceph/gf-complete>, a6862d1 | BSD, three clauses: `gf-complete/COPYING`, and the head of `src/neon/*.c` |
| `jerasure/` | jerasure, changed by this project | <https://github.com/ceph/jerasure>, de1739c | BSD, three clauses: `jerasure/COPYING` |
| `tests/reference/jerasure/` | jerasure, unchanged, to compare with | the same | `jerasure/COPYING` |
| `gf-complete/m4/`, `jerasure/m4/` | macros for Autoconf, part of the two libraries | Autoconf Archive | in most of the files: GPL 3 or later, with an exception for the `configure` that is made with them, or permission to copy with the notice |
| `dist/` | the changes of this project as patches | | that of the files which they change |
| `ceph/upstream-files/` | two files of Ceph's build, unchanged | <https://github.com/ceph/ceph>, 08f4d0f | LGPL 2.1: Ceph's `COPYING`, "Files: *" |
| `plugins/costs/` | cycles for each vector instruction on four cores, taken from tables of measurements | <https://camel-cdr.github.io/rvv-bench-results/> | the site names none; the measured numbers are quoted with their source |
| `docs/technical-report/main.pdf`, `demo-video/demo.mp4` | embedded or drawn fonts: Inter, Inconsolata, and in the report TeX Gyre Pagella | Ubuntu's packages `fonts-inter`, `fonts-inconsolata`, `fonts-texgyre` | SIL Open Font License 1.1; SIL Open Font License 1.0; GUST Font License |
| `demo-video/demo.mp4` | narration by the voice `en_US-ljspeech-high` of Piper TTS, trained by Bryce Beattie with the LJ Speech dataset | <https://huggingface.co/rhasspy/piper-voices>, `en/en_US/ljspeech/high` | MIT for the collection of voices; the recordings are in the public domain: `MODEL_CARD` there |

## Used by the checks, not in this repository

`scripts/fetch_upstream.sh` downloads the first three, always the same revision, and
`liberasurecode/ubuntu/fetch_sysroot.sh` the packages.

| What | From | Licence |
|:---|:---|:---|
| ISA-L, to compare results and speed | <https://github.com/intel/isa-l>, ab01645 | BSD, three clauses: `LICENSE` |
| liberasurecode, the library between OpenStack Swift and jerasure | <https://github.com/openstack/liberasurecode>, 8005b07 | BSD, two clauses: `COPYING` |
| zlib, which liberasurecode needs | <https://github.com/madler/zlib>, v1.3.1 | zlib: `LICENSE` |
| Python, PyECLib, liberasurecode, jerasure, gf-complete and Swift as packages | Ubuntu 25.04, the list is `liberasurecode/ubuntu/packages.csv` | in each package: `usr/share/doc/<package>/copyright` |
| PyECLib's unit tests | <https://pypi.org/project/pyeclib/1.6.1/> | BSD: the package's description |
| QEMU's header for plugins, included by `plugins/*.c` | the installed QEMU 11.1.3 | GPL 2 or later: head of `qemu-plugin.h` |
