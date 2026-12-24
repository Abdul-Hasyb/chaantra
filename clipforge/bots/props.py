"""More things the pen can draw: pictures for ideas (a knot for something complicated, dominoes for one thing
causing the next) and ordinary horsemen in their side's colours.

Every prop is a function (k, u, s, th): k is the pen standing where the thing stands, u its height in pixels,
s the seconds since it arrived, th the scene's own words for it. Nobody here has a face."""
from __future__ import annotations

import math

from .doodle import *  # noqa: F401,F403
from .doodle import _N

WOOD, STONE, IRON, WATER = (150, 104, 70), (190, 180, 166), (166, 172, 176), (150, 180, 192)


def P(u, *pts):
    return [(x * u, y * u) for x, y in pts]


# ======================================================================= horses
HORSES = [(158, 116, 84), (190, 156, 118), (118, 98, 90), (206, 190, 164), (138, 94, 70)]
BODY = [(-.63, -.95), (-.38, -1.03), (-.08, -.95), (.22, -1.0), (.38, -1.18), (.50, -1.40), (.56, -1.55), (.62, -1.44), (.72, -1.34), (.90, -1.13), (.90, -1.04), (.82, -1.02),
        (.70, -1.12), (.60, -1.08), (.55, -.85), (.50, -.62), (.30, -.54), (.0, -.50), (-.32, -.56), (-.58, -.58), (-.70, -.76)]


def horse(k, h, s, i=0, gallop=None, col=None):
    """A horse on (0, 0) facing right; h is its height at the shoulder."""
    col = col or HORSES[i % len(HORSES)]
    lw = max(3.0, h / 42)
    g = gallop
    for n, (hx, hy, ph) in enumerate(((.33, -.62, .7), (-.43, -.66, 3.3), (.40, -.62, 0), (-.52, -.66, 2.6))):
        if g is None:
            pts = [(hx, hy), (hx + (.03 if hx > 0 else .05), hy + .32), (hx + (.01 if hx > 0 else -.02), -.02)]
        else:
            a, b = math.sin(g + ph), max(0, math.cos(g + ph))
            kx, ky = hx + a * .27, hy + .3 - abs(a) * .05
            pts = [(hx, hy), (kx, ky), (kx + a * .2 - b * .22, ky + .29 - b * .14)]
        p = P(h, *pts)
        k.line(p, h * .11, taper=.1)
        k.line(p, h * .11 - lw * 1.7, tuple(int(c * (.86 if n < 2 else 1)) for c in col), taper=.1)
        k.line([(p[-1][0] - h * .03, p[-1][1]), (p[-1][0] + h * .06, p[-1][1] + 1)], h * .06)
    sw = math.sin(s * 3 + i) * .05
    k.line(P(h, (-.64, -.9), (-.84, -.78 + sw), (-.92, -.42 + sw)), h * .1, tuple(int(c * .55) for c in col), taper=.7)
    k.shape(P(h, *BODY), col, lw)
    for q in range(5):
        u = q / 4
        k.line(P(h, (lerp(.3, .53, u), lerp(-1.06, -1.46, u)), (lerp(.3, .53, u) - .13, lerp(-1.06, -1.46, u) + .06 + sw)), h * .05, tuple(int(c * .55) for c in col), taper=.6)
    k.line(P(h, (.62, -1.33), (.80, -1.08)), lw * .8)
    k.line(P(h, (.66, -1.36), (.40, -1.12), (.24, -1.02)), lw * .7)


def horseman(k, x, y, h, who, s, i=0, f=1, gallop=None, hold="spear", fight=False):
    """An ordinary rider: robe, hat and flag as on foot."""
    g = gallop
    k.push(x, y - (abs(math.sin(g)) * h * .09 if g is not None else 0), math.sin(g) * .05 * f if g is not None else 0, f, 1)
    horse(k, h, s, i, g)
    lw = max(3.0, h / 42)
    k.shape(P(h, (-.22, -1.0), (.14, -.99), (.16, -.72), (-.02, -.66), (-.2, -.74)), tuple(int(c * .8) for c in who.get("flag", OCHRE)), lw * .8)
    a = math.sin(s * 9 + i * 2) if fight else 0
    guy(k, -.03 * h, -.9 * h, h * 1.12, dict(who, leg=.05, bw=min(.15, who["bw"]), bent=0), la=((1.6 + a * .7) if fight else .8, .5), ra=(.55, .7), hold=hold, lean=.1 if g is not None else .02 * math.sin(s * 1.6 + i))
    k.line(P(h, (.0, -.96), (.13, -.76), (.07, -.52)), h * .06)
    k.line(P(h, (.06, -.52), (.16, -.5)), h * .055)
    k.pop()


def o_horse(k, u, s, th):
    k.push(0, 0, 0, -1 if th.get("face") == "left" else 1, 1)
    horse(k, u * .62, s, int(th.get("n") or 1))
    k.pop()


# ======================================================================= ideas
def o_dominoes(k, u, s, th):
    """A row falling, each one knocking over the next."""
    n = int(th.get("n") or 7)
    for i in range(n):
        a = 0 if th.get("do") == "stand" else 1.18 * ease((s - .45 - i * .16) / .3)
        k.push((i - (n - 1) / 2) * .34 * u + .07 * u, 0, min(a, 1.18 if i < n - 1 else 1.5))
        k.shape(P(u, (-.14, 0), (-.14, -.78), (0, -.78), (0, 0)), (CREAM, OCHRE, (206, 142, 112))[i % 3], u / 60, curve=False)
        k.line(P(u, (-.12, -.39), (-.02, -.39)), u / 90)
        k.pop()


def _piece(k, u, x, y, col, tabs):
    """A jigsaw piece, .5 u wide; tabs = (right, down) knobs."""
    r = .25
    k.shape(P(u, (x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)), col, u / 60, curve=False)
    for on, (dx, dy) in zip(tabs, ((r, 0), (0, r), (-r, 0), (0, -r))):
        if on:
            k.blob((x + dx) * u, (y + dy) * u, .085 * u, col=col, w=u / 70)
            k.fill(P(u, *[(x + dx * .8 + a, y + dy * .8 + b) for a, b in ((-.07, -.07), (.07, -.07), (.07, .07), (-.07, .07))]), col, False, (0, 0))


def o_puzzle(k, u, s, th):
    """A jigsaw whose last piece drops in; missing=true keeps it out (something isn't understood)."""
    for x, y, col, tabs in ((-.25, -.75, (206, 142, 112), (1, 1, 0, 0)), (.25, -.75, OCHRE, (0, 0, 0, 0)), (-.25, -.25, (140, 158, 176), (0, 0, 0, 0))):
        _piece(k, u, x, y, col, tabs)
    if th.get("missing"):
        k.push((.78 + .02 * math.sin(s * 2)) * u, -.42 * u, .35 + .05 * math.sin(s * 1.7))
        _piece(k, u, 0, 0, (150, 170, 140), (0, 0, 1, 1))
        k.pop()
    else:
        e = back((s - .5) / .45) if s > .5 else 0
        _piece(k, u, lerp(.95, .25, e), lerp(-.62, -.25, e), (150, 170, 140), (0, 0, 1, 1))
        if .9 < s < 1.2:
            burst(k, .25 * u, -.25 * u, .34 * u, .5 * u, 10, u / 50)


def o_stairs(k, u, s, th):
    """Steps climbing to a flag: rising, step by step."""
    n = 5
    for i in range(n):
        e = back((s - i * .16) / .25) if s > i * .16 else 0
        if e > 0:
            k.shape(P(u, (-1.0 + i * .4, 0), (-1.0 + i * .4, -.17 * (i + 1) * e), (-.6 + i * .4, -.17 * (i + 1) * e), (-.6 + i * .4, 0)), ((214, 190, 146), (226, 204, 162))[i % 2], u / 60, curve=False)
    if s > .9:
        e = ease((s - .9) / .5)
        k.line(P(u, (.8, -.85), (.8, -.85 - .62 * e)), u / 34)
        if e > .5:
            cloth(k, .8 * u, (-.85 - .62 * e) * u, .4 * u, .25 * u, th.get("col") or CREAM, u / 80)


def o_wave(k, u, s, th):
    """A great wave rearing up from the left (being overwhelmed)."""
    e = ease(s / 1.4)
    k.push((-.5 + .28 * e) * u, 0, 0, 1, .35 + .65 * e)
    r = math.sin(s * 3) * .02
    k.shape(P(u, (-1.4, .2), (-1.3, -.5), (-.7, -.95), (-.1, -1.05 + r), (.34, -.86), (.42, -.6), (.2, -.72), (-.02, -.66), (-.06, -.44), (.1, -.2), (.6, -.04), (1.0, .2)), WATER, u / 40)
    for q in range(3):
        k.line(P(u, (-1.1 + q * .12, -.1 - q * .1), (-.7 + q * .1, -.62 - q * .08), (-.25 + q * .08, -.84 + q * .1)), u / 80, (226, 236, 238))
    for q in range(6):
        k.blob((.3 + .1 * math.sin(q * 2 + s * 2)) * u + q * .035 * u, (-.62 + q * .05) * u, (.05 + .015 * (q % 3)) * u, col=(242, 246, 246), w=u / 110)
    k.pop()


def o_bridge(k, u, s, th):
    """Two cliffs, and planks laid across one by one."""
    for sd in (-1, 1):
        k.shape(P(u, (sd * 1.7, .3), (sd * 1.7, -.42), (sd * .78, -.46), (sd * .7, -.1), (sd * .84, .3)), (206, 178, 138), u / 45, curve=False)
        k.line(P(u, (sd * .82, -.42), (sd * .82, -.86)), u / 26, WOOD)
    sag = lambda x: .1 * (1 - (x / .82) ** 2)  # noqa: E731
    n = 9
    for i in range(n):
        if s > .15 + i * .1:
            x = -.68 + i * .17
            k.push(x * u, (-.42 + sag(x)) * u, 0, max(.01, back((s - .15 - i * .1) / .2)))
            k.shape(P(u, (-.07, -.035), (.07, -.035), (.07, .035), (-.07, .035)), (196, 160, 108), u / 80, curve=False)
            k.pop()
    e = min(1, max(0, (s - .1) / 1.0))
    pts = [(x, -.84 + sag(x) * 1.3) for x in [-.82 + 1.64 * e * q / 10 for q in range(11)]]
    k.line(P(u, *pts), u / 60, WOOD)


def o_knot(k, u, s, th):
    """A tangled rope; do=untie pulls it straight (a problem solved)."""
    e = ease((s - .3) / .6) if th.get("do") == "untie" else 0
    a = [(-1.2, -.5), (-.7, -.45), (-.3, -.72), (.12, -.86), (.36, -.6), (.08, -.32), (-.26, -.3), (-.34, -.62), (0, -.8), (.3, -.36), (.02, -.12), (-.2, -.4), (.14, -.6), (.6, -.52), (1.2, -.48)]
    b = [(-1.2 + 2.4 * i / (len(a) - 1), -.5 + .03 * math.sin(i)) for i in range(len(a))]
    m = .02 * math.sin(s * 5)
    pts = P(u, *[(lerp(p[0], q[0], e), lerp(p[1] + m * (i % 3 - 1), q[1], e)) for i, (p, q) in enumerate(zip(a, b))])
    for w, c in ((u / 7.5, INK), (u / 11, (206, 170, 118))):
        k.line(pts, w, c, taper=.05, wob=1)
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        k.line([(x - u * .02, y - u * .03), (x + u * .02, y + u * .03)], u / 110, (140, 104, 70))


def _pawn(k, u, col, tall=1.0, crown=False):
    k.shape(P(u, (-.12, 0), (-.05, -.2 * tall), (.05, -.2 * tall), (.12, 0)), col, u / 75, curve=False)
    if crown:
        k.shape(P(u, (-.07, -.2 * tall), (-.09, -.36 * tall), (-.03, -.29 * tall), (0, -.38 * tall), (.03, -.29 * tall), (.09, -.36 * tall), (.07, -.2 * tall)), col, u / 85, curve=False)
    else:
        k.blob(0, -.25 * tall * u, .065 * u, col=col, w=u / 80)


def o_chess(k, u, s, th):
    """A board seen from the side, one piece moving in: strategy, position."""
    n = 6
    def at(c, r):  # noqa: E306
        v = r / n
        return ((c / n - .5) * lerp(1.5, 2.3, v), -.62 + .66 * v)
    k.shape(P(u, *[at(*q) for q in ((-.25, -.25), (n + .25, -.25), (n + .25, n + .25), (-.25, n + .25))]), WOOD, u / 50, curve=False)
    for r in range(n):
        for c in range(n):
            k.fill(P(u, at(c, r), at(c + 1, r), at(c + 1, r + 1), at(c, r + 1)), (238, 226, 196) if (r + c) % 2 else (176, 138, 100), False, (0, 0))
    mine, theirs = CREAM, th.get("col") or (156, 62, 52)
    e = ease((s - .6) / .6)
    for c, r, col, big in sorted(((1, 0, theirs, 0), (2, 0, theirs, 0), (3, 0, theirs, 1), (4, 0, theirs, 0), (2, 1, theirs, 0), (0, 4, mine, 0), (1, 5, mine, 0), (3, 5, mine, 1), (4, 5, mine, 0), (lerp(5, 4.6, e), lerp(4.6, .8, e), mine, 0)), key=lambda z: z[1]):
        x, y = at(c + .5, r + .6)
        k.push(x * u, y * u)
        _pawn(k, u * lerp(.95, 1.35, r / n), col, 1.35 if big else 1, bool(big))
        k.pop()
    if s > .5:
        pts = [at(5.6, 4.6), at(5.9, 2.8), at(5.3, 1.4)]
        k.line(P(u, *pts)[:3], u / 45, RED)


def o_sapling(k, u, s, th):
    """A seed growing into a tree: something small becoming great."""
    e = ease((s + .3) / 2.0)
    h = .2 + .42 * e
    k.line(P(u, (0, .02), (.02 * math.sin(s), -h * .6), (0, -h)), u / (30 - 14 * e), WOOD, taper=.25)
    if e > .15:
        for q, (x, y, r) in enumerate(((0, -.2, .24), (-.24, -.06, .19), (.25, -.08, .2), (-.12, -.32, .17), (.14, -.34, .18))):
            g = max(0, min(1, e * 1.6 - .2 - q * .08))
            if g > 0:
                k.blob(x * g * u + math.sin(s * 1.5 + q) * 3, (-h + y * g) * u, r * g * u, col=((140, 164, 112), (154, 176, 124), (128, 152, 104))[q % 3], w=u / 65, lump=.05, seed=q)
    k.blob(0, .02 * u, .26 * u, .07 * u, (176, 140, 100), u / 80)


def o_ripples(k, u, s, th):
    """A stone dropped into still water: the effect spreads."""
    k.blob(0, -.12 * u, 1.25 * u, .34 * u, WATER, u / 45)
    if s < .35:
        k.blob(0, (-.2 - (1 - (s / .35) ** 2) * 1.6) * u, .09 * u, .075 * u, STONE, u / 70)
    else:
        for q in range(4):
            v = (s - .35 - q * .42) / 1.7
            if 0 < v < 1:
                k.blob(0, -.12 * u, 1.15 * v * u, .3 * v * u, None, u / 45 * (1 - v) + 1.5, (242, 247, 247))
        if s < .75:
            burst(k, 0, -.14 * u, .08 * u, .32 * u, 9, u / 45, (232, 240, 242))


def o_timeline(k, u, s, th):
    """A line through the years; a marker runs along it and stops. text = the date."""
    e = ease(s / .5)
    k.line(P(u, (-1.55, -.25), (-1.55 + 3.1 * e, -.25)), u / 30)
    for i in range(9):
        x = -1.4 + i * .35
        if x < -1.55 + 3.1 * e:
            k.line(P(u, (x, -.33 if i % 4 else -.4), (x, -.17 if i % 4 else -.1)), u / 60)
    to = float(th.get("left") or 0) if isinstance(th.get("left"), (int, float)) else 0
    x = lerp(-1.4, .35 + to * .1, ease((s - .35) / .8))
    if s > .35:
        k.push(x * u, -.27 * u, 0, max(.01, back((s - .35) / .25)))
        k.shape(P(u, (0, 0), (-.13, -.22), (-.13, -.34), (0, -.44), (.13, -.34), (.13, -.22)), RED, u / 60)
        k.blob(0, -.3 * u, .05 * u, col=CREAM, w=0, off=(0, 0))
        k.pop()
    th["_x"], th["_y"] = .35 + to * .1, -.98


def o_chest(k, u, s, th):
    """An open chest of coins: wealth, resources."""
    k.shape(P(u, (-.62, -.42), (-.7, -.86), (.7, -.86), (.62, -.42)), (124, 82, 56), u / 45, curve=False)
    for i in range(13):
        x = -.52 + (i * .37) % 1.06
        k.blob(x * u, (-.44 - .1 * abs(_N[i]) - .1 * (1 - abs(x) * 1.6)) * u, .085 * u, .07 * u, OCHRE if i % 3 else (240, 206, 130), u / 85)
    k.shape(P(u, (-.66, 0), (-.66, -.44), (.66, -.44), (.66, 0)), WOOD, u / 45, curve=False)
    for x in (-.4, .4):
        k.line(P(u, (x, 0), (x, -.44)), u / 26, (206, 168, 88))
    k.shape(P(u, (-.08, -.2), (-.08, -.36), (.08, -.36), (.08, -.2)), (206, 168, 88), u / 75, curve=False)
    for i in range(3):
        v = (s * .7 + i * .33) % 1
        if v < .4:
            burst(k, (-.35 + i * .33) * u, (-.62 - .06 * (i % 2)) * u, 3, .1 * u * math.sin(v / .4 * math.pi), 4, u / 90, (250, 240, 200))


def o_door(k, u, s, th):
    """A door that opens onto light: a chance, a beginning."""
    e = ease((s - .45) / .7)
    k.shape(P(u, (-.4, 0), (-.4, -1.02), (.4, -1.02), (.4, 0)), (206, 178, 138), u / 40, curve=False)
    k.fill(P(u, (-.31, 0), (-.31, -.93), (.31, -.93), (.31, 0)), (252, 240, 200), False, (0, 0))
    if e > .05:
        k.fill(P(u, (-.31, 0), (.31, 0), (.31 + .5 * e, .3 * e), (-.31 - .5 * e, .3 * e)), (250, 236, 192), False, (0, 0))
    w = lerp(.62, .12, e)
    k.shape(P(u, (-.31, 0), (-.31, -.93), (-.31 + w, -.93 + .07 * e), (-.31 + w, .07 * e)), (138, 96, 66), u / 50, curve=False)
    k.blob((-.31 + w * .82) * u, -.44 * u, .035 * u, col=OCHRE, w=u / 100)


def o_spotlight(k, u, s, th):
    """A beam from above onto the ground: look at this one. In daylight everything around it goes dim instead."""
    e = min(1, s / .25)
    dx = -1.5 * (1 - out(s / .6)) + .02 * math.sin(s * 1.7)  # it swings in and finds its place
    beam = P(u, (-.12, -1.7), (.12, -1.7), (.62 * e + dx, 0), (-.62 * e + dx, 0))
    if k.im[::40, ::40].mean() > 120:
        m = np.full((k.h, k.w), 255, np.uint8)
        for pts in (beam, [(math.cos(q * .4) * .62 * u * e + dx * u, math.sin(q * .4) * .13 * u * e) for q in range(16)]):
            cv2.fillPoly(m, [np.round(np.clip(k._to(pts), -4000, 6000) * 8).astype(np.int32)], 0, cv2.LINE_AA, 3)
        k.mask_shade(m, lerp(1, .55, e))
        return
    lay = k.im.copy()
    k.fill(beam, (250, 238, 200), False, (0, 0), 0, solid=True)
    k.blob(dx * u, 0, .62 * u * e, .13 * u * e, (250, 238, 200), 0, off=(0, 0))
    k.im = cv2.addWeighted(k.im, .55, lay, .45, 0)


def o_helmet(k, u, s, th):
    """A soldier's helmet set down: his work, without showing him."""
    k.shape(P(u, (-.5, -.02), (-.44, -.42), (-.2, -.72), (0, -1.0), (.2, -.72), (.44, -.42), (.5, -.02)), IRON, u / 38)
    k.shape(P(u, (-.56, 0), (-.54, -.15), (.54, -.15), (.56, 0)), (150, 156, 160), u / 45, curve=False)
    k.line(P(u, (-.16, -.3), (-.05, -.74)), u / 55, (214, 220, 222))
    for i in range(5):
        k.blob((-.42 + i * .21) * u, -.075 * u, .02 * u, col=INK, w=0, off=(0, 0))


def o_quill(k, u, s, th):
    """A feather pen writing a line: someone recorded this."""
    e = min(1, s / 1.4)
    n = 26
    pts = P(u, *[(-.95 + 1.5 * i / n, -.12 + .035 * math.sin(i * 1.7) + .02 * math.sin(i * .9)) for i in range(int(n * e) + 2)])
    k.line(pts, u / 55, taper=.1)
    x, y = pts[-1]
    k.push(x, y, .5 + .05 * math.sin(s * 14) * (e < 1))
    k.shape(P(u, (0, 0), (-.02, -.3), (-.13, -.55), (-.1, -.95), (.03, -1.15), (.12, -.9), (.1, -.5), (.03, -.3)), CREAM, u / 60)
    k.line(P(u, (0, .0), (.0, -.5), (.02, -1.08)), u / 70)
    k.pop()


def o_cross(k, u, s, th):
    """A big red X over whatever stands there: no, not this."""
    w = u / 11
    a = min(1, s / .14)
    k.line(P(u, (-.42, -.92), (lerp(-.42, .42, a), lerp(-.92, -.08, a))), w, RED, taper=.2, wob=3)
    if s > .16:
        b = min(1, (s - .16) / .14)
        k.line(P(u, (.42, -.92), (lerp(.42, -.42, b), lerp(-.92, -.08, b))), w, RED, taper=.2, wob=3)


def o_ring(k, u, s, th):
    """A red circle drawn round something: this one."""
    e = min(1, s / .4)
    pts = P(u, *[(.6 * math.cos(a) * (1 + .03 * math.sin(a * 3)), -.5 + .55 * math.sin(a)) for a in [-1.8 + 6.7 * e * i / 20 for i in range(21)]])
    k.line(pts, u / 24, RED, taper=.25, wob=2.5)


def o_magnifier(k, u, s, th):
    """A magnifying glass searching: look closely, be careful."""
    k.push(.1 * math.sin(s * 1.6) * u, -.62 * u + .05 * math.cos(s * 2.1) * u, .12 * math.sin(s * 1.1))
    k.line(P(u, (.23, .24), (.52, .56)), u / 9)
    k.line(P(u, (.23, .24), (.52, .56)), u / 15, WOOD)
    k.blob(0, 0, .34 * u, col=(226, 238, 240), w=u / 22)
    k.line(P(u, (-.18, -.06), (-.1, -.2), (.03, -.24)), u / 45, (250, 252, 252))
    k.pop()


def o_heart(k, u, s, th):
    """A heart, beating softly."""
    b = 1 + .05 * max(0, math.sin(s * 5)) ** 3
    k.push(0, -.45 * u, 0, b)
    k.shape(P(u, (0, .42), (-.42, .02), (-.44, -.26), (-.2, -.4), (0, -.2), (.2, -.4), (.44, -.26), (.42, .02)), (196, 84, 72), u / 45)
    k.pop()


def o_bolt(k, u, s, th):
    """Lightning: something sudden."""
    on = s < .12 or .2 < s < .3 or s > .4
    k.shape(P(u, (.1, -1.0), (-.3, -.42), (-.03, -.44), (-.16, 0), (.32, -.6), (.04, -.58), (.26, -1.0)), (240, 200, 104) if on else CREAM, u / 45, curve=False)


def o_lights(k, u, s, th):
    """Small lights coming on one after another across the picture: something good spreading."""
    n = int(th.get("n") or 7)
    for i in range(n):
        v = s - .1 - i * .28
        if v <= 0:
            continue
        x, y = (-1.5 + 3.0 * ((i * .382 + .13) % 1)) * u, (-.12 - .95 * ((i * .618 + .3) % 1)) * u
        r = .17 * back(v / .35) * u
        k.blob(x, y, r * 1.5, col=(250, 238, 200), w=0, off=(0, 0))
        k.blob(x, y, r * .8, col=(252, 226, 150), w=u / 90, line=(214, 160, 80), off=(0, 0))
        for q in range(6):
            a = q * math.pi / 3 + s * .3
            k.line([(x + math.cos(a) * r * 1.7, y + math.sin(a) * r * 1.7), (x + math.cos(a) * r * 2.2, y + math.sin(a) * r * 2.2)], u / 60, (222, 164, 70))


def o_ridge(k, u, s, th):
    """A long rocky mountain, worn and uneven."""
    top = [(-1.75, .03), (-1.52, -.2), (-1.3, -.3), (-1.12, -.52), (-.9, -.56), (-.74, -.74), (-.5, -.7), (-.34, -.9), (-.1, -.97), (.08, -.84), (.3, -.88), (.46, -.68), (.72, -.64), (.9, -.42), (1.18, -.36), (1.4, -.16), (1.75, .03)]
    k.shape(P(u, *top), (198, 164, 128), u / 45)
    for x, y, d in ((-.98, -.44, .24), (-.52, -.56, .34), (-.16, -.78, .4), (.2, -.66, .32), (.56, -.5, .26), (.98, -.3, .16), (-1.3, -.18, .1)):
        k.line(P(u, (x, y), (x - .06, y + d * .5), (x + .03, y + d)), u / 75, (138, 108, 82))
    for x, y in ((-.7, -.2), (.05, -.3), (.42, -.18), (-1.05, -.08), (.8, -.1)):
        k.line(P(u, (x, y), (x + .09, y - .05), (x + .18, y + .01)), u / 90, (138, 108, 82))


def o_oil_lamp(k, u, s, th):
    """A clay lamp with a small flame; out=seconds until it goes out (a death)."""
    out_ = float(th.get("out") or 0)
    dead = out_ and s > out_
    k.shape(P(u, (-.42, -.1), (-.46, -.28), (-.2, -.4), (.22, -.38), (.52, -.44), (.62, -.36), (.4, -.12), (.1, 0), (-.24, 0)), (190, 122, 84), u / 42)
    k.line(P(u, (-.44, -.26), (-.64, -.3), (-.62, -.12), (-.42, -.12)), u / 26, (170, 104, 72))
    k.blob(-.02 * u, -.36 * u, .13 * u, .04 * u, (120, 76, 54), u / 80)
    if not dead:
        f = 1 + .12 * math.sin(s * 11)
        k.blob(.58 * u, -.6 * u, .26 * u, col=(250, 236, 196), w=0, off=(0, 0))
        k.shape(P(u, (.52, -.44), (.5, -.56), (.58, -.42 - .36 * f), (.66, -.56), (.63, -.43)), OCHRE, u / 60)
    else:
        v = s - out_
        k.line([(.58 * u + math.sin(v * 3 + q * .9) * u * .05 * q * .4, (-.48 - q * .09 * min(1, v)) * u) for q in range(7)], u / 55, (150, 144, 140))


OBJECTS = {
    "horse": (o_horse, "a horse without a rider"), "helmet": (o_helmet, "a soldier's helmet set down (his work, without showing him)"),
    "dominoes": (o_dominoes, "dominoes falling (one thing causes the next)"), "puzzle": (o_puzzle, "a jigsaw, last piece dropping in; missing=true keeps it out"),
    "stairs": (o_stairs, "steps climbing to a flag (rising)"), "wave": (o_wave, "a huge wave from the left (overwhelmed)"), "bridge": (o_bridge, "a bridge being laid between two cliffs (joining, changing sides)"),
    "knot": (o_knot, "a tangled rope; do=untie pulls it straight"), "chess": (o_chess, "a chess board, a piece moving in (strategy)"), "sapling": (o_sapling, "a seed growing into a tree"),
    "ripples": (o_ripples, "a stone dropped in water (an effect spreading)"), "timeline": (o_timeline, "a line through the years with a marker; text=the date"),
    "chest": (o_chest, "an open chest of coins (wealth)"), "door": (o_door, "a door opening onto light (a chance, a beginning)"), "spotlight": (o_spotlight, "a beam of light from above; put the thing it lights after it"),
    "quill": (o_quill, "a feather pen writing (it was recorded)"), "magnifier": (o_magnifier, "a magnifying glass (look closely, be careful)"), "heart": (o_heart, "a heart beating softly"),
    "bolt": (o_bolt, "lightning (something sudden)"), "lights": (o_lights, "n small lights coming on one by one (something good spreading)"), "lamp": (o_oil_lamp, "a clay oil lamp; out=seconds until it goes out (a death)"),
    "mountain": (o_ridge, "a long rocky mountain"),
    "cross": (o_cross, "a big red X drawn over what stands there (no, not this)"), "ring": (o_ring, "a red circle drawn round something (this one)"),
}
