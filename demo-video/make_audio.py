#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-3-Clause
# Copyright (C) 2026 the gf-complete-rvv authors
"""Speak the narration, and lay out the film in time.

The length of the spoken sentences decides when a caption, a picture and a scene begin. Written are
build/narration.wav, build/timeline.json (for the page), demo.srt and script.md. Sentences that were
spoken before are kept in audio/.

  make_audio.py              do all this
  make_audio.py --phonemes   only print how the voice reads each caption

environment variable:
  VOICE    the voice, en_US-ryan-high.onnx of rhasspy/piper-voices, with its .json beside it
"""

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import wave
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

import numpy as np
import onnxruntime
from piper_tts import PiperVoice, SynthesisConfig
from piper_tts.config import PiperConfig

import narration
import speech

HERE = Path(__file__).resolve().parent
CACHE = HERE / "audio"
BUILD = HERE / "build"

PACE = 1.0  # length of the sounds; 1 is the voice's own pace
THREADS = 2

# Seconds of silence.
BEFORE_SCENE, AFTER_SCENE = 0.6, 0.7
BETWEEN_SENTENCES, BETWEEN_CAPTIONS = 0.32, 0.5

LONGEST_CAPTION = 190  # characters: two lines
MARK = re.compile(r"\[(\w+)\]")
STRESS_AND_SPACE = set("ˈˌ ")


class Sentence(NamedTuple):
    samples: np.ndarray
    sounds: list[str]  # the phonemes
    lengths: list[int]  # and how many samples each one takes


# ---- the voice ----


def protobuf_field(number: int, payload: bytes) -> bytes:
    """A field of a protobuf message that holds another message or a string (up to 127 bytes)."""
    return bytes([number << 3 | 2, len(payload)]) + payload


def with_sound_lengths(model: bytes) -> bytes:
    """The model with a second output: the length of every sound, which it calculates anyway.

    A protobuf message is merged with one that is appended to it. The appended one says that the
    tensor w_ceil is an output of the graph: ModelProto.graph (7), GraphProto.output (12),
    ValueInfoProto.name (1).
    """
    return model + protobuf_field(7, protobuf_field(12, protobuf_field(1, b"w_ceil")))


def load_voice(path: Path) -> PiperVoice:
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = THREADS
    session = onnxruntime.InferenceSession(
        with_sound_lengths(path.read_bytes()), options, providers=["CPUExecutionProvider"]
    )
    config = PiperConfig.from_dict(json.loads(Path(f"{path}.json").read_text()))
    return PiperVoice(session=session, config=config)


def phonemes(voice: PiperVoice, text: str) -> str:
    return "".join(sound for sentence in voice.phonemize(text) for sound in sentence)


class Speaker:
    """Speaks sentences, and remembers in audio/ those that it has spoken."""

    def __init__(self, voice: Path) -> None:
        self.voice = load_voice(voice)
        self.manner = f"{voice.name} {PACE}"
        CACHE.mkdir(exist_ok=True)

    def say(self, text: str) -> list[Sentence]:
        name = hashlib.sha256(f"{self.manner} {text}".encode()).hexdigest()[:16]
        path = CACHE / f"{name}.npz"
        if not path.exists():
            self.speak(text, path)
        with np.load(path) as f:
            return [
                Sentence(f[f"samples{i}"], f[f"sounds{i}"].tolist(), f[f"lengths{i}"].tolist())
                for i in range(len(f.files) // 3)
            ]

    def speak(self, text: str, path: Path) -> None:
        arrays = {}
        config = SynthesisConfig(length_scale=PACE, normalize_audio=False)
        for i, chunk in enumerate(self.voice.synthesize(text, config, include_alignments=True)):
            arrays[f"samples{i}"] = chunk.audio_float_array.astype(np.float32)
            arrays[f"sounds{i}"] = np.array([a.phoneme for a in chunk.phoneme_alignments])
            arrays[f"lengths{i}"] = np.array([a.num_samples for a in chunk.phoneme_alignments])
        np.savez(path, **arrays)

    def count_sounds(self, text: str) -> int:
        return sum(sound not in STRESS_AND_SPACE for sound in phonemes(self.voice, text))


# ---- the time line ----


def mark_times(speaker: Speaker, text: str, sentences: list[Sentence], rate: int) -> dict:
    """Seconds from the begin of a caption to each of its marks.

    A mark stands before a word: it belongs behind as many sounds as the text before it has.
    """
    starts = []  # of every sound that is no stress mark, space, begin or end
    time = 0
    for sentence in sentences:
        for sound, length in zip(sentence.sounds, sentence.lengths, strict=True):
            if sound not in STRESS_AND_SPACE | {"^", "$"}:
                starts.append(time / rate)
            time += length
        time += round(BETWEEN_SENTENCES * rate)
    times = {}
    for mark in MARK.finditer(text):
        before = speech.spoken(MARK.sub("", text[: mark.start()])).strip()
        index = speaker.count_sounds(before) if before else 0
        times[mark[1]] = starts[min(index, len(starts) - 1)]
    return times


class Timeline:
    """Scenes, captions and marks, with the audio track that they come from."""

    def __init__(self, speaker: Speaker) -> None:
        self.speaker = speaker
        self.rate = speaker.voice.config.sample_rate
        self.now = 0.0
        self.scenes = []
        self.clips = []  # (second, samples)

    def add_scene(self, name: str, captions: list[narration.Caption]) -> None:
        scene = {"name": name, "start": self.now, "captions": [], "marks": {}}
        self.now += BEFORE_SCENE
        for i, caption in enumerate(captions):
            self.now += BETWEEN_CAPTIONS if i else 0
            self.add_caption(scene, caption)
        self.now += AFTER_SCENE
        scene["end"] = self.now
        self.scenes.append(scene)

    def add_caption(self, scene: dict, caption: narration.Caption) -> None:
        text = MARK.sub("", caption.text)
        if len(text) > LONGEST_CAPTION:
            sys.exit(f"make_audio.py: {len(text)} characters are too long for a caption: {text}")
        sentences = self.speaker.say(speech.spoken(text))
        start = self.now
        for mark, seconds in mark_times(self.speaker, caption.text, sentences, self.rate).items():
            if mark in scene["marks"]:
                sys.exit(f"make_audio.py: scene {scene['name']} has two marks [{mark}]")
            scene["marks"][mark] = start + seconds
        for i, sentence in enumerate(sentences):
            self.now += BETWEEN_SENTENCES if i else 0
            self.clips.append((self.now, sentence.samples))
            self.now += len(sentence.samples) / self.rate
        scene["captions"].append({"text": text, "start": start, "end": self.now})
        self.now += caption.pause

    def track(self) -> np.ndarray:
        """The audio track, with a peak of 1 dB below the maximum."""
        track = np.zeros(int(self.now * self.rate) + 1, np.float32)
        for second, samples in self.clips:
            first = round(second * self.rate)
            track[first : first + len(samples)] += samples
        return track * (10 ** (-1 / 20) / np.abs(track).max())


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((samples * 32767).astype("<i2").tobytes())


# ---- subtitles and script ----


def clock(time: float) -> str:
    """Hours, minutes, seconds and milliseconds as SubRip wants them."""
    seconds, milliseconds = divmod(round(time * 1000), 1000)
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}:{seconds:02d},{milliseconds:03d}"


def subtitles(scenes: list[dict]) -> str:
    captions = [c for scene in scenes for c in scene["captions"]]
    return "\n".join(
        f"{i}\n{clock(c['start'])} --> {clock(c['end'])}\n{c['text']}\n"
        for i, c in enumerate(captions, 1)
    )


def script(scenes: list[dict]) -> str:
    lines = [
        "<!-- Written by make_audio.py from narration.py and the results. -->",
        "# What the film says",
        "",
        "| time | scene | text |",
        "|---:|:---|:---|",
    ]
    for scene in scenes:
        minutes, seconds = divmod(int(scene["start"]), 60)
        text = " ".join(c["text"] for c in scene["captions"])
        lines.append(f"| {minutes}:{seconds:02d} | {scene['name']} | {text} |")
    return "\n".join(lines) + "\n"


def write_files(timeline: Timeline) -> None:
    BUILD.mkdir(exist_ok=True)
    write_wav(BUILD / "narration.wav", timeline.track(), timeline.rate)
    data = {"length": timeline.now, "scenes": timeline.scenes}
    (BUILD / "timeline.json").write_text(json.dumps(data, indent=1))
    (HERE / "demo.srt").write_text(subtitles(timeline.scenes))
    (HERE / "script.md").write_text(script(timeline.scenes))


def print_phonemes(speaker: Speaker, captions: Iterable[narration.Caption]) -> None:
    for caption in captions:
        text = MARK.sub("", caption.text)
        print(f"{text}\n    {phonemes(speaker.voice, speech.spoken(text))}")


def main() -> int:
    summary, _, details = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--phonemes", action="store_true", help="print how the voice reads it")
    args = parser.parse_args()

    path = Path(os.environ.get("VOICE", "en_US-ryan-high.onnx"))
    if not path.exists():
        sys.exit(f"make_audio.py: no voice {path}; VOICE has to name en_US-ryan-high.onnx")
    speaker = Speaker(path)
    wrong = speech.wrong_names(lambda text: phonemes(speaker.voice, text))
    if wrong:
        sys.exit("make_audio.py: the voice mispronounces\n  " + "\n  ".join(wrong))
    scenes = narration.scenes()
    if args.phonemes:
        print_phonemes(speaker, itertools.chain(*scenes.values()))
        return 0

    timeline = Timeline(speaker)
    for name, captions in scenes.items():
        timeline.add_scene(name, captions)
        print(f"{timeline.scenes[-1]['start']:6.1f} to {timeline.now:6.1f}  {name}", flush=True)
    write_files(timeline)
    return 0


if __name__ == "__main__":
    sys.exit(main())
