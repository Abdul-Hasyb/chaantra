"""Small sound effects made on the spot (no files to download): a paper swish on a cut, a pop when
a picture appears, a whoosh, a stamp, a deep hit, a chime, a marker stroke, a riser before a reveal.
Mixed quietly under the voice. The recipes follow the procedural Foley of doorlessai/explainer-video
(MIT, core/audio/synth_audio.py), rewritten with NumPy only (no SciPy)."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from .sound import loudness

RATE = 48000
UNDER_VOICE = 10.0  # every effect sits this many LU under the voice


def level(x, target):
    """Bring one effect to the target loudness, hold back its peaks softly, and settle it there."""
    if not len(x) or np.abs(x).max() < 1e-6:
        return x
    for _ in range(2):
        x = x * 10 ** ((target - loudness(x)) / 20)
        ceil = 10 ** ((target + 13) / 20)  # sudden peaks: at most 13 dB over the effect's own loudness
        a = np.abs(x)
        knee = 0.6 * ceil
        x = np.where(a > knee, np.sign(x) * (knee + (ceil - knee) * np.tanh((a - knee) / (ceil - knee))), x).astype(np.float32)
    return x


def _band(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    """Keep only the frequencies between lo and hi (Hz)."""
    f = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / RATE)
    soft = np.clip((freqs - lo * 0.8) / (lo * 0.2 + 1), 0, 1) * np.clip((hi * 1.25 - freqs) / (hi * 0.25 + 1), 0, 1)
    return np.fft.irfft(f * soft, n=len(x))


def _norm(x: np.ndarray) -> np.ndarray:
    m = np.abs(x).max() or 1.0
    return x / m


def make(name: str, seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if name == "whoosh":
        n = int(0.36 * RATE)
        t = np.linspace(0, 1, n)
        return _norm(_band(rng.standard_normal(n), 220, 2600)) * np.sin(np.pi * t) ** 1.8 * 0.5
    if name == "pop":
        n = int(0.11 * RATE)
        t = np.arange(n) / RATE
        freq = 160 + 460 * np.exp(-t * 42)
        return np.sin(2 * np.pi * np.cumsum(freq) / RATE) * np.exp(-t * 32) * 0.55
    if name in ("swish", "paper_flip"):
        n = int(0.19 * RATE)
        t = np.linspace(0, 1, n)
        return _norm(_band(rng.standard_normal(n), 1200, 7500)) * np.exp(-((t - 0.22) ** 2) / 0.035) * 0.4
    if name == "marker":
        n = int(0.28 * RATE)
        t = np.linspace(0, 1, n)
        return _norm(_band(rng.standard_normal(n), 1600, 6200)) * np.sin(np.pi * t) ** 0.7 * 0.25
    if name == "riser":
        n = int(0.85 * RATE)
        t = np.linspace(0, 1, n)
        freq = 140 * (4.2 ** (t ** 1.7))
        shimmer = _norm(_band(rng.standard_normal(n), 400, 4500)) * t ** 2.2 * 0.35
        return (np.sin(2 * np.pi * np.cumsum(freq) / RATE) * 0.55 + shimmer) * t ** 1.6 * 0.45
    if name in ("impact", "sub_drop"):
        n = int(0.58 * RATE)
        t = np.arange(n) / RATE
        freq = 44 + 125 * np.exp(-t * 19)
        punch = rng.standard_normal(n) * np.exp(-t * 85) * 0.25
        return np.tanh((np.sin(2 * np.pi * np.cumsum(freq) / RATE) * np.exp(-t * 6.2) + punch) * 1.35) * 0.7
    if name in ("ding", "chime"):
        n = int(0.65 * RATE)
        t = np.arange(n) / RATE
        return (np.sin(2 * np.pi * 880 * t) * 0.55 + np.sin(2 * np.pi * 1318.5 * t) * 0.3
                + np.sin(2 * np.pi * 1760 * t) * 0.15) * np.exp(-t * 5.8) * 0.45
    if name == "stamp":
        n = int(0.26 * RATE)
        t = np.arange(n) / RATE
        thud = np.sin(2 * np.pi * (65 + 180 * np.exp(-t * 38)) * t) * np.exp(-t * 16)
        snap = rng.standard_normal(n) * np.exp(-t * 95) * 0.45
        return np.tanh((thud + snap) * 1.4) * 0.65
    return np.zeros(1)


_CACHE: dict = {}
_LEVELLED: dict = {}


def track(events: list[tuple[float, str, float]], total: float, out: str, voice: float = -23.0) -> str:
    """Mix (time, sound, volume) events into one mono WAV of `total` seconds. Every effect gets the same
    perceived loudness under the voice (see level); `volume` no longer makes some louder than others."""
    buf = np.zeros(int(RATE * (total + 1)), np.float32)
    last: dict = {}
    for t, name, vol in sorted(events):
        if t - last.get(name, -9) < 0.12:  # the same sound twice at once: once is enough
            continue
        last[name] = t
        if name not in _CACHE:
            m = make(name).astype(np.float32)
            _CACHE[name] = m
        if (name, voice) not in _LEVELLED:
            m = _CACHE[name]
            _LEVELLED[(name, voice)] = level(np.stack([m, m], 1), voice - UNDER_VOICE)[:, 0]
        x = _LEVELLED[(name, voice)]
        i = int(t * RATE)
        if 0 <= i < len(buf):
            j = min(len(buf), i + len(x))
            buf[i:j] += x[: j - i]
    buf = np.clip(np.nan_to_num(buf), -1, 1)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((buf[: int(RATE * total)] * 32000).astype(np.int16).tobytes())
    return out
