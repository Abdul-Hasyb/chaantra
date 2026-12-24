"""The look of the drawings: paper, ink, colours, pen, movement and pace, all in one small record.

The doodle engine asks the current look about every line it draws, so the same scenes can be drawn on
paper, on a whiteboard, on a chalkboard or in the look of a video you like. `learn` measures that from the
video itself. It takes the way a video is drawn (colours, line, texture, rhythm), never its characters."""
from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

import cv2
import numpy as np

from ..media import ffmpeg as ff

NAME = "Style Copier"
BASE = {"paper": (236, 232, 222), "ink": (38, 34, 32), "red": (190, 62, 44), "ochre": (222, 164, 70), "green": (112, 140, 96),
        "blue": (112, 138, 156), "sand": (222, 204, 166), "sand2": (206, 182, 138), "cream": (248, 245, 236), "glow": (252, 238, 194)}


@dataclass
class Look:
    name: str = "Doodle paper"
    colours: dict = field(default_factory=dict)  # base colour name -> its colour in this look
    papers: list = field(default_factory=list)   # the backgrounds of a video that has several
    line: float = 1.0       # thickness of the pen
    wobble: float = 1.0     # how shaky it is
    boil: float = 6.0       # new wobbles per second
    outline: bool = True    # shapes have an ink outline
    fill: str = "flat"      # flat | hatch | crayon | none
    grain: float = 1.0      # paper texture
    body: str = "robe"      # robe | stick: how people are built
    pace: float = 2.7       # seconds per scene
    camera: float = 1.0     # how much the camera moves
    caption: dict = field(default_factory=dict)
    source: str = ""        # the video it was learned from
    notes: list = field(default_factory=list)
    brief: str = ""         # the style in words, for the AI director

    def __post_init__(self):
        self._t, self._at = {}, {}
        self._a = [(np.array(BASE[k], np.float32), np.array(v, np.float32) - np.array(BASE[k], np.float32))
                   for k, v in self.colours.items() if k in BASE]

    def tone(self, col):
        """This look's version of a colour: colours near a base colour move with it."""
        if not self._a:
            return col
        key = tuple(int(c) for c in col[:3])
        if key not in self._t:
            c = np.array(key, np.float32)
            w = np.array([1.0 / (((c - a) ** 2).sum() + 30.0) ** 1.5 for a, _ in self._a])
            d = sum(wi * mv for wi, (_, mv) in zip(w, self._a)) / w.sum()
            self._t[key] = tuple(int(x) for x in np.clip(c + d, 0, 255))
        return self._t[key]

    def at(self, place: str, seed: int = 0) -> "Look":
        """This look with the background of one place: a video with several keeps several."""
        if len(self.papers) < 2:
            return self
        i = (seed if place in ("paper", "rays") else sum(map(ord, place))) % len(self.papers)
        if i not in self._at:
            self._at[i] = replace(self, colours=_apart({**self.colours, **_ground(self.papers[i], self.colours.get("ochre", BASE["ochre"]))}), papers=[])
        return self._at[i]

    def data(self) -> dict:
        d = asdict(self)
        if not self.papers:
            d.pop("papers")
        return d

    @staticmethod
    def of(d: dict | None) -> "Look":
        d = d or {}
        if d.get("preset") in PRESETS:
            return PRESETS[d["preset"]]
        keep = {k: v for k, v in d.items() if k in Look.__dataclass_fields__}
        if "colours" in keep:
            keep["colours"] = {k: tuple(int(x) for x in v) for k, v in keep["colours"].items() if k in BASE}
        keep["papers"] = [tuple(int(x) for x in v) for v in keep.get("papers") or []]
        return Look(**keep)


PRESETS = {
    "doodle": Look(),
    "whiteboard": Look(name="Whiteboard", colours={"paper": (250, 250, 248), "ink": (28, 32, 44), "red": (208, 48, 48), "ochre": (238, 150, 40),
                       "green": (40, 140, 90), "blue": (40, 96, 190), "sand": (244, 244, 240), "sand2": (232, 234, 234), "cream": (253, 253, 251)},
                       line=0.9, wobble=0.55, boil=4, fill="none", grain=0.15, body="stick"),
    "chalk": Look(name="Chalkboard", colours={"paper": (44, 62, 56), "ink": (236, 236, 224), "red": (236, 130, 118), "ochre": (244, 212, 120),
                  "green": (150, 206, 150), "blue": (140, 190, 222), "sand": (56, 78, 70), "sand2": (62, 86, 77), "cream": (52, 72, 65), "glow": (250, 234, 176)},
                  line=1.05, wobble=1.3, fill="crayon", grain=1.6),
    "crayon": Look(name="Crayon book", colours={"paper": (246, 238, 218), "ink": (62, 48, 58), "red": (222, 74, 60), "ochre": (246, 180, 58),
                   "green": (104, 164, 88), "blue": (84, 142, 196), "sand": (244, 214, 150), "sand2": (232, 188, 112), "cream": (255, 250, 236)},
                   line=1.35, wobble=1.7, boil=5, fill="crayon", grain=1.4),
    "flat": Look(name="Clean flat", colours={"paper": (238, 234, 226), "ink": (44, 46, 62), "red": (214, 78, 66), "ochre": (240, 178, 82),
                 "green": (92, 156, 126), "blue": (88, 132, 184), "sand": (236, 212, 170), "sand2": (220, 188, 140), "cream": (252, 248, 240)},
                 line=0.9, wobble=0.12, boil=2, outline=False, grain=0.0),
    "ink": Look(name="Ink and wash", colours={"paper": (232, 226, 210), "ink": (24, 22, 26), "red": (150, 40, 34), "ochre": (188, 158, 108),
                "green": (130, 134, 116), "blue": (118, 126, 138), "sand": (214, 206, 186), "sand2": (190, 180, 158), "cream": (242, 238, 224)},
                line=1.25, wobble=1.2, fill="hatch", grain=1.5),
}
CURRENT = [PRESETS["doodle"]]


def use(look: Look):
    """Draw in this look from now on (in this process)."""
    CURRENT[0] = look


# ======================================================================= learning it from a video
def _lab(c):
    return cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)


def _frames(path: str, n: int = 48) -> tuple[list[np.ndarray], float, float]:
    """n pictures from the whole video, 720 pixels on the short side. Read with FFmpeg: it opens every format YouTube serves."""
    info = ff.probe(str(path))
    dur, fps, w, h = info["duration"], info["fps"] or 30.0, info["width"], info["height"]
    if not dur or not w:
        raise RuntimeError("this video couldn't be read")

    def one(t):
        try:
            return ff.grab_frame(str(path), float(t), width=round(w * 720 / min(w, h) / 2) * 2)
        except Exception:  # noqa: BLE001  (a moment that can't be read is skipped)
            return None
    with ThreadPoolExecutor(3) as ex:
        got = [f for f in ex.map(one, np.linspace(dur * .03, dur * .95, n)) if f is not None]
    return got, dur, fps


def _rhythm(path: str, dur: float, fps: float) -> tuple[float, float, float]:
    """(drawings per second, seconds between cuts, how much the picture travels) from a few short looks."""
    news, frames, cuts, secs, moves = 0, 0, 0, 0.0, []
    for at in np.linspace(.1, .85, 6):
        r = subprocess.run([ff.FFMPEG, "-v", "error", "-ss", f"{at * dur:.2f}", "-t", f"{min(8, dur / 8):.2f}", "-i", str(path), "-an", "-vf", "scale=160:90:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        look = np.frombuffer(r[:len(r) // 14400 * 14400], np.uint8).reshape(-1, 90, 160).astype(np.float32)
        for prev, g in zip(look, look[1:]):
            d = float(np.abs(g - prev).mean())
            frames += 1
            secs += 1 / fps
            news += d > 0.35
            if d > 22:
                cuts += 1
            elif d > 0.35:
                (dx, dy), _r = cv2.phaseCorrelate(prev, g)
                moves.append(min(8.0, (dx * dx + dy * dy) ** 0.5))
    if not frames:
        return 12.0, 3.0, 1.0
    return news / secs, secs / max(cuts, 1), float(np.mean(moves)) if moves else 0.0


_BEND = np.linalg.pinv(np.vander(np.arange(-20, 21, dtype=np.float64), 3, increasing=True))[0]


def _shaky(m: np.ndarray) -> np.ndarray:
    """How far the edges of the ink stray from smooth curves: ~.03 for clean computer lines, .15 and up by hand."""
    out = []
    for c in cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
        p = c[:, 0].astype(np.float64)
        if len(p) < 260 or np.ptp(p, 0).max() < m.shape[0] * .12:  # letters and crumbs say nothing about the hand
            continue
        q = [np.convolve(np.r_[p[-40:, a], p[:, a], p[:40, a]], np.ones(7) / 7, "same") for a in (0, 1)]
        out.append(np.hypot(*[z - np.convolve(z, _BEND, "same") for z in q])[40:-40])
    return np.concatenate(out) if out else np.zeros(0)


def _backgrounds(fr: list, main, ink) -> list:
    """The backgrounds of a video that changes its own from scene to scene (none when it keeps to one)."""
    h, w = fr[0].shape[:2]
    seen = []
    for f in fr:
        e = np.concatenate([f[int(h * .04):int(h * .16)].reshape(-1, 3), f[int(h * .1):int(h * .5), int(w * .02):int(w * .1)].reshape(-1, 3), f[int(h * .1):int(h * .5), int(w * .9):int(w * .98)].reshape(-1, 3)])[::3]
        q = (e // 12).astype(np.int32)
        _, inv, cnt = np.unique(q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2], return_inverse=True, return_counts=True)
        if cnt.max() > len(e) * .5:  # one flat colour behind everything
            seen.append(np.median(e[inv == np.argmax(cnt)], 0))
    groups: list = []
    for c in seen:
        g = next((g for g in groups if np.abs(_lab(c) - _lab(g[0])).sum() < 26), None)
        groups.append([c]) if g is None else g.append(c)
    good = [np.median(g, 0) for g in sorted(groups, key=len, reverse=True) if len(g) >= max(3, len(fr) * .08) and abs(_lab(np.median(g, 0))[0] - _lab(ink)[0]) > 60]
    if len(good) < 2 or max(len(g) for g in groups) > len(seen) * .7:
        return []
    good = sorted(good, key=lambda c: np.abs(_lab(c) - _lab(main)).sum())
    return [tuple(int(x) for x in c) for c in good[:5]]


def learn(path: str, name: str = "", log=print) -> Look:
    """Measure how a video is drawn."""
    fr, dur, fps = _frames(path)
    if len(fr) < 4:
        raise RuntimeError("this video couldn't be read")
    h, w = fr[0].shape[:2]
    # the paper: the colour most of the picture's edge has, over the whole video
    edge = np.concatenate([np.concatenate([f[int(h * .06):int(h * .2)].reshape(-1, 3), f[:, int(w * .03):int(w * .12)].reshape(-1, 3), f[:, int(w * .88):int(w * .97)].reshape(-1, 3)])[::5] for f in fr])
    q = (edge // 12).astype(np.int32)
    keys, inv, cnt = np.unique(q[:, 0] * 10000 + q[:, 1] * 100 + q[:, 2], return_inverse=True, return_counts=True)
    top = int(np.argmax(cnt))
    paper = np.median(edge[inv == top], 0)
    steady = float(cnt[top] / cnt.sum())
    px = np.concatenate([f[::3, ::3].reshape(-1, 3) for f in fr]).astype(np.uint8)
    lab = cv2.cvtColor(px[None], cv2.COLOR_RGB2LAB)[0].astype(np.float32)
    pl = _lab(paper)
    dark_paper = pl[0] < 110
    # the ink: the far end of the light range from the paper, where thin marks are
    L = lab[:, 0]
    lim = np.percentile(L, 98.5) if dark_paper else np.percentile(L, 1.5)
    sel = L >= lim if dark_paper else L <= lim
    ink = np.median(px[sel], 0)
    il = _lab(ink)[0]
    if abs(il - pl[0]) < 60:  # no real ink in this video
        ink = np.array((236, 236, 230) if dark_paper else (40, 36, 40), np.float32)
        il = _lab(ink)[0]
    papers = _backgrounds(fr, paper, ink)
    behind = [_lab(c) for c in papers] or [pl]
    # the pen: how thick thin ink marks are, how many edges carry ink, and the texture of paper and colour
    widths, inked, grain, rub, covered, shaded, stray = [], [], [], [], [], [], []
    flat_px = []
    for f in fr:
        lf = cv2.cvtColor(f, cv2.COLOR_RGB2LAB)
        Lf = lf[..., 0].astype(np.float32)
        m = (np.abs(Lf - il) < 50).astype(np.uint8)
        dt = cv2.distanceTransform(m, cv2.DIST_L2, 5)
        ridge = (dt > .9) & (dt >= cv2.dilate(dt, np.ones((3, 3))) - 1e-3)
        r = dt[ridge & (dt < min(h, w) * .012)]
        if len(r) > 60:
            widths.append(float(r.mean()))
        stray.append(_shaky(m))
        lab_f = lf.astype(np.float32)
        far = np.min([np.abs(lab_f - b).sum(2) for b in behind], 0)
        away_ink = (np.abs(lab_f - _lab(ink)).sum(2) if dark_paper else np.abs(Lf - il)) > 60  # on a board, coloured chalk is as light as the white
        # edges between two areas that both aren't ink: does a line run along them?
        soft = cv2.GaussianBlur(lf, (0, 0), 1.2).astype(np.float32)
        gx = np.abs(cv2.Sobel(soft[..., 0], cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(soft[..., 0], cv2.CV_32F, 0, 1))
        cgrad = sum(np.abs(cv2.Sobel(soft[..., c], cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(soft[..., c], cv2.CV_32F, 0, 1)) for c in (0, 1, 2))
        colour = (far > 34) & away_ink
        body = cv2.erode(colour.astype(np.uint8), np.ones((9, 9))) > 0
        rim = (cv2.dilate(body.astype(np.uint8), np.ones((13, 13))) > 0) & ~colour
        if rim.sum() > 300:
            inked.append(float(cv2.dilate(m, np.ones((3, 3)))[rim].mean()))
        covered.append(float(colour.mean()))
        hi = Lf - cv2.GaussianBlur(Lf, (0, 0), 2)
        page = cv2.erode((far < 26).astype(np.uint8), np.ones((9, 9))) > 0
        if page.mean() > .08:
            grain.append(float(hi[page].std()))
        if body.sum() > 800:
            rub.append(float(hi[body].std()))
            flat_px.append(f[body & (cgrad < 60)][::7])
        lap = np.abs(cv2.Laplacian(cv2.GaussianBlur(Lf, (5, 5), 0), cv2.CV_32F))
        shaded.append(float(((lap > 1.2) & (lap < 12)).mean()))
        del gx
    width = float(np.median(widths)) if widths else 2.0
    ring = float(np.median(inked)) if inked else 0.0
    outline = ring > OUTLINED or float(np.median(covered)) < .08
    g, gr = float(np.median(grain)) if grain else .5, float(np.median(rub)) if rub else .5
    flat = np.concatenate(flat_px) if flat_px else np.zeros((0, 3), np.uint8)
    colours = {"paper": tuple(int(x) for x in paper), "ink": tuple(int(x) for x in ink)}
    colours = _apart({**colours, **_colours(flat, colours["paper"])})
    drawings, every, travel = _rhythm(path, dur, fps)
    fill = "none" if np.median(covered) < .05 else "hatch" if gr > g + 6 else "crayon" if gr > g + 2.2 else "flat"
    stray = np.concatenate(stray)
    shake = float(np.median(stray)) if len(stray) > 2000 else (.2 if outline else .06)
    lk = Look(name=name or Path(path).stem[:40], colours=colours, papers=papers, line=round(float(np.clip((width - .9) / 1.75, .6, 2.3)), 2), outline=outline, fill=fill,
              wobble=round(float(np.clip((shake - .03) / .15, .08, 1.0)), 2), boil=float(np.clip(round(drawings / 4), 2, 8)), grain=round(float(np.clip((g - .5) / 1.0, 0, 1.8)), 2),
              pace=round(float(np.clip(every, 1.3, 4.5)), 2), camera=round(float(np.clip(.5 + travel * .8, .4, 1.6)), 2), source=str(path))
    lk.raw = dict(width=width, ring=ring, grain=g, rub=gr, covered=float(np.median(covered)), drawings=drawings, every=every, travel=travel, shaded=float(np.median(shaded)), steady=steady, shake=shake)
    if lk.raw["shaded"] > .5 or (steady < .1 and not papers):
        lk.notes.append("This video isn't drawn flat (it looks filmed, 3D or heavily shaded). I took its colours, pace and camera; the drawing stays hand-made.")
    if len(flat) < 300:
        lk.notes.append("It has almost no colour besides ink and paper, so the scenes stay simple too.")
    log(f"learned the look of {lk.name}: {'outlined' if outline else 'no outlines'}, {'clean' if lk.wobble < .4 else 'hand-drawn'} lines {lk.line:g}x as thick, {fill} fills, {len(papers) or 1} background{'s' if len(papers) > 1 else ''}, a new scene about every {lk.pace:g}s")
    return lk


OUTLINED = .68


def _ground(paper, ochre) -> dict:
    """The colours that lie on the paper: ground, light parts and glow."""
    P, o, dark = np.array(paper, np.float32), np.array(ochre, np.float32), _lab(paper)[0] < 110
    mix = lambda a, b, k: tuple(int(x) for x in np.clip(np.asarray(a, np.float32) * (1 - k) + np.asarray(b, np.float32) * k, 0, 255))  # noqa: E731
    return {"paper": tuple(int(x) for x in paper), "sand": mix(P, o, .16 if dark else .26), "sand2": mix(P, o, .26 if dark else .48),
            "cream": tuple(int(x) for x in np.clip(P + 11, 0, 255)) if dark else mix(P, (255, 255, 255), .55), "glow": mix((255, 246, 214), o, .35)}


def _apart(colours: dict) -> dict:
    """Side colours that would sink into this paper become darker (or lighter on a dark one)."""
    p, out = _lab(colours["paper"]), dict(colours)
    for n in ("red", "ochre", "green", "blue"):
        c = _lab(out.get(n, BASE[n]))
        if np.abs(c - p).sum() < 48:
            c[0] = c[0] - 58 if p[0] > 110 else c[0] + 58
            out[n] = tuple(int(x) for x in cv2.cvtColor(np.uint8([[np.clip(c, 0, 255)]]), cv2.COLOR_LAB2RGB)[0, 0])
    return out


def _colours(px, paper) -> dict:
    """This look's red, ochre, green and blue: the video's own where it has one near, otherwise ours made as
    strong and as light as its colours are. So two sides of a story never end up the same colour."""
    out, dark = {}, _lab(paper)[0] < 110
    names = ["red", "ochre", "green", "blue"]
    ratio, lift = .55, 0.0
    found = []
    if len(px) > 300:
        lab = cv2.cvtColor(px[None].astype(np.uint8), cv2.COLOR_RGB2LAB)[0].astype(np.float32)
        ab = lab[:, 1:] - 128
        ch = np.hypot(ab[:, 0], ab[:, 1])
        hue = np.degrees(np.arctan2(ab[:, 1], ab[:, 0])) % 360
        strong = ch > max(9.0, np.percentile(ch, 55) * .8)
        rest = strong.copy()
        for _ in range(7):
            hist = np.bincount((hue[rest] // 10).astype(int), minlength=36).astype(np.float32)
            hist = hist + np.roll(hist, 1) + np.roll(hist, -1)
            k = int(np.argmax(hist))
            if hist[k] < max(60, strong.sum() * .012):
                break
            near = rest & (np.abs((hue - (k * 10 + 5) + 180) % 360 - 180) < 18)
            live = ch + lab[:, 0] * .8 if dark else ch  # chalk on a dark board: the brightest strokes are its real colour
            top = near & (live >= np.percentile(live[near], 82))
            c = np.median(lab[top], 0)
            found.append((float(np.degrees(np.arctan2(c[2] - 128, c[1] - 128)) % 360), c))
            rest &= ~near
        base = np.mean([np.hypot(*(_lab(BASE[n])[1:] - 128)) for n in names])
        if found:
            ratio = float(np.clip(np.mean([np.hypot(c[1] - 128, c[2] - 128) for _, c in found]) / base, .5, 1.7))
            lift = float(np.clip(np.mean([c[0] for _, c in found]) - np.mean([_lab(BASE[n])[0] for n in names]), -45, 60))
    used = set()
    for n in names:
        b = _lab(BASE[n])
        h = np.degrees(np.arctan2(b[2] - 128, b[1] - 128)) % 360
        best = min(((abs((fh - h + 180) % 360 - 180), q) for q, (fh, _) in enumerate(found) if q not in used), default=(999, -1))
        if best[0] < (34 if n in ("red", "ochre") else 48):
            used.add(best[1])
            c = found[best[1]][1]
        else:
            c = np.array([np.clip(b[0] + lift, 40, 225), 128 + (b[1] - 128) * ratio, 128 + (b[2] - 128) * ratio])
        if dark and c[0] < 172:  # on a dark board colours have to be light to be seen
            c = np.array([172, *(128 + (c[1:] - 128) * min(1.45, 172 / max(c[0], 60)))])
        out[n] = tuple(int(x) for x in cv2.cvtColor(np.uint8([[np.clip(c, 0, 255)]]), cv2.COLOR_LAB2RGB)[0, 0])
    out.update(_ground(paper, out["ochre"]))
    return out


def with_ai(look: Look, path: str, see, cfg: dict, log=print) -> Look:
    """Let the AI look at frames too: it can name what measuring can't (how people are built, the feel)."""
    fr, _, _ = _frames(path, 9)
    ask = """These are frames from one video whose drawing style I want to use for my own original scenes. Describe only the style, no characters or brands.
Answer with only JSON: {"brief": "two sentences on how it is drawn and staged", "body": "stick" or "robe" (stick = people are thin line bodies),
"fill": "flat"|"hatch"|"crayon"|"none", "outline": true|false, "wobble": 0-2 (0 = perfectly clean lines, 1 = hand-drawn, 2 = very shaky)}"""
    try:
        import re
        raw = see(ask, fr, cfg)
        d = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        look.brief = str(d.get("brief") or "")[:500]
        if d.get("body") in ("stick", "robe"):
            look.body = d["body"]
        if d.get("fill") in ("flat", "hatch", "crayon", "none"):
            look.fill = d["fill"]
        if isinstance(d.get("outline"), bool):
            look.outline = d["outline"]
        if isinstance(d.get("wobble"), (int, float)):
            look.wobble = float(np.clip(d["wobble"], 0, 2))
    except Exception as e:  # noqa: BLE001
        log(f"the AI couldn't look at the video ({str(e)[:100]}); using what was measured")
    return look


# ======================================================================= the looks a project has
def shelf(folder: Path) -> dict:
    """{"current": key, "looks": {key: look}, "job": {...}} kept in the project's style folder."""
    f = Path(folder) / "looks.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    return {"current": d.get("current") or "doodle", "looks": d.get("looks") or {}, "job": d.get("job")}


def keep(folder: Path, **change) -> dict:
    d = shelf(folder)
    d.update(change)
    f = Path(folder) / "looks.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    return d


def named(folder: Path, key: str | None = None) -> dict:
    """The look with this key (or the project's current one), as data."""
    d = shelf(folder)
    k = key or d["current"]
    return PRESETS[k].data() if k in PRESETS else d["looks"].get(k) or PRESETS["doodle"].data()
