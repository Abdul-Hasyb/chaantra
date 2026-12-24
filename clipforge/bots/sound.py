"""Sound effects: real recordings, made soft, and all heard equally quiet (assets/sounds/soft).

The recordings are public domain (CC0) and come from sound libraries on GitHub; soft/CREDITS.md names every one of them.
Each was cut to one clean sound, its sharp highs were taken off and its hits held back. Then it was set by how loud the ear
hears it (Zwicker loudness), not by its level: a page, a thud and a rush of air at the same level are far from equally loud.
sounds.json keeps that setting for every file.

A scene asks for a kind of sound ("page"), never for a file: Library.cast() takes the one that wasn't heard for longest.
Musical instruments are left out on purpose."""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np

RATE = 48000
BLOCK = .05  # seconds: how finely the voice is followed
QUIET = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def read(path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"],
                         capture_output=True, check=True, **QUIET).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def kweight(x):
    """What the ear hears: the K-weighting used by loudness meters (BS.1770)."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-i", "-", "-af",
                        "highpass=f=38:p=2,treble=g=4:f=1500:t=s", "-f", "f32le", "-"],
                       input=x.astype("<f4").tobytes(), capture_output=True, check=True, **QUIET).stdout
    return np.frombuffer(p, np.float32).reshape(-1, 2)


def loudness(x, window=0.2):
    """Loudness of the loudest moment (dB)."""
    w = int(window * RATE)
    e = np.cumsum(np.r_[np.zeros(w + 1), (kweight(x).astype(np.float64) ** 2).sum(1), np.zeros(w)])
    return 10 * np.log10(max((e[w:] - e[:-w]).max() / w, 1e-12))


def speech(path) -> tuple[float, np.ndarray]:
    """The narration: its loudness while he is actually speaking (dB), and its power in every 50 ms."""
    k = (kweight(read(path)).astype(np.float64) ** 2).sum(1)
    w = int(BLOCK * RATE)
    p = np.add.reduceat(k, np.arange(0, len(k), w)) / w
    b = p[:len(p) // 8 * 8].reshape(-1, 8).mean(1) if len(p) >= 8 else p  # .4 s at a time
    b = 10 * np.log10(b + 1e-12)
    return float(np.median(b[b > b.max() - 15])), p


def swell(n: int) -> np.ndarray:
    """0 to 1, soft at both ends."""
    return ((1 - np.cos(np.linspace(0, np.pi, n))) / 2).astype(np.float32)[:, None]


class Library:
    def __init__(self, root: Path):
        """root: assets/sounds."""
        self.root = Path(root) / "soft"
        f = self.root / "sounds.json"
        found = json.loads(f.read_text(encoding="utf-8"))["sounds"] if f.exists() else []
        self.sounds = {s["id"]: s for s in found if (self.root / f"{s['id']}.ogg").exists()}
        self.kinds: dict[str, list[str]] = {}
        for s in self.sounds.values():
            self.kinds.setdefault(s["family"], []).append(s["id"])
        self._c: dict = {}

    def get(self, name) -> np.ndarray:
        if name not in self._c:
            self._c[name] = read(self.root / f"{name}.ogg")
        return self._c[name]

    def cast(self, cues) -> list[tuple[float, str, dict]]:
        """Which file plays each cue (moment, kind of sound, options): the one of its kind not heard for longest."""
        heard, out = {}, []
        for at, kind, o in sorted(cues, key=lambda c: c[0]):
            if kind in self.kinds:
                name = min(self.kinds[kind], key=lambda i: heard.get(i, -1.0))
                heard[name] = at
                out.append((at, name, o))
        return out

    def mix(self, cues, total: float, voice, out_path, volume: float = 0.0) -> str:
        """Lay the cues into one track as long as the film. voice: the narration's file; volume: dB more or less for all.
        options: length, fadein, fade (seconds), rate, pan (-1 left .. 1 right), gain (dB)."""
        say, talk = speech(voice)
        n = int(total * RATE)
        buf = np.zeros((n, 2), np.float32)
        for at, name, o in self.cast(cues):
            s, x = self.sounds[name], self.get(name)
            r, loop = o.get("rate", 1.0), s.get("loop")
            if r != 1.0:
                g = np.arange(0, len(x) - 1, r)
                x = np.stack([np.interp(g, np.arange(len(x)), x[:, c]) for c in (0, 1)], 1).astype(np.float32)
            if "length" in o:
                want = int(o["length"] * RATE)
                x = np.tile(x, (want // len(x) + 1, 1))[:want] if loop else x[:want]
            db = say + s["gain"] + volume + o.get("gain", 0.0)
            if not loop:  # in a pause a sound stands alone and seems louder, under the voice it seems quieter
                a = int(max(0.0, at - .1) / BLOCK)
                near = 10 * np.log10(float(talk[a:a + 8].mean() if a < len(talk) else 0) + 1e-12) - say
                db += float(np.interp(near, (-18, -8, 0, 4), (-2.5, -.5, 1.5, 3.0)))
            x = x * np.float32(10 ** (db / 20))
            f, q = (min(int(o.get(k, d) * RATE), len(x) // 2) for k, d in (("fade", .02), ("fadein", .004)))
            if q > 1:
                x[:q] *= swell(q)
            if f > 1:
                x[-f:] *= swell(f)[::-1]
            p = o.get("pan", 0.0)
            if p:
                x *= np.array([np.cos((p + 1) * np.pi / 4), np.sin((p + 1) * np.pi / 4)], np.float32) * 1.414
            i = int((at - (0 if loop else s["sync"] / r)) * RATE)
            if i < 0:
                x, i = x[-i:], 0
            m = min(len(x), n - i)
            if m > 0:
                buf[i:i + m] += x[:m]
        with wave.open(str(out_path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(buf, -1, 1) * 32700).astype(np.int16).tobytes())
        return str(out_path)
