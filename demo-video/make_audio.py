#!/usr/bin/env python3
"""Synthesize the narration (Piper TTS), fix the timeline, write the audio track and the subtitles.

    python3 make_audio.py            -> build/timeline.json, build/narration.wav, demo.srt
Voice model: VOICE=/path/to/en_US-ryan-high.onnx (rhasspy/piper-voices). Segment audio is cached in audio/.
"""
import hashlib, json, os, wave
import numpy as np
from narration import SCENES

HERE = os.path.dirname(os.path.abspath(__file__))
VOICE = os.environ.get("VOICE", "/tmp/voice/en_US-ryan-high.onnx")
LEAD, GAP, TAIL = 0.7, 0.45, 0.9          # seconds: before the first segment, between segments, after the last
RATE = 22050

_voice = None
def synth(text, path):
    global _voice
    if _voice is None:
        from piper import PiperVoice
        _voice = PiperVoice.load(VOICE)
    with wave.open(path, "wb") as w:
        _voice.synthesize_wav(text, w)

def load(path):
    with wave.open(path) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)

os.makedirs(os.path.join(HERE, "audio"), exist_ok=True)
os.makedirs(os.path.join(HERE, "build"), exist_ok=True)
t = 0.0
scenes, clips, subs = [], [], []
for sid, segs in SCENES:
    s0 = t
    t += LEAD
    out = []
    for i, seg in enumerate(segs):
        h = hashlib.sha1((VOICE + seg["say"]).encode()).hexdigest()[:16]
        p = os.path.join(HERE, "audio", h + ".wav")
        if not os.path.exists(p):
            synth(seg["say"], p)
        a = load(p)
        # trim leading/trailing near-silence
        nz = np.nonzero(np.abs(a) > 250)[0]
        a = a[max(0, nz[0] - 800): nz[-1] + 1800] if len(nz) else a
        d = len(a) / RATE
        out.append({"start": round(t, 3), "end": round(t + d, 3), "cap": seg["cap"], "say": seg["say"]})
        clips.append((t, a))
        subs.append((t, t + d, seg["cap"]))
        t += d + seg.get("hold", 0) + (GAP if i < len(segs) - 1 else 0)
    t += TAIL
    scenes.append({"id": sid, "start": round(s0, 3), "end": round(t, 3), "segs": out})
total = t
track = np.zeros(int(total * RATE) + RATE, dtype=np.float32)
for start, a in clips:
    i = int(start * RATE)
    track[i:i + len(a)] += a.astype(np.float32)
peak = np.abs(track).max()
track = (track / peak * 0.89 * 32767).astype(np.int16)
with wave.open(os.path.join(HERE, "build", "narration.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(track.tobytes())
json.dump({"total": round(total, 3), "scenes": scenes}, open(os.path.join(HERE, "build", "timeline.json"), "w"), indent=1)

def ts(x):
    h, r = divmod(x, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"
with open(os.path.join(HERE, "demo.srt"), "w") as f:
    for i, (a, b, c) in enumerate(subs, 1):
        f.write(f"{i}\n{ts(a)} --> {ts(b)}\n{c}\n\n")
words = sum(len(s["cap"].split()) for _, segs in SCENES for s in segs)
print(f"total {total:.1f}s = {int(total // 60)}:{total % 60:04.1f}, {len(subs)} segments, {words} words")
for s in scenes:
    print(f"  {s['id']:12s} {s['start']:7.1f} - {s['end']:7.1f}  ({s['end'] - s['start']:.1f}s)")
