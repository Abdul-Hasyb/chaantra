"""The Reviewer: looks at every scene the way a careful editor would, before and after it is drawn, and fixes
what it can. What it checks is measured from small test drawings of the real scenes, not guessed from the plan.

- a picture nobody could read: almost empty, cut off at the top, no contrast
- lettering that covers something, or sits where the captions go
- the same picture twice in a row, or nothing moving
- the rules of respect (they are applied again on whatever comes out)
With an AI set up it also looks at contact sheets of the drawings and may restage a scene that doesn't tell
its line. When the video is finished it watches all of it once more (`watch`), and what isn't right is drawn
again. Every finding is kept, so you can see what it changed."""
from __future__ import annotations

import re
import subprocess

import cv2
import numpy as np

from . import director, scenes as sc

NAME = "Reviewer"
BEHIND = {"sun", "moon", "mountain", "clouds", "light", "lights", "gate", "kaaba", "path_map", "house", "tent", "palm", "banner", "spotlight", "wave", "door"}
OUTDOOR = ["desert", "battlefield", "camp", "town", "road"]


def _flat(s):
    """The scene without its lettering."""
    return dict(s, things=[t for t in s["things"] if t["kind"] not in sc.WORDS and t["kind"] != "mark"])


def _mirror(s):
    s["seed"] += 1
    for t in s["things"]:
        t["x"] = round(1 - t["x"], 3)
        if t.get("face"):
            t["face"] = "left" if t["face"] == "right" else "right"
        elif t["kind"] in sc.ACTORS and t["kind"] != "narrator":
            t["face"] = "left"
        if "to" in t:
            t["to"] = -t["to"]
        if t.get("pose") in ("point_left", "point_right"):
            t["pose"] = "point_left" if t["pose"] == "point_right" else "point_right"


def _marks(stage, s, at):
    full, bare_ = stage.draw(_flat(s), at), stage.draw(dict(s, things=[]), at)
    return full, (np.abs(full.astype(np.int16) - bare_).sum(2) > 40)


def review(scenes: list[dict], stage, words: list[dict], pics: set, log=print, progress=None) -> tuple[list[dict], list[dict]]:
    """Fix the scenes in place; returns them and what was found. stage draws small test pictures."""
    found: list[dict] = []
    w, h = stage.size
    before = None
    recent: list[str] = []
    story = " ".join(x["text"] for x in scenes)

    def sign(x):
        return x.get("place", "") + "|" + ",".join(sorted(f"{t['kind']}{t.get('do') or ''}{t.get('name') or ''}" for t in x["things"] if t["kind"] not in sc.WORDS))

    def note(i, what, did):
        found.append({"scene": i + 1, "at": round(scenes[i]["start"], 1), "problem": what, "fixed": did})
    for i, s in enumerate(scenes):
        if s.get("set"):
            before = None
            continue
        # 0. the same idea as a moment ago
        if sign(s) in recent[-9:] and not s.get("wish"):
            line = {"start": s["start"], "end": s["end"], "text": s["text"], "of": s.get("of"), "who": s.get("who"), "words": [x for x in words if s["start"] - .02 <= x["start"] < s["end"] - .02]}
            for k in range(24):
                alt = director.another(line, k, story, pics)
                if sign(alt) not in recent[-12:]:
                    alt["in"], alt["seed"] = s["in"], s["seed"]
                    s = scenes[i] = alt
                    note(i, "the same idea was just used", "found another one")
                    break
        recent.append(sign(s))
        T = s["things"]
        # things that belong behind people are painted first
        front = [t for t in T if t["kind"] not in BEHIND]
        T[:] = [t for t in T if t["kind"] in BEHIND] + front
        at = min(s["dur"] - .05, max(s["dur"] * .72, max(float(t.get("at") or 0) for t in T) + .5))
        full, m = _marks(stage, s, at)
        # 1. nothing much to see
        cover = float(m.mean())
        has_words = any(t["kind"] in sc.WORDS for t in T)
        if front and all(t["kind"] in sc.WORDS or t["kind"] == "mark" for t in T):
            cover = 1  # a scene of lettering alone, on purpose
        if cover < (.012 if has_words else .03):
            big = [t for t in front if t["kind"] not in sc.WORDS and t["kind"] != "mark"]
            for t in big:
                t["size"] = min(8, float(t.get("size") or 4) * 1.6)
            full, m = _marks(stage, s, at)
            if float(m.mean()) < (.012 if has_words else .025):
                new = director.another({"start": s["start"], "end": s["end"], "text": s["text"], "of": s.get("of"), "who": s.get("who"), "words": []}, 3, story, pics)
                s.update(dict(new, seed=s["seed"], **{"in": s["in"]}))
                T = s["things"]
                full, m = _marks(stage, s, at)
                note(i, "almost nothing in the picture", "staged it again")
            else:
                note(i, "too small to read", "made it bigger")
        # 1b. something to look at from the first moment, not only at the last word (a beam of light on nothing isn't it)
        lit = dict(s, things=[t for t in T if t["kind"] not in director.LIGHTING] or T)
        early = min(s["dur"] * .5, sc.SPAN[s.get("in") or "cut"][1] + (.35 if s.get("place") in director.BLANK else .6))
        if s["dur"] > 1 and float(_marks(stage, lit, early)[1].mean()) < .006 and not any(t["kind"] in sc.WORDS and float(t.get("at") or 0) < early for t in T):
            first = min((t for t in lit["things"] if t["kind"] != "mark"), key=lambda t: (t["kind"] in sc.WORDS, float(t.get("at") or 0)), default=None)
            if first is not None and float(first.get("at") or 0) > .06:
                first["at"] = .05
                note(i, "the picture was empty at first", "brought it in at the start")
                full, m = _marks(stage, s, at)
        # 2. cut off at the top
        for _ in range(3):
            pole = [t for t in T if t["kind"] == "rider" and m[:2, max(0, int((t["x"] - .12) * w)):int((t["x"] + .12) * w)].any()]  # (his flag: thin, but missed)
            if (m[:max(2, h // 90)].mean() < .008 and not pole) or s.get("place") in ("dark",):
                break
            tall = [t for t in T if t["kind"] in ("rider", "cavalry", "flag", "sword", "narrator", "banner", "man", "pic", "scroll", "book", "light", "sun", "clouds")]
            if not tall:
                break
            for t in tall:
                if t.get("dy", 0) < -.2:  # someone standing on a hill: lower them a little too
                    t["dy"] = round(t["dy"] + .015, 3)
                t["size"] = round(float(t.get("size") or 5) * .87, 2)
                if t.get("up"):
                    t["up"] = round(t["up"] * .8, 2)
            full, m = _marks(stage, s, at)
            if not found or found[-1]["scene"] != i + 1 or "cut off" not in found[-1]["problem"]:
                note(i, "something was cut off at the top", "made it fit")
        # 3. something important hidden behind something else: a glow or sun on a rider's head
        riders = [t for t in T if t["kind"] == "rider"]
        for t in T:
            if t["kind"] in ("light", "sun") and riders and abs(t["x"] - riders[0]["x"]) < .12 and s["place"] != "dusk":
                t["x"] = round(min(.85, max(.15, t["x"] + (.3 if riders[0]["x"] < .5 else -.3))), 3)
                note(i, "the light sat on the rider", "moved it beside him")
        # 4. lettering: put it where the picture is calm
        text = [t for t in T if t["kind"] in sc.WORDS]
        if text:
            _, m = _marks(stage, s, at)
            taken = m.copy()
            for t in text:
                when = min(s["dur"], at + .3)  # (both at the same moment: the camera moves)
                box = np.abs(stage.draw(dict(s, things=[t]), when).astype(np.int16) - stage.draw(dict(s, things=[]), when)).sum(2) > 40
                ys, xs = np.nonzero(box)
                if not len(ys):
                    continue
                y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                over = float(taken[y0:y1, x0:x1].mean())
                if over > .12 or y1 > h * .7:
                    bh, bw = y1 - y0, x1 - x0
                    best = None
                    for yy in range(int(h * .05), max(int(h * .05) + 1, int(h * .66) - bh), max(4, h // 30)):
                        for xx in {int(w * .5 - bw / 2), int(w * .27 - bw / 2), int(w * .73 - bw / 2)}:
                            xx = min(max(8, xx), max(8, w - bw - 8))
                            c = float(taken[yy:yy + bh, xx:xx + bw].mean()) + .02 * abs(yy - y0) / h
                            if best is None or c < best[0]:
                                best = (c, yy, xx)
                    if best and best[0] < over - .04:
                        t["y"] = round(min(.62, max(.05, (best[1] + bh / 2) / h)), 3)
                        t["x"] = round((best[2] + bw / 2) / w, 3)
                        y0, y1, x0, x1 = best[1], best[1] + bh, best[2], best[2] + bw
                        note(i, f"“{t['text']}” covered part of the picture", "moved it to a clear spot")
                    if best and best[0] > .3:
                        t["size"] = round(float(t.get("size") or 1) * .7, 2)
                taken[y0:y1, x0:x1] = True
        # 5. the same picture as the one before
        small = cv2.resize(cv2.cvtColor(full, cv2.COLOR_RGB2GRAY), (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32)
        if before is not None and before[1] == s["place"]:
            a, b = small - small.mean(), before[0] - before[0].mean()
            like = float((a * b).sum() / (np.sqrt((a * a).sum() * (b * b).sum()) + 1e-6))
            if like > .9:
                _mirror(s)
                if s["place"] in OUTDOOR:
                    s["place"] = OUTDOOR[(OUTDOOR.index(s["place"]) + 1 + i % 3) % len(OUTDOOR)]
                note(i, "looked the same as the scene before it", "turned it round and moved it")
                full = stage.draw(_flat(s), at)
                small = cv2.resize(cv2.cvtColor(full, cv2.COLOR_RGB2GRAY), (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32)
        before = (small, s["place"])
        # 6. nothing moving
        if s["dur"] > 1.6:
            d = float(np.abs(stage.draw(s, at).astype(np.int16) - stage.draw(s, max(0, at - .5))).mean())
            if d < .8:
                s["cam"] = "pan" if s["cam"] in ("still", "push") else "push"
                note(i, "nothing moved", "gave the camera a move")
        # 7. respect, once more, on whatever this scene is now
        s2 = director.clean(s, words, pics, s["seed"])
        for k in ("by", "wish"):
            if s.get(k):
                s2[k] = s[k]
        scenes[i] = s2
        if progress and i % 8 == 0:
            progress(i / len(scenes), f"Checking every scene ({i + 1} of {len(scenes)})")
    log(f"checked {len(scenes)} scenes: " + (f"fixed {len(found)} things in {len({f['scene'] for f in found})} of them" if found else "nothing to fix"))
    return scenes, found


def sheet(scenes: list[dict], stage, idx: list[int], cols=4) -> np.ndarray:
    """Small pictures of some scenes, numbered, on one page."""
    ims = []
    for i in idx:
        s = scenes[i]
        im = cv2.resize(stage.draw(s, s["dur"] * .75), (400, int(400 * stage.size[1] / stage.size[0])), interpolation=cv2.INTER_AREA)
        cv2.rectangle(im, (0, 0), (52, 26), (20, 20, 20), -1)
        cv2.putText(im, str(i + 1), (6, 20), cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 2, cv2.LINE_AA)
        ims.append(im)
    while len(ims) % cols:
        ims.append(np.full_like(ims[0], 60))
    return np.vstack([np.hstack(ims[a:a + cols]) for a in range(0, len(ims), cols)])


def second_look(scenes: list[dict], stage, words, pics: set, look, see, cfg: dict, log=print, progress=None) -> list[dict]:
    """Show the AI the drawings; it may restage the ones that don't work."""
    from .story import SPLIT
    found = []
    ids = [i for i, s in enumerate(scenes) if not s.get("set")]
    for a in range(0, len(ids), 12):
        part = ids[a:a + 12]
        rows = "\n".join(f"{i + 1}. ({scenes[i]['dur']:.1f}s) {scenes[i]['text']}{director.facts(scenes[i])}" for i in part)
        ask = f"""You are the reviewing editor of a hand-drawn explainer video. The picture shows a dozen numbered scenes, each drawn about three quarters of the way through. Below it is what the voiceover says over each.
Find only real problems: the picture doesn't tell its line, tells something wrong, can't be read at a glance, or repeats its neighbour. Good scenes are left alone; often nothing needs changing. Restage at most 4.

{director.guide(look, pics)}

{director.RULES}{SPLIT}LINES
{rows}

Answer with only a JSON array (may be empty): [{{"scene": number, "problem": "short", "new": {{the whole new scene}}}}]"""
        try:
            got = director._array(see(ask, [sheet(scenes, stage, part)], cfg))
        except Exception as e:  # noqa: BLE001
            log(f"the AI couldn't look at the drawings ({str(e)[:100]})")
            break
        for g in got[:4]:
            i = int(g.get("scene") or 0) - 1 if isinstance(g, dict) and str(g.get("scene", "")).isdigit() else -1
            if i in part and isinstance(g.get("new"), dict) and g["new"].get("things"):
                s = scenes[i]
                new = director.clean(dict(g["new"], start=s["start"], end=s["end"], text=s["text"], of=s.get("of"), who=s.get("who"), seed=s["seed"], by="ai", **({"in": s["in"]} if "in" not in g["new"] else {})), words, pics, s["seed"])
                if s.get("wish"):
                    new["wish"] = s["wish"]
                scenes[i] = new
                found.append({"scene": i + 1, "at": round(s["start"], 1), "problem": str(g.get("problem") or "didn't tell its line")[:140], "fixed": "the AI staged it again"})
        if progress:
            progress(min(1, (a + 12) / len(ids)), "The AI is looking at the drawings")
    if found:
        log(f"the AI looked at the drawings and restaged {len(found)} scenes")
    return found


# ======================================================================= watching the finished film
RATE = 10  # pictures looked at per second


def _runs(bad: np.ndarray, least: float) -> list[tuple[float, float]]:
    """(from, to) in seconds of every stretch that is bad for at least this long."""
    out, a = [], None
    for i, v in enumerate(np.r_[bad, False]):
        if v and a is None:
            a = i
        elif not v and a is not None:
            if (i - a) / RATE >= least:
                out.append((a / RATE, i / RATE))
            a = None
    return out


def watch(path: str, scenes: list[dict], progress=None) -> dict:
    """Watch the finished video from start to end, ten pictures a second. Returns what is wrong, where, and how
    well the pictures keep time with the plan: {"seen": seconds, "bad": [{scene, at, for, problem}], "late": seconds}."""
    total = scenes[-1]["end"]
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", path], capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    vw, vh = (int(x) for x in (r.stdout.strip().split(",") + ["1920", "1080"])[:2]) if r.stdout.strip() else (1920, 1080)
    W, H = (192, 108) if vw >= vh else (108, 192)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf", f"fps={RATE},scale={W}:{H}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    marks, moved, before, n = [], [], None, 0
    while True:
        raw = p.stdout.read(W * H)
        if len(raw) < W * H:
            break
        f = np.frombuffer(raw, np.uint8).reshape(H, W)[int(H * .055):int(H * .78)].astype(np.int16)  # (above the captions)
        marks.append(float(((np.abs(np.diff(f, axis=0))[:, :-1] + np.abs(np.diff(f, axis=1))[:-1]) > 16).mean()))
        moved.append(float(np.abs(f - before).mean()) if before is not None else 99.0)
        before, n = f, n + 1
        if progress and n % 100 == 0:
            progress(min(1.0, n / RATE / total), "Watching the finished video")
    p.wait()
    marks, moved = np.array(marks), np.array(moved)
    at = lambda t: next((i for i, s in enumerate(scenes) if s["start"] <= t < s["end"]), len(scenes) - 1)  # noqa: E731
    bad = [{"scene": at((a + b) / 2), "at": round(a, 1), "for": round(b - a, 1), "problem": "nothing in the picture"} for a, b in _runs(marks < .006, .45)]
    bad += [{"scene": at((a + b) / 2), "at": round(a, 1), "for": round(b - a, 1), "problem": "the picture stood still"} for a, b in _runs(moved < .05, 2.5)]
    # does every clean cut come when the plan says? (then pictures and voice are in step to the end)
    off = []
    for a, b in zip(scenes, scenes[1:]):
        k = int(np.ceil(b["start"] * RATE - .01))
        if (b.get("in") or "cut") == "cut" and min(a["dur"], b["dur"]) > .9 and 5 <= k < len(moved) - 5:
            near = moved[k - 5:k + 6]
            if near.max() > 8:
                off.append((int(near.argmax()) - 5) / RATE)
    tail = off[-max(6, len(off) // 4):]
    return {"seen": round(n / RATE, 1), "bad": sorted(bad, key=lambda b: b["at"]), "late": float(np.median(tail)) if len(tail) >= 4 else 0.0, "cuts": len(off)}


def mend(scenes: list[dict], bad: list[dict], words: list[dict], pics: set) -> list[dict]:
    """Change the scenes in which something was wrong. Returns what was done; scenes of the approved opening stay."""
    done, story = [], " ".join(x["text"] for x in scenes)
    for b in bad:
        i = b["scene"]
        s = scenes[i]
        if s.get("set") or any(d["scene"] == i + 1 for d in done):
            continue
        if "still" in b["problem"]:
            s["cam"], did = "pan" if s["cam"] != "pan" else "push", "gave the camera a move"
        else:
            solid = [t for t in s["things"] if t["kind"] != "mark" and t["kind"] not in director.LIGHTING]
            first = min(solid, key=lambda t: float(t.get("at") or 0), default=None)
            if first is not None and float(first.get("at") or 0) > .12 and not s.get("mended"):
                first["at"], did = .05, "brought it in at the start"
            else:
                line = {"start": s["start"], "end": s["end"], "text": s["text"], "of": s.get("of"), "who": s.get("who"), "words": [x for x in words if s["start"] - .02 <= x["start"] < s["end"] - .02]}
                new = director.another(line, 2 + int(s.get("mended") or 0), story, pics)
                new = director.clean(dict(new, seed=s["seed"], things=new["things"] + [t for t in s["things"] if t["kind"] == "term"], **{"in": s["in"]}), words, pics, s["seed"])
                scenes[i] = s = dict(new, **{k: s[k] for k in ("wish", "mended") if s.get(k)})
                did = "staged it again"
        s["mended"] = int(s.get("mended") or 0) + 1
        done.append({"scene": i + 1, "at": b["at"], "problem": f"{b['problem']} for {b['for']:g} seconds in the finished video", "fixed": did})
    return done


def watched(rep: dict, scenes: list[dict]) -> list[dict]:
    """What the watching found, as checks for the video's page."""
    clock = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"  # noqa: E731
    left, whole = rep["bad"], abs(rep["seen"] - scenes[-1]["end"]) < 1.5
    return [{"name": "Watched to the end", "hard": True, "ok": whole and not any(b["for"] >= 1 for b in left),
             "detail": (f"{clock(rep['seen'])} watched, something to see at every moment" if not left else "; ".join(f"{b['problem']} at {clock(b['at'])} for {b['for']:g}s" for b in left[:5]))
             if whole else f"only {clock(rep['seen'])} of {clock(scenes[-1]['end'])} is there"},
            {"name": "Pictures in step with the voice", "hard": True, "ok": abs(rep["late"]) <= .25, "detail": f"{rep['cuts']} cuts measured, the last ones {abs(rep['late']):.1f}s off" if rep["cuts"] else "no clean cuts to measure"}]


def sound_check(path: str) -> list[dict]:
    """Does the sound stay clear of distortion? Measured on the finished video."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-vn", "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, text=True, errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r.stderr)
    return [{"name": "Sound never distorts", "ok": float(pk[-1]) <= -.3, "detail": f"loudest moment {float(pk[-1]):.1f} dB", "hard": False}] if pk else []


def quiet_check(effects: str, voice: str) -> list[dict]:
    """Do the sound effects stay far below the voice? Measured on what was really mixed, a minute at a time."""
    from .sound import RATE, loudness, read, speech
    x = read(effects)
    below = speech(voice)[0] - max(loudness(x[a:a + 60 * RATE]) for a in range(0, len(x), 60 * RATE))
    return [{"name": "Sound effects stay soft", "ok": bool(below >= 10), "detail": f"the loudest one is {below:.0f} dB below the voice", "hard": False}]


def as_checks(found: list[dict], n: int) -> list[dict]:
    return [{"name": "Every scene looked at", "ok": True, "hard": False, "detail": f"{n} scenes, " + (f"{len(found)} thing{'s' * (len(found) > 1)} put right" if found else "nothing to put right")}]
