# Demo video: RISC-V Vector for pocketfft and gf-complete / jerasure

`demo.mp4` (1920x1080, 30 fps, about 8 min 17 s, English narration with burned-in captions) presents the two
libraries of this work to the judges, including the work of the second round (2026-11-28):

| time | content |
|---|---|
| 0:00 | title, starting point on RISC-V, the four rules both ports follow |
| 0:51 | **pocketfft**: every pass has an RVV kernel (complex radix 2/3/4/5/7/8/11 and generic, real radix 2-5 and generic, Bluestein); one `rv64gc` binary that selects the kernels at run time |
| 1:35 | live run under QEMU: one clang 19 build without V, run at VLEN 128-1024 and on a CPU without V, compared with NumPy (n = 44,100 and the prime 4,099); instruction counts for n = 44,100 |
| 2:27 | results: lengths with a factor 7, 11 or a larger prime before and after the second round; powers of two from the first round |
| 3:06 | batched calls, 15,136 transforms against NumPy, Ubuntu 25.04's NumPy with only its FFT module rebuilt |
| 3:50 | **gf-complete / jerasure**: split tables with `vrgather.vv`, a live run (run-time detection, oracle check in seven situations, Ceph's RS(7,3) encode A/B, Swift's default policy), results |
| 6:02 | second-round evidence: Intel ISA-L's RVV assembly (instruction counts, with the caveats), Ubuntu 25.04's Swift stack with only `libgf_complete.so.1` replaced |
| 6:56 | verification and integration (Ceph, OpenStack Swift), CI on GitHub for both repositories, defects fixed |
| 7:40 | what is not shown (no RISC-V hardware), compilers behind the numbers, deliverables |

`script.md` is the narration with time codes; `demo.srt` the same as subtitles.

## What is real in it

* **Terminal scenes** show commands that were executed exactly as displayed (`capture/record.py`, output in
  `capture/sessions.json`), in `../../pocketfft-rvv` and in this repository, under `qemu-riscv64` 11.1.3. Only the
  waiting time is cut. The helper functions (`rv`, `norv`, `insn`, `perbyte`, `lec`) and the small scripts they
  call (`fft_numpy.sh`, `fft_counts.sh`, `ec_check.sh`, `ec_ab.sh`) are in `demo/`. Both sessions were recorded
  again for the second-round version; the gf-complete commands are unchanged.
* **Charts and tiles** are filled by `build_html.py` from the result files of the two repositories; no number in a
  chart is typed by hand. From this repository: `results/*.csv` (including `isal_compare.csv` and `c9_*.csv`).
  From pocketfft-rvv: `final_insns.csv`, `lengths_insns.csv`, `lengths_insns_before.csv`, `batch_insns.csv`,
  `check_numpy.csv`, `numpy_distro_tests.csv`, `numpy_distro_counts.csv`.
* **Compilers.** pocketfft: the second-round numbers (lengths with 7, 11 and primes, batches, NumPy checks) and the
  live run use clang 19.1 (and GCC 14.2 where stated); the powers-of-two chart is the first round's clang 23
  measurement; Ubuntu's NumPy module was rebuilt with GCC 14.2. The live run's counts for n = 44,100 reproduce
  `results/lengths_insns.csv` to within 13 instructions per transform (out of 0.6 to 6.4 million). gf-complete: GCC 14 (and clang 18).
  Counts from different compilers are not compared with each other.
* **Every RISC-V performance number is a QEMU dynamic instruction count**, a trend and not a time; no RISC-V
  hardware was available.
* **Narration** is synthesized (Piper TTS, voice `en_US-ryan-high`); it is not a human recording.

## Rebuild

```bash
./make_video.sh            # audio + timeline, page, frame-accurate render, mux  -> demo.mp4
./make_video.sh record     # the same, re-running the demo commands under QEMU first
python3 capture/record.py fft   # re-record one terminal session only (fft or ec)
```

Pipeline: `narration.py` (text) -> `make_audio.py` (Piper; fixes the timeline from the speech durations) ->
`build_html.py` + `video.template.html` (one seekable page: Web Animations paused and driven by a `seek(t)`
function) -> `render.js` (Playwright/Chromium screenshots every frame that can change, piped to ffmpeg) -> mux.
Requirements: `piper-tts`, `numpy`, the voice model (`VOICE=/path/en_US-ryan-high.onnx`), node with Playwright,
ffmpeg, the fonts Inter and Inconsolata, a checkout of `pocketfft-rvv` next to this repository
(`POCKETFFT_RVV=...`). Recording additionally needs clang 19, the riscv64 binutils, QEMU 11.1.3 with its
`libinsn` plugin, NumPy on the host and the gf-complete builds under `build/` (`rv-rvv-gcc`, `rv-rvv-gcc-dbg`,
`rv-scalar-gcc`, `lec/*`).
