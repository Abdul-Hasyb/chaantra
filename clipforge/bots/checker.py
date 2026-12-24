"""Bot 5 - Checker. Inspects every rendered video before it can be approved or uploaded.

Hard fails block the clip. Warnings are shown to you in the review screen.
"""
from __future__ import annotations

import cv2
import numpy as np

from ..media import ffmpeg as ff
from ..media.transcribe import words_between

NAME = "Checker"


def _check(name: str, ok: bool, detail: str, hard: bool = True) -> dict:
    return {"name": name, "ok": bool(ok), "detail": detail, "hard": hard}


def check(path: str, clip: dict, segments: list[dict], others: list[dict], cfg: dict,
          fmt: str = "vertical") -> dict:
    """fmt: 'vertical' = a Short (1080x1920, up to 180 s); 'horizontal' = a long-form video (1920x1080)."""
    v = cfg["verify"]
    res = []
    try:
        info = ff.probe(path)
    except Exception as e:
        return {"passed": False, "checks": [_check("file", False, f"unreadable: {e}")]}

    size = (1920, 1080) if fmt == "horizontal" else (1080, 1920)
    res.append(_check("resolution", (info["width"], info["height"]) == size,
                      f"{info['width']}x{info['height']} (need {size[0]}x{size[1]})"))
    res.append(_check("frame rate", info["fps"] >= 24, f"{info['fps']:.1f} fps"))
    want = float(clip["end"]) - float(clip["start"])
    cap = None if fmt == "horizontal" else 180
    res.append(_check("length", abs(info["duration"] - want) < 1.0 and (cap is None or info["duration"] <= cap),
                      f"{info['duration']:.1f}s (planned {want:.1f}s" + (", Shorts max 180s)" if cap else ")")))
    res.append(_check("audio", info["has_audio"], "audio track present" if info["has_audio"] else "no audio"))

    if info["has_audio"]:
        lufs = ff.loudness_lufs(path)
        lo, hi = v["lufs_range"]
        res.append(_check("loudness", lufs is not None and lo <= lufs <= hi,
                          f"{lufs} LUFS (want {lo}..{hi})", hard=False))
        sr = ff.silence_ratio(path)
        res.append(_check("silence", sr <= v["max_silence_ratio"], f"{sr*100:.0f}% silent"))

    br = ff.black_ratio(path)
    res.append(_check("black frames", br <= v["max_black_ratio"], f"{br*100:.0f}% black"))

    sharp = []
    for t in np.linspace(0.2, max(0.3, info["duration"] - 0.3), 5):
        try:
            g = cv2.cvtColor(ff.grab_frame(path, float(t), width=540), cv2.COLOR_RGB2GRAY)
            sharp.append(cv2.Laplacian(g, cv2.CV_64F).var())
        except Exception:
            pass
    s = float(np.median(sharp)) if sharp else 0.0
    res.append(_check("sharpness", s >= v["min_sharpness"], f"detail score {s:.0f}", hard=False))

    if segments:
        a, b = float(clip["start"]), float(clip["end"])
        cut_word = [w["word"] for w in words_between(segments, a - 0.01, a + 0.01)
                    if w["start"] < a - 0.05 and w["end"] > a + 0.05]
        cut_word += [w["word"] for w in words_between(segments, b - 0.01, b + 0.01)
                     if w["start"] < b - 0.05 and w["end"] > b + 0.05]
        res.append(_check("clean edges", not cut_word,
                          "starts and ends between words" if not cut_word
                          else f"cuts through: {', '.join(cut_word)}", hard=False))
        hook = any(w["start"] < a + 2.0 for w in words_between(segments, a, a + 2.0))
        res.append(_check("hook", hook, "speech in first 2s" if hook else "quiet first 2s", hard=False))

    dup = 0.0
    for o in others:
        if o.get("id") == clip.get("id") or o.get("source_url") != clip.get("source_url"):
            continue
        inter = max(0.0, min(o["end"], clip["end"]) - max(o["start"], clip["start"]))
        dup = max(dup, inter / max(1e-6, clip["end"] - clip["start"]))
    res.append(_check("not a duplicate", dup <= v["max_overlap"], f"max overlap {dup*100:.0f}%"))

    passed = all(c["ok"] for c in res if c["hard"])
    return {"passed": passed, "checks": res,
            "warnings": [c["name"] for c in res if not c["ok"] and not c["hard"]]}
