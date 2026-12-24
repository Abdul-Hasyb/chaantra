"""Synthetic media for tests: a 3-minute 'stream' with two loud moments and a reference clip."""
from __future__ import annotations

from pathlib import Path

from clipforge.media import ffmpeg as ff

LOUD = [(60, 64), (130, 134)]


def make_stream(dest: Path, seconds: int = 180) -> Path:
    if dest.exists():
        return dest
    vol = "+".join(f"between(t,{a},{b})*6" for a, b in LOUD)
    ff.run(["-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=30:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}:sample_rate=48000",
            "-filter:a", f"volume='0.05+{vol}':eval=frame",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-c:a", "aac",
            "-shortest", str(dest)])
    return dest


def make_reference(dest: Path, seconds: int = 25) -> Path:
    """A vertical 'blurred background' edit with a loud bit at ~60% of the clip."""
    if dest.exists():
        return dest
    a, b = seconds * 0.55, seconds * 0.65
    ff.run(["-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate=30:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}:sample_rate=48000",
            "-filter_complex",
            "[0:v]split[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
            "boxblur=10:2,scale=1080:1920[bg];[b]scale=-2:845,crop=1080:845[fg];"
            "[bg][fg]overlay=0:537,format=yuv420p[v]",
            "-map", "[v]", "-map", "1:a",
            "-filter:a", f"volume='0.05+between(t,{a},{b})*6':eval=frame",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-c:a", "aac",
            "-shortest", str(dest)])
    return dest


def fake_transcript(seconds: int = 180) -> list[dict]:
    segs = []
    t = 0.5
    i = 0
    while t < seconds - 3:
        hype = any(a - 1 <= t <= b for a, b in LOUD)
        text = ["NO WAY", "bro", "what", "just", "happened!"] if hype else \
               ["okay", "so", "we", "go", "left", "now"]
        words, w0 = [], t
        for w in text:
            words.append({"start": w0, "end": w0 + 0.35, "word": w, "prob": 0.9})
            w0 += 0.4
        segs.append({"start": t, "end": w0, "text": " ".join(text), "words": words})
        t = w0 + 0.8
        i += 1
    return segs
