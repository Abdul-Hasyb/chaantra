"""Find where a Short came from inside the long stream, by matching what was said.

Used to place Shorts you already posted on the stream's timeline, so ClipForge
(1) never re-cuts a moment you already uploaded and (2) can continue right after
your last uploaded Short.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict


def norm(word: str) -> str:
    return re.sub(r"[^\w']", "", word.lower())


def flat_words(segments: list[dict]) -> list[dict]:
    out = []
    for s in segments:
        for w in s.get("words", []):
            t = norm(w["word"])
            if t:
                out.append({"t": t, "start": w["start"], "end": w["end"]})
    return out


def locate(short_segments: list[dict], source_words: list[dict], index=None,
           min_votes: int = 3) -> tuple[float, float, float] | None:
    """Return (start, end, confidence 0..1) of the Short's speech inside the source, or None."""
    sw = [w["t"] for w in flat_words(short_segments)]
    if len(sw) < 5:
        return None
    index = index or build_index(source_words)
    votes = Counter()
    for i in range(len(sw) - 2):
        for pos in index.get((sw[i], sw[i + 1], sw[i + 2]), ()):
            votes[(pos - i) // 4] += 1        # bucket offsets so small word-count differences agree
    if not votes:
        return None
    bucket, v = votes.most_common(1)[0]
    total = votes[bucket] + votes.get(bucket - 1, 0) + votes.get(bucket + 1, 0)
    conf = total / max(1, len(sw) - 2)
    if total < min_votes or conf < 0.25:
        return None
    # exact offset: the most common raw offset inside the winning bucket
    raw = Counter()
    for i in range(len(sw) - 2):
        for pos in index.get((sw[i], sw[i + 1], sw[i + 2]), ()):
            if abs((pos - i) // 4 - bucket) <= 1:
                raw[pos - i] += 1
    off = raw.most_common(1)[0][0]
    a = max(0, off)
    b = min(len(source_words) - 1, off + len(sw) - 1)
    return source_words[a]["start"], source_words[b]["end"], min(1.0, conf)


def build_index(source_words: list[dict]) -> dict:
    idx = defaultdict(list)
    for i in range(len(source_words) - 2):
        idx[(source_words[i]["t"], source_words[i + 1]["t"], source_words[i + 2]["t"])].append(i)
    return idx
