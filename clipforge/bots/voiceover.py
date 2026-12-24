"""Bridge to your own Voiceover Tool (E:/Abdul Haseeb/coding/voiceover-tool).

The tool runs in its own conda environment ("voiceover", Python 3.11) with Kokoro,
Chatterbox (emotion) and the Urdu voices, and serves POST /api/line -> WAV on port 8000.
Chaantra talks to it over HTTP, so the two projects keep their own Python packages.
If it isn't running, Chaantra starts it in the background (no browser window).
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NAME = "Narrator"
ROOT = Path(__file__).resolve().parents[2]

# Shown in the voice list when the tool isn't running yet (Kokoro's English voices).
FALLBACK_VOICES = {
    "American male": ["am_michael", "am_adam", "am_echo", "am_eric", "am_fenrir",
                      "am_liam", "am_onyx", "am_puck", "am_santa"],
    "British male": ["bm_george", "bm_daniel", "bm_fable", "bm_lewis"],
    "American female": ["af_heart", "af_bella", "af_alloy", "af_aoede", "af_jessica",
                        "af_kore", "af_nicole", "af_nova", "af_river", "af_sarah", "af_sky"],
    "British female": ["bf_emma", "bf_alice", "bf_isabella", "bf_lily"],
    "Urdu": ["ur_mms"],
}
FALLBACK_EMOTIONS = {"natural": "Natural", "calm": "Calm", "excited": "Excited",
                     "dramatic": "Dramatic", "intense": "Intense"}


def settings(cfg: dict) -> dict:
    return {"url": "http://127.0.0.1:8000", "dir": None, "python": None, "start_timeout": 300,
            **(cfg.get("voiceover") or {})}


def tool_dir(cfg: dict) -> Path:
    d = settings(cfg)["dir"]
    return Path(d) if d else ROOT.parent / "voiceover-tool"


def python_exe(cfg: dict) -> Path | None:
    s = settings(cfg)
    cands = [Path(s["python"])] if s["python"] else []
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    for base in ("miniconda3", "anaconda3", "Miniconda3", "Anaconda3"):
        cands.append(home / base / "envs" / "voiceover" / ("python.exe" if sys.platform == "win32" else "bin/python"))
    return next((c for c in cands if c.exists()), None)


def _get(url: str, timeout: float = 3) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def listening(url: str) -> bool:
    """A program answers there. Windows needs two seconds to say that none does, so don't wait for it."""
    u = urllib.parse.urlsplit(url)
    try:
        socket.create_connection((u.hostname, u.port or 80), timeout=.3).close()
        return True
    except OSError:
        return False


def info(cfg: dict) -> dict | None:
    """The tool's voice list if it is running, else None."""
    if not listening(settings(cfg)["url"]):
        return None
    try:
        return _get(settings(cfg)["url"].rstrip("/") + "/api/voices", timeout=2)
    except Exception:
        return None


def status(cfg: dict) -> dict:
    d, py = tool_dir(cfg), python_exe(cfg)
    running = info(cfg)
    emo = None
    if running:
        try:
            emo = _get(settings(cfg)["url"].rstrip("/") + "/api/expressive", timeout=2)
        except Exception:
            pass
    return {"found": (d / "app.py").exists(), "dir": str(d), "python": str(py) if py else None,
            "running": bool(running), "emotion": emo}


def ensure_running(cfg: dict, log=print) -> dict:
    """Start the Voiceover Tool if needed and wait until its voices answer."""
    got = info(cfg)
    if got:
        return got
    d, py = tool_dir(cfg), python_exe(cfg)
    if not (d / "app.py").exists():
        raise RuntimeError(f"Voiceover Tool not found in {d}. Set its folder under Integrations.")
    if not py:
        raise RuntimeError('The "voiceover" conda environment is missing - see the Voiceover Tool README, "Setup".')
    port = settings(cfg)["url"].rsplit(":", 1)[-1].strip("/") or "8000"
    log("starting your Voiceover Tool (the voice model takes a minute to load)...")
    logf = open(d / "logs" / "chaantra_start.log", "a", encoding="utf-8") if (d / "logs").is_dir() else subprocess.DEVNULL
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([str(py), "app.py", "--no-browser", "--port", port], cwd=str(d),
                     stdout=logf, stderr=subprocess.STDOUT, creationflags=flags)
    deadline = time.time() + float(settings(cfg)["start_timeout"])
    while time.time() < deadline:
        got = info(cfg)
        if got:
            log("Voiceover Tool is ready")
            return got
        time.sleep(2)
    raise RuntimeError("the Voiceover Tool didn't start in time - open it with 'Start Voiceover Tool.bat' to see why")


def voices(cfg: dict) -> dict:
    """{groups, labels, emotions, running} for the voice pickers."""
    got = info(cfg)
    if got:
        return {"groups": got["groups"], "labels": got["labels"], "emotions": got.get("emotions") or FALLBACK_EMOTIONS,
                "default": got.get("default", "am_michael"), "running": True}
    labels = {v: ("Urdu: MMS baseline" if v == "ur_mms" else v.split("_", 1)[1].title())
              for g in FALLBACK_VOICES.values() for v in g}
    return {"groups": FALLBACK_VOICES, "labels": labels, "emotions": FALLBACK_EMOTIONS,
            "default": "am_michael", "running": False}


def synth(cfg: dict, text: str, voice: str, speed: float = 1.0, emotion: str | None = None,
          mix_voice: str | None = None, mix: float = 0.0, take: int = 1, log=print) -> bytes:
    """One line of narration as WAV bytes (24 kHz mono)."""
    ensure_running(cfg, log)
    body = {"text": text[:1000], "voice": voice, "speed": max(0.5, min(2.0, speed)),
            "mix_voice": mix_voice, "mix": mix, "take": take,
            "emotion": emotion if emotion and not voice.startswith("ur_") else None}
    req = urllib.request.Request(settings(cfg)["url"].rstrip("/") + "/api/line",
                                 data=json.dumps(body).encode(), headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except Exception:
            pass
        raise RuntimeError(f"Voiceover Tool: {detail}") from None


def rate_to_speed(rate: str | float | None) -> float:
    """Edge-style '+12%' (or a plain number) -> Kokoro speed 1.12."""
    if rate is None or rate == "":
        return 1.0
    if isinstance(rate, (int, float)):
        return float(rate)
    m = re.match(r"([+-]?\d+)%", str(rate).strip())
    return 1.0 + int(m.group(1)) / 100 if m else 1.0


def estimate_words(text: str, duration: float, lead: float = 0.05, tail: float = 0.1) -> list[dict]:
    """Word timings for captions, spread over the line by length (the tool returns audio only).
    Longer words and punctuation pauses get more time, so captions stay close to the voice."""
    words = text.split()
    if not words or duration <= 0:
        return []
    weights = []
    for w in words:
        wt = len(re.sub(r"\W", "", w)) + 1.5
        if w[-1] in ",;:":
            wt += 3
        elif w[-1] in ".!?…":
            wt += 5
        weights.append(wt)
    span = max(0.1, duration - lead - tail)
    total = sum(weights)
    out, t = [], lead
    for w, wt in zip(words, weights):
        d = span * wt / total
        out.append({"start": round(t, 3), "end": round(t + d * 0.9, 3), "word": w})
        t += d
    return out


def make_tts(cfg: dict, story: dict, log=print):
    """A narrate()-compatible tts(text, voice, rate, out_path) -> words using the Voiceover Tool."""
    from ..media import ffmpeg as ff
    from . import terms
    emotion = story.get("emotion") or None
    mix_voice, mix = story.get("mix_voice") or None, float(story.get("mix") or 0)

    def tts(text: str, voice: str, rate, out_path: str) -> list[dict]:
        kokoro = re.match(r"[ab][mf]_", voice or "") and not emotion  # (it can be told how Hijrah sounds; the others can't)
        wav = synth(cfg, terms.said(text, marks=True) if kokoro else text, voice, rate_to_speed(story.get("speed") or rate), emotion, mix_voice, mix, log=log)
        Path(out_path).write_bytes(wav)
        return estimate_words(text, ff.probe(out_path)["duration"])
    tts.suffix = ".wav"
    return tts
