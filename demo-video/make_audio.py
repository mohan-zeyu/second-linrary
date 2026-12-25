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
  VOICE    the voice, en_US-ljspeech-high.onnx, with its .json beside it; see README.md
"""

import argparse
import hashlib
import itertools
import json
import os
import re
import sys
import wave
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

import numpy as np
import onnxruntime
from piper_tts import PiperVoice, SynthesisConfig
from piper_tts.config import PiperConfig
from piper_tts.phonemize_espeak import ESPEAK_DATA_DIR, EspeakPhonemizer

import narration
import speech

HERE = Path(__file__).resolve().parent
CACHE = HERE / "audio"
BUILD = HERE / "build"

# For en_US-ljspeech-high.onnx: the length of the sounds, where 1 is the voice's own pace, and how
# much chance varies the sounds and their lengths.
PACE = 0.91
VARIATION = 0.667, 0.333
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


# ---- the length of every sound ----
#
# A voice calculates these lengths, but its model does not return them. The model is a protobuf
# message, in which these functions find the lengths and make them a second output. Piper's
# patch_voice_with_alignment.py does the same with the help of the package onnx.

GRAPH = 7  # in ModelProto
NODE, OUTPUT = 1, 12  # in GraphProto
RESULT, OPERATION = 2, 4  # in NodeProto
NAME = 1  # in ValueInfoProto


def read_varint(message: memoryview, at: int) -> tuple[int, int]:
    """A number of one or more bytes, and the place behind it."""
    value = shift = 0
    while True:
        value |= (message[at] & 0x7F) << shift
        shift += 7
        at += 1
        if message[at - 1] < 0x80:
            return value, at


def read_fields(message: memoryview) -> Iterator[tuple[int, memoryview]]:
    """Number and content of every field of a protobuf message."""
    at = 0
    while at < len(message):
        key, at = read_varint(message, at)
        kind = key & 7
        if kind == 0:  # a number
            end = read_varint(message, at)[1]
        elif kind == 2:  # a string or another message
            size, at = read_varint(message, at)
            end = at + size
        else:  # 8 or 4 bytes
            end = at + (8 if kind == 1 else 4)
        yield key >> 3, message[at:end]
        at = end


def write_field(number: int, content: bytes) -> bytes:
    """A field with a string or another message, of up to 127 bytes."""
    return bytes([number << 3 | 2, len(content)]) + content


def with_sound_lengths(model: bytes) -> bytes:
    """The model with a second output, the result of the only operation that rounds up."""
    graph = dict(read_fields(memoryview(model)))[GRAPH]
    nodes = [dict(read_fields(content)) for number, content in read_fields(graph) if number == NODE]
    names = [bytes(node[RESULT]) for node in nodes if node[OPERATION] == b"Ceil"]
    if len(names) != 1:
        sys.exit("make_audio.py: this voice does not tell how long its sounds are")
    # a message is merged with another one that is appended to it
    return model + write_field(GRAPH, write_field(OUTPUT, write_field(NAME, names[0])))


# ---- the voice ----


class Speaker:
    """Speaks sentences, and remembers in audio/ those that it has spoken."""

    def __init__(self, voice: Path) -> None:
        self.model = with_sound_lengths(voice.read_bytes())
        settings = json.loads(Path(f"{voice}.json").read_text())
        self.config = PiperConfig.from_dict(settings)
        is_american = settings["language"]["code"] == "en_US"
        self.needs_r = is_american and self.config.espeak_voice == "en"
        self.phonemizer = EspeakPhonemizer(ESPEAK_DATA_DIR)
        self.manner = f"{voice.name} {PACE} {VARIATION}"
        CACHE.mkdir(exist_ok=True)

    def start_voice(self, take: int) -> PiperVoice:
        """The voice at the beginning of a take: the same take always sounds the same."""
        onnxruntime.set_seed(take)
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        session = onnxruntime.InferenceSession(
            self.model, options, providers=["CPUExecutionProvider"]
        )
        return PiperVoice(session=session, config=self.config)

    def phonemes(self, text: str) -> list[str]:
        """What the voice reads, for each sentence of a text."""

        def read(variety: str) -> list[str]:
            return ["".join(sentence) for sentence in self.phonemizer.phonemize(variety, text)]

        sentences = read(self.config.espeak_voice)
        if not self.needs_r:
            return sentences
        return [speech.with_r(*pair) for pair in zip(sentences, read("en-us"), strict=True)]

    def say(self, text: str, take: int) -> list[Sentence]:
        phonemes = self.phonemes(text)
        name = hashlib.sha256(f"{self.manner} {take} {phonemes}".encode()).hexdigest()[:16]
        path = CACHE / f"{name}.npz"
        if not path.exists():
            self.speak(phonemes, take, path)
        with np.load(path) as f:
            return [
                Sentence(f[f"samples{i}"], f[f"sounds{i}"].tolist(), f[f"lengths{i}"].tolist())
                for i in range(len(f.files) // 3)
            ]

    def speak(self, phonemes: list[str], take: int, path: Path) -> None:
        arrays = {}
        sound, length = VARIATION
        config = SynthesisConfig(
            length_scale=PACE, noise_scale=sound, noise_w_scale=length, normalize_audio=False
        )
        voice = self.start_voice(take)
        for i, sentence in enumerate(phonemes):
            # double brackets: these are phonemes
            (chunk,) = voice.synthesize(f"[[{sentence}]]", config, include_alignments=True)
            arrays[f"samples{i}"] = chunk.audio_float_array.astype(np.float32)
            arrays[f"sounds{i}"] = np.array([a.phoneme for a in chunk.phoneme_alignments])
            arrays[f"lengths{i}"] = np.array([a.num_samples for a in chunk.phoneme_alignments])
        np.savez(path, **arrays)

    def count_sounds(self, text: str) -> int:
        return sum(sound not in STRESS_AND_SPACE for sound in "".join(self.phonemes(text)))


# ---- the time line ----


def level(sentences: list[Sentence], rate: int) -> float:
    """How loud they are: the root mean square of their louder half, in pieces of 20 ms."""
    samples = np.concatenate([sentence.samples for sentence in sentences])
    size = rate // 50
    pieces = samples[: len(samples) // size * size].reshape(-1, size)
    energies = np.sort((pieces**2).mean(axis=1))
    return float(np.sqrt(energies[len(energies) // 2 :].mean()))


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
        self.rate = speaker.config.sample_rate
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
        sentences = self.speaker.say(speech.spoken(text), caption.take)
        start = self.now
        for mark, seconds in mark_times(self.speaker, caption.text, sentences, self.rate).items():
            if mark in scene["marks"]:
                sys.exit(f"make_audio.py: scene {scene['name']} has two marks [{mark}]")
            scene["marks"][mark] = start + seconds
        gain = 1 / level(sentences, self.rate)  # every caption is as loud as the others
        for i, sentence in enumerate(sentences):
            self.now += BETWEEN_SENTENCES if i else 0
            self.clips.append((self.now, sentence.samples * gain))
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
        print(f"{text}\n    {' '.join(speaker.phonemes(speech.spoken(text)))}")


def main() -> int:
    summary, _, details = __doc__.partition("\n")
    parser = argparse.ArgumentParser(
        description=summary, epilog=details, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--phonemes", action="store_true", help="print how the voice reads it")
    args = parser.parse_args()

    path = Path(os.environ.get("VOICE", "en_US-ljspeech-high.onnx"))
    if not path.exists():
        sys.exit(f"make_audio.py: no voice {path}; VOICE has to name it, see README.md")
    speaker = Speaker(path)
    wrong = speech.wrong_names(lambda name: "".join(speaker.phonemes(name)))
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
