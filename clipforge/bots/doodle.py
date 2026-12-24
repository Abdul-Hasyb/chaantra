"""Hand-drawn doodle animation, redrawn on every frame with a shaky, uneven pen.

Nothing here is a sprite being moved: every line of every character is drawn again for each frame, and
its wobble changes about 8 times a second ("line boil"), the way frame-by-frame animation looks.
Characters are odd on purpose - lumpy heads, crooked legs, hats that do not fit - and have no faces:
they act with their bodies. Honoured people are only ever a still, dark silhouette.
OpenCV only, so it needs nothing new on the PC."""
from __future__ import annotations

import math
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .look import CURRENT

W, H = 1920, 1080
PAPER = (236, 232, 222)
INK = (38, 34, 32)
RED = (190, 62, 44)
OCHRE = (222, 164, 70)
GREEN = (112, 140, 96)
BLUE = (112, 138, 156)
SAND = (222, 204, 166)
SAND2 = (206, 182, 138)
CREAM = BASE_CREAM = (248, 245, 236)
_N = np.random.default_rng(7).normal(0, 1, 8192).astype(np.float32)


def smooth(pts, closed=False, n=7):
    """A soft curve through the points (Catmull-Rom)."""
    p = np.asarray(pts, np.float32)
    if len(p) < 3:
        return p if len(p) < 2 else np.linspace(p[0], p[1], 8)
    q = np.vstack([p[-1], p, p[0], p[1]]) if closed else np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None, None]
    a, b, c, d = q[:-3], q[1:-2], q[2:-1], q[3:]
    r = 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)
    r = r.transpose(1, 0, 2).reshape(-1, 2)
    return r if closed else np.vstack([r, p[-1]])


def ease(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


def out(u):
    return 1 - (1 - min(1.0, max(0.0, u))) ** 3


def back(u):
    """Overshoots, then settles."""
    u = min(1.0, max(0.0, u))
    return 1 + 2.7 * (u - 1) ** 3 + 1.7 * (u - 1) ** 2


def lerp(a, b, u):
    return a + (b - a) * u


_PAGES: dict = {}


class Ink:
    def __init__(self, t: float, bg=PAPER, size=(W, H)):
        self.w, self.h = size
        self.look = CURRENT[0]
        self.hand = min(1.0, self.look.wobble * 2)  # a clean pen presses evenly and colours stay inside their lines
        self.px = min(size) / 1080  # pens are sized for a 1080 picture
        self.small = self.px if self.px < .9 else 1  # small previews get a small pen, so they look like the video
        page = (self.w, self.h, tuple(int(c) for c in self.look.tone(bg)))
        if page not in _PAGES:
            if len(_PAGES) > 12:
                _PAGES.clear()
            _PAGES[page] = np.full((self.h, self.w, 3), page[2], np.uint8)
        self.im = _PAGES[page].copy()
        self.t, self.boil, self.k = t, int(t * self.look.boil), 0
        self.M, self.stack, self.z = np.eye(3, dtype=np.float32), [], 1.0

    # --- where to draw
    def push(self, x=0.0, y=0.0, rot=0.0, sx=1.0, sy=None):
        sy = sx if sy is None else sy
        c, s = math.cos(rot), math.sin(rot)
        self.stack.append((self.M, self.z))
        self.M = self.M @ np.array([[c * sx, -s * sy, x], [s * sx, c * sy, y], [0, 0, 1]], np.float32)

    def cam(self, cx, cy, z=1.0, rot=0.0):
        """Look at (cx, cy): line weight follows the zoom."""
        self.push(self.w / 2, self.h / 2, rot, z)
        self.M = self.M @ np.array([[1, 0, -cx], [0, 1, -cy], [0, 0, 1]], np.float32)
        self.z *= z

    def pop(self):
        self.M, self.z = self.stack.pop()

    def _to(self, p):
        p = np.asarray(p, np.float32).reshape(-1, 2)
        return p @ self.M[:2, :2].T + self.M[:2, 2]

    def _shake(self, p, amp):
        """Smooth shake along the line, a new one a few times a second."""
        self.k += 1
        n = len(p)
        i = (self.k * 131 + (self.boil % 4) * 977) % 7000
        m = max(3, n // 5 + 2)
        g = np.linspace(0, m - 1, n)
        p[:, 0] += np.interp(g, np.arange(m), _N[i:i + m]) * amp
        p[:, 1] += np.interp(g, np.arange(m), _N[i + 400:i + 400 + m]) * amp
        return p

    # --- marks
    def line(self, pts, w=6.0, col=INK, curve=True, closed=False, wob=1.6, taper=0.45):
        p = np.asarray(pts, np.float32)
        col, w, wob = self.look.tone(col), w * self.look.line * self.small, wob * self.look.wobble * self.small
        if curve and len(p) > 2:
            p = smooth(p, closed)
        elif len(p) == 2:
            p = np.linspace(p[0], p[1], 9)
        if closed:
            p = np.vstack([p, p[:1]])
        p = self._shake(self._to(p), wob * min(2.2, self.z ** 0.5))
        n = len(p)
        u = np.linspace(0, 1, n)
        i = (self.k * 57) % 7000
        press = 1 + 0.16 * self.hand * np.interp(np.linspace(0, 5, n), np.arange(6), _N[i:i + 6])
        ends = 1 - taper * np.abs(2 * u - 1) ** 3 if not closed else 1
        th = np.maximum(1, np.round(w * self.z * press * ends)).astype(int)
        q = np.round(np.clip(p, -4000, 6000) * 8).astype(int).tolist()
        for a, b, tt in zip(q[:-1], q[1:], th.tolist()):
            cv2.line(self.im, a, b, col, tt, cv2.LINE_AA, 3)

    def fill(self, pts, col, curve=True, off=(3, 3), wob=1.2, solid=False):
        p = smooth(pts, True) if curve else np.asarray(pts, np.float32)
        p = self._shake(self._to(p), wob * self.look.wobble * self.small) + np.asarray(off, np.float32) * self.z * self.hand * self.small
        q = np.round(np.clip(p, -4000, 6000) * 8).astype(np.int32)
        mode = self.look.fill
        if mode == "flat" or solid or tuple(off) == (0, 0):  # skies, silhouettes and ground stay solid in every look
            cv2.fillPoly(self.im, [q], self.look.tone(col), cv2.LINE_AA, 3)
        elif mode == "none":
            cv2.fillPoly(self.im, [q], self.look.tone(PAPER), cv2.LINE_AA, 3)
        else:
            self._rub(q, col, mode)

    def _rub(self, q, col, mode):
        """Colour put on with a crayon or with pen strokes: the paper shows through."""
        lo, hi = q.min(0) // 8 - 2, q.max(0) // 8 + 3
        x0, y0, x1, y1 = max(0, int(lo[0])), max(0, int(lo[1])), min(self.w, int(hi[0])), min(self.h, int(hi[1]))
        if x1 <= x0 or y1 <= y0:
            return
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        cv2.fillPoly(m, [q - np.array([x0 * 8, y0 * 8], np.int32)], 255, cv2.LINE_AA, 3)
        c, under = self.look.tone(col), self.look.tone(PAPER)
        mixed = tuple(int(lerp(u, v, 0.55 if mode == "crayon" else 0.35)) for u, v in zip(under, c))
        roi = self.im[y0:y1, x0:x1]
        pat = cv2.multiply(m, _strokes(mode)[y0:y1, x0:x1], scale=1 / 255)
        for colour, mask in ((mixed, m), (c, pat)):
            a = cv2.merge([mask] * 3)
            roi[:] = cv2.add(cv2.multiply(np.full_like(roi, colour), a, scale=1 / 255), cv2.multiply(roi, 255 - a, scale=1 / 255))

    def shape(self, pts, col, w=6.0, curve=True, line=INK, off=(4, 3)):
        self.fill(pts, col, curve, off)
        if not self.look.outline and tuple(line) == INK:
            return
        self.line(list(pts), w, line, curve, closed=True) if curve else \
            self.line(np.vstack([np.linspace(a, b, 6) for a, b in zip(pts, list(pts[1:]) + [pts[0]])]), w, line, False)

    def blob(self, x, y, rx, ry=None, col=None, w=6.0, line=INK, lump=0.0, seed=0, off=(4, 3)):
        ry = rx if ry is None else ry
        a = np.linspace(0, 2 * np.pi, 10, endpoint=False)
        r = 1 + lump * _N[seed * 17:seed * 17 + 10]
        p = np.stack([x + np.cos(a) * rx * r, y + np.sin(a) * ry * r], 1)
        if col is not None:
            self.fill(p, col, off=off)
        if w and (col is None or self.look.outline or tuple(line) != INK):
            self.line(p, w, line, closed=True)

    def limb(self, pts, ws, col):
        """A thick solid limb whose width changes along it."""
        p, col = self._to(smooth(pts)), self.look.tone(col) if tuple(col) != (255, 255, 255) else col
        s = float(np.sqrt(abs(np.linalg.det(self.M[:2, :2]))))
        th = np.maximum(1, np.interp(np.linspace(0, len(ws) - 1, len(p)), np.arange(len(ws)), ws) * s).astype(int)
        q = np.round(np.clip(p, -4000, 6000) * 8).astype(int).tolist()
        for a, b, tt in zip(q[:-1], q[1:], th.tolist()):
            cv2.line(self.im, a, b, col, tt, cv2.LINE_AA, 3)

    def hatch(self, x0, y0, x1, y1, n, dx=-26, dy=40, col=INK, w=3):
        for i in range(n):
            u = (i + 0.5) / n
            x, y = lerp(x0, x1, u), lerp(y0, y1, u)
            self.line([(x, y), (x + dx, y + dy * (0.7 + 0.5 * abs(_N[i * 3])))], w, col)

    def shade(self, pts, k=0.6, curve=True):
        """Darken an area (a shadow falling on everything already drawn)."""
        p = self._to(smooth(pts, True) if curve else pts)
        m = np.zeros((self.h, self.w), np.uint8)
        cv2.fillPoly(m, [np.round(np.clip(p, -4000, 6000) * 8).astype(np.int32)], 255, cv2.LINE_AA, 3)
        self.mask_shade(m, k)

    def mask_shade(self, m, k=0.6):
        dark = cv2.convertScaleAbs(self.im, alpha=k)
        a = cv2.merge([m, m, m])
        self.im = cv2.add(cv2.multiply(dark, a, scale=1 / 255), cv2.multiply(self.im, 255 - a, scale=1 / 255))

    def sprite(self, rgba, x, y, s=1.0, rot=0.0, sx=1.0, sy=1.0, alpha=1.0, anchor=(0.5, 0.5)):
        """A picture (words, your stickman) at (x, y), squashed and turned; anchor is the point that stays put."""
        if s <= 0.01 or alpha <= 0.01:
            return
        hh, ww = rgba.shape[:2]
        self.push(x, y, rot, s * sx, s * sy)
        A = (self.M @ np.array([[1, 0, -ww * anchor[0]], [0, 1, -hh * anchor[1]], [0, 0, 1]], np.float32))[:2]
        self.pop()
        c = (np.array([[0, 0], [ww, 0], [ww, hh], [0, hh]], np.float32) @ A[:, :2].T) + A[:, 2]
        x0, y0 = np.maximum(np.floor(c.min(0)).astype(int) - 1, 0)
        x1, y1 = np.ceil(c.max(0)).astype(int) + 1
        x1, y1 = min(x1, self.w), min(y1, self.h)
        if x1 <= x0 or y1 <= y0:
            return
        A = A.copy()
        A[:, 2] -= (x0, y0)
        o = cv2.warpAffine(rgba, A, (int(x1 - x0), int(y1 - y0)), flags=cv2.INTER_AREA if s < 0.6 else cv2.INTER_LINEAR)
        a = cv2.convertScaleAbs(o[..., 3], alpha=alpha)
        a = cv2.merge([a, a, a])
        roi = self.im[y0:y1, x0:x1]
        roi[:] = cv2.add(cv2.multiply(o[..., :3], a, scale=1 / 255), cv2.multiply(roi, 255 - a, scale=1 / 255))


# ======================================================================= lettering
_T: dict = {}


def words(text, size, fonts, col=INK, font="PatrickHand-Regular.ttf", edge=0, rtl=False):
    col, CREAM = CURRENT[0].tone(col), CURRENT[0].tone(BASE_CREAM)
    key = (text, size, col, CREAM, font, edge)
    if key not in _T:
        f = ImageFont.truetype(str(Path(fonts) / font), size)
        kw = {"direction": "rtl"} if rtl else {}
        b = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), text, font=f, stroke_width=edge, **kw)
        im = Image.new("RGBA", (int(b[2] - b[0]) + 24, int(b[3] - b[1]) + 24), CREAM + (0,) if edge else col + (0,))
        ImageDraw.Draw(im).text((12 - b[0], 12 - b[1]), text, font=f, fill=col + (255,), stroke_width=edge,
                                stroke_fill=CREAM + (255,), **kw)
        _T[key] = np.array(im)
    return _T[key]


def lettering(text, size, fonts, col, edge) -> tuple:
    """A big word, and how far down in it the letters stand (j and y hang below that)."""
    f = ImageFont.truetype(str(Path(fonts) / "Fredoka-Bold.ttf"), size)
    top = ImageDraw.Draw(Image.new("L", (8, 8))).textbbox((0, 0), text, font=f, stroke_width=edge)[1]
    return words(text, size, fonts, col, "Fredoka-Bold.ttf", edge), 12 - top + f.getmetrics()[0]


def mixed(text, size, fonts, col=INK, edge=0):
    """Handwriting that may hold Arabic signs like ﷺ, which handwriting fonts don't have."""
    parts = [p for p in re.split(r"([\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]+)", text) if p.strip()]
    if len(parts) == 1:
        return words(text, size, fonts, col, edge=edge)
    ims = []
    for p in parts:
        far = ord(p.strip()[0]) > 0x5ff
        im = words(p.strip(), int(size * 1.3) if far else size, fonts, col, "AmiriArabic-Regular.ttf" if far else "PatrickHand-Regular.ttf", edge)
        ys, xs = np.nonzero(im[..., 3] > 8)
        ims.append(im[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    gap = [int(size * (.22 if (a.endswith(" ") or b.startswith(" ")) else .06)) for a, b in zip(parts, parts[1:])] + [0]
    h = max(im.shape[0] for im in ims)
    out = np.zeros((h + 8, sum(im.shape[1] for im in ims) + sum(gap) + 8, 4), np.uint8)
    x = 4
    for im, g in zip(ims, gap):
        y = 4 + (h - im.shape[0]) // 2
        out[y:y + im.shape[0], x:x + im.shape[1]] = im
        x += im.shape[1] + g
    return out


def fold(text, size, fonts, most):
    """The text in as few lines as fit the width, split where the lines come out about as long."""
    f = ImageFont.truetype(str(Path(fonts) / "PatrickHand-Regular.ttf"), size)
    ws, long = text.split(), f.getlength
    if long(text) <= most or len(ws) < 2:
        return [text]
    cuts = [(max(long(" ".join(ws[:i])), long(" ".join(ws[i:]))), i) for i in range(1, len(ws))]
    i = min(cuts)[1]
    return [" ".join(ws[:i]), *fold(" ".join(ws[i:]), size, fonts, most)] if min(cuts)[0] > most else [" ".join(ws[:i]), " ".join(ws[i:])]


# ======================================================================= people (odd ones, no faces)
def cast_member(i: int) -> dict:
    """A crowd where nobody looks alike: head, body, legs, hat and colour all differ."""
    heads = [(1.0, 1.25), (1.35, 0.85), (0.85, 1.0), (1.05, 1.5), (1.25, 1.15), (0.8, 1.35)]
    robes = [(196, 168, 128), (150, 164, 150), (204, 142, 112), (168, 156, 178), (214, 190, 120), (140, 158, 176),
             (186, 178, 164)]
    return {"head": heads[i % 6], "hr": [0.115, 0.13, 0.1, 0.12, 0.15, 0.105][(i * 5) % 6], "bw": [0.13, 0.22, 0.1, 0.17, 0.26][(i * 3) % 5],
            "leg": [0.3, 0.2, 0.38, 0.26][(i * 7) % 4], "hat": ["cone", "wrap", "pot", "tail", "cone", "wrap", "bare"][(i * 4) % 7],
            "robe": robes[(i * 5) % 7], "lump": 0.05 + 0.03 * (i % 3), "seed": i + 1, "bent": 0.12 * _N[i * 9]}


def hat(ink: Ink, kind, r, hx, hy, sway=0.0):
    if kind == "cone":  # a pointed iron helmet with a mail curtain
        ink.shape([(-r * hx * 1.12, -r * hy * 0.1), (-r * hx * 0.75, -r * hy * 0.95), (0, -r * hy * 1.95),
                   (r * hx * 0.75, -r * hy * 0.95), (r * hx * 1.12, -r * hy * 0.1)], (166, 172, 176), 5)
        ink.line([(-r * hx * 1.1, -r * hy * 0.3), (0, -r * hy * 0.18), (r * hx * 1.1, -r * hy * 0.3)], 5)
    elif kind == "pot":  # far too big: it sits where the eyes would be
        ink.shape([(-r * hx * 1.5, r * hy * 0.25), (-r * hx * 1.35, -r * hy * 0.9), (0, -r * hy * 1.75),
                   (r * hx * 1.35, -r * hy * 0.9), (r * hx * 1.5, r * hy * 0.25)], (150, 156, 160), 6)
        ink.line([(-r * hx * 1.7, r * hy * 0.3), (0, r * hy * 0.42), (r * hx * 1.7, r * hy * 0.3)], 7)
    elif kind == "crest":  # a round helmet with a stiff brush on top
        ink.shape([(-r * hx * 0.15, -r * hy * 1.2), (-r * hx * 0.9, -r * hy * 1.75), (0, -r * hy * 2.15), (r * hx * 0.9, -r * hy * 1.75), (r * hx * 0.15, -r * hy * 1.2)], RED, 4)
        ink.shape([(-r * hx * 1.15, -r * hy * 0.05), (-r * hx * 0.95, -r * hy * 0.95), (0, -r * hy * 1.35), (r * hx * 0.95, -r * hy * 0.95), (r * hx * 1.15, -r * hy * 0.05)], (196, 172, 104), 5)
    elif kind == "tall":  # a high felt cap
        ink.shape([(-r * hx * 1.05, -r * hy * 0.3), (-r * hx * 0.8, -r * hy * 1.7), (0, -r * hy * 2.1), (r * hx * 0.8, -r * hy * 1.7), (r * hx * 1.05, -r * hy * 0.3)], (92, 128, 132), 5)
        ink.line([(-r * hx * 1.0, -r * hy * 0.6), (0, -r * hy * 0.45), (r * hx * 1.0, -r * hy * 0.6)], 6, OCHRE)
    elif kind in ("wrap", "tail"):  # a turban, sometimes with a loose end
        c = CREAM if kind == "wrap" else (206, 120, 92)
        ink.shape([(-r * hx * 1.15, -r * hy * 0.25), (-r * hx * 0.95, -r * hy * 1.1), (0, -r * hy * 1.4),
                   (r * hx, -r * hy * 1.05), (r * hx * 1.15, -r * hy * 0.25), (0, -r * hy * 0.1)], c, 5)
        ink.line([(-r * hx, -r * hy * 0.5), (r * hx * 0.2, -r * hy * 0.95), (r * hx * 0.9, -r * hy * 0.95)], 4)
        if kind == "tail":
            ink.line([(-r * hx, -r * hy * 0.4), (-r * hx * 1.8, -r * hy * 0.1 - sway * r), (-r * hx * 2.3, r * hy * 0.7 - sway * r)], 9, c)


def guy(ink: Ink, x, y, h, who: dict, f=1, lean=0.0, sq=1.0, tilt=0.0, up=0.0, la=(0.4, 0.3), ra=(-0.4, -0.3),
        ll=0.12, rl=-0.12, knee=0.0, hold="", spear=1.0, hatdy=0.0, sway=0.0, nohat=False):
    """One faceless doodle person, feet at (x, y). Angles in radians from straight down; f is facing.
    sq > 1 stretches, < 1 squashes. hold: spear, shield, rod, bread, flag."""
    lw = max(3.0, h / 62)
    leg, bw, r = who["leg"] * h, who["bw"] * h, who["hr"] * h
    top = -h * (0.98 - who["hr"] * 1.6 * who["head"][1])
    ink.push(x, y - up, 0, f * (1 / math.sqrt(sq)), sq)
    ink.push(0, 0, lean)
    hip = -leg
    for a, s in ((ll, 1), (rl, -1)):
        kx, ky = s * bw * 0.4 + math.sin(a) * leg * 0.5, hip + math.cos(a) * leg * 0.5
        fx, fy = kx + math.sin(a - knee * abs(a)) * leg * 0.5, ky + math.cos(a - knee * abs(a)) * leg * 0.5
        ink.line([(s * bw * 0.4, hip - 4), (kx + who["bent"] * leg, ky), (fx, fy)], lw * 1.15)
        ink.line([(fx - lw, fy), (fx + h * 0.055, fy + 1)], lw * 1.3)
    sh = top + h * 0.05
    # back arm, then the robe, then the front arm
    def arm(a, s):
        L = h * 0.2
        sx, sy = s * bw * 0.35, sh + h * 0.03
        ex, ey = sx + math.sin(a[0]) * L, sy + math.cos(a[0]) * L
        px, py = ex + math.sin(a[0] + a[1]) * L * 0.9, ey + math.cos(a[0] + a[1]) * L * 0.9
        ink.line([(sx, sy), (ex, ey), (px, py)], lw * 1.1)
        ink.blob(px, py, lw * 1.3, col=INK, w=0, off=(0, 0))
        return px, py
    bx, by = arm(ra, -1)
    if hold == "shield":
        ink.blob(bx, by, h * 0.15, col=(176, 116, 72), w=lw, lump=0.03, seed=who["seed"])
        ink.blob(bx, by, h * 0.04, col=(206, 176, 110), w=lw * 0.8)
    b = who["bent"] * bw
    if ink.look.body == "stick":
        ink.line([(0, sh), (b, (sh + hip) / 2), (0, hip)], lw * 1.3)
        ink.shape([(-bw * .55, sh), (bw * .55, sh), (bw * .3 + b, sh + (hip - sh) * .55), (-bw * .3 + b, sh + (hip - sh) * .55)], who["robe"], lw * .8)
    else:
        ink.shape([(-bw * 0.5, sh), (bw * 0.5, sh), (bw * 0.85 + b, (sh + hip) / 2), (bw * 1.05, hip + leg * 0.42),
               (0, hip + leg * 0.5), (-bw * 1.05, hip + leg * 0.4), (-bw * 0.85 + b, (sh + hip) / 2)], who["robe"], lw)
        ink.line([(-bw * 0.85, hip - h * 0.04), (0, hip - h * 0.02), (bw * 0.85, hip - h * 0.045)], lw * 0.9)
    ink.push(who["bent"] * h * 0.1, top - r * who["head"][1] * 0.75, tilt)
    hx, hy = who["head"]
    ink.blob(0, 0, r * hx, r * hy, CREAM, lw, lump=who["lump"], seed=who["seed"])
    if not nohat:
        ink.push(0, -hatdy)
        hat(ink, who["hat"], r, hx, hy, sway)
        ink.pop()
    ink.pop()
    px, py = arm(la, 1)
    if hold == "spear":
        L = h * 0.95 * spear
        ink.line([(px - 4, py + L * 0.42), (px + 5, py - L * 0.58)], lw)
        ink.shape([(px - 7, py - L * 0.56), (px + 6, py - L * 0.72), (px + 17, py - L * 0.55)], (190, 194, 196), lw * 0.8, curve=False)
    elif hold == "rod":
        ink.line([(px - h * 0.08, py + h * 0.12), (px + h * 0.2, py - h * 0.35), (px + h * 0.5, py - h * 0.5)], lw)
        ink.line([(px + h * 0.5, py - h * 0.5), (px + h * 0.52, py - h * 0.1 + math.sin(ink.t * 5) * 8)], 2.5)
    elif hold == "flag":
        L = h * 1.0
        ink.line([(px, py + L * 0.35), (px, py - L * 0.7)], lw)
        cloth(ink, px, py - L * 0.7, h * 0.4, h * 0.24, who.get("flag", GREEN), lw)
    ink.pop()
    ink.pop()


def cloth(ink: Ink, x, y, w, h, col, lw=6, speed=6.0):
    """A flag rippling from its pole at (x, y)."""
    u = np.linspace(0, 1, 7)
    d = np.sin(u * 6 - ink.t * speed) * h * 0.13 * u
    a = np.stack([x + u * w, y + d], 1)
    b = np.stack([x + u * w * 0.96, y + h + d * 1.15], 1)[::-1]
    p = np.vstack([a, b])
    ink.fill(p, col, curve=False, solid=ink.look.fill == "none")
    ink.line(a, lw)
    ink.line(b, lw)
    ink.line([a[-1], b[0]], lw)


# ======================================================================= the rider: a silhouette, never a cartoon
def rider(ink: Ink, x, y, s, col=INK, gallop=None, wind=1.0, lance=True, f=1, pennant=None):
    """Horse and cloaked rider as one dark shape; s is the horse's height at the shoulder in pixels.
    gallop: phase in radians, or None to stand still."""
    ink.push(x, y, 0, f * s, s)
    t = ink.t
    g = gallop
    dy = 0 if g is None else -abs(math.sin(g)) * 0.09
    ink.push(0, dy, 0 if g is None else math.sin(g) * 0.05)
    if g is None:
        legs = [((0.40, -0.62), (0.43, -0.32), (0.41, -0.03)), ((0.30, -0.62), (0.31, -0.32), (0.28, -0.03)),
                ((-0.52, -0.68), (-0.47, -0.36), (-0.55, -0.03)), ((-0.42, -0.66), (-0.36, -0.36), (-0.42, -0.03))]
    else:
        legs = []
        for hx, hy, ph, fr in ((0.40, -0.62, 0, 1), (0.33, -0.62, 0.7, 1), (-0.52, -0.66, 2.6, 0), (-0.43, -0.66, 3.3, 0)):
            a = math.sin(g + ph)
            k = max(0, math.cos(g + ph))
            kx, ky = hx + a * 0.27, hy + 0.3 - abs(a) * 0.05
            legs.append(((hx, hy), (kx, ky), (kx + a * 0.2 - k * 0.22, ky + 0.29 - k * 0.14)))
    for (a, b, c) in legs:
        ink.limb([a, b, c], [0.17, 0.1, 0.062, 0.055], col)
        ink.limb([c, (c[0] + 0.045, c[1] + 0.025)], [0.07, 0.07], col)
    ink.fill([(-.63, -.95), (-.38, -1.03), (-.08, -.95), (.22, -1.0), (.38, -1.18), (.50, -1.40), (.56, -1.55), (.62, -1.44),
              (.72, -1.34), (.90, -1.13), (.90, -1.04), (.82, -1.02), (.70, -1.12), (.60, -1.08), (.55, -.85), (.50, -.62),
              (.30, -.54), (.0, -.50), (-.32, -.56), (-.58, -.58), (-.70, -.76)], col, off=(0, 0), wob=0.5)
    sw = math.sin(t * 3) * 0.05 * wind
    for k in range(3):  # tail
        ink.limb([(-.64, -.9), (-.82 - .05 * k, -.82 + sw), (-.90 - .08 * k * wind, -.45 + sw + .06 * k)], [0.07, 0.09, 0.015], col)
    for k in range(9):  # mane
        u = k / 8
        px, py = lerp(.27, .53, u), lerp(-1.05, -1.46, u)
        ink.limb([(px, py), (px - .09, py - .02 + sw), (px - .16 * wind, py + .07 + sw)], [0.06, 0.05, 0.012], col)
    c1, c2 = math.sin(t * 4) * .06 * wind, math.sin(t * 4 + 1.2) * .1 * wind
    ink.fill([(.10, -1.62), (-.10, -1.60), (-.36, -1.36 + c1), (-.62, -1.22 + c2), (-.88 - .1 * wind, -1.02 + c2),
              (-.60, -.98 + c1), (-.30, -.92), (.02, -.88), (.16, -1.0), (.20, -1.3)], col, off=(0, 0), wob=0.5)
    ink.limb([(.02, -1.0), (.17, -.80), (.10, -.58)], [0.17, 0.12, 0.08], col)
    ink.limb([(.10, -.58), (.21, -.55)], [0.07, 0.05], col)
    ink.limb([(.10, -1.52), (.28, -1.32), (.42, -1.28)], [0.11, 0.08, 0.05], col)
    ink.limb([(.04, -1.52), (.07, -1.74)], [0.15, 0.13], col)
    ink.blob(.08, -1.76, .10, .115, col, 0, off=(0, 0))
    ink.fill([(-.08, -1.76), (-.08, -1.92), (.06, -1.99), (.20, -1.92), (.23, -1.80), (.08, -1.80)], col, off=(0, 0), wob=0.4)
    ink.fill([(-.04, -1.86), (.02, -1.60), (-.10, -1.50 + c1), (-.24 * wind, -1.56 + c2), (-.18, -1.72)], col, off=(0, 0), wob=0.4)
    if lance and pennant:
        w = math.sin(t * 7) * .04
        ink.fill([(.42, -2.36), (.05, -2.30 + w), (-.32, -2.17 + w * 2), (.05, -2.08 + w), (.42, -2.0)], pennant, off=(0, 0), wob=0.5)
    if lance:
        ink.limb([(.42, -.95), (.42, -1.28), (.42, -2.45)], [0.026, 0.026, 0.02], col)
        ink.fill([(.39, -2.42), (.42, -2.62), (.45, -2.42)], col, curve=False, off=(0, 0), wob=0.2)
    ink.pop()
    ink.pop()


def rider_mask(t, x, y, s, skew, squash, size=(W, H)):
    """The rider's shadow on the ground, stretched out by a low sun."""
    k = Ink(t, (0, 0, 0), size)
    k.M = np.array([[1, skew, x], [0, squash, y], [0, 0, 1]], np.float32)
    rider(k, 0, 0, s, (255, 255, 255))
    return cv2.GaussianBlur(k.im[..., 0], (9, 9), 0)


# ======================================================================= land
def dunes(ink: Ink, y, amp, seed, col, shift=0.0, x0=-400, x1=2400, w=5.0, ripples=0):
    xs = np.linspace(x0, x1, 26)
    ys = y + amp * (np.sin((xs + shift) / 310 + seed) + 0.5 * np.sin((xs + shift) / 137 + seed * 2.3))
    p = np.stack([xs, ys], 1)
    ink.fill(np.vstack([p, [(x1, y + 1600), (x0, y + 1600)]]), col, curve=False, off=(0, 0))
    ink.line(p, w)
    for i in range(ripples):
        u = abs(_N[i * 7 + seed]) % 1
        x = lerp(x0, x1, u)
        yy = y + 60 + amp + (abs(_N[i * 5 + seed + 60]) % 1) * 260
        ink.line([(x, yy), (x + 40, yy - 9), (x + 90, yy + 2)], 3)


def palm(ink: Ink, x, y, h, lean=0.1):
    tx, ty = x + lean * h, y - h
    ink.line([(x, y), (x + lean * h * 0.3, y - h * 0.5), (tx, ty)], h * 0.05, (150, 112, 74))
    ink.line([(x - h * .025, y), (x + lean * h * 0.3 - h * .025, y - h * 0.5), (tx, ty)], 4)
    for k in range(7):
        a = -2.9 + k * 0.45 + math.sin(ink.t * 2 + k) * 0.05
        L = h * 0.42
        e = (tx + math.cos(a) * L, ty + math.sin(a) * L * 0.55 + L * 0.35)
        m = (tx + math.cos(a) * L * 0.55, ty + math.sin(a) * L * 0.75)
        ink.line([(tx, ty), m, e], h * 0.045, (118, 142, 92))
        ink.line([(tx, ty), m, e], 4)


def puff(ink: Ink, x, y, r, u, seed=0):
    """A scribbled dust puff, u = 0..1 over its life."""
    if not 0 <= u < 1:
        return
    for k in range(4):
        a = _N[seed * 11 + k] * 1.4
        d = r * (0.3 + u)
        rr = r * (0.55 - 0.1 * k) * (1 - u) ** 0.5
        ink.blob(x + math.sin(a) * d, y - abs(math.cos(a)) * d * 0.7, rr, rr * 0.8, CREAM, 4, lump=0.1, seed=seed + k)


def burst(ink: Ink, x, y, r0, r1, n=22, w=9, col=INK, seed=0):
    """Hand-drawn impact lines."""
    for k in range(n):
        a = 2 * math.pi * (k + 0.35 * _N[k + seed + ink.boil % 3 * 40]) / n
        j = 1 + 0.18 * _N[k * 3 + seed + ink.boil % 3 * 50]
        ink.line([(x + math.cos(a) * r0 * j, y + math.sin(a) * r0 * j * 0.8), (x + math.cos(a) * r1, y + math.sin(a) * r1 * 0.8)],
                 w * (0.6 + 0.5 * (k % 3)), col, taper=0.8)


_GRAIN: dict = {}
_S: dict = {}


def _strokes(mode):
    """A page of crayon rubbing or pen hatching to fill shapes with."""
    if mode not in _S:
        n = 2000
        rng = np.random.default_rng(5)
        if mode == "crayon":
            g = cv2.GaussianBlur(rng.normal(0, 1, (n, n)).astype(np.float32), (0, 0), 1.4)
            g += 0.8 * cv2.warpAffine(cv2.blur(rng.normal(0, 1, (n, n)).astype(np.float32), (41, 1)) * 4, cv2.getRotationMatrix2D((n / 2, n / 2), 32, 1.5), (n, n))
            _S[mode] = np.clip(150 + g / g.std() * 90, 0, 255).astype(np.uint8)
        else:
            m = np.zeros((n, n), np.uint8)
            for i in range(-n, n, 15):
                j = rng.normal(0, 4, 2)
                cv2.line(m, (int(i + j[0]), 0), (int(i + n * .8 + j[1]), n), 255, 5, cv2.LINE_AA)
            _S[mode] = m
    return _S[mode]



def finish(im):
    """Paper tooth over everything: colours look rubbed onto the page."""
    h, w = im.shape[:2]
    k = CURRENT[0].grain
    if k <= 0:
        return im
    if (w, h, k) not in _GRAIN:
        rng = np.random.default_rng(3)
        g = rng.normal(0, 5, (h, w)) + cv2.resize(rng.normal(0, 5, (h // 5, w // 5)), (w, h))
        yy, xx = np.mgrid[-1:1:h * 1j, -1:1:w * 1j]
        g = 255 - 6 * k + g * k - 16 * np.clip(xx ** 2 + yy ** 2 - 0.9, 0, 1)
        _GRAIN[(w, h, k)] = cv2.merge([np.clip(g, 0, 255).astype(np.uint8)] * 3)
    return cv2.multiply(im, _GRAIN[(w, h, k)], scale=1 / 255)


# ======================================================================= telling the two sides apart
def banner(ink: Ink, x, ground, top, w, text, col, ink_col, fonts, h=190):
    """A big cloth on two poles with the side's name on it, readable from far away."""
    m = ink.small  # in a small preview everything about it is small
    for sx in (-1, 1):
        ink.line([(x + sx * w / 2, ground), (x + sx * w / 2 + 4 * m, top - 26 * m)], 13)
    u = np.linspace(-0.5, 0.5, 9)
    sag = m * (26 * (1 - (2 * u) ** 2) + 7 * np.sin(u * 9 + ink.t * 5))
    a, b = np.stack([x + u * w, top + sag], 1), np.stack([x + u * w, top + h + sag * 1.3], 1)[::-1]
    ink.fill(np.vstack([a, b]), col, curve=False, solid=True)
    ink.line(a, 8)
    ink.line(b, 8)
    pic = words(text, 150, fonts, ink_col, "Fredoka-Bold.ttf")
    ink.sprite(pic, x, top + h / 2 + 26 * m, min(m, (w - 70 * m) / pic.shape[1]), 0.012 * math.sin(ink.t * 5))


def house(ink: Ink, x, y, w, h):
    """A plain mud-brick house, as in early Madinah."""
    ink.shape([(x, y), (x, y - h), (x + w, y - h), (x + w, y)], (226, 206, 170), 6, curve=False)
    ink.line([(x - 8, y - h), (x + w + 8, y - h - 3)], 9)
    ink.shape([(x + w * .38, y), (x + w * .38, y - h * .5), (x + w * .62, y - h * .5), (x + w * .62, y)], (120, 88, 62), 5, curve=False)
    for k in range(4):
        ink.line([(x + w * (.14 + k * .24), y - h + 4), (x + w * (.14 + k * .24), y - h - 14)], 6)


def tent(ink: Ink, x, y, w, h, col=(150, 88, 72)):
    ink.shape([(x - w / 2, y), (x - w * .12, y - h * .84), (x, y - h), (x + w * .12, y - h * .84), (x + w / 2, y)], col, 7)
    ink.shape([(x - w * .1, y), (x, y - h * .55), (x + w * .1, y)], (74, 48, 44), 5, curve=False)
    ink.line([(x, y - h), (x + 3, y - h - 34)], 7)


def muslim(ink: Ink, i, x, y, h, **kw):
    """White turbans, light robes, upright and in order."""
    c = dict(cast_member(i + 20), hat="wrap", robe=[(240, 238, 226), (206, 220, 188), (226, 230, 208)][i % 3], bent=0.02, flag=CREAM)
    guy(ink, x, y, h, c, **kw)


def quraysh(ink: Ink, i, x, y, h, **kw):
    """Iron helmets, dark red robes, restless."""
    c = dict(cast_member(i + 41), hat=["cone", "cone", "pot"][i % 3], robe=[(156, 62, 52), (128, 50, 48), (178, 82, 62)][i % 3], flag=RED)
    guy(ink, x, y, h, c, up=6 * abs(math.sin(ink.t * 6 + i)), lean=0.05 * math.sin(ink.t * 3 + i * 2), **kw)


def tint(ink: Ink, x_mid, left, right, k):
    """Wash each side of the land in its own colour, meeting at x_mid (screen pixels)."""
    x_mid = int(min(ink.w, max(0, x_mid)))
    for a, b, col in ((0, x_mid, left), (x_mid, ink.w, right)):
        if b > a and k > 0:
            wash = cv2.multiply(ink.im[:, a:b], np.full((ink.h, b - a, 3), col, np.uint8), scale=1 / 255)
            ink.im[:, a:b] = cv2.addWeighted(ink.im[:, a:b], 1 - k, wash, k, 0)


def mark(ink: Ink, kind, x, y, size, t, at, col=INK, tilt=0.0):
    """A hand-drawn ? or ! that is written on at time `at`, then hangs there, barely moving."""
    u = (t - at) / 0.22
    if u <= 0:
        return
    s = size * (0.7 + 0.3 * back(u))
    ink.push(x, y + 5 * math.sin(t * 2.3 + x), tilt + 0.04 * math.sin(t * 1.9 + y), s / 100)
    w = 17
    for halo, extra in ((CREAM, 15), (col, 0)):
        if kind == "?":
            p = smooth([(-30, -46), (-16, -74), (14, -80), (34, -58), (26, -30), (4, -12), (0, 14)])
            ink.line(p[:max(3, int(len(p) * min(1, u * 1.3)))], (w + extra) * size / 100, halo, curve=False, wob=1.2, taper=.12)
        else:
            e = min(1, u * 1.5)
            ink.line([(3, -80), (lerp(3, 0, e), lerp(-80, 12, e))], (w + 3 + extra) * size / 100, halo, wob=1.2, taper=.3)
        if u > .7:
            ink.blob(0, 44, (w * .62 + extra / 2) , None, halo, 0, off=(0, 0))
    ink.pop()
