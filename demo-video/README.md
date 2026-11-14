# Demo video: RISC-V Vector for pocketfft and gf-complete / jerasure

`demo.mp4` (1920x1080, 30 fps, about 6 min 40 s, English narration with burned-in captions) presents the two
libraries of this work to the judges:

| time | content |
|---|---|
| 0:00 | title, starting point on RISC-V, the four rules both ports follow |
| 0:51 | **pocketfft**: what was added, a live run under QEMU (build, NumPy comparison at VLEN 128/256/512, instruction counts), results |
| 2:56 | **gf-complete / jerasure**: split tables with `vrgather.vv`, a live run (run-time detection, oracle check in seven situations, Ceph's RS(7,3) encode A/B, Swift's default policy), results |
| 5:26 | verification and integration (Ceph, OpenStack Swift), defects fixed |
| 6:05 | what is not shown (no RISC-V hardware), deliverables |

`script.md` is the narration with time codes; `demo.srt` the same as subtitles.

## What is real in it

* **Terminal scenes** show commands that were executed exactly as displayed (`capture/record.py`, output in
  `capture/sessions.json`), in `../../pocketfft-rvv` and in this repository, under `qemu-riscv64` 11.1.3. Only the
  waiting time is cut. The helper functions (`rv`, `norv`, `insn`, `perbyte`, `lec`) and the three small scripts they
  call are in `demo/`.
* **Charts and tiles** are filled by `build_html.py` from the result files of the two repositories
  (`results/*.csv` here; `results/final_insns.csv` and `results/xisa_insns.txt` of pocketfft-rvv).
  pocketfft's chart values are that repository's clang 23 measurements; its live run here uses clang 18 and
  reproduces them within 3 %.
* **Narration** is synthesized (Piper TTS, voice `en_US-ryan-high`); it is not a human recording.

## Rebuild

```bash
./make_video.sh            # audio + timeline, page, frame-accurate render, mux  -> demo.mp4
./make_video.sh record     # the same, re-running the demo commands under QEMU first
```

Pipeline: `narration.py` (text) -> `make_audio.py` (Piper; fixes the timeline from the speech durations) ->
`build_html.py` + `video.template.html` (one seekable page: Web Animations paused and driven by a `seek(t)`
function) -> `render.js` (Playwright/Chromium screenshots every frame that can change, piped to ffmpeg) -> mux.
Requirements: `piper-tts`, `numpy`, the voice model (`VOICE=/path/en_US-ryan-high.onnx`), node with Playwright,
ffmpeg, the fonts Inter and Inconsolata, a checkout of `pocketfft-rvv` next to this repository.
