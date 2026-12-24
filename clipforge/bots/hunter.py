"""Bot 3 - Moment Hunter. Scores every second of the stream and picks the best clips.

Signals (each turned into a "how unusual is this second" score, relative to the
surrounding few minutes so a loud streamer isn't always 'hype'):
  loudness, loud_jump   - shouting, screaming, sudden noise
  speech_hype           - fast talking, hype words, laughter (English + Roman Urdu/Hindi)
  keyword_match         - words that show up in YOUR reference clips
  chat                  - chat explodes (shifted back: chat reacts late)
  visual_match          - frames that look like your reference clips
  motion                - big on-screen changes
Then it builds clip windows shaped like your references (length, where the peak
sits), snaps the start and end to sentence edges so nothing starts mid-word, and
removes overlaps.
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np

from ..media import ffmpeg as ff
from ..media.embed import max_similarity

NAME = "Moment Hunter"

HYPE = set("""no way what wtf omg oh god bro bruh yo lets go let's insane crazy clutch
dead dude yes yess yesss noo nooo wait what's holy damn sheesh hahaha haha lol lmao
bhai yaar kya oye abey abay chal bas wah waah kamaal kya baat hai pagal mar gaya
""".split())
LAUGH = re.compile(r"\b(ha){2,}\b|\bhaha+\b|\[laugh", re.I)


# --------------------------------------------------------------------------- utils
def smooth(x: np.ndarray, sigma: float = 2.0) -> np.ndarray:
    if len(x) == 0 or sigma <= 0:
        return x
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    return np.convolve(np.pad(x, r, mode="edge"), k, mode="valid")


def local_z(x: np.ndarray, window: int = 300) -> np.ndarray:
    """z-score against a rolling ~5-minute baseline (median) and a robust spread (MAD)."""
    x = np.asarray(x, np.float32)
    n = len(x)
    if n == 0:
        return x
    step = max(1, window // 5)
    centers, meds = [], []
    for c in range(0, n, step):
        a, b = max(0, c - window // 2), min(n, c + window // 2)
        centers.append(c)
        meds.append(np.median(x[a:b]))
    base = np.interp(np.arange(n), centers, meds)
    resid = x - base
    mad = np.median(np.abs(resid - np.median(resid))) * 1.4826 + 1e-6
    std = resid.std() + 1e-6
    spread = max(mad, 0.25 * std)
    return np.clip(resid / spread, -3, 6)


def per_second(times: np.ndarray, values: np.ndarray, n: int, how: str = "max") -> np.ndarray:
    out = np.full(n, np.nan, np.float32)
    idx = np.clip(np.floor(times).astype(int), 0, n - 1)
    for i, v in zip(idx, values):
        if np.isnan(out[i]):
            out[i] = v
        elif how == "max":
            out[i] = max(out[i], v)
        else:
            out[i] += v
    if np.all(np.isnan(out)):
        return np.zeros(n, np.float32)
    good = ~np.isnan(out)
    return np.interp(np.arange(n), np.where(good)[0], out[good]).astype(np.float32)


# --------------------------------------------------------------------------- signals
def audio_signals(path: str, n: int) -> dict:
    db = ff.audio_db_series(path, hop=0.5)
    if len(db) == 0:
        return {}
    t = np.arange(len(db)) * 0.5
    lvl = per_second(t, db, n, "max")
    prev = np.convolve(np.pad(lvl, (5, 0), mode="edge"), np.ones(5) / 5, mode="valid")[:n]
    jump = np.maximum(0, lvl - prev)
    return {"loudness": local_z(lvl), "loud_jump": local_z(jump)}


def speech_signals(segments: list[dict], n: int, keywords: list[str]) -> dict:
    if not segments:
        return {}
    rate = np.zeros(n, np.float32)
    hype = np.zeros(n, np.float32)
    kw = np.zeros(n, np.float32)
    kws = set(keywords or [])
    for s in segments:
        excl = s["text"].count("!") + (2 if LAUGH.search(s["text"]) else 0)
        for w in s["words"]:
            i = min(n - 1, max(0, int(w["start"])))
            token = re.sub(r"[^\w']", "", w["word"].lower())
            rate[i] += 1
            if token in HYPE:
                hype[i] += 1.5
            if token in kws:
                kw[i] += 1
            if w["word"].isupper() and len(w["word"]) > 2:
                hype[i] += 0.5
        hype[min(n - 1, max(0, int(s["start"])))] += excl
    rate = smooth(rate, 2.5)
    return {
        "speech_hype": local_z(rate) * 0.5 + np.clip(smooth(hype, 2.0) * 2.0, 0, 6),
        "keyword_match": np.clip(smooth(kw, 2.0) * 3.0, 0, 6) if kws else np.zeros(n),
    }


def chat_signal(msgs: list[list], n: int, delay: float) -> dict:
    if not msgs:
        return {}
    t = np.array([m[0] for m in msgs], np.float32) - delay
    t = t[(t >= 0) & (t < n)]
    counts = np.bincount(t.astype(int), minlength=n)[:n].astype(np.float32)
    return {"chat": local_z(smooth(counts, 2.0))}


def visual_signals(path: str, n: int, fps: float, embedder, ref_vectors: np.ndarray | None,
                   log=print, start: float = 0.0) -> dict:
    times, frames, motion = [], [], []
    prev = None
    batch_t, batch_f, sims = [], [], []
    for t, f in ff.iter_frames(path, fps=fps, width=256, start=start or None):
        g = cv2.cvtColor(f, cv2.COLOR_RGB2GRAY)
        motion.append(0.0 if prev is None else float(cv2.absdiff(g, prev).mean()))
        prev = g
        times.append(t)
        if ref_vectors is not None and len(ref_vectors):
            batch_t.append(t)
            batch_f.append(f)
            if len(batch_f) == 64:
                sims.append(max_similarity(embedder.embed(batch_f), ref_vectors))
                batch_f = []
        if len(times) % 1800 == 0:
            log(f"looked at {t/60:.0f} min of video")
    if batch_f:
        sims.append(max_similarity(embedder.embed(batch_f), ref_vectors))
    if not times:
        return {}
    times = np.array(times)
    out = {"motion": local_z(per_second(times, np.array(motion), n))}
    if sims:
        s = np.concatenate(sims)
        out["visual_match"] = local_z(per_second(np.array(batch_t), s, n), window=900)
    return out


def combine(signals: dict, weights: dict, bias: dict | None = None) -> tuple[np.ndarray, dict]:
    used = {k: v for k, v in signals.items() if k in weights and weights[k] > 0 and len(v)}
    if not used:
        raise ValueError("no signals available to score the video")
    n = min(len(v) for v in used.values())
    parts = {k: smooth(np.clip(v[:n], -2, 6), 1.5) * weights[k] * (bias or {}).get(k, 1.0)
             for k, v in used.items()}
    total = sum(weights[k] * (bias or {}).get(k, 1.0) for k in parts)
    score = sum(parts.values()) / total
    return score, parts


# --------------------------------------------------------------------------- windows
def _snap(t: float, edges: list[float], window: float, default: float) -> float:
    near = [e for e in edges if abs(e - t) <= window]
    return min(near, key=lambda e: abs(e - t)) if near else default


def _sentence_edges(segments: list[dict]) -> tuple[list[float], list[float], list[tuple]]:
    starts = [s["start"] for s in segments]
    ends = [s["end"] for s in segments]
    words = [(w["start"], w["end"]) for s in segments for w in s["words"]]
    return starts, ends, words


def _inside_word(t: float, words: list[tuple]) -> tuple | None:
    for a, b in words:
        if a < t < b:
            return a, b
    return None


def find_peaks(score: np.ndarray, min_dist: int, k: int) -> list[int]:
    order = np.argsort(score)[::-1]
    taken: list[int] = []
    for i in order:
        if all(abs(i - j) >= min_dist for j in taken):
            taken.append(int(i))
        if len(taken) >= k:
            break
    return taken


def build_windows(score: np.ndarray, parts: dict, segments: list[dict], profile: dict,
                  dcfg: dict, duration: float, min_time: float = 0.0) -> list[dict]:
    n = len(score)
    lo, hi = dcfg["min_len"], dcfg["max_len"]
    p25 = float(np.clip(profile.get("duration_p25", 20), lo, hi))
    med = float(np.clip(profile.get("duration_median", 30), lo, hi))
    p75 = float(np.clip(profile.get("duration_p75", 40), lo, hi))
    lengths = sorted({round(p25), round(med), round(p75)})
    peak_pos = float(np.clip(profile.get("peak_position", 0.6), 0.2, 0.9))
    starts, ends, words = _sentence_edges(segments)
    snap = dcfg["snap_window"]
    masked = score.copy()
    if min_time > 0:
        masked[: min(len(masked), int(min_time + lo * 0.3))] = -1e9  # nothing before the start point
    peaks = [p for p in find_peaks(masked, max(6, int(lo * 0.8)), dcfg["top_k"] * 5) if masked[p] > -1e8]
    cands = []
    for p in peaks:
        best = None
        for L in lengths:
            a = p - peak_pos * L
            b = a + L
            if segments:
                a = _snap(a, starts, snap, a)
                b = _snap(b, ends, snap, b)
                w = _inside_word(a, words)
                if w:
                    a = w[0]
                w = _inside_word(b, words)
                if w:
                    b = w[1]
            a, b = max(min_time, a - 0.15), min(duration, b + 0.25)
            if b - a < lo * 0.9 or b - a > hi + snap:
                continue
            ia, ib = int(a), max(int(a) + 1, min(n, int(math.ceil(b))))
            seg = score[ia:ib]
            top = np.sort(seg)[::-1][: max(1, len(seg) // 3)].mean()
            hook = 0.0
            if segments and any(a <= w0 <= a + 2.0 for w0, _ in words):
                hook = 0.15
            # a peak too close to the start gives no build-up; too close to the end, no payoff
            rel = (p - a) / max(b - a, 1e-6)
            shape = -0.3 * abs(rel - peak_pos)
            s = 0.55 * top + 0.45 * score[p] + hook + shape
            if best is None or s > best["score"]:
                contrib = {k: float(v[max(0, p - 3):p + 4].mean()) for k, v in parts.items()}
                best = {"start": round(a, 2), "end": round(b, 2), "peak": float(p),
                        "score": float(s), "signals": contrib,
                        "moment_type": max(contrib, key=contrib.get) if contrib else "unknown"}
        if best:
            cands.append(best)
    cands.sort(key=lambda c: c["score"], reverse=True)
    kept: list[dict] = []
    floor = (cands[0]["score"] - dcfg.get("relative_floor", 0.5) * abs(cands[0]["score"])) if cands else 0
    for c in cands:
        if c["score"] < floor:
            break  # much weaker than the best moment: not worth a Short
        if all(_overlap(c, k) < 0.2 for k in kept):
            kept.append(c)
        if len(kept) >= dcfg["top_k"]:
            break
    return kept


def _overlap(a: dict, b: dict) -> float:
    inter = max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
    return inter / max(1e-6, min(a["end"] - a["start"], b["end"] - b["start"]))


def hook_title(segments: list[dict], a: float, b: float) -> str:
    best, best_s = "", -1.0
    for s in segments:
        if s["end"] < a or s["start"] > b or not s["text"]:
            continue
        toks = re.findall(r"[\w']+", s["text"].lower())
        sc = sum(t in HYPE for t in toks) * 2 + s["text"].count("!") + \
            (3 if LAUGH.search(s["text"]) else 0) + min(len(toks), 12) / 12
        if sc > best_s:
            best, best_s = s["text"], sc
    best = re.sub(r"\s+", " ", best).strip(" .,-")
    if len(best) > 60:
        best = best[:57].rsplit(" ", 1)[0] + "..."
    return best[:1].upper() + best[1:] if best else "This moment was insane"


def hunt(source: str, segments: list[dict], chat: list[list], profile: dict, cfg: dict,
         embedder=None, ref_vectors=None, bias: dict | None = None, log=print,
         min_time: float = 0.0, return_parts: bool = False):
    """Pick the best moments. min_time: ignore everything before this second (continue a stream)."""
    info = ff.probe(source)
    duration = info["duration"]
    n = int(math.ceil(duration))
    dcfg = cfg["detect"]
    signals = {}
    signals.update(audio_signals(source, n) if info["has_audio"] else {})
    signals.update(speech_signals(segments, n, profile.get("keywords", [])))
    signals.update(chat_signal(chat, n, dcfg["chat_delay"]))
    fps = cfg["visual"]["fps_max"] if cfg.get("precision") == "max" else cfg["visual"]["fps_balanced"]
    signals.update(visual_signals(source, n, fps, embedder, ref_vectors, log=log, start=min_time))
    log("signals: " + ", ".join(sorted(signals)))
    score, parts = combine(signals, dcfg["weights"], bias)
    clips = build_windows(score, parts, segments, profile, dcfg, duration, min_time=min_time)
    for c in clips:
        c["hook"] = hook_title(segments, c["start"], c["end"]) if segments else "This moment was insane"
    log(f"picked {len(clips)} moments" + (f" after {min_time/3600:.2f}h" if min_time else ""))
    return (clips, parts) if return_parts else clips


def moment_type_at(parts: dict, a: float, b: float) -> str | None:
    """Which signal dominated a window - used to label clips you already posted."""
    if not parts:
        return None
    ia, ib = int(a), max(int(a) + 1, int(b))
    contrib = {k: float(v[ia:ib].mean()) for k, v in parts.items() if len(v) > ia}
    return max(contrib, key=contrib.get) if contrib else None
