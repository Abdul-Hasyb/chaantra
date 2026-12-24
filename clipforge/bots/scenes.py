"""The scene language: a scene is a small piece of data (place, camera, things and what they do) and this
file draws it with the doodle pen. The director writes scenes, the reviewer reads and fixes them, the chat
changes them, and nobody has to write drawing code for a new video.

    {"place": "camp", "cam": "push", "in": "page", "title": {"text": "Uhud", "at": 1.2},
     "things": [{"kind": "crowd", "side": "quraysh", "n": 5, "x": .7, "do": "march", "at": 0},
                {"kind": "sword", "x": .3, "size": 3, "do": "drop", "at": .8}]}

x is 0..1 across the picture, size is in tenths of the picture's height, at is seconds from the scene's start.
Nobody has a face. People who must not be drawn never reach this file (director.clean sees to that)."""
from __future__ import annotations

import io
import json
import zipfile

from .doodle import *  # noqa: F401,F403
from .doodle import _N
from . import look as looks, props

PLACES = {
    "desert": "open dunes", "town": "mud-brick houses and palms (Madinah, any early town)", "city": "a dense old city between hills (Makkah, Damascus)",
    "battlefield": "dusty plain with spears stuck in the ground", "camp": "rows of tents", "hill": "a big hill on the right to stand on",
    "road": "a road running to the horizon", "palace": "columns and a tiled floor (empires, rulers)", "night": "dark desert, moon and stars",
    "dusk": "huge low sun (quiet, solemn or grand moments)", "sea": "waves", "room": "inside a plain room with a window",
    "paper": "empty paper (for one idea, a drawing or words)", "rays": "bright turning rays (surprise, punchlines)", "page": "an old page pinned up (records, sources, history)",
    "map": "an old map", "dark": "dark, for tension",
}
ACTORS = {"crowd": "n people of one side", "man": "one ordinary person", "rider": "one dignified dark silhouette on a horse: only ever the honoured person the story is about",
          "cavalry": "n ordinary horsemen in their side's colours; lead=true puts the dignified silhouette at their head", "narrator": "the storyteller stickman (hook, talking to the viewer, the end)"}
DOES = ["stand", "march", "run", "leave", "retreat", "cheer", "look", "shake", "fight", "point", "talk", "think", "turn", "kneel", "wait", "work"]
OBJ_DOES = ["pop", "drop", "grow", "draw", "slide", "float", "shake", "break", "fall", "raise", "spin", "untie"]
SIDES = ["muslims", "quraysh", "byzantine", "persian", "rebels", "crusaders", "mongols", "enemy", "people"]
CAMS = ["still", "push", "pull", "pan", "follow", "shake"]
INS = ["cut", "punch", "whip", "page", "iris", "drop", "mosaic", "tilt", "wipe"]


# ======================================================================= pictures traced into doodles
class Pics:
    """Clip-art traced into a few flat patches, so our own pen can redraw them, wobble and all."""

    def __init__(self, path):
        self.zip = zipfile.ZipFile(path) if Path(path).exists() else None
        self.names = {Path(n).stem for n in self.zip.namelist() if n.endswith(".png")} if self.zip else set()
        self._c: dict = {}

    def patches(self, name):
        if name not in self._c:
            a = np.array(Image.open(io.BytesIO(self.zip.read(f"{name}.png"))).convert("RGBA").resize((200, 200), Image.LANCZOS))
            solid = a[..., 3] > 120
            px = a[solid][:, :3].astype(np.float32)
            cv2.setRNGSeed(1)
            k = min(5, max(1, len(np.unique((px // 24).astype(int), axis=0))))
            _, lb, ce = cv2.kmeans(px, k, None, (3, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
            full = np.full((200, 200), -1)
            full[solid] = lb[:, 0]
            out_ = []
            for i in range(k):
                m = cv2.morphologyEx((full == i).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
                m = cv2.dilate(m, np.ones((3, 3), np.uint8))
                for c in cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]:
                    ar = cv2.contourArea(c)
                    if ar < 60:
                        continue
                    p = cv2.approxPolyDP(c, 1.6, True)[:, 0].astype(np.float32)
                    if len(p) < 3:
                        continue
                    col = np.array(ce[i], np.float32)
                    col = (col * .62 + col.mean() * .38) * 0.72 + np.array((214, 182, 138), np.float32) * 0.28  # sit with the other colours
                    out_.append((ar, (p - (100, 200)) / 200, tuple(int(x) for x in np.clip(col, 0, 255))))
            out_.sort(key=lambda z: -z[0])
            edge = [cv2.approxPolyDP(c, 1.4, True)[:, 0].astype(np.float32) for c in cv2.findContours(solid.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0] if cv2.contourArea(c) > 60]
            self._c[name] = ([(p, c) for _, p, c in out_], [(e - (100, 200)) / 200 for e in edge if len(e) > 2])
        return self._c[name]

    def draw(self, ink, name, h):
        """Standing on (0, 0), h pixels tall."""
        parts, edges = self.patches(name)
        for p, c in parts:
            ink.fill(p * h, c, curve=False, off=(3, 2))
        for e in edges:
            ink.line(np.vstack([e, e[:1]]) * h, max(4, h / 55), curve=False, wob=2.2, taper=.1)


# ======================================================================= objects: each stands on (0, 0), about 1 unit = u pixels tall
def _p(u, *pts):
    return [(x * u, y * u) for x, y in pts]


def o_sword(k, u, s, th):
    n = th.get("broken")
    k.push(0, 0, th.get("rot", 0.0))
    blade = [(-.045, -.3), (-.04, -.95), (0, -1.05), (.04, -.95), (.045, -.3)] if not n else [(-.045, -.3), (-.042, -.62), (-.01, -.55), (.02, -.68), (.045, -.3)]
    k.shape(_p(u, *blade), (206, 208, 204), u / 60, curve=False)
    k.shape(_p(u, (-.16, -.31), (.16, -.31), (.16, -.25), (-.16, -.25)), (196, 156, 84), u / 60, curve=False)
    k.shape(_p(u, (-.03, -.25), (.03, -.25), (.03, -.05), (-.03, -.05)), (132, 92, 62), u / 60, curve=False)
    k.blob(0, -.02 * u, .05 * u, col=(196, 156, 84), w=u / 70)
    k.pop()


def o_swords(k, u, s, th):
    """n swords in a row; they break one after another when do is break."""
    n = int(th.get("n") or 9)
    for i in range(n):
        x = (i - (n - 1) / 2) * u * .2
        at = i * float(th.get("every") or .28)
        broke = th.get("do") == "break" and s > at + .5 and i < n - int(th.get("left") or 0)
        k.push(x, 0 if not broke else -abs(math.sin(min(1, (s - at - .5) / .3) * math.pi)) * 30, 0)
        o_sword(k, u * .8, s, {"broken": broke})
        if broke:
            v = s - at - .5
            if v < 1.2:
                k.push(40 * v + 20, -u * .55 - 240 * v + 700 * v * v, v * 7)
                k.shape(_p(u * .8, (-.045, 0), (-.04, -.3), (0, -.4), (.04, -.3), (.045, .05)), (206, 208, 204), u / 60, curve=False)
                k.pop()
        k.pop()


def o_shield(k, u, s, th):
    k.blob(0, -.5 * u, .46 * u, .5 * u, th.get("col") or (176, 116, 72), u / 45, lump=.02)
    k.blob(0, -.5 * u, .32 * u, .35 * u, None, u / 70)
    k.blob(0, -.5 * u, .1 * u, .11 * u, (206, 176, 110), u / 60)


def o_book(k, u, s, th):
    k.shape(_p(u, (-.72, -.08), (-.7, -.72), (0, -.6), (.7, -.72), (.72, -.08), (0, .04)), (150, 92, 62), u / 45, curve=False)
    for sd in (-1, 1):
        k.shape(_p(u, (0, -.02), (sd * .3, -.12), (sd * .66, -.14), (sd * .64, -.74), (sd * .3, -.74), (0, -.6)), CREAM, u / 60, curve=False)
        for j in range(4):
            e = min(1, max(0, (s - .2 - j * .18) / .3)) if th.get("do") == "draw" else 1
            if e > 0:
                k.line(_p(u, (sd * .1, -.5 + j * .11), (sd * (.1 + .44 * e), -.6 + j * .11)), u / 80, (120, 108, 96))


def o_scroll(k, u, s, th):
    k.shape(_p(u, (-.42, -.9), (.42, -.92), (.44, -.1), (-.4, -.08)), (242, 228, 192), u / 50, curve=False)
    for y in (-.92, -.08):
        k.line(_p(u, (-.52, y), (.54, y - .01)), u / 9, (196, 160, 108))
        k.line(_p(u, (-.5, y - .05), (.52, y - .06)), u / 80)
        k.line(_p(u, (-.5, y + .05), (.52, y + .04)), u / 80)
    for j in range(5):
        e = min(1, max(0, (s - .2 - j * .16) / .3))
        if e > 0:
            k.line(_p(u, (-.3, -.76 + j * .13), (-.3 + (.6 - .1 * (j % 2)) * e, -.77 + j * .13)), u / 70, (110, 96, 84))
    if th.get("seal", True) and s > .9:
        k.blob(.22 * u, -.17 * u, .07 * u, col=RED, w=u / 80)


def o_hourglass(k, u, s, th):
    f = min(1, s / 3.0)
    k.push(0, -.5 * u, math.pi * ease((s - .1) / .4) if th.get("do") == "spin" else 0)
    for y in (-.5, .5):
        k.line(_p(u, (-.32, y), (.32, y)), u / 14, (150, 104, 70))
    k.shape(_p(u, (-.25, -.46), (.25, -.46), (.22, -.22), (.03, 0), (.22, .22), (.25, .46), (-.25, .46), (-.22, .22), (-.03, 0), (-.22, -.22)), (226, 236, 236), u / 60)
    t0 = lerp(.34, .06, f)
    k.fill(_p(u, (-.6 * t0, -t0), (.6 * t0, -t0), (0, -.02)), OCHRE, False, (0, 0))
    k.fill(_p(u, (-.2, .44), (.2, .44), (0, .44 - .32 * f)), OCHRE, False, (0, 0))
    k.line(_p(u, (0, 0), (0, .4)), u / 60, OCHRE)
    k.pop()


def o_scale(k, u, s, th):
    """A balance; tip: -1 left down .. 1 right down."""
    a = float(th.get("tip") or .5) * .3 * (back(s / .7) if s < .7 else 1 + .06 * math.sin(s * 5) * math.exp(-(s - .7)))
    k.line(_p(u, (0, 0), (0, -.95)), u / 22, (150, 104, 70))
    k.line(_p(u, (-.25, 0), (.25, 0)), u / 16, (150, 104, 70))
    k.push(0, -.92 * u, a)
    k.line(_p(u, (-.62, 0), (.62, 0)), u / 26)
    k.pop()
    for sd in (-1, 1):
        x, y = sd * .62 * math.cos(a), -.92 + sd * .62 * math.sin(a)
        for d in (-.18, .18):
            k.line(_p(u, (x, y), (x + d, y + .4)), u / 110)
        k.shape(_p(u, (x - .22, y + .4), (x + .22, y + .4), (x + .12, y + .5), (x - .12, y + .5)), OCHRE, u / 70)
        put = (th.get("left") if sd < 0 else th.get("right")) or ""
        if put == "stones":
            for q in range(3):
                k.blob((x - .1 + q * .1) * u, (y + .35) * u, .08 * u, .06 * u, (150, 144, 136), u / 90)
        elif put == "sword":
            k.push(x * u, (y + .4) * u, .2)
            o_sword(k, u * .42, s, {})
            k.pop()
        elif put == "light":
            o_light(k, u * .3, s, {"x0": x * u, "y0": (y + .3) * u})
        elif put:
            k.blob(x * u, (y + .32) * u, .1 * u, col=GREEN, w=u / 80)


def o_light(k, u, s, th):
    """A soft glow with short rays: hope, faith, an idea. Never a person."""
    x, y = th.get("x0", 0), th.get("y0", -.6 * u)
    k.blob(x, y, u * .34 * (1 + .03 * math.sin(s * 3)), col=(252, 240, 200), w=0, off=(0, 0))
    k.blob(x, y, u * .22, col=(253, 242, 204), w=u / 90, line=(214, 160, 80), off=(0, 0))
    for i in range(12):
        a = i * math.pi / 6 + s * .12
        r = u * (.42 + .03 * math.sin(s * 4 + i))
        k.line([(x + math.cos(a) * r, y + math.sin(a) * r), (x + math.cos(a) * r * 1.35, y + math.sin(a) * r * 1.35)], u / 40, (222, 164, 70))


def o_sun(k, u, s, th):
    k.blob(0, -.5 * u, .5 * u, col=(250, 226, 164), w=0, off=(0, 0))
    k.blob(0, -.5 * u, .4 * u, col=(252, 240, 200), w=u / 60, line=(214, 150, 84), off=(0, 0))


def o_moon(k, u, s, th):
    a = np.linspace(-1.9, 1.9, 9)
    k.shape([(math.cos(q) * .42 * u, -.5 * u + math.sin(q) * .46 * u) for q in a] + [(-.05 * u + math.cos(q) * .22 * u, -.5 * u + math.sin(q) * .33 * u) for q in a[::-1]], (246, 236, 200), u / 60)


def o_candle(k, u, s, th):
    outt = float(th.get("out") or 0) and s > float(th["out"])
    k.shape(_p(u, (-.12, 0), (-.12, -.55), (.12, -.56), (.12, 0)), CREAM, u / 50, curve=False)
    k.line(_p(u, (0, -.56), (0, -.66)), u / 60)
    if not outt:
        f = 1 + .12 * math.sin(s * 11)
        k.shape(_p(u, (-.07, -.68), (0, -.68 - .26 * f), (.07, -.68), (0, -.62)), OCHRE, u / 70)
    else:
        v = s - float(th["out"])
        k.line([(math.sin(v * 3 + q * .9) * u * .05 * q * .4, (-.68 - q * .09 * min(1, v)) * u) for q in range(7)], u / 60, (150, 144, 140))


def o_chain(k, u, s, th):
    n, cut = 7, th.get("do") == "break" and s > .7
    for i in range(n):
        g = (s - .7) if cut else 0
        x = (i - 3) * .24 + (0 if not cut else (-1 if i < 3 else 1) * min(.5, g * 1.2))
        if cut and i == 3:
            continue
        k.blob(x * u, -.4 * u + (min(.35, g * g * 3) * u if cut else 0), .16 * u, .09 * u, None, u / 18, (120, 122, 126))
    if cut and s < 1.1:
        burst(k, 0, -.4 * u, .12 * u, .42 * u, 12, u / 40)


def o_key(k, u, s, th):
    k.push(0, -.5 * u, -.6)
    k.blob(-.35 * u, 0, .17 * u, col=OCHRE, w=u / 45)
    k.blob(-.35 * u, 0, .07 * u, col=PAPER, w=u / 70)
    k.shape(_p(u, (-.18, -.035), (.5, -.035), (.5, .16), (.42, .16), (.42, .04), (.32, .04), (.32, .13), (.25, .13), (.25, .04), (-.18, .04)), OCHRE, u / 60, curve=False)
    k.pop()


def o_fire(k, u, s, th):
    for sx, col, w in ((1, RED, .34), (.6, OCHRE, .24), (.3, (250, 232, 170), .13)):
        f = [math.sin(s * 9 + i * 2 + sx) * .05 for i in range(4)]
        k.shape(_p(u, (-w, 0), (-w * 1.1, -.3 * sx), (-w * .5 + f[0], -.55 * sx), (-w * .1 + f[1], -.42 * sx), (f[2], -.95 * sx), (w * .5, -.45 * sx), (w * 1.05 + f[3], -.5 * sx), (w, 0)), col, u / 60)


def o_gate(k, u, s, th):
    """A city wall with a gate; do=open swings it."""
    op = ease((s - .5) / .8) if th.get("open") else 0
    k.shape(_p(u, (-1.5, 0), (-1.5, -.8), (1.5, -.8), (1.5, 0)), (214, 188, 146), u / 45, curve=False)
    for i in range(10):
        k.shape(_p(u, (-1.5 + i * .31, -.8), (-1.5 + i * .31, -.95), (-1.32 + i * .31, -.95), (-1.32 + i * .31, -.8)), (214, 188, 146), u / 60, curve=False)
    for sd in (-1, 1):
        k.shape(_p(u, (sd * .42, 0), (sd * .42, -1.2), (sd * .78, -1.2), (sd * .78, 0)), (202, 172, 128), u / 45, curve=False)
    k.fill(_p(u, (-.36, 0), (-.36, -.55), (0, -.76), (.36, -.55), (.36, 0)), (252, 236, 190) if op else (92, 64, 48), False, (0, 0))
    for sd in (-1, 1):
        w = .36 * (1 - .82 * op)
        k.shape(_p(u, (sd * .36, 0), (sd * .36, -.55), (sd * (.36 - w), -.55 - .16 * (1 - op)), (sd * (.36 - w), 0)), (138, 96, 66), u / 55, curve=False)


def o_kaaba(k, u, s, th):
    k.shape(_p(u, (-.45, 0), (-.45, -.95), (.4, -.95), (.4, 0)), (46, 42, 46), u / 45, curve=False)
    k.shape(_p(u, (.4, 0), (.4, -.95), (.62, -1.03), (.62, -.08)), (34, 30, 36), u / 45, curve=False)
    k.fill(_p(u, (-.45, -.76), (.4, -.76), (.4, -.68), (-.45, -.68)), (206, 168, 88), False, (0, 0))
    k.fill(_p(u, (.4, -.76), (.62, -.84), (.62, -.76), (.4, -.68)), (180, 144, 72), False, (0, 0))


def o_anvil(k, u, s, th):
    k.shape(_p(u, (-.55, -.62), (.5, -.62), (.5, -.46), (.18, -.4), (.16, -.16), (.36, 0), (-.36, 0), (-.16, -.16), (-.18, -.4), (-.5, -.44)), (112, 114, 122), u / 45, curve=False)


def o_calendar(k, u, s, th):
    """Pages fly off: time passes."""
    k.shape(_p(u, (-.42, 0), (-.42, -.95), (.42, -.95), (.42, 0)), CREAM, u / 50, curve=False)
    k.shape(_p(u, (-.42, -.76), (-.42, -.95), (.42, -.95), (.42, -.76)), RED, u / 50, curve=False)
    for j in range(3):
        for i in range(4):
            k.line(_p(u, (-.3 + i * .19, -.58 + j * .19), (-.22 + i * .19, -.58 + j * .19)), u / 22, (170, 160, 150))
    for q in range(6):
        v = s - .15 - q * .32
        if 0 < v < 1.4:
            k.push(v * u * 1.1, -.45 * u - v * u * .9 + v * v * u * .5, v * 2.6 + q)
            k.shape(_p(u, (-.34, .3), (-.34, -.3), (.34, -.3), (.34, .3)), CREAM, u / 60, curve=False)
            k.pop()


def o_arrow(k, u, s, th):
    """A thick path drawn by hand; bend curves it over (a manoeuvre), to is how far it goes in units."""
    e = ease(s / float(th.get("dur") or .8))
    to, bend = float(th.get("to") or 2.4), float(th.get("bend") or 0)
    pts = smooth([(-to / 2, -.3), (0, -.3 - bend), (to / 2, -.3)], n=16) * u
    n = max(3, int(len(pts) * e))
    col = tuple(th.get("col") or RED)
    k.line(pts[:n], u / 9, col, curve=False, taper=.15, wob=3)
    a, b = pts[max(0, n - 4)], pts[n - 1]
    q = math.atan2(b[1] - a[1], b[0] - a[0])
    for d in (2.5, -2.5):
        k.line([(b[0], b[1]), (b[0] + math.cos(q + d) * u * .28, b[1] + math.sin(q + d) * u * .28)], u / 9, col)


def o_fork(k, u, s, th):
    """A road that splits: a decision. pick: left or right lights up."""
    e = ease((s - .8) / .5)
    for sd in (-1, 1):
        on = (th.get("pick") or "right") == ("left" if sd < 0 else "right")
        col = tuple(int(lerp(a, b, e if on else 0)) for a, b in zip((214, 190, 146), (250, 226, 164)))
        k.shape(_p(u, (-.22, .1), (.22, .1), (.16, -.42), (sd * .95 + .12, -1.0), (sd * .95 - .1, -1.0), (-.16, -.42)), col, u / 50, curve=False)
        k.line(_p(u, (0, .02), (0, -.3), (sd * .4, -.68), (sd * .88, -.96)), u / 60, CREAM)
    k.line(_p(u, (0, -.46), (0, -1.25)), u / 24, (138, 96, 66))
    for sd, y in ((-1, -1.15), (1, -.98)):
        k.shape(_p(u, (0, y - .09), (sd * .42, y - .09), (sd * .54, y), (sd * .42, y + .09), (0, y + .09)), (226, 200, 156), u / 60, curve=False)


def o_letter(k, u, s, th):
    k.shape(_p(u, (-.55, -.05), (-.55, -.75), (.55, -.75), (.55, -.05)), CREAM, u / 50, curve=False)
    k.line(_p(u, (-.55, -.75), (0, -.34), (.55, -.75)), u / 50, curve=False)
    k.blob(0, -.36 * u, .1 * u, col=RED, w=u / 70)


def o_crown(k, u, s, th):
    k.shape(_p(u, (-.5, 0), (-.58, -.6), (-.28, -.32), (0, -.78), (.28, -.32), (.58, -.6), (.5, 0)), OCHRE, u / 45, curve=False)
    for x, y in ((-.58, -.6), (0, -.78), (.58, -.6)):
        k.blob(x * u, y * u, .06 * u, col=RED, w=u / 80)


def o_wall(k, u, s, th):
    for r in range(5):
        for c in range(5):
            x, y = -.9 + c * .4 + (.2 if r % 2 else 0), -r * .2
            v = max(0, s - .7 - (r + c) * .04) if th.get("do") == "break" else 0
            k.push((x + v * (c - 2) * .7) * u, (y - v * .6 + v * v * 2.2) * u, v * (c - 2))
            k.shape(_p(u, (-.18, 0), (-.18, -.18), (.18, -.18), (.18, 0)), (196, 130, 96), u / 70, curve=False)
            k.pop()


def o_steps(k, u, s, th):
    """Footprints walking across the picture."""
    for i in range(int(min(10, s / .22))):
        k.push(i * .3 * u, (.06 if i % 2 else -.06) * u, 1.57)
        k.blob(0, 0, .05 * u, .1 * u, (150, 116, 84), 0, off=(0, 0))
        k.pop()


def o_bubble(k, u, s, th):
    k.shape(_p(u, (-.75, -.3), (-.7, -.85), (0, -1.0), (.7, -.85), (.75, -.35), (.1, -.2), (-.3, 0), (-.25, -.2)), CREAM, u / 45)
    th.setdefault("text", "...")


def o_target(k, u, s, th):
    for r, c in ((.5, RED), (.36, CREAM), (.22, RED), (.09, CREAM)):
        k.blob(0, -.5 * u, r * u, col=c, w=u / 60)


def o_clouds(k, u, s, th):
    for q, (cx, cy, z) in enumerate(((-.75, -.55, 1), (.7, -.62, .9), (0, -.42, 1.15))):
        x = cx + .05 * s * (1 if q % 2 else -1)
        bumps = [(-.36, .0, .17), (-.18, -.14, .2), (.06, -.18, .23), (.27, -.06, .18), (.4, .04, .13)]
        for grow, col in ((u / 40, INK), (0, (150, 146, 158))):  # one outline round all the bumps
            for bx, by, r in bumps:
                k.blob((x + bx * z) * u, (cy + by * z) * u, r * z * u + grow, col=col, w=0, off=(0, 0))
            k.fill(_p(u, (x - .42 * z, cy), (x + .46 * z, cy), (x + .4 * z, cy + .15 * z), (x - .38 * z, cy + .15 * z)), col, False, (0, 0))


def o_bow(k, u, s, th):
    k.line(_p(u, (-.1, 0), (.24, -.3), (.24, -.7), (-.1, -1.0)), u / 18, (138, 96, 66))
    k.line(_p(u, (-.1, 0), (-.3, -.5), (-.1, -1.0)), u / 90, curve=False)
    k.line(_p(u, (-.3, -.5), (.6, -.5)), u / 45)


def o_flag(k, u, s, th):
    """A standard; do=fall lowers it (that is how a loss is shown), do=raise lifts it again."""
    side = th.get("side") or "muslims"
    a = 0.0
    if th.get("do") == "fall":
        a = 1.35 * ease((s - .35) / .55)
    elif th.get("do") == "raise":
        a = 1.35 * (1 - back((s - .2) / .6))
    k.push(0, 0, a)
    k.line(_p(u, (0, 0), (.01, -1.25)), u / 26)
    cloth(k, .02 * u, -1.24 * u, .62 * u, .4 * u, SIDE[side]["flag"], u / 60)
    k.pop()


def o_path_map(k, u, s, th):
    k.shape(_p(u, (-1.3, -.06), (-1.34, -1.0), (0, -.94), (1.32, -1.02), (1.3, -.04), (0, -.1)), (236, 220, 182), u / 45, curve=False)
    k.line(_p(u, (-1.0, -.7), (-.7, -.8), (-.4, -.66), (-.2, -.82), (.1, -.7)), u / 90, (150, 128, 96))
    for i in range(3):
        k.line(_p(u, (.5 + i * .2, -.3), (.58 + i * .2, -.44), (.66 + i * .2, -.3)), u / 70, (150, 128, 96), curve=False)
    e = ease(s / 1.6)
    pts = smooth(_p(u, (-1.0, -.3), (-.5, -.5), (.1, -.32), (.9, -.72)), n=14)
    n = max(2, int(len(pts) * e))
    for a in range(0, n - 2, 4):
        k.line(pts[a:a + 3], u / 40, RED, curve=False)
    k.blob(*pts[0], .05 * u, col=GREEN, w=u / 90)
    if e >= .98:
        k.line(_p(u, (.82, -.8), (.98, -.64)), u / 30, RED)
        k.line(_p(u, (.98, -.8), (.82, -.64)), u / 30, RED)


OBJECTS = {
    "sword": (o_sword, "an early straight sword"), "swords": (o_swords, "n swords in a row; do=break snaps them one by one, left=how many stay whole"),
    "shield": (o_shield, "a round shield"), "bow": (o_bow, "bow and arrow"), "flag": (o_flag, "a side's standard; do=fall lowers it (a loss), do=raise lifts it"),
    "book": (o_book, "an open book"), "scroll": (o_scroll, "a written scroll with a seal"), "letter": (o_letter, "a sealed letter"),
    "path_map": (o_path_map, "a map with a dotted route to a red X"), "arrow": (o_arrow, "a thick drawn arrow; bend curves it (a manoeuvre)"),
    "fork": (o_fork, "a road that splits (a decision); pick=left|right"), "scale": (o_scale, "a balance; tip=-1..1, left/right=stones|sword|light"),
    "hourglass": (o_hourglass, "time running"), "calendar": (o_calendar, "pages flying off (years pass)"), "candle": (o_candle, "a candle; out=seconds until it goes out (a death)"),
    "light": (o_light, "a warm glow (faith, truth, an idea)"), "sun": (o_sun, "a low sun"), "moon": (o_moon, "a crescent"), "clouds": (o_clouds, "dark clouds"),
    "fire": (o_fire, "flames"), "chain": (o_chain, "a chain; do=break snaps it"), "key": (o_key, "a key (the important thing)"), "crown": (o_crown, "a crown (rule, empire)"),
    "gate": (o_gate, "a city wall and gate; open=true opens it"), "kaaba": (o_kaaba, "the Kaaba"), "wall": (o_wall, "a brick wall; do=break bursts it"),
    "anvil": (o_anvil, "a blacksmith's anvil"), "footprints": (o_steps, "footprints crossing the picture"), "bubble": (o_bubble, "a speech bubble with text"), "target": (o_target, "a target"),
}
OBJECTS.update(props.OBJECTS)
OVER = {"cross", "ring"}  # drawn on top of everything else
SET = {"palm": "a palm tree", "house": "a mud-brick house", "tent": "a tent", "banner": "a big cloth on two poles with text (names a side or place)"}
WORDS = {"label": "small handwriting", "big": "large lettering", "number": "a huge number", "stamp": "a red rubber stamp", "arabic": "Arabic lettering",
         "term": "a foreign word in big letters with its simple meaning in brackets below it (\"text\", \"means\")"}

# ======================================================================= people
SIDE = {
    "muslims": dict(hat=["wrap"], robe=[(240, 238, 226), (206, 220, 188), (226, 230, 208)], flag=CREAM, bent=.02, seed=20, name="MUSLIMS", cloth=(248, 246, 236), ink=(52, 84, 56)),
    "quraysh": dict(hat=["cone", "cone", "pot"], robe=[(156, 62, 52), (128, 50, 48), (178, 82, 62)], flag=RED, bent=.06, seed=41, name="QURAYSH", cloth=(168, 44, 38), ink=(250, 238, 214)),
    "byzantine": dict(hat=["crest"], robe=[(118, 96, 156), (138, 112, 170), (100, 86, 142)], flag=(118, 86, 156), bent=0, seed=60, name="BYZANTINES", cloth=(112, 82, 150), ink=(250, 236, 200)),
    "persian": dict(hat=["tall"], robe=[(216, 152, 72), (92, 142, 144), (200, 126, 64)], flag=(206, 132, 56), bent=0, seed=77, name="PERSIANS", cloth=(200, 124, 54), ink=(255, 244, 216)),
    "rebels": dict(hat=["tail", "bare", "tail"], robe=[(122, 108, 96), (146, 126, 104), (104, 96, 96)], flag=(96, 88, 88), bent=.12, seed=90, name="REBEL TRIBES", cloth=(104, 94, 90), ink=(250, 240, 220)),
    "crusaders": dict(hat=["pot", "bare", "pot"], robe=[(172, 184, 200), (120, 138, 166), (198, 204, 212)], flag=(84, 106, 146), bent=0, seed=101, name="CRUSADERS", cloth=(84, 106, 146), ink=(250, 246, 232)),
    "mongols": dict(hat=["tall", "cone"], robe=[(96, 126, 110), (140, 112, 78), (78, 104, 98)], flag=(70, 102, 92), bent=.05, seed=120, name="MONGOLS", cloth=(70, 102, 92), ink=(250, 240, 214)),
    "enemy": dict(hat=["cone", "bare", "pot"], robe=[(120, 110, 112), (146, 130, 120), (98, 92, 100)], flag=(88, 82, 92), bent=.08, seed=90, name="THE ENEMY", cloth=(88, 82, 92), ink=(250, 240, 220)),
    "people": dict(hat=None, robe=None, flag=OCHRE, bent=None, seed=0, name="PEOPLE", cloth=(222, 190, 130), ink=(60, 44, 36)),
}


def member(side, i):
    s = SIDE.get(side) or SIDE["people"]
    c = cast_member(i + s["seed"])
    if s["hat"]:
        c = dict(c, hat=s["hat"][i % len(s["hat"])], robe=s["robe"][i % len(s["robe"])], bent=s["bent"] * (1 if i % 2 else -1))
    return dict(c, flag=s["flag"])


def person(k, x, y, h, who, do, s, i=0, f=1, hold=""):
    """One person doing something; s is seconds since they arrived."""
    ph = s * 11 + i * 1.7
    kw = dict(la=(.4 + .05 * math.sin(s * 2 + i), .3), ra=(-.4, -.3), hold=hold, f=f, up=0, lean=.012 * math.sin(s * 1.7 + i))
    if do in ("march", "follow"):
        a = math.sin(ph * .8) * .5
        kw.update(ll=a, rl=-a, knee=.5, up=abs(math.sin(ph * .8)) * h * .03, lean=.05, la=(.7 + a * .3, .7), sway=math.sin(ph))
    elif do in ("run", "retreat", "leave"):
        a = math.sin(ph * 1.7) * .9
        kw.update(ll=a, rl=-a, knee=.7, up=abs(math.sin(ph * 1.7)) * h * .07, lean=.17, la=(1.4 - a * .4, .7), ra=(-1.2 - a * .4, -.6), sway=math.sin(ph * 1.7), hatdy=abs(math.sin(ph * 1.7)) * h * .015)
    elif do == "cheer":
        b = abs(math.sin(s * 6 + i * .9))
        kw.update(la=(2.5, .3), ra=(-2.5, -.3), up=b * h * .09, sq=1 + .05 * b)
    elif do == "look":
        u = ease((s - .2 - i * .06) / .25)
        kw.update(tilt=-.34 * u, lean=-.08 * u)
    elif do == "shake":
        kw.update(sq=.94, tilt=.12, la=(.9, 1.4), ra=(-.9, -1.4))
        x += math.sin(s * 52 + i) * h * .008
    elif do == "fight":
        a = math.sin(s * 9 + i * 2.1)
        kw.update(la=(1.5 + a * .8, .3), ra=(-.8, -.9), lean=.1 + .1 * a, ll=.35, rl=-.35, up=max(0, a) * h * .03)
    elif do == "point":
        kw.update(la=(lerp(.4, 1.62, back(s / .3)), .02))
    elif do == "talk":
        kw.update(la=(1.1 + .35 * math.sin(s * 5), .8), ra=(-.7 + .25 * math.sin(s * 4.1), -.6), tilt=.05 * math.sin(s * 5))
    elif do == "think":
        kw.update(la=(.9, 1.75), tilt=.14 + .03 * math.sin(s * 1.6), ra=(-.3, -.9))
    elif do == "turn":
        kw["f"] = f if s < .7 else -f
        kw["sq"] = 1 - .12 * math.sin(min(1, max(0, (s - .6) / .3)) * math.pi)
    elif do == "kneel":
        kw.update(sq=.78, lean=.2 * ease(s / .5), tilt=.28 * ease(s / .5), ll=.9, rl=-.5, knee=1.4)
    elif do == "work":
        a = (s * 1.6 + i * .3) % 1
        sw = 2.3 - 1.6 * (ease(a / .25) if a < .25 else 1 - ease((a - .25) / .75))
        kw.update(la=(sw, .2), lean=.1)
    guy(k, x, y, h, who, **kw)
    if do == "shake":
        for j in range(2):
            v = (s * 1.4 + j * .5 + i * .2) % 1
            k.shape([(x + h * (.16 + .05 * j), y - h * (.86 - v * .3)), (x + h * (.18 + .05 * j), y - h * (.81 - v * .3)), (x + h * (.14 + .05 * j), y - h * (.81 - v * .3))], (150, 190, 214), 3)


# ======================================================================= the stage
class Stage:
    """Draws scenes. size is the picture; words, clip-art and your stickman are shared by every scene."""

    def __init__(self, fonts, pics: Pics, narrator=None, size=(W, H), look=None, backs=None):
        self.fonts, self.pics, self.n, self.size = fonts, pics, narrator, size
        self.look = look or looks.PRESETS["doodle"]
        self.u = min(size[0], size[1]) / 1080 if size[0] >= size[1] else size[1] / 1920 * .92
        self.gy = size[1] * (.83 if size[0] >= size[1] else .66)
        self._h: dict = {}
        self.backs, self._b = backs or {}, {}  # your own background pictures, by place

    # ---------------------------------------------------------------- places
    def place(self, k, kind, s, seed, cam, things=(), night=False):
        w, h, u, gy = self.size[0], self.size[1], self.u, self.gy
        far, sh = gy - 210 * u, seed * 211
        own = next((f for name, f in self.backs.items() if name.replace(" ", "") == kind or kind in name.split()), None)
        if own:
            if own not in self._b:
                im = Image.open(own).convert("RGB")
                q = max(w / im.width, h / im.height) * 1.02
                self._b[own] = np.dstack([np.array(im.resize((int(im.width * q) + 1, int(im.height * q) + 1), Image.LANCZOS)), np.full((int(im.height * q) + 1, int(im.width * q) + 1), 255, np.uint8)])
            k.sprite(self._b[own], w / 2, h / 2)
            return
        x0, x1 = -w * .5, w * 1.5
        if kind in ("desert", "town", "city", "battlefield", "camp", "hill", "road", "night", "sea"):
            dunes(k, far, 40 * u, seed % 7, (228, 216, 188), sh, x0, x1, 4 * u)
        if kind == "town":
            for i in range(5):
                x = (i * .24 - .06 + .03 * _N[seed + i]) * w
                (palm(k, x, gy - 90 * u, (330 + 60 * _N[i + seed]) * u, .07) if (i + seed) % 2 else house(k, x, gy - 86 * u, 230 * u, (170 + 30 * (i % 3)) * u))
        elif kind == "city":
            for mx, mz in ((.14, 330), (.9, 290)):
                k.push(w * mx, gy - 120 * u)
                props.o_ridge(k, mz * u, s, {})
                k.pop()
            for r in range(2):
                for i in range(9):
                    house(k, (i * .125 - .08 + r * .05) * w, gy - (120 - 44 * r) * u, 190 * u, (150 + 50 * abs(_N[i + seed + r * 9])) * u)
        elif kind == "camp":
            for i in range(5):
                tent(k, (i * .24 + .02) * w, gy - 82 * u, (330 + 40 * (i % 2)) * u, (230 + 30 * (i % 3)) * u, [(150, 88, 72), (176, 136, 92), (138, 104, 88)][(i + seed) % 3])
        if kind in ("desert", "town", "city", "battlefield", "camp", "road", "hill"):
            dunes(k, gy - 60 * u, 14 * u, 1 + seed % 5, SAND, sh, x0, x1, 5 * u, ripples=9)
        if kind == "battlefield":
            for i in range(9):
                x = ((i * .137 + .05 * _N[i + seed]) % 1.1) * w
                y = gy - (30 - 14 * (i % 3)) * u
                a = .3 * _N[i * 3 + seed]
                k.line([(x, y), (x + math.sin(a) * 190 * u, y - 190 * u)], 6 * u, (112, 84, 62))
        elif kind == "hill":
            k.shape([(w * .52, gy + 60 * u), (w * .64, gy - 210 * u), (w * .78, gy - 330 * u), (w * .94, gy - 330 * u), (w * 1.1, gy - 220 * u), (w * 1.3, gy + 60 * u)], (212, 186, 142), 6 * u)
            k.hatch(w * .7, gy - 200 * u, w * .98, gy - 220 * u, 9, -30 * u, 70 * u, (170, 142, 104), 4)
        elif kind == "road":
            k.fill([(w * .36, h * 1.1), (w * .485, far + 30 * u), (w * .515, far + 30 * u), (w * .64, h * 1.1)], (240, 224, 186), False, (0, 0))
            for q in range(6):
                v = ((q + s * .5) % 6) / 6
                y = lerp(far + 40 * u, h * 1.1, v ** 2)
                k.line([(w / 2, y), (w / 2, y + 60 * u * v)], 12 * u * v + 2, (206, 178, 132))
        elif kind == "sea":
            for r in range(5):
                y = far + (60 + r * 80) * u
                xs = np.linspace(x0, x1, 40)
                p = np.stack([xs, y + np.sin(xs / (60 * u) + s * 2 + r) * 12 * u], 1)
                k.fill(np.vstack([p, [(x1, h * 1.6), (x0, h * 1.6)]]), [(150, 180, 192), (136, 168, 184), (122, 156, 176)][r % 3], False, (0, 0))
                k.line(p, 4 * u)
        if kind == "night" or night:
            if kind == "night":
                dunes(k, gy - 60 * u, 14 * u, 1 + seed % 5, SAND, sh, x0, x1, 5 * u)
            k.im = cv2.multiply(k.im, np.full_like(k.im, (96, 98, 142)), scale=1 / 255)
            for i in range(26 if kind != "room" else 0):
                x, y = (abs(_N[i + seed]) * .7 % 1) * w, (abs(_N[i + 90 + seed]) * .5 % .46) * h
                k.blob(x, y, (2.5 + 1.5 * math.sin(s * 3 + i)) * u, col=(244, 236, 206), w=0, off=(0, 0))
            if kind != "room" and not any(t.get("kind") in ("light", "lights", "sun") for t in things):  # one light in the sky is enough
                tall = [float(t.get("x", .5)) for t in things if t.get("kind") not in WORDS and float(t.get("size") or 4) + float(t.get("up") or 0) - 10 * float(t.get("dy") or 0) > 4.4]
                side = max((.8, .2) if seed % 2 else (.2, .8), key=lambda q: min([abs(q - x) for x in tall] or [1]))
                k.push(w * side, h * .3)
                o_moon(k, 170 * u, s, {})
                k.pop()
        if kind == "dusk":
            for i in range(6):
                k.fill([(x0, 130 * i * u), (w * .5, (130 * i - 24) * u), (x1, 130 * i * u), (x1, h), (x0, h)], (238 - i, 202 - i * 9, 142 - i * 11), off=(0, 0))
            k.push(w * (.64 if seed % 2 else .38), gy - 60 * u - 30 * u * ease(s / 4))
            o_sun(k, 640 * u, s, {})
            k.pop()
            xs = np.linspace(x0, x1, 24)
            k.fill(np.vstack([np.stack([xs, gy - 20 * u + .00009 * (xs - w / 2) ** 2 / u + 6 * np.sin(xs / 90)], 1), [(x1, h * 1.5), (x0, h * 1.5)]]), (72, 50, 46), False, (0, 0))
        elif kind == "palace":
            k.fill([(x0, gy - 80 * u), (x1, gy - 80 * u), (x1, h * 1.5), (x0, h * 1.5)], (206, 190, 176), False, (0, 0))
            k.line([(x0, gy - 80 * u), (x1, gy - 80 * u)], 6 * u)
            for i in range(-4, 13):
                k.line([(w * i / 8, gy - 80 * u), (w * (i - 4) / 8 * 1.8 + w * .5, h * 1.2)], 3 * u, (170, 152, 140))
            for i in range(5):
                x = (i * .25) * w
                k.shape([(x - 46 * u, gy - 80 * u), (x - 40 * u, -40), (x + 40 * u, -40), (x + 46 * u, gy - 80 * u)], (236, 226, 208), 6 * u, False)
                for q in (-16, 0, 16):
                    k.line([(x + q * u, 0), (x + q * u, gy - 90 * u)], 3 * u, (180, 164, 150))
        elif kind == "room":
            k.fill([(x0, -99), (x1, -99), (x1, gy - 90 * u), (x0, gy - 90 * u)], (230, 214, 186), False, (0, 0))
            k.fill([(x0, gy - 90 * u), (x1, gy - 90 * u), (x1, h * 1.5), (x0, h * 1.5)], (190, 152, 112), False, (0, 0))
            k.line([(x0, gy - 90 * u), (x1, gy - 90 * u)], 6 * u)
            wx = w * (.16 if seed % 2 else .74)
            k.shape([(wx, 460 * u), (wx, 230 * u), (wx + 90 * u, 150 * u), (wx + 180 * u, 230 * u), (wx + 180 * u, 460 * u)], (250, 236, 196), 8 * u, False)
        elif kind == "paper":
            k.hatch(w * .02, h * .05, w * .98, h * .05, 24, -140 * u, 900 * u, (228, 222, 210), 8)
        elif kind == "rays":
            c, d = [((232, 190, 112), (238, 202, 132)), ((226, 176, 120), (232, 186, 134)), ((178, 198, 178), (190, 208, 188)), ((168, 188, 204), (180, 199, 213)), ((222, 160, 136), (230, 173, 149))][seed % 5]
            k.fill([(-9, -9), (w + 9, -9), (w + 9, h + 9), (-9, h + 9)], c, False, (0, 0), 0)
            for i in range(16):
                a = i * math.pi / 8 - s * .05
                k.fill([(w / 2, h * .45), (w / 2 + math.cos(a) * w * 1.3, h * .45 + math.sin(a) * w * 1.3), (w / 2 + math.cos(a + .19) * w * 1.3, h * .45 + math.sin(a + .19) * w * 1.3)], d, False, (0, 0))
        elif kind in ("page", "map"):
            k.fill([(-99, -99), (w + 99, -99), (w + 99, h + 99), (-99, h + 99)], (206, 180, 134) if kind == "page" else (150, 172, 178), False, (0, 0))
            m = 118 * u
            k.fill([(m + 18, m + 20), (w - m + 18, m + 12), (w - m + 16, h - m + 18), (m + 14, h - m + 22)], (146, 124, 92) if kind == "page" else (108, 128, 138), False, (0, 0))
            k.shape([(m, m), (w * .5, m + 8), (w - m, m - 6), (w - m + 8, h * .5), (w - m, h - m), (w * .5, h - m - 8), (m, h - m + 6), (m - 6, h * .5)], (242, 230, 200), 7 * u)
            if kind == "map":
                k.line([(m + 60, h * .62), (w * .22, h * .5), (w * .3, h * .7), (w * .42, h * .56), (w * .5, h * .8), (w * .6, h - m - 30)], 5 * u, (130, 150, 156))
                for i in range(8):
                    x, y = w * (.12 + abs(_N[i + seed]) * .5 % .76), h * (.16 + abs(_N[i + 40 + seed]) * .4 % .62)
                    k.line([(x, y), (x + 34 * u, y - 52 * u), (x + 68 * u, y)], 4 * u, (168, 144, 108), False)
            else:
                for i in range(12):
                    y = h * (.16 + i * .06)
                    k.line([(w * .1, y), (w * .2, y + 3)], 4 * u, (196, 178, 146))
                    k.line([(w * .8, y), (w * (.88 - .03 * (i % 3)), y + 2)], 4 * u, (196, 178, 146))
        elif kind == "dark":
            k.fill([(-9, -9), (w + 9, -9), (w + 9, h + 9), (-9, h + 9)], (58, 52, 62), False, (0, 0), 0)
            k.fill([(x0, gy - 20 * u), (x1, gy - 40 * u), (x1, h * 1.5), (x0, h * 1.5)], (76, 68, 76), False, (0, 0))

    def slope(self, x):
        """Where the ground is at x on the hill."""
        return self.gy + float(np.interp(x / self.size[0], (.52, .64, .78, .94, 1.1, 1.3), (20, -205, -326, -326, -216, 20))) * self.u

    # ---------------------------------------------------------------- one thing
    def thing(self, k, th, s, sc, dur, seed):
        w, h, u, gy = self.size[0], self.size[1], self.u, self.gy
        kind, do = th.get("kind"), th.get("do") or ""
        v = s - float(th.get("at") or 0)
        if v < 0 and not (kind in ("crowd", "cavalry") and do in ("march",) and th.get("enter")):
            return
        x = float(th.get("x", .5)) * w
        y = gy + float(th.get("dy") or 0) * h
        size = float(th.get("size") or 0)
        f = -1 if (th.get("face") == "left") else 1
        hill = sc.get("place") == "hill" and float(th.get("dy") or 0) < -.2
        ground = self.slope if hill else (lambda _: y)
        gone = th.get("until") is not None and s > float(th["until"])
        if kind == "crowd":
            n = int(max(1, min(12, th.get("n") or 5)))
            side = th.get("side") or "people"
            hh = (size or 3.4) * 112 * u
            span = float(th.get("w") or min(.8, .085 * n + .04)) * w
            speed = {"march": 150, "run": 420, "retreat": 460, "leave": 380}.get(do, 0) * u * f * (-1 if do == "retreat" else 1)
            holds = th.get("hold")
            for i in sorted(range(n), key=lambda i: i % 2):
                q = v - (.05 * i if not sc.get("_held") else 0)
                if q < 0:
                    continue
                pop = back(q / .28) if not th.get("enter") and float(th.get("at") or 0) > .05 else 1
                px = x + (i - (n - 1) / 2) * span / max(1, n - 1 if n > 1 else 1) + speed * v
                if th.get("enter"):
                    px += (1 - out(q / .7)) * (-w * .8 * f)
                ff = -f if do == "retreat" else f
                hold = (["spear", "shield", "spear", "", "shield"][(i + seed) % 5] if holds is None and side != "people" else (holds or ""))
                if holds == "flag" or (holds is None and side != "people" and i == n // 2 and n > 3):
                    hold = "flag"
                yy = ground(px) + (i % 2) * (10 if hill else 34) * u
                k.push(px, yy, 0, max(.01, pop))
                person(k, 0, 0, hh * (1 - .09 * (i * 5 % 4) / 2), member(side, i + seed), do, q, i, ff, hold)
                k.pop()
                if do in ("run", "retreat", "leave"):
                    puff(k, px - ff * hh * .2, yy, hh * .16, (q * 2.4 + i * .3) % 1, i)
        elif kind == "man":
            hh = (size or 5.2) * 100 * u
            px = x + {"march": 120, "run": 380, "leave": 380}.get(do, 0) * u * f * v
            if th.get("enter"):
                px += (1 - out(v / .6)) * (-w * .7 * f)
            q = 1 if th.get("enter") or float(th.get("at") or 0) <= .05 else back(v / .28)
            k.push(px, ground(px), 0, max(.01, q))
            person(k, 0, 0, hh, member(th.get("side") or "people", int(th.get("look") or seed % 9)), do or "stand", v, 0, f, th.get("hold") or "")
            if th.get("hammer") or do == "work":
                a = (v * 1.6) % 1
                if .2 < a < .32:
                    burst(k, hh * .42, -hh * .3, 12, hh * .16, 9, 5, OCHRE)
            k.pop()
        elif kind == "rider":
            hh = (size or 4) * 60 * u
            g = v * 13 if do in ("run", "march") else None
            px = x + ((v * (560 if do == "run" else 230)) * u * f if g is not None else 0)
            if th.get("enter"):
                px += (1 - out(v / .8)) * (-w * .75 * f)
                g = v * 13 if v < .7 else g
            rise = (1 - out(v / .7)) * h * .7 if do == "rise" else 0
            y = ground(px)
            rider(k, px, y + rise, hh, (44, 32, 34), gallop=g, wind=1.2, f=f, pennant=SIDE[th["side"]]["flag"] if th.get("side") in SIDE else None)
            if g is not None:
                puff(k, px - f * hh * .8, y, hh * .4, (v * 2.2) % 1, 2)
        elif kind == "cavalry":
            n = int(max(2, min(8, th.get("n") or 4)))
            hh = (size or 3) * 60 * u
            sp = (520 if do == "run" else 210 if do == "march" else 0) * u * f
            side = th.get("side") if th.get("side") in SIDE else "muslims"
            for i in sorted(range(n), key=lambda i: i % 2):
                px = x + (i - (n - 1) / 2) * hh * 1.5 + sp * v
                if th.get("enter"):
                    px += (1 - out((v - i * .05) / .8)) * (-w * .9 * f)
                g = v * 13 + i * 1.3 if sp or (th.get("enter") and v < .9) else None
                yy = y + (i % 2) * 40 * u
                if i == n - 1 and th.get("lead"):  # the honoured one rides ahead
                    rider(k, px + hh * .25 * f, yy, hh * 1.08, (44, 32, 34), g, 1.2, True, f, SIDE[side]["flag"])
                else:
                    props.horseman(k, px, yy, hh * (1 - .06 * (i % 3)), member(side, i + seed), v, i + seed, f, g, "flag" if i == n // 2 and n > 2 else "spear", do == "fight")
                if sp:
                    puff(k, px - f * hh * .8, y + (i % 2) * 40 * u, hh * .45, (v * 2.2 + i * .2) % 1, i)
        elif kind == "narrator":
            if self.n is not None:
                rise = (1 - out(v / .6)) * h * .9 if float(th.get("at") or 0) > .05 or sc.get("in") == "cut" and False else 0
                pose = th.get("pose") or "idle"
                seq = [(-1, "idle"), (.35 if v < 99 else 0, pose)] + [(float(a), b) for a, b in th.get("poses") or []]
                self.n.draw(k, x, y + 90 * u + rise, (size or 8) * 100 * u, seq, v)
            else:  # until you add your stickman, a plain drawn one tells the story
                person(k, x, y, (size or 7) * 95 * u, dict(cast_member(3), hat="bare", robe=(120, 146, 176)), {"thinking": "think", "shocked": "cheer", "point_right": "point", "point_left": "point"}.get(th.get("pose") or "", "talk"), v, 0, -1 if th.get("pose") == "point_left" else 1)
        elif kind == "term":
            if not gone:
                self.term(k, th, v, x, float(th.get("y", .2)) * h, sc)
        elif kind in WORDS:
            self.write(k, th, v, x, float(th.get("y", .3)) * h)
        elif kind == "mark":
            mark(k, "!" if str(th.get("text")).strip() == "!" else "?", x, float(th.get("y", .22)) * h, (size or 1.1) * 100 * u, v, 0, RED if th.get("red") else INK, .2 if x > w / 2 else -.2)
        else:
            self.solid(k, th, v, x, y, dur, seed, gone, s)

    def solid(self, k, th, v, x, y, dur, seed, gone, s):
        """Things that aren't people: how they arrive, then what they are."""
        u, h, w = self.u, self.size[1], self.size[0]
        kind, do = th["kind"], th.get("do") or "pop"
        U = float(th.get("size") or 4) * 100 * u
        y -= float(th.get("up") or 0) * 100 * u
        z, rot, sq = 1.0, float(th.get("turn") or 0), 1.0
        first = float(th.get("at") or 0) <= .05 and do == "pop"
        if do == "drop":
            a = min(1, v / .22)
            y -= (1 - a * a) * h * .9
            if v > .22:
                sq = 1 - .16 * math.exp(-(v - .22) * 9) * math.cos((v - .22) * 26)
                puff(k, x - U * .35, y, U * .16, (v - .22) / .5, 3)
                puff(k, x + U * .35, y, U * .16, (v - .22) / .5, 4)
        elif do in ("pop", "break", "spin") and not first:
            z = max(.01, back(v / .3))
        elif do == "grow":
            z = max(.01, .25 + .75 * out(v / max(.8, min(2.2, dur * .6))))
        elif do == "slide":
            x += (1 - out(v / .55)) * w * (.8 if x > w / 2 else -.8)
        elif do == "float":
            y += math.sin(v * 1.8) * 14 * u - 20 * u
            z = max(.01, back(v / .4))
        elif do == "shake":
            x += math.sin(v * 48) * 6 * u
            rot += .03 * math.sin(v * 41)
        elif do == "fall" and kind != "flag":
            q = max(0, v - .4)
            rot += (1 if seed % 2 else -1) * min(1.5, q * q * 5)
        if do != "drop":
            rot += .008 * math.sin(v * 2 + seed)
        k.push(x, y, rot, z / math.sqrt(sq), z * sq)
        t2 = dict(th)
        if kind in OBJECTS:
            OBJECTS[kind][0](k, U, v, t2)
        elif kind == "palm":
            palm(k, 0, 0, U)
        elif kind == "house":
            house(k, -U * .6, 0, U * 1.2, U * .8)
        elif kind == "tent":
            tent(k, 0, 0, U * 1.4, U)
        elif kind == "banner":
            sd = SIDE.get(th.get("side") or "", SIDE["people"])
            text = str(th.get("text") or sd["name"])
            bw = max(U * .9, min(U * 2.4, len(text) * U * .17, 2 * (min(x, w - x) - .07 * w) - 30 * u))  # all of it inside the picture, also when the camera moves in
            banner(k, 0, 0, -U, bw, text, sd["cloth"], sd["ink"], self.fonts, U * .36)
        elif kind == "pic" and th.get("name") in self.pics.names:
            self.pics.draw(k, th["name"], U)
        elif kind == "draw":
            for p in th.get("parts") or []:
                pts = [((a - 50) / 100 * U, (b - 100) / 100 * U) for a, b in p["pts"]]
                (k.shape(pts, p["fill"], p["w"] * U / 300, p["curve"]) if p.get("fill") and p["w"] else k.fill(pts, p["fill"], p["curve"]) if p.get("fill")
                 else k.line(pts, p["w"] * U / 300, p.get("ink") or INK, p["curve"], p["closed"]))
        k.pop()
        if kind == "timeline" and v > .8:
            self.write(k, {"kind": "big", "text": t2.get("text"), "size": float(th.get("size") or 4) * .2, "red": True}, v - .8, x + t2["_x"] * U, y + t2["_y"] * U)
        if kind == "bubble":
            self.write(k, {"kind": "label", "text": t2.get("text"), "size": float(th.get("size") or 4) * .2, "max": U * 1.2}, v, x, y - U * .6)

    def write(self, k, th, v, x, y):
        """Lettering, written on by hand. Never wider than the picture."""
        kind, text = th["kind"], str(th.get("text") or "").strip()
        if not text:
            return
        w, u = self.size[0], self.u
        rtl = kind == "arabic"
        px = int({"label": 104, "big": 150, "number": 330, "stamp": 120, "arabic": 150}[kind] * u * (float(th.get("size")) if th.get("size") else 1))
        col = RED if kind == "stamp" or th.get("red") else (CREAM if th.get("light") else INK)
        im = words(text.upper() if kind == "stamp" else text, max(20, px), self.fonts, col,
                   "AmiriArabic-Regular.ttf" if rtl else "PatrickHand-Regular.ttf" if kind == "label" else "Fredoka-Bold.ttf", rtl=rtl, edge=0 if kind == "stamp" or th.get("light") or th.get("max") else max(4, px // 16))
        most = float(th.get("max") or .86)
        z = min(1.0, (most * w if most <= 1 else most) / im.shape[1])  # a share of the picture, or pixels
        x = min(max(x, im.shape[1] * z / 2 + 30), w - im.shape[1] * z / 2 - 30)
        if kind == "stamp":
            q = max(.01, 1 + 1.4 * (1 - out(v / .16)))
            ww, hh = im.shape[1] * z / 2 + 34, im.shape[0] * z / 2 + 24
            k.push(x, y, -.1, q)
            k.line([(-ww, -hh), (ww, -hh), (ww, hh), (-ww, hh)], 11 * u, RED, False, True)
            k.sprite(im, 0, 0, z)
            k.pop()
            return
        if kind == "number":
            k.sprite(im, x, y, z * max(.01, back(v / .3)), .02 * math.sin(v * 2))
            return
        e = v / max(.25, min(1.0, len(text) * .045))
        if e < 1:
            im = im.copy()
            n = im.shape[1]
            g = np.arange(n, dtype=np.float32)
            im[..., 3] = (im[..., 3] * np.clip((max(0, e) * (n + 60) - (g[::-1] if rtl else g)) / 60, 0, 1)).astype(np.uint8)
        k.sprite(im, x, y + 3 * math.sin(v * 1.6), z, float(th.get("turn") or 0) + .006 * math.sin(v * 1.9))

    def term(self, k, th, v, x, y, sc):
        """A word people may not know, big, underlined with a marker, and what it means in brackets. y is the middle of the word."""
        w, u, size = self.size[0], self.u, float(th.get("size") or 1)
        dark = sc.get("place") in ("night", "dark") or bool(sc.get("night"))
        col = CREAM if dark else INK
        px, small = max(20, int(176 * u * size)), max(12, int(92 * u * size))
        im, base = lettering(str(th["text"]), px, self.fonts, col, 0 if dark else max(3, px // 15))
        rows = [mixed(r, small, self.fonts, col, 0 if dark else max(2, small // 14)) for r in fold(f"({th.get('means')})", small, self.fonts, .7 * w if w > self.size[1] else .88 * w)]
        z = min(1.0, .9 * w / im.shape[1])
        wide = max([im.shape[1] * z] + [r.shape[1] for r in rows])
        x = min(max(x, wide / 2 + 30), w - wide / 2 - 30)

        def written(p, e):  # from left to right, like a hand does
            if e >= 1:
                return p
            p, n = p.copy(), p.shape[1]
            p[..., 3] = (p[..., 3] * np.clip((max(0, e) * (n + 60) - np.arange(n, dtype=np.float32)) / 60, 0, 1)).astype(np.uint8)
            return p
        foot = y + .36 * px * z  # where the letters stand: j, p and y hang below it, and the line goes behind them
        e = min(1.0, max(0.0, (v - .22) / .28))
        if e > 0:
            a, b = x - im.shape[1] * z * .47, x + im.shape[1] * z * .47
            n = np.linspace(0, e, 9)
            k.line([(a + (b - a) * q, foot + .19 * px * z + (5 * math.sin(q * 5.2) - 4 * q) * u) for q in n], 11 * u / k.px * size, RED, True, False, .9, .3)
        k.sprite(written(im, v / .32), x, foot + (im.shape[0] / 2 - base) * z, z * (1 + .05 * math.exp(-max(0, v) * 9)))
        yy = foot + .3 * px * z + 14 * u * size
        for q, r in enumerate(rows):
            k.sprite(written(r, (v - .4 - .22 * q) / .45), x, yy + r.shape[0] / 2, 1)
            yy += r.shape[0] * .9

    # ---------------------------------------------------------------- a whole picture
    def draw(self, sc, s, held=False):
        """The scene s seconds in."""
        w, h, u = self.size[0], self.size[1], self.u
        dur, seed = float(sc["dur"]), int(sc.get("seed") or 0) % 89
        looks.use(self.look.at(sc.get("place") or "desert", seed))
        k = Ink(s + seed, size=self.size)
        cam, e = sc.get("cam") or "push", ease(s / max(dur, .1)) * .6 + .4 * min(1, s / max(dur, .1))
        c = self.look.camera
        z0, z1, dx = {"push": (1.0, 1 + .1 * c, 0), "pull": (1 + .14 * c, 1.0, 0), "pan": (1 + .08 * c, 1 + .08 * c, .07 * c), "follow": (1.04, 1.04, .1 * c),
                      "still": (1.0, 1.02, 0), "shake": (1.03, 1.06, 0)}.get(cam, (1, 1.05, 0))
        fx, fy = float(sc.get("fx", .5)) * w, h * .52
        jx = jy = 0.0
        hits = [s - float(t.get("at") or 0) - .22 for t in sc["things"] if t.get("do") == "drop"]
        amp = max([9 * math.exp(-a * 7) for a in hits if a > 0] + [5 if cam == "shake" else 0]) * u
        if amp > .3:
            jx, jy = math.sin(s * 80) * amp, math.cos(s * 71) * amp
        z = lerp(z0, z1, e)
        room = (w - w / z) / 2
        k.cam(w / 2 + max(-room, min(room, (fx - w / 2) * (1 - 1 / z) * 2 + (e - .5) * dx * w * 2 * (-1 if seed % 2 else 1))) + jx, h / 2 + (fy - h / 2) * (1 - 1 / z) + jy, z)
        self.place(k, sc.get("place") or "desert", s, seed, cam, sc["things"], bool(sc.get("night")))
        for th in sorted((t for t in sc["things"] if t.get("kind") not in WORDS and t.get("kind") != "mark"), key=lambda t: t["kind"] in OVER):
            self.thing(k, th, s, sc, dur, seed)
        if sc.get("tint"):
            tint(k, k._to([(w / 2, 0)])[0][0], SIDE[sc["tint"][0]]["cloth"] if False else (196, 224, 180), (236, 150, 128), .3)
        k.pop()
        for th in sc["things"]:
            if th.get("kind") in WORDS or th.get("kind") == "mark":
                self.thing(k, th, s, sc, dur, seed)
        return k.im

    def _hold(self, key, fn):
        if key not in self._h:
            if len(self._h) > 3:
                self._h.clear()
            self._h[key] = fn()
        return self._h[key]


# ======================================================================= from one scene to the next
SPAN = {"cut": (0, 0), "punch": (.22, .3), "whip": (.16, .26), "page": (0, .55), "iris": (0, .42), "drop": (0, .5), "mosaic": (.2, .22), "tilt": (.2, .36), "wipe": (0, .42)}


def zoomed(im, z, cx, cy, blur=0.0):
    h, w = im.shape[:2]
    k = 12 if blur > .02 else 1
    if k > 1:
        im, W2, H2, cx, cy = cv2.resize(im, (w // 2, h // 2), interpolation=cv2.INTER_AREA), w // 2, h // 2, cx / 2, cy / 2
    else:
        W2, H2 = w, h
    o = np.zeros((H2, W2, 3), np.uint16)
    for i in range(k):
        q = z * (1 + blur * .55 * i / k)
        o += cv2.warpAffine(im, np.float32([[q, 0, cx - cx * q], [0, q, cy - cy * q]]), (W2, H2), borderMode=cv2.BORDER_REFLECT)
    o = (o // k).astype(np.uint8)
    return cv2.resize(o, (w, h)) if k > 1 else o


def cross(kind, u, before, A, B, t, seed=0):
    """The picture during a change: A() is the old scene, B() the new one, u runs 0..1 on each side of the cut."""
    f = A() if before else B()
    h, w = f.shape[:2]
    if kind == "punch":
        return zoomed(f, 1 + 1.1 * u ** 3, w * .5, h * .48, .26 * u * u) if before else zoomed(f, 1 + .4 * (1 - out(u)), w * .5, h * .48, .18 * (1 - u) ** 2)
    if kind == "whip":
        d = int(w * (.5 * u ** 3 if before else -.4 * (1 - out(u)))) * (1 if seed % 2 else -1)
        f = cv2.warpAffine(f, np.float32([[1, 0, -d], [0, 1, 0]]), (w, h), borderMode=cv2.BORDER_REFLECT)
        return cv2.blur(f, (max(1, int(170 * (u * u if before else (1 - u) ** 2)) | 1), 1))
    if kind == "tilt":
        d = int(h * (.45 * u ** 3 if before else -.45 * (1 - out(u))))
        f = cv2.warpAffine(f, np.float32([[1, 0, 0], [0, 1, -d]]), (w, h), borderMode=cv2.BORDER_REFLECT)
        return cv2.blur(f, (1, max(1, int(150 * (u * u if before else (1 - u) ** 2)) | 1)))
    if kind == "mosaic":
        n = int(5 + 60 * (u ** 2 if before else (1 - u) ** 2))
        return cv2.resize(cv2.resize(f, (max(2, w // n), max(2, h // n)), interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_NEAREST)
    if before:
        return f
    old = A()
    ink = tuple(int(x) for x in CURRENT[0].tone(INK))
    if kind == "iris":
        m = np.zeros((h, w), np.uint8)
        r = int(math.hypot(w, h) * .56 * ease(u) ** 1.3)
        cv2.circle(m, (w // 2, h // 2), r, 255, -1, cv2.LINE_AA)
        o = np.where(m[..., None] > 127, f, old)
        cv2.circle(o, (w // 2, h // 2), r, ink, 9, cv2.LINE_AA)
        return o
    if kind == "drop":
        k = Ink(t, size=(w, h))
        k.im = f.copy()
        g = u * u
        k.sprite(np.dstack([old, np.full((h, w), 255, np.uint8)]), w / 2 + 60 * u, h / 2 + h * 1.45 * g, 1 - .04 * u, (.3 if seed % 2 else -.3) * g)
        return k.im
    if kind == "wipe":  # one big brush stroke uncovers the next picture
        e = ease(u) * 1.25
        ys = np.arange(h)
        edge = (w * e - 120 + 46 * np.sin(ys / 61 + seed) + 24 * np.sin(ys / 23)).astype(np.int32)
        m = np.arange(w)[None] < edge[:, None]
        o = np.where(m[..., None], f, old)
        for q in range(3):
            pts = np.stack([edge - q * 16, ys], 1)[::12].astype(np.int32)
            cv2.polylines(o, [pts], False, ink, 12 - q * 4, cv2.LINE_AA)
        return o
    if kind == "page":
        x = int(ease(u) * (w + 420)) - 50
        o = old.copy()
        if x > 0:
            o[:, :min(x, w)] = f[:, :min(x, w)]
        ww = int(360 * math.sin(ease(u) * math.pi)) + 6
        paper = CURRENT[0].tone(PAPER)
        for i in range(0, ww, 3):
            q = x + i
            if 0 <= q < w:
                g = .9 + .12 * math.sin(i / ww * math.pi) - .15 * (i / ww) ** 6
                o[:, q:q + 3] = [int(min(255, c * g)) for c in paper]
        for i in range(0, 90, 3):
            q = x - i
            if 3 <= q < w:
                o[:, q - 3:q] = cv2.convertScaleAbs(o[:, q - 3:q], alpha=.72 + .28 * i / 90)
        for q in (x, x + ww):
            if 3 <= q < w:
                cv2.line(o, (q, 0), (q, h), ink, 6, cv2.LINE_AA)
        return o
    return f


# ======================================================================= sound that belongs to what is seen
# Kinds of sound, not files: assets/sounds/soft has several recordings of each, and sound.Library takes turns with them.
FOR_IN = {"tilt": ("air", 0), "whip": ("air", 0), "punch": ("air", 0), "wipe": ("air", .5), "page": ("page", .5), "drop": ("deep", .55)}  # kind, and when during the change
PAPERS, DOORS = {"scroll", "book", "letter", "calendar", "path_map", "quill"}, {"door", "gate", "chest"}
STILL = {"narrator", "man", "mark", "label", "arabic", "crowd", "cavalry", "rider", "flag", "light", "sun", "moon", "candle", "clouds", "spotlight", "lamp", "bubble", "heart"}  # these come without a sound
AROUND = dict.fromkeys(("desert", "hill", "road", "battlefield", "dusk", "night", "camp", "town", "city"), "wind") | {"sea": "sea"}
APART = 1.7  # seconds between two sounds
AGAIN = {"air": 4.5, "page": 6.0, "cloth": 7.0, "wood": 6.0, "thud": 2.4}  # and between two that sound alike


def around(scenes: list[dict], hold: float = 7.0) -> list[tuple]:
    """The open air behind the scenes. It stays over the short pictures in between: a background that goes on and
    off with every scene is heard as noise."""
    def joined(runs):
        out_ = []
        for a, b, k in runs:
            if out_ and out_[-1][2] == k:
                out_[-1][1] = b
            else:
                out_.append([a, b, k])
        return out_
    runs = joined([s["start"], s["end"], AROUND.get(s.get("place"))] for s in scenes)
    while len(runs) > 1 and min(b - a for a, b, _ in runs) < hold:
        i = min(range(len(runs)), key=lambda i: runs[i][1] - runs[i][0])
        runs[i][2] = max((runs[j] for j in (i - 1, i + 1) if 0 <= j < len(runs)), key=lambda r: r[1] - r[0])[2]  # it goes along with its longer neighbour
        runs = joined(runs)
    return [(max(0.0, a - .5), k, {"length": b - a + 1.3, "fadein": 1.8, "fade": 2.2}) for a, b, k in runs if k and b - a >= hold]


def scene_sounds(scenes: list[dict], words: bool = True) -> list[tuple]:
    """What is heard: (moment, kind of sound, options). Few and soft: one sound for the thing that matters, quiet around it.
    words: whether the big words have a sound of their own."""
    c, under = [], []  # single sounds with their weight; walking, hooves, a fire or the sea that lie under a scene
    for sc in scenes:
        t0, dur = sc["start"], sc["dur"]
        if sc.get("in") in FOR_IN:
            kind, share = FOR_IN[sc["in"]]
            c.append((3, t0 + SPAN[sc["in"]][1] * share, kind, {}))
        for th in sc["things"]:
            rel, do, kind = float(th.get("at") or 0), th.get("do") or "", th["kind"]
            if rel < 0:  # (a card that is still there from the scene before)
                continue
            at, left = t0 + rel, dur - rel
            o = {"pan": round(max(-.3, min(.3, (float(th.get("x", .5)) - .5) * .7)), 2)}
            if kind in ("term", "big", "number"):
                if words:
                    c.append((6, at + .25, "word", o))
            elif do == "drop":
                c.append((5, at + .22, "thud", o))
            elif kind == "stamp":
                c.append((5, at + .1, "thud", o))
            elif do == "break" and kind == "swords":
                every = float(th.get("every") or .28)
                c += [(5, at + .5 + i * every, "thud", {"gain": -2.0, "with": 1}) for i in range(0, int(th.get("n") or 9) - int(th.get("left") or 0), 2)]
            elif do == "break":
                c.append((5, at + .7, "thud", o))
            elif kind == "flag":
                if do in ("fall", "raise"):
                    c.append((3, at + (.33 if do == "raise" else .6), "cloth", o))
            elif kind in ("crowd", "cavalry", "rider") and do in ("march", "run", "retreat", "leave"):
                under.append((at, "march" if kind == "crowd" else "gallop", left))
            elif kind in ("fire", "wave"):
                under.append((at, "fire" if kind == "fire" else "sea", left))
            elif kind in PAPERS:
                if rel > .1 or do in ("draw", "slide") or kind == "calendar":
                    c.append((2, at + .2, "page", o))
            elif kind in DOORS:
                if rel > .1:
                    c.append((2, at + .12, "wood", o))
            elif do == "slide":
                c.append((2, at + .2, "air", o))
            elif rel > .1 and kind not in STILL and do in ("", "pop", "float", "spin"):
                c.append((1, at + (.3 if kind == "arrow" else .1), "air", o))
    def apart(a, b):
        """Seconds from one sound to the next: longer when they sound alike. Two big words may follow each other sooner."""
        a, b = (("air" if k in ("word", "deep") else k) if {a, b} != {"word"} else "" for k in (a, b))
        return AGAIN[a] if a and a == b else APART
    keep = []
    for w, at, k, o in sorted(c, key=lambda z: (-z[0], z[1])):
        if all(abs(at - b) >= apart(k, m) or (o.get("with") and q.get("with")) for _, b, m, q in keep):
            keep.append((w, at, k, o))
    out_ = [(max(0.0, at), k, {q: v for q, v in o.items() if q != "with"}) for _, at, k, o in keep]
    last = {}
    for at, k, left in sorted(under):
        if left >= .9 and at - last.get(k, -9) > 1.5:
            last[k] = at + min(left, 5.0)
            out_.append((at, k, {"length": min(left, 5.0) + .2, "fadein": .5 if k in ("fire", "sea") else .12, "fade": min(.9, left / 2)}))
    return sorted(out_ + around(scenes), key=lambda z: z[0])
