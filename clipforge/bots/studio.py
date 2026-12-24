"""The Studio: turns a voiceover into a finished hand-drawn film, by itself.

plan (Director) -> check (Reviewer) -> draw every scene on all processor cores -> sound -> hand over to be cut
together with captions. Every scene is its own small film, kept by its contents: change one scene and only that
one (and its neighbours' transitions) is drawn again."""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path

import cv2
import numpy as np

from . import critic, director, look as looks, puppet, scenes as sc, terms
from .doodle import finish
from .sound import Library

NAME = "Studio"
FPS = 30
VERSION = 5  # change when the drawing itself changes, so old pieces aren't reused


def setup(cfg: dict, cast: dict, story: dict, size) -> dict:
    """Everything a worker needs to draw, as plain data."""
    fonts = str(Path(cfg["paths"]["fonts"]))
    main = {k: [str(x) for x in v] for k, v in (cast.get("main") or {}).items()}
    return {"fonts": fonts, "clips": str(Path(fonts).parent / "clipart.zip"), "main": main, "size": tuple(size), "backs": {k: str(v) for k, v in (cast.get("backgrounds") or {}).items()}, "look": looks.Look.of(story.get("look")).data()}


def pictures(cfg: dict) -> set:
    """Names of the ready drawings scenes can use."""
    return sc.Pics(str(Path(cfg["paths"]["fonts"]).parent / "clipart.zip")).names


def stage_for(kit: dict, size=None) -> sc.Stage:
    return sc.Stage(kit["fonts"], sc.Pics(kit["clips"]), puppet.narrator({"main": kit["main"]}), size or kit["size"], looks.Look.of(kit["look"]), kit.get("backs"))


# ======================================================================= planning
def hook_end(words: list[dict], kit: dict) -> float:
    """Where the approved Khalid opening ends in this voiceover, or 0 when it isn't that voiceover."""
    from .hook import Hook
    lk = looks.Look.of(kit["look"])
    if tuple(kit["size"]) != (1920, 1080) or lk.colours or lk.fill != "flat" or not kit["main"]:
        return 0.0
    if not isinstance(puppet.narrator({"main": kit["main"]}), puppet.Narrator):
        return 0.0
    ws = [(director.bare(w["word"]), w["start"]) for w in words if w["start"] < 33]
    want = {"imagine": 0.0, "real": 10.2, "opposite": 26.3, "soldier": 30.4}
    for k, t in want.items():
        if not any(b == k and abs(s - t) < .9 for b, s in ws):
            return 0.0
    cut = next((s for (b, s), (b2, _) in zip(ws, ws[1:]) if b == "he" and b2 == "was" and 30.6 < s < 32), 0.0)
    return cut if cut and Hook.CUTS else 0.0


def make_plan(nar: dict, kit: dict, story: dict, cfg: dict, llm=None, see=None, log=print, progress=None) -> tuple[list[dict], list[dict]]:
    words, total = nar["words"], nar.get("duration") or nar["lines"][-1]["end"] + .6
    pics = sc.Pics(kit["clips"]).names
    look = looks.Look.of(kit["look"])
    step = (lambda a, b: (lambda f, n: progress(a + (b - a) * f, n))) if progress else (lambda a, b: None)
    end = 0.0 if story.get("own_opening") is False else hook_end(words, kit)
    rest = [w for w in words if w["start"] >= end - .01]
    from .stickman import is_automatic
    wishes = [(l["start"] - end, l["end"] - end + .2, l["visual"].strip()) for l in nar.get("lines") or []
              if (l.get("visual") or "").strip() and not is_automatic(l["visual"])]  # (old automatic directions aren't wishes)
    plan = director.plan([dict(w, start=w["start"] - end, end=w["end"] - end) for w in rest], total - end, pics, look, cfg, llm, log=log, progress=step(0, .5), wishes=wishes)
    asked = {}
    for i, s in enumerate(plan):  # without an AI, do what can be understood of your notes, once for each line
        if s.get("wish") and s.get("by") != "ai" and s["wish"] not in asked:
            try:
                new, did = change(plan, i, s["wish"], [dict(w, start=w["start"] - end, end=w["end"] - end) for w in rest], pics, look, cfg)
                plan[i] = dict(new, wish=s["wish"])
                asked[s["wish"]] = did
            except ValueError:
                asked[s["wish"]] = ""
    if wishes:
        lost = [w for w, did in asked.items() if not did]
        log(f"followed your notes on {len(wishes) - len(lost)} of {len(wishes)} lines" + (f"; without an AI I couldn't work out: {'; '.join(lost)[:200]}" if lost else ""))
    for s in plan:
        s["start"], s["end"] = round(s["start"] + end, 3), round(s["end"] + end, 3)
    if end:
        plan.insert(0, {"set": "khalid-hook", "start": 0.0, "end": end, "dur": end, "text": " ".join(w["word"] for w in words if w["start"] < end), "place": "desert", "cam": "still", "in": "cut", "seed": 0, "things": []})
        log("using the opening you approved, shot for shot")
    small = stage_for(kit, _small(kit["size"]))
    plan, found = critic.review(plan, small, words, pics, log, step(.5, .8))
    if see is not None:
        found += critic.second_look(plan, small, words, pics, look, see, cfg, log, step(.8, 1))
    return plan, found


def _small(size):
    return (640, 360) if size[0] >= size[1] else (360, 640)


# ======================================================================= drawing
_K: dict = {}


def _worker_kit(kit):
    k = json.dumps(kit, sort_keys=True)
    if _K.get("k") != k:
        cv2.setNumThreads(1)
        _K.clear()
        _K.update(k=k, stage=stage_for(kit))
    return _K["stage"]


def _hook(stage):
    if "hook" not in _K:
        from .hook import Hook
        looks.use(stage.look)
        _K["hook"] = Hook(stage.fonts, stage.n)
    return _K["hook"]


def picture(stage, plan, i, t):
    """Scene i at video time t, on paper."""
    s = plan[i]
    if s.get("set") == "khalid-hook":
        return _hook(stage).frame(t)
    return finish(stage.draw(s, min(max(0.0, t - s["start"]), s["dur"] + .6)))


def frame(stage, plan, i, t):
    """The finished picture at time t, inside scene i, transitions included."""
    s = plan[i]
    kind = s.get("in") or "cut"
    post = sc.SPAN[kind][1]
    if i and post and t < s["start"] + post:
        old = lambda: stage._hold(("end", i), lambda: picture(stage, plan, i - 1, plan[i - 1]["end"]))  # noqa: E731
        return sc.cross(kind, (t - s["start"]) / post, False, old, lambda: picture(stage, plan, i, t), t, s["seed"])
    if i + 1 < len(plan):
        kind = plan[i + 1].get("in") or "cut"
        pre = sc.SPAN[kind][0]
        if pre and t >= s["end"] - pre:
            return sc.cross(kind, (t - s["end"] + pre) / pre, True, lambda: picture(stage, plan, i, t), None, t, plan[i + 1]["seed"])
    return picture(stage, plan, i, t)


def _pipe(out, size):
    return subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                             "-threads", "2", "-crf", "17", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def draw_part(kit: dict, near: list[dict], i: int, f0: int, f1: int, out: str) -> str:
    """Draw frames f0..f1 of near[i]; near holds the scene with its neighbours. Runs in its own process."""
    stage = _worker_kit(kit)
    stage._h.clear()
    tmp = f"{out}.part.mp4"
    p = _pipe(tmp, kit["size"])
    for n in range(f0, f1):
        p.stdin.write(frame(stage, near, i, n / FPS).tobytes())
    p.stdin.close()
    if p.wait():
        raise RuntimeError("the picture could not be saved")
    os.replace(tmp, out)
    return out


def _key(kit, near, i, f0, f1):
    prev = near[i - 1] if i and (near[i].get("in") or "cut") != "cut" else None
    nxt = near[i + 1].get("in") if i + 1 < len(near) else None
    return hashlib.sha1(json.dumps([VERSION, kit["size"], kit["look"], kit["main"], kit.get("backs"), prev, near[i], nxt, near[i + 1].get("seed") if nxt and nxt != "cut" else 0, f0, f1], sort_keys=True).encode()).hexdigest()[:20]


def draw(plan: list[dict], kit: dict, folder: Path, log=print, progress=None, workers: int | None = None) -> list[dict]:
    """Every scene as a small film: [{src, dur}] in order. Pieces that already exist are used again."""
    folder.mkdir(parents=True, exist_ok=True)
    jobs, shots, keep = [], [], set()
    for i, s in enumerate(plan):
        a, b = round(s["start"] * FPS), round(s["end"] * FPS)
        near, j = plan[max(0, i - 1):i + 2], min(i, 1)
        cuts = list(range(a, b, 240)) if s.get("set") else [a]  # a long set piece is drawn in parts
        for f0, f1 in zip(cuts, cuts[1:] + [b]):
            if f1 <= f0:
                continue
            out = folder / f"{_key(kit, near, j, f0, f1)}.mp4"
            keep.add(out.name)
            shots.append({"src": str(out), "dur": (f1 - f0) / FPS})
            if not out.exists():
                jobs.append((kit, near, j, f0, f1, str(out)))
    frames, done = sum(j[4] - j[3] for j in jobs) or 1, 0
    if len(shots) > len(jobs):
        log(f"drawing {len(jobs)} of {len(shots)} pieces; the rest haven't changed")
    n = workers or max(1, min(8, (os.cpu_count() or 2) - (1 if (os.cpu_count() or 2) > 2 else 0)))

    def tell(j):
        nonlocal done
        done += j[4] - j[3]
        if progress:
            progress(done / frames, f"Drawing the scenes ({round(100 * done / frames)}%)")
    if n > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as ex:  # fresh processes: copies of a busy one can hang
            fs = {ex.submit(draw_part, *j): j for j in sorted(jobs, key=lambda j: j[3] - j[4])}
            for f in as_completed(fs):
                f.result()
                tell(fs[f])
    else:
        for j in jobs:
            draw_part(*j)
            tell(j)
    for f in folder.glob("*.mp4"):
        if f.name not in keep:
            f.unlink(missing_ok=True)
    return shots


# ======================================================================= sound
def effects(plan: list[dict], cfg: dict, total: float, audio: str, out: Path, how: str = "on") -> tuple[str | None, int]:
    """how: on, soft (quieter still), scenes (the big words stay silent) or off; see knobs.EFFECTS."""
    lib = Library(Path(cfg["paths"]["fonts"]).parent / "sounds")
    if not lib.sounds or how == "off":
        return None, 0
    ev = []
    if plan and plan[0].get("set") == "khalid-hook":
        from .hook import Hook
        ev = [e for e in Hook.sounds() if e[0] < plan[0]["end"] - .3]
    ev += sc.scene_sounds([s for s in plan if not s.get("set")], words=how != "scenes")
    return lib.mix(ev, total, audio, out, volume=-4.0 if how == "soft" else 0.0), len(ev)


# ======================================================================= the whole film
def retime(plan: list[dict], old: list[dict], new: list[dict], total: float) -> list[dict]:
    """The scenes of a film whose voice was said again in places: every cut and every action goes with the word it was made
    for. Scenes in which nothing moved stay as they are, so they needn't be drawn again."""
    a, b = [director.bare(w["word"]) for w in old], [director.bare(w["word"]) for w in new]
    t0, t1 = [0.0], [0.0]
    for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for q in range(m.size):
            x, y = old[m.a + q]["start"], new[m.b + q]["start"]
            if x > t0[-1] + .01 and y > t1[-1] + .01:
                t0.append(x), t1.append(y)
    end = max(plan[-1]["end"], t0[-1] + .02)
    t0.append(end), t1.append(max(total, t1[-1] + .02))

    def at(t):
        q = float(np.interp(t, t0, t1))
        return t if abs(q - t) < .02 else q
    out = json.loads(json.dumps(plan))
    for s, p in zip(out, plan):
        s["start"], s["end"] = round(at(p["start"]), 3), round(at(p["end"]), 3)
        if (s["start"], s["end"]) != (p["start"], p["end"]):
            s["dur"] = round(s["end"] - s["start"], 3)
        for t, q in zip(s["things"], p["things"]):
            for k in ("at", "until"):
                if isinstance(q.get(k), (int, float)) and q[k] > .05:
                    v = at(p["start"] + q[k]) - s["start"]
                    t[k] = q[k] if abs(v - q[k]) < .02 else round(max(0.0, v), 3)
    return out


def film(script: dict, nar: dict, cast: dict, story: dict, size, cfg: dict, work: Path, llm=None, see=None, log=print, progress=None) -> tuple[list[dict], dict]:
    """Shots for the assembler. The plan is kept in the script, so scenes can be changed later."""
    kit = setup(cfg, cast, story, size)
    say = (lambda a, b: (lambda f, n=None: progress(a + (b - a) * f, n))) if progress else (lambda a, b: None)
    plan, found = script.get("scenes"), script.get("review") or []
    total = nar.get("duration") or nar["lines"][-1]["end"] + .6
    if script.get("own_opening") is False:
        story = dict(story, own_opening=False)
    if not plan or abs(plan[-1]["end"] - total) > .5:
        plan, found = make_plan(nar, kit, story, cfg, llm, see, log, say(0, .2))
        script["scenes"], script["review"] = plan, found
        script.pop("cards", None)
    if script.get("cards") is None:  # once: what you take out afterwards stays out
        script["cards"] = terms.show(plan, nar["words"], stage_for(kit, _small(kit["size"])), log)
    shots = draw(plan, kit, work / "scenes", log, say(.2, 1))
    nar["sfx"], n = effects(plan, cfg, total, nar["audio"], work / "sfx.wav", story.get("effects") or "on")
    log(f"{len(plan)} scenes, a new one every {total / max(1, len(plan)):.1f}s, " + (f"{n} soft sounds, all equally quiet" if n else "no sound effects"))
    return shots, {"scenes": len(plan), "found": found}


# ======================================================================= changing scenes afterwards
PLACE_WORDS = {"night": "night", "sunset": "dusk", "sunrise": "dusk", "dusk": "dusk", "desert": "desert", "camp": "camp", "tents": "camp", "town": "town", "madinah": "town", "city": "city", "makkah": "city", "hill": "hill",
               "battlefield": "battlefield", "road": "road", "palace": "palace", "sea": "sea", "ocean": "sea", "room": "room", "inside": "room", "map": "map", "dark": "dark", "plain": "paper", "empty": "paper", "paper": "paper", "rays": "rays", "page": "page"}


def change(plan: list[dict], i: int, wish: str, words: list[dict], pics: set, look, cfg: dict, llm=None) -> tuple[dict, str]:
    """Scene i the way you asked for it, and what was done. Raises ValueError with a plain reason if it can't."""
    if plan[i].get("set"):
        raise ValueError("That is the opening you approved, kept shot for shot. Ask me to restage the opening if you want new scenes there.")
    if llm is None:
        return _change_by_words(plan, i, wish, words, pics)
    if cfg["story"]["llm"] != "anthropic":  # a small local AI: what can be done without it is done better without it
        try:
            return _change_by_words(plan, i, wish, words, pics)
        except ValueError:
            pass
    try:
        return _change_by_ai(plan, i, wish, words, pics, look, cfg, llm)
    except Exception as e:  # noqa: BLE001
        why = str(e)[:160] or type(e).__name__
        try:
            new, did = _change_by_words(plan, i, wish, words, pics)
        except ValueError as no:
            raise ValueError(f"The AI didn't answer ({why}). {no}") from None
        return new, f"{did} (The AI didn't answer, so I did this on my own: {why})"


def _change_by_ai(plan, i, wish, words, pics, look, cfg, llm):
    import re
    from .story import SPLIT
    s = plan[i]
    raw = llm(f"""You are changing one scene of a hand-drawn explainer video because its owner asked for it.

{director.guide(look, pics)}

{director.RULES}{SPLIT}THE SCENE NOW ({s['dur']:.1f}s), while the voice says "{s['text']}"{director.facts(s)}:
{json.dumps({k: s[k] for k in ('place', 'cam', 'in', 'things')}, ensure_ascii=False)}
THE SCENES AROUND IT: before: {json.dumps([t.get('kind') for t in plan[i - 1]['things']] if i else [])} after: {json.dumps([t.get('kind') for t in plan[i + 1]['things']] if i + 1 < len(plan) else [])}
WHAT THE OWNER WANTS: {wish}

Answer with only JSON: {{"did": "one short sentence on what you changed", "scene": {{the whole new scene}}}}""", cfg, 4000)
    if "{" not in raw:
        raise RuntimeError("it gave no scene")
    got = json.JSONDecoder().raw_decode(raw[raw.index("{"):])[0]
    if not isinstance(got.get("scene"), dict) or not got["scene"].get("things"):
        raise RuntimeError("it gave no scene")
    new = director.clean(dict(got["scene"], start=s["start"], end=s["end"], text=s["text"], of=s.get("of"), who=s.get("who"), seed=s["seed"], by="ai"), words, pics, s["seed"])
    return new, re.sub(r"\s+", " ", str(got.get("did") or "Changed the scene."))[:300]


def _change_by_words(plan, i, wish, words, pics):
    import re
    s = plan[i]
    t, new, did = wish.lower(), json.loads(json.dumps(s)), []
    if re.search(r"\b(other|another|different(ly)?|new|redo|again|don'?t like|bad|boring|restage|else)\b", t):
        cuts = [{"start": s["start"], "end": s["end"], "text": s["text"], "of": s.get("of"), "who": s.get("who"), "words": [w for w in words if s["start"] - .02 <= w["start"] < s["end"] - .02]}]
        story_words = " ".join(p["text"] for p in plan)
        now = {json.dumps([(x["kind"], x.get("do")) for x in s["things"] if x["kind"] != "term"])}
        for k in range(40):  # the director's other ideas for the same line, best first
            cand = director.another(cuts[0], k, story_words, pics)
            if json.dumps([(x["kind"], x.get("do")) for x in cand["things"]]) not in now and not (i and cand["place"] == plan[i - 1]["place"]):
                new = dict(cand, things=cand["things"] + [x for x in s["things"] if x["kind"] == "term"], **{"in": s["in"]})
                did.append("staged it a different way")
                break
    already = ""
    for w, p in PLACE_WORDS.items():
        if not re.search(rf"\b{w}\b", t) or re.search(rf"(no|not|without|less) {w}", t):
            continue
        if p == "night" and new["place"] in director.OUTSIDE and not new.get("night"):  # the same place, after dark
            new["night"] = True
            did.append("made it night")
        elif new["place"] == p or p == "night" and new.get("night"):
            already = {"night": "It is already night in that scene.", "dusk": "That scene is already at sunset."}.get(p, f"That scene is already there: {sc.PLACES[p].split('(')[0].strip()}.")
            continue
        else:
            new["place"] = p
            new.pop("night", None)
            did.append({"night": "made it night", "dusk": "put it at sunset", "paper": "gave it an empty page", "dark": "made it dark"}.get(p) or f"moved it to: {sc.PLACES[p].split('(')[0].strip()}")
        break
    if re.search(r"\b(day|daytime|daylight|morning)\b", t) and (new.get("night") or new["place"] in ("night", "dark")):
        new.pop("night", None)
        new["place"] = "desert" if new["place"] in ("night", "dark") else new["place"]
        did.append("made it day")
    big = [x for x in new["things"] if x["kind"] not in sc.WORDS]
    if re.search(r"\b(bigger|larger|closer|zoom in)\b", t):
        for x in big:
            x["size"] = round(min(8.5, float(x.get("size") or 4) * 1.3), 2)
        did.append("made everything bigger")
    if re.search(r"\b(smaller|further|wider|zoom out)\b", t):
        for x in big:
            x["size"] = round(float(x.get("size") or 4) * .75, 2)
        did.append("made everything smaller")
    if re.search(r"\b(no|remove|without|delete|take out|hide)\b.*\b(text|words?|writing|letters|title|label)\b|\btake\b.*\b(text|words?|writing|letters|title|label)\b.*\b(out|away|off)\b", t):
        new["things"] = [x for x in new["things"] if x["kind"] not in sc.WORDS]
        if len(new["things"]) < len(s["things"]):
            did.append("took the writing out")
        else:
            raise ValueError("There is no writing in that scene. The captions at the bottom belong to the whole video.")
    m = re.search(r"(?:write|say|text|title)[^\"“]*[\"“]([^\"”(]{1,40}\([^\"”)]{1,80}\))[\"”]", wish, re.I) or re.search(r"(?:write|say|text|title)[^\"“']*[\"“']([^\"”']{1,34})[\"”']", wish, re.I)
    if m and "text" not in "".join(did):
        b = re.match(r"(.+?)\s*\((.+)\)$", m.group(1))  # "Ummah (the whole Muslim community)": the word big, its meaning in brackets
        new["things"] = [x for x in new["things"] if x["kind"] not in sc.WORDS] + [{"kind": "term", "text": b.group(1), "means": b.group(2), "x": .5, "y": .16, "at": .2} if b else {"kind": "big", "text": m.group(1), "x": .5, "y": .14, "at": .2}]
        did.append(f"wrote “{m.group(1)}”")
    if re.search(r"\b(no|remove|without|hide|take out)\b.*\b(narrator|explainer|stickman|my (guy|character))\b", t):
        new["things"] = [x for x in new["things"] if x["kind"] != "narrator"] or [{"kind": "crowd", "side": "people", "n": 5, "x": .5, "do": "look", "at": 0}]
        did.append("took your stickman out")
    elif re.search(r"\b(add|put|show|with)\b.*\b(narrator|explainer|stickman|my (guy|character))\b", t):
        new["things"].append({"kind": "narrator", "x": .82, "pose": "point_left", "at": .1, "size": 7})
        did.append("put your stickman in")
    if re.search(r"\b(slow|slower|calm|still|smooth)\b", t):
        new["cam"] = "still"
        did.append("calmed the camera")
    if re.search(r"\b(mirror|flip|other side)\b", t):
        critic._mirror(new)
        did.append("turned it round")
    for k, v in (("question mark", "?"), ("exclamation", "!")):
        if k in t:
            new["things"].append({"kind": "mark", "text": v, "x": .74, "y": .2, "at": .4, "size": 1.5, "red": True})
            did.append(f"added a {v}")
    if not did and already:
        raise ValueError(already)
    if not did:
        raise ValueError("I couldn't work out that change on my own. I can stage it differently, move it (night, camp, city, map...), make things bigger or smaller, change or remove writing, add or remove your stickman, calm the camera, or flip it. "
                         "With an AI connected in Settings you can ask for anything.")
    new = director.clean(new, words, pics, new.get("seed", s["seed"]))
    return new, "I " + (", ".join(did[:-1]) + " and " if len(did) > 1 else "") + did[-1] + "."
