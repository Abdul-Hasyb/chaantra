"""Bot 2 - Style Analyst. Studies your reference clips and writes a style profile:

* WHICH moments: visual fingerprints, words people say, loudness shape, where the
  peak sits inside the clip, how long clips are.
* HOW they're edited: vertical layout (blurred background / split facecam / face crop),
  caption position, cut pace (-> punch zoom), hook in the first seconds.

Everything measured is saved so you can see it and override it in the app.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import cv2
import numpy as np

from ..media import ffmpeg as ff
from ..media.embed import Embedder

NAME = "Style Analyst"
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
STOP = set("""a an the and or but so to of in on at for with is are was were be been it its
this that i you he she we they me my your our their him her them do did does not no yes
just like um uh oh okay ok yeah gonna wanna got get go going what who how why when where
there here then than if as from up down out into about can could would should will
""".split())


def reference_files(folder: str) -> list[Path]:
    """Video files in the folder, skipping yt-dlp's half-finished pieces (name.f251.webm, .temp.mp4)."""
    p = Path(folder or "")
    if not p.is_dir():
        return []
    return sorted(f for f in p.iterdir() if f.suffix.lower() in VIDEO_EXT
                  and not re.search(r"\.f\d+$", f.stem) and not f.stem.endswith(".temp"))


def _row_sharpness(gray: np.ndarray, bands: int = 48) -> np.ndarray:
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
    h = gray.shape[0]
    edges = np.linspace(0, h, bands + 1).astype(int)
    return np.array([lap[edges[i]:edges[i + 1]].mean() for i in range(bands)])


def _split_line(gray: np.ndarray) -> float | None:
    """Row (0..1) of a hard horizontal seam between ~25% and 60% height, if any."""
    g = gray.astype(np.float32)
    diff = np.abs(np.diff(g, axis=0)).mean(axis=1)
    h = len(diff)
    lo, hi = int(h * 0.25), int(h * 0.60)
    seg = diff[lo:hi]
    if len(seg) == 0:
        return None
    i = int(np.argmax(seg))
    if seg[i] > 4.0 * (np.median(diff) + 1e-3) and seg[i] > 12:
        return (lo + i) / h
    return None


def _caption_row(rgb: np.ndarray) -> float | None:
    """Row (0..1) where bright outlined text sits, if the frame seems to have captions."""
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    bright = ((hsv[..., 2] > 215) & ((hsv[..., 1] < 50) |
              ((hsv[..., 0] > 18) & (hsv[..., 0] < 35) & (hsv[..., 1] > 120))))
    dark = hsv[..., 2] < 50
    dark_near = cv2.dilate(dark.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    text = (bright & dark_near).astype(np.uint8)
    h = text.shape[0]
    rows = text.mean(axis=1)
    k = max(3, h // 40)
    rows = np.convolve(rows, np.ones(k) / k, mode="same")
    lo = int(h * 0.15)
    i = lo + int(np.argmax(rows[lo:int(h * 0.92)]))
    return i / h if rows[i] > 0.03 else None


def _content_band(sharp: np.ndarray) -> tuple[float, float]:
    m = sharp.max() + 1e-6
    idx = np.where(sharp > 0.35 * m)[0]
    if len(idx) == 0:
        return 0.0, 1.0
    return idx[0] / len(sharp), (idx[-1] + 1) / len(sharp)


def analyse_layout(frames: list[np.ndarray]) -> dict:
    votes = Counter()
    split_rows, cap_rows, bands = [], [], []
    for f in frames:
        gray = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        sharp = _row_sharpness(gray)
        mid = sharp[len(sharp) // 3: 2 * len(sharp) // 3].mean() + 1e-6
        top = sharp[: len(sharp) // 7].mean()
        bot = sharp[-len(sharp) // 7:].mean()
        line = _split_line(gray)
        if top < 0.25 * mid and bot < 0.25 * mid:
            votes["blur_fill"] += 1
            bands.append(_content_band(sharp))
        elif line is not None:
            votes["split"] += 1
            split_rows.append(line)
        else:
            votes["face_crop"] += 1
        c = _caption_row(f)
        if c is not None:
            cap_rows.append(c)
    layout = votes.most_common(1)[0][0] if votes else "blur_fill"
    out = {"layout": layout, "layout_votes": dict(votes),
           "has_captions": len(cap_rows) >= 0.4 * max(len(frames), 1),
           "caption_y": float(np.median(cap_rows)) if cap_rows else None}
    if split_rows:
        out["split_top_ratio"] = float(np.median(split_rows))
    if bands:
        out["content_band"] = [float(np.median([b[0] for b in bands])),
                               float(np.median([b[1] for b in bands]))]
    return out


def _keywords(texts: list[str], n: int = 40) -> list[str]:
    c = Counter()
    for t in texts:
        for w in re.findall(r"[\w']+", t.lower()):
            if len(w) > 2 and w not in STOP and not w.isdigit():
                c[w] += 1
    return [w for w, k in c.most_common(n) if k >= 1]


def background_colour(px: np.ndarray) -> str | None:
    """The samples' plain background colour (e.g. white or paper for stickman videos), if they have one."""
    q = (px.astype(np.int32) // 16)
    keys = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    k = int(np.argmax(counts))
    if counts[k] / len(keys) < 0.25:
        return None
    sel = px[keys == vals[k]].mean(axis=0)
    return "#%02X%02X%02X" % tuple(int(v) for v in sel)


def _study(f: Path, emb, transcriber, most_frames: int) -> dict:
    """One reference video. A frame that can't be read is left out; a video without a readable frame raises."""
    info = ff.probe(str(f))
    d = info["duration"]
    if d <= 0.5 or not info["has_video"]:
        raise ValueError("no video in it")
    is_vert = info["height"] > info["width"]
    cuts = ff.scene_cuts(str(f))
    lvl = ff.audio_db_series(str(f), hop=0.25) if info["has_audio"] else np.zeros(0)
    peak = float(np.argmax(np.convolve(lvl, np.ones(4) / 4, mode="same"))) * 0.25 / d if len(lvl) > 4 else None
    frames = []
    for t in np.linspace(0.05 * d, 0.95 * d, max(4, min(16, int(d / 2)))):
        try:
            frames.append(ff.grab_frame(str(f), t, width=360))
        except Exception:  # noqa: BLE001  a damaged spot in the file
            pass
    if not frames:
        raise ValueError("no picture could be read from it")
    # fingerprint the actual content: for blurred-background edits, the sharp band only
    crops = []
    for fr in frames:
        if is_vert:
            a, b = _content_band(_row_sharpness(cv2.cvtColor(fr, cv2.COLOR_RGB2GRAY)))
            h = fr.shape[0]
            if b - a > 0.15:
                fr = fr[int(a * h):int(b * h)]
        crops.append(fr)
    segs = transcriber(str(f)) if transcriber else []
    words = [w for s in segs for w in s["words"]]
    few = frames[:: max(1, -(-len(frames) // most_frames))]
    return {"duration": d, "vertical": is_vert, "cuts": len(cuts), "peak": peak, "vectors": emb.embed(crops), "frames": few,
            "pixels": np.concatenate([fr.reshape(-1, 3)[::37] for fr in frames]), "text": " ".join(s["text"] for s in segs),
            "wps": len(words) / d, "hook": any(w["start"] < 1.5 for w in words)}


def build_profile(ref_dir: str, out_dir: str, cfg: dict, transcriber=None, log=print) -> dict:
    """Analyse every clip in ref_dir. transcriber(path)->segments is optional. One bad file never stops the rest."""
    files = reference_files(ref_dir)
    if not files:
        raise ValueError(f"no reference clips found in {ref_dir}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    emb = Embedder(cfg["visual"]["clip_model"], cfg["visual"]["clip_pretrained"], log=log)

    durations, cut_rates, peaks, hooks, wps, texts = [], [], [], [], [], []
    vertical, layout_frames, vectors, bg_px = 0, [], [], []
    most = max(2, 480 // len(files))  # many videos: a few frames of each say enough, and fit in memory
    for f in files:
        try:
            one = _study(f, emb, transcriber, most)
        except Exception as e:  # noqa: BLE001
            log(f"skipped {f.name}: {str(e)[:120] or type(e).__name__}")
            continue
        durations.append(one["duration"])
        cut_rates.append(one["cuts"] / one["duration"] * 60)
        if one["peak"] is not None:
            peaks.append(one["peak"])
        bg_px.append(one["pixels"])
        vectors.append(one["vectors"])
        if one["vertical"]:
            vertical += 1
            layout_frames += one["frames"]
        if transcriber:
            texts.append(one["text"])
            wps.append(one["wps"])
            hooks.append(one["hook"])
        log(f"studied {f.name}: {one['duration']:.1f}s, {one['cuts']} cuts, {'vertical' if one['vertical'] else 'horizontal'}")
    if not durations:
        raise ValueError(f"none of the {len(files)} videos could be read")

    vec = np.concatenate(vectors) if vectors else np.zeros((0, 1), np.float32)
    np.save(out / "reference_vectors.npy", vec)
    lay = analyse_layout(layout_frames) if layout_frames else {
        "layout": "blur_fill", "has_captions": True, "caption_y": None}
    d = np.array(durations)
    bg = background_colour(np.concatenate(bg_px)) if bg_px else None
    profile = {
        "bg_color": bg,
        "n_refs": len(durations),
        "embedder": emb.kind,
        "vectors_path": str(out / "reference_vectors.npy"),
        "duration_median": float(np.median(d)),
        "duration_p25": float(np.percentile(d, 25)),
        "duration_p75": float(np.percentile(d, 75)),
        "vertical_share": vertical / len(durations),
        "cuts_per_min": float(np.median(cut_rates)) if cut_rates else 0.0,
        "peak_position": float(np.median(peaks)) if peaks else 0.6,
        "hook_speech_share": float(np.mean(hooks)) if hooks else None,
        "words_per_sec": float(np.median(wps)) if wps else None,
        "keywords": _keywords(texts),
        **lay,
    }
    profile["punch_zoom"] = profile["cuts_per_min"] >= 8
    (out / "style_profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
    log(f"style: {profile['layout']}, ~{profile['duration_median']:.0f}s clips, peak at "
        f"{profile['peak_position']*100:.0f}% of the clip, {profile['cuts_per_min']:.1f} cuts/min, "
        f"captions {'yes' if profile['has_captions'] else 'no'}")
    return profile
