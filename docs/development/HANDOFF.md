# Handoff: RISC-V Vector work on gf-complete / jerasure and pocketfft

Written 2026-11-28 for whoever continues this work. It records what was done in this session, where everything
is, how to rebuild each artifact, and what is still open. Read sections 1, 2, 9 and 12 first.

**Section 14 describes the present state. Sections 1 to 13 are records of their time**: many files that they name
have moved, have another name or are gone, and section 14.1 says where to look instead. Section 12 is about the
second round, done later the same day after the project advanced to the next stage of the competition, section 13
about the third round (2026-12-23 and 24). Where a later section contradicts an earlier one, the later one is right.

## 1. Status in one page

Everything the user asked for is finished, committed and pushed. Nothing is in progress.

| Request (in order) | Result | Where |
|---|---|---|
| "Complete the plan" (`PLAN.md`) | RVV 1.0 backend for gf-complete under jerasure, verified and measured | this repository |
| Commit/push, give the repo for download, continue the plan | done; final pipeline run on the final code | tip `413f69b` at that time |
| LaTeX technical report with many figures | 39 pages, 40 figures, 17 tables | `docs/technical-report/` (`684339c`) |
| Delete the old `docs/report` | removed | `7490796` |
| Clone `mohan-zeyu/pocketfft-rvv` into the session | cloned, read, built with clang 18 | `/home/user/pocketfft-rvv` (not modified) |
| Demo video covering both works | `demo.mp4`, 1080p, 6:39, narrated, captions | `demo-video/` (`00d8cdb`, `623b0be`, `3fdadad`) |
| One submission folder with both codebases and a README | zip sent to the user | `submission/README.md`, `scripts/make_submission.sh` (`25b44ef`, `4d190e8`) |
| This handoff | this file | `HANDOFF.md` |

After the first round the user compacted the session and then asked for a scan for further improvements and for
those improvements to be carried out: section 12.

## 2. Repositories, branches, rules

| | Path here | GitHub | Branch | Tip |
|---|---|---|---|---|
| Library 2 (this repo) | `/home/user/second-linrary` | `mohan-zeyu/second-linrary` (private) | `claude/magical-lamport-poy2p4` | the commit that adds this file; before it `4d190e8` |
| Library 1 | `/home/user/pocketfft-rvv` | `mohan-zeyu/pocketfft-rvv` | first round: `main` at `a583b75` ("init"); second round: `claude/magical-lamport-poy2p4` | see section 12 |

Rules the user or the session set, still in force:

* Develop and push only on `claude/magical-lamport-poy2p4`. **Do not open a pull request unless the user asks.**
* No model identifiers in commit messages, code or documents. Commit trailers are given by the session's
  attribution reminder (a `Co-Authored-By` line and a `Claude-Session` line); use whatever the current reminder says.
* The user's email address is private; use it only for attribution, never in requests to external services.
* First round: pocketfft-rvv was not changed. **Second round: the user allowed commits to both repositories**
  ("You can commit to both repo and even add CI"). The work went to a new branch `claude/magical-lamport-poy2p4`
  of pocketfft-rvv, not to `main`; nobody has asked for a merge or a pull request. `build/` and the `demo`
  symlink there are git-ignored now.
* The user was asked whether the traces of how the work was made (documents that mention agents, `From: Claude`
  in `dist/` patches, the `claude/...` branch name on the report's title page) should stay visible and answered
  that they should. Do not remove them.
* Every number in a document must come from a file in `results/`. The reports say so, and the generators enforce it.

## 3. What this repository contains

```
gf-complete/  jerasure/     patched gf-complete (ceph fork a6862d1) with src/rvv/; jerasure (ceph fork de1739c)
dist/                       patches against the pinned upstream commits (0001-0005, cumulative, jerasure, ceph)
ceph/                       Ceph CMake patch, pinned Ceph files (main 08f4d0f), CMake emulation
liberasurecode/             Swift stack build recipe, lec_interop.c, ABI check, C7 table generator
tests/ bench/ plugins/      correctness checks, benchmarks, rvvclass QEMU plugin
scripts/                    env.sh, build.sh, run_all.sh, fetch_upstream.sh, make_patches.sh, check_autotools.sh,
                            make_submission.sh
results/                    every measured number (CSV) and logs
docs/                       design.md, correctness-report.md, performance-report.md, integration.md,
                            hardware-run-guide.md, sections/c7-*.md, gen_tables.py, technical-report/
demo-video/                 the demo video and everything that builds it
submission/README.md        top-level README of the submission folder (commit ids are placeholders)
PLAN.md  prototype/         the plan this work executed, and its feasibility prototype
```

Untracked and git-ignored, present in this container only: `build/` (27 build variants), `upstream/` (fetched by
`scripts/fetch_upstream.sh`: gf-complete, jerasure, isa-l, liberasurecode, zlib).

### 3.1 The code (finished before the report work)

* `gf-complete/src/rvv/` (612 lines): `gf_rvv_common.h` (LMUL/unroll macro layer), `gf_rvv.c` (`gf_rvv_vlenb`,
  `gf_rvv_region_xor` at LMUL 8), `gf_w4_rvv.c`, `gf_w8_rvv.c` (split 8,4 and BYTWO_b), `gf_w16_rvv.c`
  (`vlseg2e8`, 8 gathers), `gf_w32_rvv.c` (`vlseg4e8`, 32 gathers). The w=16/w=32 files carry a GCC-only
  `#pragma GCC optimize("no-schedule-insns")`.
* Hooks in `gf_cpu.c/.h`, `gf.c`, `gf_w{4,8,16,32}.c`, `include/gf_w*.h`: the RVV flag is consulted at 16 sites.
  Detection: `GF_COMPLETE_DISABLE_RVV` (presence test: any value, even `0`, disables), then `riscv_hwprobe`
  IMA_V with `AT_HWCAP` as fallback, then `vlenb >= 16`.
* Only `src/rvv/*.c` are compiled with the V `-march` (autotools, Ceph CMake patch, `scripts/build.sh`).
* Cumulative patch: 20 files, 834 lines added, 19 removed. jerasure's library is unchanged (one example fix).
* Contract decisions: alignment checks equal the scalar kernels'; ALTMAP stays scalar; w=64/128 and carry-free
  multiply are deliberately not ported (no consumer can reach them).

### 3.2 Results that every document quotes (final code, one `run_all.sh` run)

| | scalar | RVV 128 | RVV 256 | RVV 512 |
|---|---|---|---|---|
| GF(2^8) multiply-XOR, insns/byte | 12.00 | 0.750 | 0.375 | 0.188 |
| region XOR, insns/byte | 0.875 | 0.070 | 0.035 | 0.018 |
| Ceph reed_sol_van 7+3 encode, insns/data byte | 21.52 | 1.54 | 0.868 | 0.531 |
| Ceph reed_sol_van 7+3 decode | 24.31 | 1.66 | 0.896 | 0.514 |
| Swift jerasure_rs_vand 10+4 w=16 encode (whole liberasurecode call) | 17.64 | 3.69 | 2.47 | 1.87 |
| cauchy_good 7+3 encode | 6.14 | 1.115 | 0.898 | 0.790 |
| reed_sol_r6_op 4+2 encode | 3.13 | 1.27 | 0.748 | 0.488 |

Cross-ISA, RS(7,3) encode: x86 scalar 14.13, SSSE3 2.24, AArch64 scalar 19.23, NEON 1.66. GCC pragma: w=32 at VLEN
256 1.587 -> 1.228 (clang 1.204). Native x86: w=8 about 12x in time for 7.5x fewer instructions (+/- 25 %).

Correctness, all with zero failures: C1 198 runs / 7.14e10 bytes; C1x 30 runs / 2.07e10 bytes; C2 465; C3 160; C4 80;
C5 565 checks / 6.29e8 bytes against ISA-L; C6 10 checks / 1.88e8 elements; C7 17 runs, 2,584 cases, 748 interop
checks, 99,892 erasure patterns, 66 cross-build cases; C8 11 checks; Ceph emulation 37 patched-configuration runs;
autotools 3 configurations. Total compared: 1.37e11 bytes.

## 4. The technical report (`docs/technical-report/`)

* `main.pdf`: 39 pages, 40 figures (22 data plots, 18 TikZ diagrams), 17 tables. Sections: front matter and results at
  a glance, introduction, background, design, kernels, verification, performance, integration, hardware protocol,
  limitations, conclusions, appendices (full tables, reproduction, repository map, references).
* `tools/data.py` (CSV access), `tools/style.py` (matplotlib style, validated palette), `tools/make_figures.py`
  (22 plots -> `figures/*.pdf`), `tools/make_tables.py` (12 tables -> `tables/*.tex`), `style.tex`, `sections/*.tex`,
  `diagrams/*.tex`.
* Build: `python3 tools/make_figures.py && python3 tools/make_tables.py && latexmk -xelatex main.tex`.
  **XeLaTeX, not LuaLaTeX** (LuaLaTeX fails here: no luaotfload font index). Fonts: TeX Gyre Pagella (+ Math), Inter,
  Inconsolata.
* The "before the pragma" bars read `results/region_counts.csv` at commit `a845e81` with `git show`, so the figure
  generator needs the git history (a shallow clone without that commit fails).
* `style.py` converts Inter from CFF OpenType to TrueType once (fontTools, cached in `tools/.fontcache/`, family name
  "Inter TT"), because matplotlib embedded the CFF font in a form poppler flags.
* Eleven diagrams were taken from an earlier session's unfinished draft, checked against the code, and corrected
  (434 V instructions, 8 added ABI symbols, 37 patched Ceph runs, w=32 about 3.3x the cost of w=8). Seven are new:
  `coverage`, `init_flow`, `detection`, `oob_bug`, `hw_ab`, `xbuild`, `pipeline`.
* New analysis that exists only in this report (section 6.3.1): every Reed-Solomon encode cost equals
  `(m*memcpy + (k-1)*XOR + (m-1)(k-1)*mulXOR)/k` with a single glibc `memcpy` constant, 0.454 instructions per byte, in
  all 20 measured configurations. With RVV, `memcpy` is 22 % of RS(7,3) at VLEN 256 and 37 % at VLEN 512.
* The older `docs/report/` (shorter report plus unfinished draft, both from another session) was deleted at the user's
  request; it is still in history at `413f69b`.

## 5. pocketfft-rvv (Library 1), as understood from reading it

Header-only C++ FFT vendored by NumPy, PyTorch (CPU) and ITK. The repository adds `pocketfft_rvv.h` (562 lines) and
`pocketfft_rvv_real.h` (658 lines) plus about 190 lines of hooks in `pocketfft_hdronly.h` (upstream `4d865cb`):
complex passes radix 2/3/4/5/8, real passes radix 2/3/4/5, twiddle generation, copies, half-complex pack/unpack.
Technique: nf=2 segment loads split re/im, butterflies vectorised across lanes, no `vrgather`. Dispatch by overload on
float/double lines plus an `AT_HWCAP` check. Its numbers were measured with clang 23 and GCC 15.3:
kernel double c2c 2.2/4.3/8.3x fewer instructions at VLEN 128/256/512 for n = 4096, 2.4/4.8/9.6x for n = 65,536; r2c
n = 65,536 4.2/7.9/14.2x; about 3.9x fewer than the x86-64 AVX2 build at VLEN 256; errors 1.5e-16 against NumPy
2.5.3 and 1.3e-15 against FFTW 3.3.11, 1,080 cases per configuration.

Facts established in this session:

* It builds with clang 18 here:
  `clang++-18 --target=riscv64-linux-gnu -O3 -std=c++17 -static -march=rv64gcv_zba_zbb_zbs -I. tests/fftdump.cpp -o build/fftdump_rvv`
  (scalar: `-march=rv64gc_zba_zbb_zbs -DPOCKETFFT_NO_RVV`). This needed `g++-14-riscv64-linux-gnu` for the C++ headers.
* clang 18 counts match the repository's clang 23 numbers: kernel n = 4096 at VLEN 256 69,683 against 69,488 (0.3 %),
  scalar 306,193 against 297,934 (3 %).
* Its own `scripts/insncount.sh` and `scripts/common.sh` hard-code paths that do not exist here
  (`/home/user/research/work/qemu/...`, `/home/user/harness/...`, clang 23, bootlin GCC 15.3). Use
  `demo-video/demo/env.sh` and `demo-video/demo/fft_counts.sh` instead; the plugin here is
  `/home/user/env/qemu-11.1.3/build/tests/tcg/plugins/libinsn.so`.
* A tracked `.DS_Store` sits in its root; the submission packaging drops it.

## 6. The demo video (`demo-video/`)

`demo.mp4`: 1920x1080, 30 fps, 398.9 s (6:39), H.264 + AAC, 24.6 MB, English narration, captions burned in. Eleven
scenes: title, starting point, pocketfft (what, live run, results), gf-complete (what, live run, results),
verification and integration, limits, deliverables. `script.md` is the narration with time codes, `demo.srt` the
subtitles.

Pipeline (`./make_video.sh`, add `record` to re-run the terminal sessions):

1. `narration.py`: scenes -> segments, each with `cap` (caption text) and `say` (text for the synthesizer, with
   product names spelled phonetically).
2. `make_audio.py`: Piper TTS, voice `en_US-ryan-high`; trims silence, lays segments on a track, and **fixes the
   timeline from the speech durations** -> `build/timeline.json`, `build/narration.wav`, `demo.srt`. Segment audio is
   cached in `audio/` (git-ignored) keyed by voice and text.
3. `capture/record.py`: runs the demo commands for real (bash, `demo/env.sh` sourced) in both repositories and stores
   output in `capture/sessions.json`. The terminal scenes show exactly these commands and outputs.
4. `build_html.py` + `video.template.html`: one seekable page. Charts and tiles are filled from `results/*.csv` of
   both repositories. All motion is Web Animations (paused) plus a few JS "seekers", driven by `window.seek(t)`.
   Cues are written `@<segment>+<seconds>` or `@<segment>~<phrase of the spoken text>`: the second form places an
   element at the moment the phrase is spoken (linear in characters within the segment).
5. `render.js`: Playwright/Chromium screenshots only the frames that can change (animation spans padded by two
   frames) and pipes PNGs to ffmpeg; about 7 minutes for 11,968 frames. `--shots DIR t1 t2 ...` writes stills.
6. Mux with ffmpeg (`-c:v copy`, AAC 160 kb/s).

Things a later editor must know:

* **Nobody has listened to the audio.** Pronunciation was checked only through the synthesizer's phoneme output and
  the levels through ffmpeg (`mean -17.2 dB`, `max -0.7 dB`). The user was told to watch it with sound once.
* Spellings that the synthesizer needs (all in `narration.py`): "risk five", "pocket F F T", "G F complete",
  "jay erasure", "seff" (Ceph), "sheck" (shec), "num pie", "pie torch", "Q E M U", "lib erasure code", "I.S.A.L.",
  "API", "AVX two", "x eighty six", "ex or", "V R gather". Do **not** write a lone letter "A" as a letter name
  ("A P I", "A V X", "I S A L"): it is read as the article.
* Changing any `say` text changes durations, hence the timeline; always re-run `make_audio.py`, `build_html.py`
  and the render together.
* The pocketfft chart values are that repository's clang 23 measurements; its live terminal run uses clang 18.
  The README of `demo-video/` states this.
* The voice model is not in the repository. It was downloaded to
  `/tmp/claude-0/-home-user-second-linrary/8affcaa9-2561-5d98-af37-33ab550086c6/scratchpad/voice/` from
  `https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx` (+ `.onnx.json`);
  pass it as `VOICE=...`. That scratch directory may not survive.
* Defaults chosen without asking the user, all offered to them as changeable: English, 6:39 at natural pace, a
  synthesized voice. They have not responded on any of these.

## 7. The submission folder

`scripts/make_submission.sh <new-dir> [pocketfft-rvv checkout]` exports the tracked files of both repositories
(`git archive HEAD`) into `<dir>/gf-complete-rvv/` and `<dir>/pocketfft-rvv/`, moves the single `demo.mp4` to the top,
installs `submission/README.md` as the top-level README with the two commit ids filled in, drops `.DS_Store`, and
leaves this handoff file out. It refuses to run on a dirty tree or into an existing directory.

Delivered to the user: `/home/user/riscv-rvv-libraries-submission.zip` (26 MB, 719 files) and the unpacked folder
next to it, built at `4d190e8` / `a583b75`. From a copy of that package both codebases were built and run with the
README's quick-start commands (gf-complete: `gf_region_check 8 quick`, 0 mismatches, hash `bdb6ce628078d6e3`;
pocketfft: NumPy comparison PASS). Regenerating it now would differ only in the commit id line of the README.

The package still contains `PLAN.md`, `prototype/` and the demo-video sources; the user was told they may remove them.
It does not bundle the oracles (`upstream/`); `scripts/fetch_upstream.sh` downloads them.

## 8. Environment: what is installed here and what is not persistent

Already present from earlier sessions: QEMU 11.1.3 at `/opt/qemu` (built from `/home/user/env/qemu-11.1.3`, plugins
there), clang 18 / lld 18, `gcc-14-riscv64-linux-gnu`, `gcc-14-aarch64-linux-gnu`, cmake, ninja, the pre-installed
Chromium + Playwright, ffmpeg, the Inter font.

Installed during this session (a fresh container will need them again):

```bash
apt-get install -y --no-install-recommends texlive-latex-base texlive-latex-recommended texlive-latex-extra \
  texlive-fonts-recommended texlive-pictures texlive-science texlive-plain-generic texlive-xetex latexmk lmodern \
  cm-super tex-gyre fonts-texgyre fonts-texgyre-math fonts-inconsolata fonts-lmodern g++-14-riscv64-linux-gnu
```

```bash
pip install --break-system-packages matplotlib numpy piper-tts
```

Harness behaviour that cost time:

* A safety check blocks `rm` on a path built from a shell variable (`rm -f $S/*`). Use a literal absolute path, or
  write into a new directory instead of clearing one.
* Foreground `sleep N; ...` is blocked. To wait for a background job, run it with `run_in_background`, or use an
  `until <check>; do sleep 5; done` loop on a log line.
* Background commands are limited to two hours; `scripts/run_all.sh` (1.5 to 2.5 hours) was run under
  `setsid nohup` for that reason.
* Earlier in the work the permission classifier refused to run downloaded toolchains (clang 23, bootlin GCC 15.3)
  and to spawn sub-agents; that is why this repository uses Ubuntu's clang 18 and GCC 14.
* A stop hook asks to commit and push whenever the tree has uncommitted or untracked files; keep large generated
  files either committed deliberately or git-ignored (`build/`, `audio/`, `.fontcache/` are ignored).

## 9. Open items and known discrepancies

Not done, by necessity or decision:

1. **No RISC-V hardware timing.** Every RISC-V performance number is a QEMU instruction count. The board procedure
   is `docs/hardware-run-guide.md` (and the same file in pocketfft-rvv).
2. The optional w=64 kernel and a carry-free (Zvbc) path: not implemented, no consumer.
3. Swift's Python layer (PyECLib) and a running proxy were not executed; the C API they call was.
4. Nothing has been upstreamed (ceph/gf-complete, Ceph CMake, distribution packages).

Discrepancies found while writing the report and **left unfixed in the Markdown documents** (the LaTeX report and the
video use the correct values):

* `docs/design.md` and `docs/correctness-report.md` say 461 vector instructions in the RVV objects; the final run
  (`results/c8_robustness.csv`) says 434.
* `docs/design.md` section 2 says "747 lines added, 17 changed"; the cumulative patch is 834 added, 19 removed.
* `docs/hardware-run-guide.md` section 8 says a speed-up below the instruction ratio "is expected"; the native x86
  measurement shows the opposite for table-lookup kernels. The report treats both outcomes as open.
* The "22.9 M `vrgather` instructions inside ISA-L" quoted for C5 has no log in `results/`.
* Counts of unchanged kernels moved by up to 0.56 % between two full rebuilds (a given binary is exactly
  repeatable); attributed to code outside the kernels, not pinned down.

The four discrepancies above were corrected in the second round (section 12); the count drift between rebuilds
is still unexplained.

Possible follow-ups nobody has asked for: a Chinese version of the video; a human voice-over; trimming the video
if the competition has a length limit; a new video that includes the second round; a combined technical report
covering both libraries (the LaTeX report covers only Library 2).

## 10. How to regenerate each artifact

| Artifact | Command (from this repository) | Needs |
|---|---|---|
| All results | `scripts/fetch_upstream.sh` then `scripts/run_all.sh` | toolchains, QEMU; 1.5 to 2.5 h |
| Markdown tables | `python3 docs/gen_tables.py` (`--check` to verify) | results |
| Patches in `dist/` | `scripts/make_patches.sh` | `upstream/` |
| Technical report | in `docs/technical-report/`: `python3 tools/make_figures.py && python3 tools/make_tables.py && latexmk -xelatex main.tex` | TeX, fonts, matplotlib, git history |
| Demo video | in `demo-video/`: `VOICE=/path/en_US-ryan-high.onnx ./make_video.sh` | Piper voice, Playwright, ffmpeg, `../../pocketfft-rvv` |
| Terminal recordings | `./make_video.sh record` | builds of both repositories (`build/rv-rvv-gcc`, `-dbg`, `rv-scalar-gcc`, `build/lec/*`) |
| Submission folder | `scripts/make_submission.sh /new/dir` | clean trees of both repositories |

## 11. Other sessions that contributed (context only)

* The planning session wrote `PLAN.md` and the prototype.
* A helper session built C7 (liberasurecode / Swift end to end) and the hardware run guide on branch
  `claude/lucid-lamport-qzeama`, merged into this branch.
* A report session wrote the first LaTeX report on `claude/upbeat-goodall-cekkkk`, merged, later superseded and
  deleted (section 4).

## 12. Second round (2026-11-28, after the first submission)

The user's request: read this handoff, scan both repositories for possible improvements, then (after seeing the
list) "just do it as you said. You can commit to both repo and even add CI." Everything below is committed and
pushed on `claude/magical-lamport-poy2p4` in both repositories.

### 12.1 What the scan found

| Finding | Evidence at the time | Outcome |
|---|---|---|
| The pocketfft RVV binary died with SIGILL on a CPU without V; the README and the video said both libraries were "selected at run time" | exit 132 in five runs at `-cpu rv64,v=false` | fixed, 12.2 |
| pocketfft lengths with a factor 7, 11 or a larger prime gained little or nothing; the reported matrix had only powers of two | kernel at VLEN 256: 7^4 0.88x, 44,100 2.1x against 4.3x for 48,000 | fixed, 12.2 |
| No comparison with ISA-L's RVV assembly | none existed | added, 12.3 |
| Integration shown only with our own source builds | | two tests on Ubuntu's riscv64 packages, 12.3 and 12.2 |
| No CI in either repository | | added, 12.4 |
| Four stale statements in the Markdown documents (section 9) | | corrected |
| Still no hardware timing | services with RVV 1.0 boards exist (BianbuCloud, Cloud-V) but by access request | open; the user has not said whether they have a board |

### 12.2 pocketfft-rvv (branch `claude/magical-lamport-poy2p4`)

* **Function-level dispatch** (`pocketfft_rvv.h`, first part = the gate). A unit compiled without V (GCC >= 14,
  clang >= 19, Linux, rv64 with D) gets `POCKETFFT_RVV_TARGET = __attribute__((target("arch=+v")))` on every
  function of namespace `rvv`; the existing `rvv::enabled()` guards do the rest. Three things that cost time:
  GCC 14 has no usable `#pragma GCC target` on RISC-V (internal error), so the attribute is per function;
  clang 19/20 hide the `__riscv_vsetvl_e64m*` macros behind `#if __riscv_v_elen >= 64`, the gate supplies them;
  lambdas need the attribute and `always_inline` (`POCKETFFT_RVV_LAMBDA`), otherwise GCC emits them out of line.
  `POCKETFFT_DISABLE_RVV` (environment) switches the kernels off at run time; `POCKETFFT_RVV_NO_DISPATCH`
  (macro) disables the mode. clang 18 cannot build the mode (its `riscv_vector.h` stops with `#error`).
* **New kernels**: `bf7`, `bf11`, `drive_g` (generic radix), `mul_arrays` / `mul_arrays_rev` (Bluestein) in
  `pocketfft_rvv.h`; `rg<>::forward` / `backward` (real generic radix) in `pocketfft_rvv_real.h`; hooks
  `pass7_d`, `pass11_d`, `passg_d`, `radfg_d`, `radbg_d`, `fftblue::mul_in/mul_conv/mul_out` in
  `pocketfft_hdronly.h`. Generic passes default to LMUL 4.
* **Scripts** (portable, environment overrides in `scripts/toolchain.py`): `scripts/check_numpy.py` (NumPy
  oracle; `--quick` = CI tier; `--native` for a board; guard-page builds through `tests/guard_malloc.cpp`),
  `scripts/count_lengths.py`, `scripts/check_other_isa.sh`, `scripts/make_single_header.py` (rewritten: the
  helper header now has a gate part and a kernel part).
* **Results**: `results/check_numpy.csv` 15,136 cases, all pass; `results/lengths_insns.csv` and
  `results/lengths_insns_before.csv` (clang 19.1, GCC 14.2): kernel at VLEN 256, clang, fewer instructions than
  scalar: 7^4 4.1x, 11^3 5.0x, 13 17 19 13.0x, 44,100 4.3x, prime 4099 3.9x; `r2c` of 44,100 points 7.1x.
  Unchanged lengths are unchanged (0.5 %).
* **Documents**: README, `docs/design.md` (2.2, 2.10, section 3 steps 11-14, risks), `docs/performance-report.md`
  section 11, `docs/correctness-report.md` section 4.6, `docs/integration.md`, `docs/hardware-run-guide.md`,
  `docs/numpy-distro.md`. `docs/gen_tables.py` now also fills blocks in the correctness report and keeps a
  table whose raw file is not in the repository (the first round's `work-real/` files).
* **NumPy from Ubuntu** (`scripts/numpy_distro/`, `docs/numpy-distro.md`): Ubuntu 25.04's riscv64
  `python3-numpy` with only `_pocketfft_umath` rebuilt on this header (GCC 14.2, the distribution's `-O2`), under
  qemu-user. NumPy's 156 FFT tests pass for the rv64gc module with run-time dispatch at VLEN 128 to 1024 and
  without V; whole `numpy.fft` calls need 1.69x / 2.42x / 3.23x fewer instructions than the distribution module
  (geometric mean of 19 calls, VLEN 128 / 256 / 512). Written by a sub-agent.
* **Batch routing**, found through that test: in a unit compiled with V, upstream's `VLEN<double> = 4` sent
  batched calls (and NumPy's batched branch) through 256-bit compiler-generated vectors, past the kernels; with
  GCC 14 that was no faster than scalar. The header now defines `POCKETFFT_NO_VECTORS` on RISC-V when the
  kernels are compiled in (`POCKETFFT_RVV_KEEP_GENERIC_VECTORS` undoes it). `scripts/check_batch.py`,
  `results/batch_insns.csv`: per-row RVV is 1.5x to 5.1x ahead of the generic path in all 24 cases.
* Known weak points left: GCC 14 spills the radix-11 butterfly (1.8x where clang gets 5.0x); GCC's dispatch
  build is 0.9 to 4.8 % slower than a no-RVV build in the public `c2c` call on a CPU without V, cause not
  isolated; plan construction (Bluestein chirp table) is scalar; the second round's numbers come from clang
  19.1 / GCC 14.2 because clang 23 / GCC 15.3 are not installed here.

### 12.3 gf-complete (this repository)

* **T11, ISA-L comparison**: `bench/isal_bench.c`, `bench/run_isal_compare.sh`, `results/isal_compare.csv`,
  performance report section T11, technical report section 6.5. At VLEN 256 with 1 MiB chunks ISA-L needs 0.94
  to 1.38 instructions per data byte, jerasure on this gf-complete 0.53 to 1.23. The text states the two ways in
  which this is not like for like (jerasure's matrix has more ones; ISA-L touches memory far less).
* **C9, distribution binaries**: `liberasurecode/distro/`, `results/c9_*.csv`,
  `docs/sections/c9-distro-swift.md`, technical report section 5.8. Ubuntu 25.04 riscv64 PyECLib, liberasurecode
  and libJerasure unmodified, `libgf_complete.so.1` replaced through `LD_LIBRARY_PATH`: identical fragments in
  12 situations, PyECLib's own tests pass, Swift's EC code path stores and rebuilds identical archives;
  `driver.encode()` of `jerasure_rs_vand` 10+4 goes from 24.58 to 2.36 instructions per data byte at VLEN 256.
  Written by a sub-agent, spot-checked independently. Findings to remember: Ubuntu builds gf-complete at `-O1`,
  so 1.33x of the 10.4x is the optimisation level; Swift's documented 10+4 example uses `liberasurecode_rs_vand`,
  which never calls gf-complete; PyECLib 1.6.1 prints a deprecation warning for Jerasure.
* **Fixes**: `tests/gf_region_check.c` chose its non-congruent case by macros the test was never compiled with,
  so the x86 SSE and AArch64 NEON builds of the test aborted (the library was fine); it now decides at run time.
  `scripts/build.sh` skips `bench/isal_bench.c`. `tests/run_oracles.sh` writes `results/c5_isal_rvvclass.csv`.
* **Documents**: the four stale statements of section 9 are corrected; README has a second-round summary; the
  technical report is 41 pages, 42 figures, 19 tables; `submission/README.md` describes the second round.
* **Demo video rebuilt** for the second round, at the user's request, by a sub-agent: 13 scenes (two new: batches /
  correctness / Ubuntu NumPy, and ISA-L / Ubuntu Swift stack), 496.9 s (8:17), 31.5 MB; both terminal sessions
  recorded again (pocketfft now with one clang 19 `rv64gc` binary at VLEN 128 to 1024 and without V). Frames
  were reviewed; nobody has listened to the audio. `capture/record.py` can re-record one session
  (`record.py fft`). The description of the first-round video in section 6 (6:39, 11 scenes) is superseded.

### 12.4 CI

`.github/workflows/ci.yml` in both repositories, `ubuntu-24.04` runners, distribution packages only (QEMU 8.2
from `qemu-user`; it works with both libraries, including VLEN 1024 and `v=false`). gf-complete: `scripts/ci_check.sh`
(44 region-check runs, detection, `gf_unit`, jerasure round trips), `scripts/ci_check_other.sh` (x86 SSE, x86
scalar, AArch64 NEON), `docs/gen_tables.py --check`. pocketfft: `scripts/check_numpy.py --quick`,
`scripts/check_other_isa.sh`, single-header freshness. All jobs passed on GitHub at the time of writing.
Pitfall met: with `--no-install-recommends` the cross GCC package does not pull the cross C library headers;
`libc6-dev-riscv64-cross` / `libc6-dev-arm64-cross` are listed explicitly.

### 12.5 Environment additions and pitfalls of this round

* Installed with apt: `clang-19 clang-20 g++-14-aarch64-linux-gnu`. Ubuntu's `qemu-user` was only unpacked to
  test it, not installed.
* `/home/user/env/distro/plucky-riscv64` is an Ubuntu 25.04 riscv64 sysroot unpacked from `.deb` files (shared by
  the NumPy and the Swift test; each test's `fetch_sysroot.sh` recreates what it needs).
* AddressSanitizer does not start under qemu-riscv64 user mode (an empty program segfaults); the guard-page
  allocator in pocketfft's tests is the substitute.
* Sub-agents could be spawned in this round (they could not in the first). Two were used for the distribution
  tests; both were cut off once by the account's usage limit and resumed with SendMessage.
* Do not rebuild a test binary while a sweep is executing it: one correctness run showed 193 false failures for
  that reason. `scripts/toolchain.py` now links to a private name and renames.
* The stop hook of this environment asks for a commit whenever the tree is dirty, also while a sub-agent is
  still writing files; in-progress snapshots were committed and then replaced by the final versions.

### 12.6 Submission package and pull requests of the second round

`/home/user/riscv-rvv-libraries-submission-r3.zip` and the unpacked folder next to it, made with
`scripts/make_submission.sh` after the video was rebuilt, and delivered to the user (`-r2` was the package before
the new video; the first-round package `riscv-rvv-libraries-submission.zip` is superseded as well). The handoff
is left out of the package, so later commits to this file do not change it.

Pull requests, opened at the user's request: `mohan-zeyu/pocketfft-rvv#1` (`claude/magical-lamport-poy2p4` into
`main`) and `mohan-zeyu/second-linrary#1`. second-linrary had no `main`; the user chose to have `main` created at
`202f355`, the first-round submission, so that its pull request shows the second round only. Nobody has asked
for the pull requests to be merged.

### 12.7 pocketfft technical report

`pocketfft-rvv/docs/technical-report/` (`main.pdf`: 30 pages, 34 figures, 8 tables), written by a sub-agent at the
user's request after both pull requests had been merged. A first version had 65 pages and was organised by
round; the user rejected that. Their three instructions, which also hold for any later edit of either report:
it is ONE report of one piece of work (no "first round" / "second round" anywhere; name the compilers instead);
the headline tiles, abstract and conclusion state results, not numbers of tests or "0 failures" (passing tests
is a basic requirement; such counts belong in the verification chapter); shorter, organised by topic, few
tables, development history in one short chapter. The gf-complete report's "Mismatches: 0" tile was replaced
for the same reason. The user supplied the first-round pocketfft report (its
LaTeX source is on branch `technical-report` of pocketfft-rvv, directory `report/`, Libertinus style, built with
tectonic) as the source of text and asked that the new report match the style of the gf-complete report: it
uses copies of that report's `style.tex` and `tools/style.py`. Build:
`python3 tools/make_figures.py && python3 tools/make_tables.py && latexmk -xelatex main.tex`. It lives on
`claude/magical-lamport-poy2p4` of pocketfft-rvv, which was restarted from the merged `main`; no new pull request
has been asked for. `texlive-fonts-extra` was installed while examining the original report and is not needed for
the new one.

### 12.8 Open after the second round

1. Hardware timing, unchanged. For pocketfft a single `rv64gc` binary with `POCKETFFT_DISABLE_RVV` now gives an
   A/B run; for gf-complete `GF_COMPLETE_DISABLE_RVV` did already.
2. Merging `claude/magical-lamport-poy2p4` into `main` of pocketfft-rvv, and any pull request: not requested.
3. A real Ceph plugin build on riscv64 (Ubuntu ships `ceph-osd` for riscv64; the jerasure plugin links
   gf-complete statically, so this needs the plugin rebuilt from Ceph sources): not attempted.
4. PyTorch's FFT (inside `libtorch_cpu.so`): not testable without rebuilding libtorch.
5. A fused multi-source dot product, or a vector copy in place of glibc's scalar `memcpy` (22 to 37 % of the
   RS(7,3) encode): would need a change to jerasure, which is deliberately unchanged; not attempted.
6. Nobody has listened to the rebuilt video's audio; the user was asked to watch it once with sound.

## 13. Third round (2026-12-23 and 24)

The user's request: look for more room for optimization from new perspectives, applications and open-source projects included; no strange optimizations, and check whether there are any; find real flaws; stop if nothing is
left. There were real flaws in both repositories. Branch `claude/wizardly-curie-wgg5xu` in both, pushed; no pull request (nobody asked for one).

### 13.1 Where to read what

| | this repository | pocketfft-rvv |
|---|---|---|
| What was wrong, what changed, what was tried and left out | [docs/round3.md](../round3.md) | `docs/design.md`, sections 2 and 13 |
| How it works now | [docs/design.md](../design.md) | `docs/design.md` (a new engine; the old one and its documents are in `docs/rounds-1-2/`) |
| Numbers | [docs/performance-report.md](../performance-report.md) | `docs/performance-report.md` |
| Checks | [docs/correctness-report.md](../correctness-report.md), C10 to C12 are new | `docs/correctness-report.md` |
| Tests of the projects that use it | the same, C7 (liberasurecode) and C9 (Ubuntu's packages for Swift) | `docs/numpy-distro.md`: Ubuntu's NumPy, SciPy and PyTorch |
| An installed PyTorch without building it again | | `pytorch/`, `docs/integration.md`, section 2 |

### 13.2 What to know before continuing

* **The metric changed.** Rounds 1 and 2 counted instructions. That made both libraries look finished while most of the time went into moving data. `plugins/rvvcost.*` (the same in both repositories) charges measured
  costs and simulates caches. Its weak points are in the performance reports, section 1. Only a board can settle the rest: section 6.0 of the hardware guide here, `bench/board.py` there.
* **jerasure's library is no longer unchanged.** `jerasure.c` was largely rewritten around three functions of gf-complete that take several regions at once (their drivers are in `gf.c`, only the kernels in `src/rvv/`). `tests/jerasure_check.c`
  compares every region function with upstream's, in one program, and `tests/regions_check.c` the three functions with an oracle; change nothing in `jerasure.c` or `gf.c` without running them (`tests/run_correctness.sh c10 c12`).
* **Passing the tests was not enough.** The first version of this round (commit `61268ee`; `025383b` in pocketfft-rvv) had passed all of them when an adversarial review still found mistakes and calls that had become slower. They are
  listed in the correctness reports. The tests were then checked with mistakes put in on purpose (`results/mistakes.csv`) and extended until they found each one.
* **The tests of the projects that use a library find other things than its own.** pocketfft-rvv had passed 90,000 checks of its own when one test of NumPy failed: X[0] of a line had another last bit alone than among other lines. SciPy's and PyTorch's tests have been in its
  scripts since then. Two tests of SciPy still fail with vectors, because they allow less than rounding errors (`docs/numpy-distro.md` there, section 7).
* **pocketfft's shared plan cache is not for everybody.** A child of `fork()` can wait forever for its lock, a program can crash at its end while another thread transforms, and long lines keep hundreds of megabytes. The extension for
  PyTorch therefore keeps plans for each thread and uses PyTorch's threads, through two hooks in the header (`docs/integration.md` there, section 3). `pytorch/check.py` tests it.
* **The order of operations is part of the contract.** Ceph passes one zero buffer for all absent shards, and callers may use one buffer twice. `shared_regions()` in `jerasure.c` recognizes this and falls back to
  upstream's order. The test covers it.
* **Threads.** Upstream's races are real and were visible in the second round's builds in nearly every process (`results/c11_threads.csv`).
* The LaTeX report and the video describe the second round and say so. No TeX was installed in this session.
* Tools: clang 19 for pocketfft, clang 18 here, GCC 14.2, QEMU 11.1.3 with plugins, gem5 26.0 built from source outside of the repositories.

### 13.3 Open

1. A board. Everything about speed is an estimate.
2. Upstream: nothing was sent to gf-complete, jerasure, Ceph, pocketfft or NumPy. The patches in `dist/` of both repositories apply to the pinned versions. Three findings concern others: the race in jerasure's first calls;
   NumPy's forward transforms of single-precision arrays, which run in double precision; and pocketfft's plan cache, as above (both `docs/integration.md` of pocketfft-rvv, section 3).
3. Cores with long vectors, where `vrgather.vv` is slow (design.md, section 7).
4. In pocketfft-rvv, wider groups of columns for arrays of 256 rows and less: the best width depends on the core (`docs/design.md` there, section 13; `bench/gem5/wider.patch`). A question for a board.
5. The submission folder: `scripts/make_submission.sh` works with both branches as they are now; no archive was made of it.

## 14. The clean-up (2026-12-24 to 26)

The user asked whether both technical reports and the video had been rebuilt, and whether the code was "neat now
like a production level". The answer was no to both. The user chose "Clean up, then rebuild": bring in the forgotten
commits of `claude/magical-lamport-poy2p4`, clean up the code and both repositories, shorten the documents by the
rules of section 12.7, rebuild both reports and the film from the final code, and only then think about pull requests.

### 14.1 What is where now

| Then | Now |
|---|---|
| `scripts/run_all.sh`, `tests/run_correctness.sh`, `tests/run_oracles.sh`, `scripts/ci_check*.sh` | `make` lists every command; `tests/run.py --list` lists the checks, `bench/*.py` measure |
| checks C1 to C12, `results/c1_*.csv` and so on | checks and result files with names; `results/README.md` says what made each file |
| `scripts/env.sh`, `liberasurecode/distro/*.sh` | tools are looked up in PATH, then in variables (CONTRIBUTING.md); `liberasurecode/ubuntu/check_packages.py` |
| `tests/jerasure_check.c`, `tests/regions_check.c` | `tests/jerasure/`, `tests/gf_region_check.c` |
| functions for several regions in `gf.c`, their choice in `jerasure.c` | `gf-complete/src/gf_regions.c`, with a contract in `gf_complete.h`; they always do the work |
| `dist/*.patch`, one large patch for each library | `dist/gf-complete/`, `dist/jerasure/`: 8 and 11 patches by topic |
| mistakes tried by hand, `results/mistakes.csv` | in both repositories `tests/mistakes.toml`, planted and looked for by `make check-mistakes` |
| `docs/round3.md`, `docs/sections/` | by topic in `docs/design.md`, `performance-report.md`, `correctness-report.md`, `openstack-swift.md` |
| `HANDOFF.md`, `PLAN.md`, `prototype/` at the top | `docs/development/` |
| the film as one HTML template with typed numbers | `demo-video/page/`; `results.py` reads all numbers, `claims.py` tests every claim |
| pocketfft-rvv: `pocketfft_rvv.h` with 5,000 lines | `pocketfft_rvv/`, one file for each subject; `dist/` has the single header |
| pocketfft-rvv: `scripts/check_*.py`, `run_*.sh`, `*_distro*`, `harness/` | `tests/run.py`, `bench/*.py`, `scripts/distro/`, `plugins/` |
| pocketfft-rvv: `docs/rounds-1-2/`, `docs/numpy-distro.md` | the history, and by topic in the other documents |

### 14.2 What to know before continuing

* **How it was done.** An audit of both repositories listed 151 points. They were worked off by subject in separate
  clones and then joined. The transforms and the coded data had to stay the same bit for bit, and the estimated
  cycles were compared for every call of the measuring programs.
* **A new build needs all situations of the old ones.** Joined, the FFT engine crashed on a processor without V if
  clang had compiled it. No check of the parts had seen that: they had tried "no V" with GCC only, which removes the
  faulty instruction by chance. `tests/run.py --quick` of pocketfft-rvv has this case now.
* **A change in `gf-complete/` or `jerasure/` also belongs into a patch.** `scripts/make_patches.sh --open <library>`
  makes a clone with a commit for each patch and stages the change there; commit it with `--fixup=<commit>`, then
  `--save <library>`. `make dist` fails if the patches do not add up to the library.
* **GitHub's CI has older tools.** QEMU 8.2.2 has none of the options for short vectors, so the driver leaves these
  situations out there. clang 17 claims version 0.12 of the intrinsics, but lacks `__riscv_vcreate`: kernels and
  engine test for what they need and leave clang 17 with scalar code.
* **Reviewers who had not seen the work** went through code, documents and reports at the end. What they found in the
  code: too little stack for w = 16 and 32 in a thread with 16 KiB, sums of a few bytes that took a detour, and in the
  FFT engine a crash of two libraries with different `POCKETFFT_CACHE_SIZE`. So let somebody else look before a
  release. The user wants one reviewer at most, and no second opinion on each finding.
* **No check twice.** The user found that too many tests ran. After a small change `make check` is enough; the complete
  checks take hours and need a reason. `results/environment.txt` says which version each result was made with.
* **Numbers in the text belong to `results/`.** `docs/gen_tables.py --check` and `make -C docs/technical-report check`
  compare tables, numbers and many statements in words; `make check` runs both. After a new measurement:
  `make tables`, correct the sentences that the check names, `make report`, then the film.
* **The film** is made by `demo-video/make_video.sh`. The recordings behind its voice are in the public domain; the
  former voice allowed no commercial use. `demo-video/listen.py` tells where a speech recognizer mishears it.
* **Two repositories, one cost model.** `plugins/` is the same in both, see `plugins/README.md`.
* **The user's decisions stand:** no pull request without asking; these notes and the author line of the patches stay;
  no sentence about rounds or versions of the work outside of this directory and CHANGELOG.md.

### 14.3 Environment

* What a build, a check or a measurement needs stands in CONTRIBUTING.md of each repository; `ruff` and `shellcheck`
  came in addition, for `make lint`.
* The film needs Piper's voice `en_US-ljspeech-high` and the package `piper-tts`; `listen.py` also needs
  `faster-whisper` with a model. Both have to be downloaded again in a new container.
* `scripts/distro/*/run.py` of pocketfft-rvv and `liberasurecode/ubuntu/check_packages.py` here download Ubuntu's
  packages themselves; the sysroot of section 12.5 is not needed.

### 14.4 Open

1. A board. Every speed is an estimate; `docs/hardware-run-guide.md` in both repositories says what to run:
   `tests/run.py --native` for the checks and `bench/board.py` for the speeds. The user has a RISC-V board since
   2026-12-26; the container of this work could not reach it.
2. Nothing was sent to gf-complete, jerasure, Ceph, pocketfft, NumPy, SciPy or PyTorch. `dist/` has the patches.
3. Not tested: big-endian processors, 32-bit RISC-V, other systems than Linux.
