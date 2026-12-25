# The film

`demo.mp4` presents both libraries in about six minutes: 1920 x 1080, 30 frames per second,
spoken in English, with the same words as captions. `demo.srt` has the captions as a file,
`script.md` the whole text with times.

| scene | content |
|:---|:---|
| title, who | the two libraries, the programs that use them, and what they lack on RISC-V |
| measure | why every speed is an estimate, how it is made, and why instruction counts mislead |
| fft_idea, fft_demo, fft_results | three ideas behind the FFT, PyTorch with the extension, estimated speed of whole calls |
| ec_idea, ec_demo, ec_results | erasure codes: small tables and one pass over the memory, an encoder, estimated speed |
| trust, limits, close | how the results were checked, what is not known, where to find everything |

## What is real in it

* **The terminal scenes** show commands that were run exactly like this, and what they printed.
  `capture/record.py` has recorded them; only the waiting time is cut. `demo/` has the small
  programs that they start: `encode.c` encodes a file with the libraries of this repository and with
  upstream's, `riscv64-python3` starts Ubuntu's Python for RISC-V in QEMU, `layer.py` compares
  PyTorch with NumPy, and `cycles.py` runs the encoder under the cost model of
  [`plugins/`](../plugins).
* **Every number**, on the screen and spoken, comes from the result files of both repositories or
  from the recorded sessions. `results.py` reads them. The only exceptions are the pictures that
  explain an idea, such as the matrix of 8 x 8 numbers.
* **Every claim in words**, such as "PyTorch gains most", is tested by `claims.py`.
* **No RISC-V processor was used.** All programs ran in the emulator QEMU 11.1.3, and all speeds are
  estimates. The [performance report](../docs/performance-report.md) says how far to trust them.
* **The voice** is synthetic: [Piper](https://github.com/OHF-Voice/piper1-gpl) with the voice
  `en_US-ljspeech-high`. Bryce Beattie has trained it with the recordings of the [LJ Speech
  dataset](https://keithito.com/LJ-Speech-Dataset/), which are in the public domain.

## How to make it again

```bash
demo-video/make_video.sh          # after new results: numbers, speech, pictures, film
demo-video/make_video.sh record   # the same, and the terminal scenes are recorded again
demo-video/make_video.sh draft    # only build/draft.mp4, small and coarse
```

`make_video.sh --help` lists what has to be set. It needs a checkout of pocketfft-rvv, Python 3.12
with `piper-tts` and `numpy`, the voice, Node.js with Playwright and Chromium, ffmpeg, and the fonts
Inter and Inconsolata. `record` also needs GCC 14 for riscv64, QEMU with plugins, and Ubuntu's
packages of PyTorch for riscv64, which `scripts/distro/torch/run.py cycles` of pocketfft-rvv
unpacks.

The voice is not in this repository. `python3 -m piper_tts.download_voices en_US-ljspeech-high`
downloads its two files from [rhasspy/piper-voices](https://huggingface.co/rhasspy/piper-voices),
directory `en/en_US/ljspeech/high`; `VOICE` names the one that ends in `.onnx`.

| file | what it does |
|:---|:---|
| `narration.py` | the text, with marks at the words where something appears |
| `results.py`, `claims.py` | the numbers, and the test of the claims |
| `speech.py`, `make_audio.py` | names and numbers for the voice; speech, time line, `demo.srt`, `script.md` |
| `page/` | the film as a page; `scenes/` has a file for each scene |
| `make_page_data.py`, `render.js` | the data of the page; pictures of it, and the film |
| `listen.py` | optional: a speech recognizer says where the voice is hard to understand |

To work on a scene, open `page/index.html#42` in a browser: it shows second 42, and the arrow keys
move by a second. `node render.js --shots DIRECTORY ec_idea` takes stills of a scene. To see how the
voice reads the text, run `make_audio.py --phonemes`; it stops if a name would sound wrong.
