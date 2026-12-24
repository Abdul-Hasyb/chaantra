"""The Khalid hook, directed beat by beat on the doodle engine (see the storyboard in each scene).
Every scene takes the video time t, and the spoken-word times are what the action lands on."""
from __future__ import annotations

from .doodle import *  # noqa: F401,F403
from .doodle import _N
from .puppet import Narrator, key

ARMY = [0, 6, 11, 4, 9, 2, 13]


class Hook:
    def __init__(self, fonts, narrator: dict):
        self.fonts, self.n = fonts, narrator
        self.sfx = []
        self._tear = None

    # ------------------------------------------------------------------ your stickman, squashed and stretched
    def me(self, ink, pose, x, y, h, rot=0.0, sq=1.0, f=1, up=0.0):
        im = self.n[pose]
        s = h / im.shape[0]
        ink.sprite(im, x, y - up, s, rot, f / math.sqrt(sq), sq, anchor=(0.5, 1.0))

    # 0.0 "Imagine going into battle" -> 1.6 "and having a reputation so crazy that"
    def march(self, t):
        halt = 1.95
        walk = min(t, halt)
        ink = Ink(t)
        cx = 300 + walk * 330
        push = ease((t - 2.5) / 0.9)
        ink.cam(cx + 660 - 0, lerp(560, 600, push), lerp(1.0, 1.16, push))
        ink.push(cx * 0.75)
        dunes(ink, 560, 34, 5, (228, 216, 188), w=4)
        ink.pop()
        ink.push(cx * 0.45)
        dunes(ink, 640, 40, 2, SAND, w=5)
        palm(ink, 900, 690, 330, .12)
        palm(ink, 2050, 700, 260, -.1)
        ink.pop()
        dunes(ink, 760, 14, 1, SAND2, x0=-200, x1=3600, ripples=16)
        # the shadow of someone much bigger slides in from the right
        su = out((t - 1.75) / 1.35)
        for i, who in enumerate(ARMY):
            # each one bumps into the one in front, a moment later
            bump = halt + (6 - i) * 0.0 + (len(ARMY) - 1 - i) * 0.075
            moving = t < bump
            wt = min(t, bump)
            x = 330 + i * 185 + wt * 330 - (0 if moving else (len(ARMY) - 1 - i) * 24)
            c = cast_member(who)
            h = [430, 330, 390, 300, 440, 350, 300][i]
            ph = wt * (13 + i % 3 * 2) + i * 1.7
            hit = max(0.0, 1 - (t - bump) / 0.32) if t >= bump else 0.0
            a = math.sin(ph) * 0.6 if moving else 0.0
            look = ease((t - 2.45 - (6 - i) * 0.05) / 0.25)  # they look up, one after another
            quake = math.sin(t * 60 + i) * 3 * look
            kw = dict(hold=["spear", "shield", "spear", "flag", "shield", "spear", "spear"][i])
            if i == 6:  # the leader: tiny, with a helmet for someone else
                c = dict(c, hat="pot", head=(1.0, 1.1), hr=0.15, robe=(214, 142, 96))
                kw.update(spear=1.75, hatdy=abs(math.sin(ph)) * 16 if moving else 70 * math.sin(min(1, max(0, (t - 2.5) / 0.45)) * math.pi))
            c["flag"] = RED
            guy(ink, x + quake, 905 + (i % 2) * 34, h, c, up=abs(math.sin(ph)) * (16 if moving else 0), ll=a, rl=-a, knee=0.5,
                lean=(0.07 * math.sin(ph) + 0.06 if moving else 0.34 * hit - 0.12 * look), sq=1 - 0.22 * hit - 0.07 * look,
                tilt=-0.38 * look, la=(0.7 + a * .3, 0.7), ra=(-0.5 - a * .3, -0.4), sway=math.sin(ph), **kw)
            if hit > 0.5:
                burst(ink, x + 70, 905 - h * 0.6, 26, 62, 8, 5)
        if t > 1.7:
            m = rider_mask(t, *self._pt(ink, lerp(cx + 2700, cx + 700, su), 1040), 470 * ink.z, -0.16, 0.86)
            ink.pop()
            ink.mask_shade(m, 0.5)
        return ink.im

    @staticmethod
    def _pt(ink, x, y):
        return [float(v) for v in ink._to([(x, y)])[0]]

    # 3.45 "people start questioning their life choices" - the spear quietly becomes a fishing rod
    def regret(self, t):
        ink = Ink(t, (226, 220, 204))
        sh = math.sin(t * 55) * 4
        z = 1 + 0.05 * (t - 3.45)
        ink.cam(960, 540, z)
        ink.hatch(80, 60, 1880, 60, 26, -150, 900, (212, 204, 186), 9)
        dunes(ink, 985, 10, 3, SAND2, w=6)
        who = dict(cast_member(4), hat="cone", head=(1.1, 1.3), hr=0.15, bw=0.2, leg=0.2)
        k = 0 if t < 4.05 else 1 if t < 4.68 else 2
        t0 = [3.5, 4.05, 4.68][k]
        u = back((t - t0) / 0.24)
        swap = math.sin(min(1, max(0, (t - 4.68) / 0.2)) * math.pi)
        def him():
            guy(ink, 430 + sh, 1040, 800, who, lean=-0.05, tilt=[0.1, 0.24, 0.32][k] * u, sq=1 - 0.05 * math.sin(min(1, (t - t0) / .2) * math.pi),
                hold="rod" if k == 2 else "spear", la=(0.9 + swap * .5, 1.0), ra=(-0.5, -2.2), hatdy=swap * 50)
        if k < 2:
            him()
        for j in range(3):  # sweat
            v = (t * 1.5 + j * 0.37) % 1
            ink.shape([(600 + j * 26, 330 + v * 190), (612 + j * 26, 362 + v * 190), (588 + j * 26, 362 + v * 190)], (150, 190, 214), 4)
        # the thought: what else he could have been
        ink.blob(690, 420, 20 * u, 17 * u, CREAM, 5)
        ink.blob(760, 372, 34 * u, 28 * u, CREAM, 6)
        ink.push(1340, 420, 0, u)
        a = np.linspace(0, 2 * np.pi, 11, endpoint=False)
        P = []
        for q in a:
            for b in (-0.2, 0.0, 0.2):
                r = 1.0 + 0.09 * math.cos(b * 7)
                P.append((math.cos(q + b) * 520 * r, math.sin(q + b) * 330 * r))
        ink.shape(P, CREAM, 8)
        if k == 0:  # a baker, with bread
            for j in range(3):
                y = 120 - j * 74
                ink.shape([(60, y), (90, y - 62), (200, y - 74), (320, y - 60), (345, y), (200, y + 10)], (218, 160, 92), 6)
                for g in (120, 190, 260):
                    ink.line([(g, y - 58), (g + 24, y - 26)], 5)
                ink.line([(140 + j * 60, y - 95), (152 + j * 60, y - 125), (138 + j * 60, y - 150)], 4)
            guy(ink, -170, 240, 430, dict(who, hat="wrap", robe=CREAM), la=(2.0, 0.5), ra=(-2.0, -0.5), up=abs(math.sin(t * 9)) * 16)
        elif k == 1:  # a shepherd: sheep that stand still and nothing that fights back
            for j, (sx, sy) in enumerate(((90, 150), (270, 60), (250, 215))):
                b = abs(math.sin(t * 8 + j)) * 9
                for lx in (-40, 40):
                    ink.line([(sx + lx, sy + 20), (sx + lx, sy + 62)], 7)
                ink.shape([(sx + math.cos(q) * 82 * (1 + .12 * (i % 2)), sy - 10 - b + math.sin(q) * 54 * (1 + .12 * (i % 2)))
                           for i, q in enumerate(np.linspace(0, 6.28, 14, endpoint=False))], (252, 250, 244), 6)
                ink.blob(sx - 86, sy - 24 - b, 25, 33, (92, 84, 78), 5)
            guy(ink, -210, 240, 420, dict(who, hat="tail", robe=(170, 188, 150)), la=(0.9, 0.9), hold="spear", spear=0.7)
        else:  # fishing, in the shade, forever
            ink.push(0, 0)
            palm(ink, -390, 200, 380, .1)
            ink.fill([(-40, 175), (150, 140), (420, 165), (400, 235), (120, 262), (-30, 228)], (156, 188, 200))
            for j in range(3):
                yy = 180 + j * 24
                ink.line([(60 + j * 50, yy), (120 + j * 50, yy - 9), (180 + j * 50, yy)], 4)
            ink.push(-190, 215, -0.2)
            guy(ink, 0, 0, 360, dict(who, hat="wrap", robe=(196, 176, 140)), la=(1.5, 0.3), ra=(-0.5, -2.2), hold="rod", rl=-.1, ll=.5)
            ink.pop()
            ink.pop()
        ink.pop()
        if k == 2:
            him()
        ink.pop()
        return ink.im

    # 5.3 "just by hearing your name" - the name itself is a wall of wind
    def blast(self, t):
        ink = Ink(t)
        hit = 6.02
        u = max(0.0, t - hit)
        shake = 9 * math.exp(-u * 5) if u else 0
        ink.cam(960 + math.sin(t * 90) * shake, 540 + math.cos(t * 77) * shake, 1.0)
        dunes(ink, 640, 40, 2, SAND, w=5)
        dunes(ink, 770, 16, 1, SAND2, ripples=10)
        for i in range(7):
            c = cast_member(ARMY[i])
            if i == 6:
                c = dict(c, hat="bare", head=(1.0, 1.1), hr=0.15, robe=(214, 142, 96))
            c["flag"] = RED
            x0, h = 210 + i * 170, [430, 330, 390, 300, 440, 350, 300][i]
            v = max(0.0, u - (6 - i) * 0.035)
            if v <= 0:  # they lean in: what was that?
                g = ease((t - 5.4) / 0.3)
                guy(ink, x0, 930 + (i % 2) * 30, h, c, lean=0.2 * g, tilt=0.15 * g, la=(0.6, 0.5), ra=(-0.7, -2.3 * g),
                    hold=["spear", "shield", "spear", "flag", "shield", "spear", "spear"][i], sq=1 - 0.03 * g)
            else:  # gone
                spin = -v * (9 + i % 3 * 3)
                ink.push(x0 - v * 2500 - v * v * 900, 930 - h * 0.5 - v * (900 + 220 * (i % 3)) + v * v * 900, spin, 1 + 0.35 * min(v, .2) * 5, 1)
                guy(ink, 0, h * 0.5, h, c, la=(2.2, .4), ra=(-2.2, -.4), ll=.9, rl=-.9, nohat=True)
                ink.pop()
            if v > 0:
                puff(ink, x0, 930, 80, v / 0.6, i)
        # the leader's helmet stays behind, spinning, then drops
        hx = 210 + 6 * 170
        if u > 0:
            yh = 640 - 330 * u + 1500 * u * u
            land = 0.62
            y = yh if u < land else 880 - abs(math.sin((u - land) * 14)) * 40 * math.exp(-(u - land) * 6)
            ink.push(hx, min(y, 880) + 20, math.sin(u * 16) * 0.8 * max(0.12, 1 - u * 1.1))
            hat(ink, "pot", 48, 1.0, 1.1)
            ink.pop()
        else:
            ink.push(hx, 930 - 292)
            hat(ink, "pot", 48, 1.0, 1.1)
            ink.pop()
        # the sound: big hand-drawn rings, with the name still a secret
        for k in range(4):
            r = (t - 5.62 - k * 0.12) * 3300
            if 60 < r < 3200:
                q = np.linspace(math.pi * 0.72, math.pi * 1.28, 16)
                ink.line(np.stack([2060 + np.cos(q) * r, 560 + np.sin(q) * r * 0.9], 1), 26 - k * 3, INK if k % 2 == 0 else RED, wob=9)
        if 5.6 < t < 6.5:
            nx = 1960 - out((t - 5.6) / 0.42) * 760
            g = back((t - 5.6) / 0.3)
            ink.push(nx, 330, -0.09 + math.sin(t * 60) * 0.02, max(g, 0.01))
            for r in range(3):  # scribbled out: we are not saying it yet
                ink.line([(lerp(-330, 300, q / 13), -62 + 124 * (q % 2) + _N[q + r * 20] * 14) for q in range(14)], 30, INK, wob=5)
            ink.pop()
            ink.sprite(words("!!", 260, self.fonts, RED, "Fredoka-Bold.ttf"), nx + 420, 300, g, .12)
        ink.pop()
        return ink.im

    # 6.86 "Sounds like a video game character, right?"
    def game(self, t):
        ink = Ink(t, (52, 48, 70))
        ink.boil = int(t * 5)
        for i in range(9):
            ink.line([(i * 240, 0), (i * 240, H)], 5, (66, 62, 88), wob=0)
        ink.sprite(words("CHOOSE YOUR FIGHTER", 104, self.fonts, (250, 222, 120), "Fredoka-Bold.ttf"), 960, 116, 1)
        order = [0, 1, 5, 6, 7]
        steps = [7.0, 7.18, 7.36, 7.54, 7.74]
        cur = order[max(0, sum(t >= x for x in steps) - 1)]
        chosen = t >= 7.98
        for i in range(8):
            cx, cy = 420 + (i % 4) * 360, 400 + (i // 4) * 380
            on = i == cur
            secret = i == 7
            c = (246, 206, 92) if (on and (int(t * 14) % 2 or not chosen)) else (112, 106, 146)
            ink.fill([(cx - 150, cy - 165), (cx + 150, cy - 165), (cx + 150, cy + 165), (cx - 150, cy + 165)],
                     (30, 26, 38) if secret else (150, 184, 196), False, (0, 0), 0)
            if secret:
                g = 1 + 0.1 * math.sin(t * 12)
                ink.sprite(words("?", 260, self.fonts, (246, 206, 92) if chosen else (150, 144, 180), "Fredoka-Bold.ttf"), cx, cy, g)
            else:  # once the last slot is picked, every other fighter leaves
                v = max(0.0, t - 8.12 - (i % 4) * 0.07 - (i // 4) * 0.05)
                run = v > 0
                q = math.sin(t * 34 + i) * 0.9 if run else 0.0
                px = cx + (-1 if i % 4 < 2 else 1) * v * 900
                if abs(px - cx) < 105:
                    guy(ink, px + (math.sin(t * 50) * 3 if chosen else 0), cy + 160, 270, cast_member(ARMY[i]), ll=q, rl=-q,
                        f=-1 if (i % 4 < 2 and run) else 1, hold="" if run else ["spear", "shield"][i % 2], la=(.6, .6) if not chosen else (2.3, .4),
                        ra=(-.4, -.3) if not chosen else (-2.3, -.4))
            ink.line([(cx - 150, cy - 165), (cx + 150, cy - 165), (cx + 150, cy + 165), (cx - 150, cy + 165)], 22 if on else 12, c, False, True, wob=0)
        if chosen and t < 8.12:
            ink.im = cv2.addWeighted(ink.im, 0.35, np.full_like(ink.im, 255), 0.65, 0)
        n = 6 if t > 7.05 else 14  # the picture breaks into pixels
        small = cv2.resize(ink.im, (W // n, H // n), interpolation=cv2.INTER_AREA)
        small = (small // 24) * 24 + 12
        im = cv2.resize(small, (W, H), interpolation=cv2.INTER_NEAREST)
        im[::6] = cv2.convertScaleAbs(im[::6], alpha=0.86)
        return im

    # 9.0 "Well, this guy was real." - the game was only paper
    def real(self, t):
        ink = Ink(t, (214, 190, 146))
        ink.cam(960, 540, 1.02 + 0.03 * (t - 9))
        for i in range(8):
            ink.fill([(-60, 140 * i), (1980, 140 * i - 20), (1980, 140 * i + 60), (-60, 140 * i + 80)], (206, 180, 134), False)
        # an old page pinned to the wall
        ink.push(1250, 520, 0.03)
        ink.fill([(-470, -400), (490, -410), (480, 420), (-480, 405)], (150, 124, 90), False, (16, 20))
        ink.shape([(-470, -400), (-100, -388), (490, -410), (478, 0), (492, 418), (100, 405), (-480, 412), (-466, 0)], (242, 230, 200), 7)
        for i in range(9):
            y = -320 + i * 26 if i < 3 else 170 + (i - 3) * 34
            ink.line([(-390, y), (-100, y + 4), (200, y - 3), (380 - 60 * (i % 3), y + 2)], 4, (150, 132, 108))
        ink.push(0, -60, -0.32)  # a straight early sword, as an ink study
        ink.shape([(-300, -20), (250, -17), (330, 0), (250, 19), (-300, 20)], (206, 208, 204), 6, curve=False)
        ink.line([(-290, 0), (230, 1)], 3)
        ink.shape([(-330, -62), (-296, -62), (-296, 62), (-330, 62)], (196, 156, 84), 6)
        ink.shape([(-430, -17), (-330, -17), (-330, 17), (-430, 17)], (132, 92, 62), 6)
        ink.blob(-448, 0, 27, 25, (196, 156, 84), 6)
        ink.pop()
        u = ease((t - 9.9) / 0.3)  # a red pen circles it on "real"
        if u > 0:
            q = np.linspace(-0.6, -0.6 + 6.9 * u, max(4, int(40 * u)))
            ink.line(np.stack([-20 + np.cos(q) * (430 + q * 6), -60 + np.sin(q) * (220 + q * 5)], 1), 15, RED, wob=5, taper=0.7)
        ink.pop()
        # already standing there when the paper comes apart; he points as the pen circles
        self.n.draw(ink, 330, 1030, 900, [(9.0, "idle"), (9.8, "point_right")], t)
        mark(ink, "!", 512, 118, 96, t, 10.0, RED, .2)
        ink.pop()
        # the torn halves of the game fall away
        v = max(0.0, t - 9.06)
        if v < 0.62:
            if self._tear is None:
                f = self.game(9.0)
                ys = np.linspace(0, H, 40)
                xs = 960 + _N[200:240] * 34 + 90 * np.sin(ys / 170)
                halves = []
                for left in (True, False):
                    m = np.zeros((H, W), np.uint8)
                    e = 0 if left else W
                    cv2.fillPoly(m, [np.vstack([[(e, 0)], np.stack([xs, ys], 1), [(e, H)]]).astype(np.int32)], 255, cv2.LINE_AA)
                    edge = cv2.dilate(m, np.ones((1, 25), np.uint8))
                    img = np.where(m[..., None] > 127, f, np.uint8(248))
                    halves.append(np.dstack([img, edge]))
                self._tear = halves
            k = Ink(t)
            k.im = ink.im
            crack = ease(v / 0.12)
            g = max(0.0, v - 0.1)
            for a, s in zip(self._tear, (-1, 1)):
                k.sprite(a, 960 + s * (crack * 18 + g * g * 5200), 540 + g * g * 1700, 1, s * g * 0.9)
            return k.im
        return ink.im

    # 11.0 "His name was Khalid ibn al-Walid" - no jokes here: quiet, still, wide
    def name(self, t):
        ink = Ink(t, (238, 202, 142))
        u = t - 10.95
        for i in range(5):
            ink.fill([(-50, 130 * i), (900, 130 * i - 24), (1970, 130 * i), (1970, 700), (-50, 700)],
                     (int(238 - i * 1), int(202 - i * 9), int(142 - i * 11)), off=(0, 0))
        ink.cam(960, 540 - 8 * u, 1.0 + 0.025 * u)
        ink.blob(1230, 560, 330, 325, (250, 226, 164), 0, off=(0, 0))
        ink.blob(1230, 560, 285, 280, (252, 240, 200), 6, (214, 150, 84), off=(0, 0))
        ink.push(-u * 14)
        dunes(ink, 700, 30, 4, (206, 146, 92), w=0.1)
        ink.pop()
        rise = out(u / 1.1)
        rider(ink, 1200, lerp(1080, 800, rise), 235, (44, 32, 34), wind=1.25)
        ink.push(-u * 40)
        xs = np.linspace(-300, 2500, 24)
        ys = 800 + 0.00012 * (xs - 1200) ** 2 + 6 * np.sin(xs / 90)
        ink.fill(np.vstack([np.stack([xs + u * 40, ys], 1), [(2500, 1500), (-300, 1500)]]), (72, 50, 46), curve=False, off=(0, 0))
        ink.pop()
        for i in range(16):  # blown sand
            x = (abs(_N[i]) * 900 - u * (500 + 160 * (i % 4))) % 2300 - 200
            y = 780 + (i * 37) % 180
            ink.line([(x, y), (x + 60, y - 5), (x + 130, y)], 3, (150, 104, 74))
        ink.pop()
        for txt, x, y, size, t0, dur, rtl in (("Khalid ibn al-Walid", 560, 250, 132, 11.8, 1.0, False), ("خالد بن الوليد", 560, 415, 120, 12.45, 0.8, True)):
            a = words(txt, size, self.fonts, (60, 38, 36), "AmiriArabic-Regular.ttf" if rtl else "PatrickHand-Regular.ttf", rtl=rtl)
            v = ease((t - t0) / dur)
            if v > 0:  # written, in the direction it is read
                b = a.copy()
                n = b.shape[1]
                g = np.arange(n, dtype=np.float32)[::-1] if rtl else np.arange(n, dtype=np.float32)
                b[..., 3] = (b[..., 3] * np.clip((v * (n + 80) - g) / 80, 0, 1)).astype(np.uint8)
                ink.sprite(b, x, y)
        return ink.im

    # 13.55 "...one of the most famous military commanders in Islamic history" - his battles, planted one by one
    PLANTS = [(14.4, "Mu'tah", "629", 0), (15.0, "Yamama", "632", 1), (15.65, "Walaja", "633", 2), (16.25, "Yarmouk", "636", 3)]

    def flags(self, t, freeze=None, solo=False):
        t = t if freeze is None else min(t, freeze)
        ink = Ink(t)
        pull = ease((t - 16.85) / 0.75)
        x = np.interp(t, [13.55, 14.4, 15.0, 15.65, 16.25, 16.8], [100, 520, 980, 1500, 2080, 2160])
        kick = sum(6 * math.exp(-(t - p[0]) * 11) for p in self.PLANTS if t >= p[0])
        ink.cam(lerp(x, 1500, pull), lerp(np.interp(t, [14.4, 16.4], [520, 390]), 250, pull) + math.sin(t * 80) * kick, lerp(np.interp(t, [14.4, 16.4], [1, .82]), 0.36, pull))
        ink.push(x * 0.5)
        dunes(ink, 690, 44, 6, (230, 218, 190), w=4, x0=-4000, x1=5000)
        ink.pop()
        dunes(ink, 800, 24, 2, SAND, x0=-3000, x1=6000, ripples=60)
        if pull > 0:  # and many more behind
            for i in range(46):
                fx = -1400 + i * 128 + _N[i] * 40
                fy = 640 - abs(_N[i + 50]) * 330
                v = back((t - 16.95 - abs(fx - 1500) / 9000) / 0.2)
                if v > 0:
                    ink.line([(fx, fy + 60), (fx, fy + 60 - 230 * v)], 9)
                    cloth(ink, fx, fy + 60 - 230 * v, 120, 70, [GREEN, OCHRE, CREAM, BLUE][i % 4], 7)
        for t0, name, yr, i in self.PLANTS:
            fx, big = 560 + i * 520, 1 + i * 0.17
            v = t - t0
            if v < -0.14:
                continue
            drop = max(0.0, -v) / 0.14
            top = 850 - 640 * big - drop * 900
            wob = math.sin(max(0, v) * 34) * 0.05 * math.exp(-max(0, v) * 6)
            ink.push(fx, 850, wob)
            ink.line([(0, 14 - drop * 900), (2, top - 850)], 15)
            cloth(ink, 4, top - 846, 400 * big, 235 * big, [GREEN, (200, 116, 78), BLUE, OCHRE][i], 8)
            ink.sprite(words(name, 104, self.fonts), 200 * big, top - 850 + 100 * big, big * 0.95, 0.02 * math.sin(t * 5))
            ink.sprite(words(yr, 76, self.fonts), 200 * big, top - 850 + 182 * big, big * 0.9)
            ink.pop()
            puff(ink, fx, 860, 120, v / 0.45, i)
        # the leader with the big helmet hurries after them with a very small flag
        run = x + 210 - 300 * ease((16.2 - t) / 2)
        q = math.sin(t * 26) * 0.9
        c = dict(cast_member(13), hat="pot", head=(1.0, 1.1), hr=0.15, robe=(214, 142, 96), flag=RED)
        jump = max([70 * math.sin(min(1, (t - p[0]) / .3) * math.pi) for p in self.PLANTS if t >= p[0]] + [0])
        guy(ink, run, 960, 250, c, ll=q, rl=-q, knee=.6, lean=.18, up=jump + abs(q) * 10, hold="flag", la=(1.6, .6), hatdy=jump * .5 + abs(q) * 12)
        ink.pop()
        if t > 17.5 and not solo:
            self.walk_on(ink, t)
        return ink.im

    # 18.5 "But here's where things get interesting." - he pulls the whole picture off like a cloth
    def walk_on(self, ink, t):
        """He comes up softly from below, whole, beside the flags; then he just stands and presents."""
        y = 1010 + 1000 * (1 - out((t - 17.75) / 0.75))
        self.n.draw(ink, 1690, y, 800, [(17.0, "idle"), (18.72, "point_left"), (19.66, "thinking")], t)
        if t < 19.66:
            mark(ink, "!", 1862, 190, 80, t, 18.76, RED, .2)
        else:  # his questions
            mark(ink, "?", 1500, 215, 84, t, 19.74, INK, -.22)
            mark(ink, "?", 1880, 190, 104, t, 19.9, RED, .2)
            mark(ink, "?", 1950, 330, 62, t, 20.06, INK, .34)

    def pull(self, t):
        ink = Ink(t, (226, 176, 120))
        for i in range(14):  # quiet rays
            a = i * 2 * math.pi / 14 + t * 0.05
            ink.fill([(1300, 520), (1300 + math.cos(a) * 1900, 520 + math.sin(a) * 1900), (1300 + math.cos(a + .22) * 1900, 520 + math.sin(a + .22) * 1900)],
                     (232, 186, 134), False, (0, 0))
        u = ease((t - 19.12) / 0.62)  # the picture leaves with the sweep of his arm
        if u < 1:
            f = self._hold("flags", lambda: self.flags(18.5, solo=True))
            ink.sprite(np.dstack([f, np.full((H, W), 255, np.uint8)]), 960 - u * 2050, 540 + 50 * math.sin(u * math.pi), 1, -.07 * u)
        lean_in = ease((t - 19.62) / 0.6)
        f = ink.im
        if lean_in > 0:
            z = 1 + .42 * lean_in
            M = np.float32([[z, 0, lerp(0, 960, lean_in) - lerp(0, 1470, lean_in) * z + 0], [0, z, lerp(0, 470, lean_in) - lerp(0, 430, lean_in) * z]])
            M[0, 2], M[1, 2] = (1 - z) * 1690 + lean_in * (960 - 1690), (1 - z) * 430 + lean_in * 60
            ink.push()
            ink.M = np.vstack([M, [0, 0, 1]]).astype(np.float32)
            ink.z = z
        self.walk_on(ink, t)
        return ink.im

    # 20.4 "Before becoming a Muslim, Khalid actually fought against the Muslims." - look for him; wrong side
    def search(self, t, freeze=None):
        t = t if freeze is None else min(t, freeze)
        ink = Ink(t)
        w = ease((t - 21.88) / 0.56)
        x = lerp(700 + (t - 20.4) * 60, 3750, w)
        hit = max(0.0, t - 22.42)
        wide = ease((t - 22.8) / 0.75)
        ink.cam(lerp(x, 2520, wide), lerp(560, 480, wide) + math.sin(t * 85) * 7 * math.exp(-hit * 7) * (hit > 0), lerp(1, 0.41, wide))
        mid = self._pt(ink, 2520, 0)[0]
        ink.push(x * 0.4)
        dunes(ink, 640, 46, 3, (230, 218, 190), w=4, x0=-3500, x1=6500)
        ink.pop()
        dunes(ink, 790, 18, 1, SAND, x0=-3500, x1=8000, ripples=70)
        turn = ease((t - 21.2) / 0.35)
        for px, ph in ((-60, 420), (330, 500), (1130, 470), (1500, 400)):  # Madinah: palms and mud-brick houses
            palm(ink, px, 800, ph, .06)
        for hx, hw in ((60, 210), (820, 190), (1240, 240)):
            house(ink, hx, 806, hw, 170)
        banner(ink, 690, 850, 70, 680, "MUSLIMS", (248, 246, 236), (52, 84, 56), self.fonts)
        for i in range(10):  # calm, in order; only the heads turn
            gx = -240 + i * 165 + (470 if i > 3 else 0)
            muslim(ink, i, gx, 940, 350 - (i % 2) * 24, tilt=(-0.13 if gx > 700 else 0.13) * (1 - 2 * turn), hold=["shield", "spear"][i % 2])
        # a dashed gap in the line, where you would expect him
        if t < 22.4:
            k = Ink(t, (0, 0, 0))
            rider(k, *self._pt(ink, 660, 940), 235 * ink.z, (255, 255, 255), lance=False)
            cs, _ = cv2.findContours(cv2.threshold(k.im[..., 0], 120, 255, 0)[1], cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            for c in cs:
                c = c[:, 0]
                for a in range(int(t * 8) % 2 * 9, len(c) - 20, 44):
                    cv2.polylines(ink.im, [c[a:a + 22]], False, RED, 8, cv2.LINE_AA)
            ink.sprite(words("?", 230, self.fonts, RED, "Fredoka-Bold.ttf"), 670, 640, back((t - 20.75) / 0.3), .12 * math.sin(t * 7))
        for tx, tw in ((4030, 420), (4420, 520), (4860, 440)):
            tent(ink, tx, 812, tw, 330)
        banner(ink, 4330, 850, 60, 640, "QURAYSH", (168, 44, 38), (250, 238, 214), self.fonts)
        for i in range(8):
            quraysh(ink, i, 4120 + i * 150, 930 + (i % 3) * 26, 380 - (i % 3) * 40, f=-1, hold=["spear", "shield", "spear"][i % 3], ra=(-.5, -.4))
        rider(ink, 3760, 900, 260, (44, 32, 34), wind=1.2, f=-1, pennant=RED)
        if wide > 0:  # the line between them
            for q in range(14):
                ink.line([(2520, 1500 - q * 150), (2526, 1500 - q * 150 - 90 * wide)], 16, RED)
        if 0 < hit < 0.35:
            burst(ink, 3760, 620, 470 + hit * 500, 700 + hit * 700, 16, 8, INK)
        ink.pop()
        tint(ink, mid, (196, 224, 180), (236, 150, 128), 0.36)
        if 0.05 < w < 0.95:  # whip
            k = int(190 * math.sin(w * math.pi)) | 1
            ink.im = cv2.blur(ink.im, (k, 1))
        return ink.im

    # 23.85 "Yes, you heard that right."
    def heard(self, t):
        ink = Ink(t, (232, 190, 112))
        for i in range(16):
            a = i * 2 * math.pi / 16 - t * 0.05
            ink.fill([(960, 470), (960 + math.cos(a) * 1500, 470 + math.sin(a) * 1500), (960 + math.cos(a + .19) * 1500, 470 + math.sin(a + .19) * 1500)],
                     (238, 202, 132), False, (0, 0))
        z = key(t, (23.9, 1.0), (25.4, 1.05))
        self.n.draw(ink, 960, 1150 + 40 * (z - 1) / .05, 1020 * z, [(23.0, "idle"), (24.24, "shocked")], t)
        mark(ink, "?", 640, 240, 128, t, 24.42, INK, -.2)
        mark(ink, "!", 1275, 235, 134, t, 24.54, RED, .2)
        return ink.im

    # 25.4 "At one point, he was on the opposite side of the battlefield." - the page splits in two
    def split(self, t):
        cr = ease((t - 26.35) / 0.3)
        gap = 185 * out((t - 26.72) / 0.8) + 1300 * ease((t - 28.02) / 0.42) ** 2
        ys = np.linspace(-60, H + 60, 16)
        xs = 960 + _N[300:316] * 48
        full = Ink(t)
        dunes(full, 560, 40, 3, (230, 218, 190), w=4)
        dunes(full, 690, 20, 1, SAND, ripples=14)
        for px, ph in ((60, 340), (720, 380)):
            palm(full, px, 720, ph, .08)
        house(full, 520, 724, 150, 120)
        banner(full, 400, 760, 90, 520, "MUSLIMS", (248, 246, 236), (52, 84, 56), self.fonts, 150)
        for i in range(6):
            muslim(full, i, 130 + i * 112, 870, 310 - (i % 2) * 20, hold=["shield", "spear"][i % 2], lean=-.05 * cr)
        for tx in (1450, 1790):
            tent(full, tx, 716, 330, 250)
        banner(full, 1600, 760, 80, 500, "QURAYSH", (168, 44, 38), (250, 238, 214), self.fonts, 150)
        for i in range(4):
            quraysh(full, i, 1510 + i * 120, 880 + (i % 2) * 40, 330 - i % 3 * 30, f=-1, hold=["spear", "shield", "spear"][i % 3])
        rider(full, 1290, 830, 205, (44, 32, 34), wind=1.1, f=-1, pennant=RED)
        tint(full, 960, (196, 224, 180), (236, 150, 128), 0.36)
        ink = Ink(t, (52, 42, 44))
        for q in range(11 if cr <= 0 else 0):  # the line, before it cracks
            full.line([(960, 1080 - q * 104), (962, 1080 - q * 104 - 60)], 9, RED)
        if gap < 2:
            ink.im = full.im
            if cr > 0:
                n = max(2, int(16 * cr))
                ink.line(np.stack([xs[:n], ys[:n]], 1), 20, curve=False)
        else:
            for s in (-1, 1):
                m = np.zeros((H, W), np.uint8)
                e = -10 if s < 0 else W + 10
                P = np.vstack([[(e, -60)], np.stack([xs, ys], 1), [(e, H + 60)]]).astype(np.int32)
                cv2.fillPoly(m, [P], 255, cv2.LINE_AA)
                ink.sprite(np.dstack([full.im, m]), 960 + s * gap, 540, 1, s * gap * 0.00008)
                ink.line(np.stack([xs + s * gap, ys], 1), 16, CREAM, curve=False)
                ink.line(np.stack([xs + s * (gap + 10), ys], 1), 7, INK, curve=False)
        # caught in the middle: the leader with the helmet, doing the splits
        if t > 26.3:
            g = min(gap, 170)
            fall = max(0.0, t - 27.62)
            y = 830 + fall * fall * 2600
            cx = 960 + math.sin(t * 40) * (4 if gap > 20 else 0)
            if y < 1500:
                r = (214, 142, 96)
                for s in (-1, 1):
                    ink.line([(cx, y - 120), (cx + s * g * .6, y - 100), (cx + s * (g + 25), y)], 13, CREAM if gap > 45 else INK)
                    ink.line([(cx, y - 215), (cx + s * 90, y - 250 + math.sin(t * 38 + s) * 34), (cx + s * 150, y - 300 + math.sin(t * 38) * 60 * s)], 11, CREAM if gap > 45 else INK)
                ink.shape([(cx - 38, y - 230), (cx + 38, y - 230), (cx + 62, y - 118), (cx, y - 100), (cx - 62, y - 118)], r, 7)
                ink.blob(cx, y - 268, 42, 46, CREAM, 7)
                ink.push(cx, y - 280 - fall * 420, math.sin(t * 12) * .12)
                hat(ink, "pot", 44, 1, 1.1)
                ink.pop()
        return ink.im

    # 28.45 "And he wasn't just some random soldier." - a red pen looks for him in the crowd
    def circle(self, t):
        ink = Ink(t)
        rv = ease((t - 30.2) / 0.5)
        shake = 5 * math.exp(-max(0, t - 30.28) * 4) * (t > 30.28)
        ink.cam(lerp(900, 960, rv), lerp(700, 430, rv) + math.sin(t * 70) * shake, lerp(1.25, 0.72, rv))
        ink.blob(960, 330, 560, 545, (240, 200, 128), 0, off=(0, 0))
        dunes(ink, 560, 40, 7, (226, 206, 164), x0=-900, x1=2900, w=5)
        rise = out((t - 30.15) / 0.5)
        if rise > 0:
            rider(ink, 940, lerp(2000, 640, rise), 440, (44, 32, 34), wind=1.3)
        dunes(ink, 720, 22, 2, SAND, x0=-900, x1=2900, ripples=20)
        tg = [(28.95, 5), (29.6, 9)]
        duck = ease((t - 30.35) / 0.2)
        spots = []
        for i in range(17):
            row = i % 2
            x, y, h = -260 + i * 155, 860 + row * 120, 330 - (i * 37) % 90
            spots.append((x, y, h))
        for row in (0, 1):
            for i in range(row, 17, 2):
                x, y, h = spots[i]
                c = cast_member(i + 60)
                me = next((a for a, k in tg if k == i), None)
                pt = ease((t - me) / 0.12) if me else 0.0  # "me?!"
                no = math.sin(t * 24) * 0.2 if me and t > me + .25 and t < me + .6 else 0
                turn = -1 if (i % 3 == 0) != (t > 30.3) else 1
                guy(ink, x, y, h, c, f=turn, la=(lerp(.5, 1.5, pt), lerp(.4, -2.3, pt)), ra=(lerp(-.4, -1.3, pt), lerp(-.3, -1.2, pt)),
                    hold="" if me else ["spear", "", "shield", ""][i % 4], tilt=no, up=36 * math.sin(pt * math.pi) + 6 * abs(math.sin(t * 7 + i * 2)) * (1 - duck),
                    sq=1 - .3 * duck, lean=-.1 * duck)
        fl = (t - 28.4) / 0.42
        c = dict(cast_member(13), hat="pot", head=(1.0, 1.1), hr=0.15, robe=(214, 142, 96))
        sq = 1 if fl < 1 else 1 - .45 * math.exp(-(fl - 1) * 4) * math.cos((fl - 1) * 9)
        guy(ink, 1385, lerp(-500, 1035, min(1, fl) ** 2), 240, c, la=(2.4, .3) if fl < 1 else (.5, .4), ra=(-2.4, -.3) if fl < 1 else (-.4, -.3), sq=sq,
            hatdy=90 * max(0, 1 - max(0, fl)) + (120 * math.sin(min(1, fl - 1) * math.pi) if fl > 1 else 0))
        if fl > 1:
            puff(ink, 1385, 1035, 90, (fl - 1) / 1.2, 5)
        for t0, k in tg:
            x, y, h = spots[k]
            u = ease((t - t0 + 0.12) / 0.24)
            if u <= 0 or t > 30.5:
                continue
            q = np.linspace(-1.2, -1.2 + 6.8 * u, max(4, int(36 * u)))
            ink.line(np.stack([x + np.cos(q) * (130 + q * 3), y - h * .55 + np.sin(q) * (h * .64 + q * 3)], 1), 13, RED, wob=4, taper=.6)
            v = t - t0 - 0.28
            if v > 0:
                for a, b in (((-1, -1), (1, 1)), ((1, -1), (-1, 1))):
                    e = ease(v / .08) if a[0] < 0 else ease((v - .08) / .08)
                    if e > 0:
                        ink.line([(x + a[0] * 120, y - h * .55 + a[1] * 150), (x + a[0] * 120 + (b[0] - a[0]) * 120 * e, y - h * .55 + a[1] * 150 + (b[1] - a[1]) * 150 * e)], 18, RED)
        ink.pop()
        return ink.im

    CUTS = [(0, "march"), (3.45, "regret"), (5.3, "blast"), (6.86, "game"), (9.02, "real"), (10.95, "name"), (13.55, "flags"),
            (18.5, "pull"), (20.4, "search"), (23.85, "heard"), (25.4, "split"), (28.45, "circle")]
    # ------------------------------------------------------------------ transitions: each one means something
    TR = {3.45: ("punch", .3, .34), 5.3: ("snap", .06, .4), 6.86: ("mosaic", .26, .26), 10.95: ("sun", .42, .46), 13.55: ("tilt", .24, .42),
          20.4: ("page", .02, .66), 23.85: ("iris", .02, .44), 25.4: ("drop", .02, .6), 28.45: ("fall", .02, .4)}

    @staticmethod
    def _zoom(im, z, cx, cy, blur=0.0):
        """Zoom into a point; blur streaks along the zoom, like a fast lens."""
        k = 16 if blur > 0.02 else 1
        if k > 1:  # many fine steps at half size: a smooth streak, no ghost copies
            im, w, h, cx, cy = cv2.resize(im, (W // 2, H // 2), interpolation=cv2.INTER_AREA), W // 2, H // 2, cx / 2, cy / 2
        else:
            w, h = W, H
        o = np.zeros((h, w, 3), np.uint16)
        for i in range(k):
            q = z * (1 + blur * 0.55 * i / k)
            o += cv2.warpAffine(im, np.float32([[q, 0, cx - cx * q], [0, q, cy - cy * q]]), (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        o = (o // k).astype(np.uint8)
        return cv2.resize(o, (W, H), interpolation=cv2.INTER_LINEAR) if k > 1 else o

    def _cross(self, kind, t, cut, pre, post, a, b):
        A = lambda: finish(getattr(self, a)(min(t, cut + post)))  # noqa: E731
        B = lambda: finish(getattr(self, b)(t))  # noqa: E731
        before = t < cut
        u = (t - cut + pre) / pre if before else (t - cut) / post
        if kind == "punch":  # dive into one soldier's head ... and we are with him
            return self._zoom(A(), 1 + 1.5 * u ** 3, 860, 560, .3 * u * u) if before else self._zoom(B(), 1 + .5 * (1 - out(u)), 420, 330, .2 * (1 - u) ** 2)
        if kind == "snap":  # daydream over: snap back out
            return A() if before else self._zoom(B(), 1 + .7 * (1 - out(u)), 960, 620, .22 * (1 - u) ** 2)
        if kind == "mosaic":  # the picture itself turns into pixels
            n = int(6 + 74 * (u ** 2 if before else (1 - u) ** 2))
            f = A() if before else B()
            return cv2.resize(cv2.resize(f, (W // n, H // n), interpolation=cv2.INTER_AREA), (W, H), interpolation=cv2.INTER_NEAREST)
        if kind == "sun":  # the red circle fills with light and becomes the sun
            f, col = (A(), (252, 240, 200)) if before else (B(), (252, 240, 200))
            c = (int(lerp(1230, 1230, 1)), int(lerp(465, 560, .5 * u if before else .5 + .5 * u)))
            r = lerp(190, 1500, ease(u) ** 2) if before else lerp(1500, 285, out(u))
            k = Ink(t)
            k.im = f.copy()
            k.blob(c[0], c[1], r, r * .98, col, 10, RED if before else (214, 150, 84), off=(0, 0))
            if before and u < .4:
                return cv2.addWeighted(f, 1 - u / .4, k.im, u / .4, 0)
            return k.im if before or u < .85 else cv2.addWeighted(f, (u - .85) / .15, k.im, 1 - (u - .85) / .15, 0)
        if kind == "tilt":  # the camera drops down the dune into his story
            d = int(H * (.32 * u ** 3 if before else .68 + .32 * out(u))) if not before else int(H * .5 * u ** 3)
            if before:
                f = A()
                o = cv2.warpAffine(f, np.float32([[1, 0, 0], [0, 1, -d]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
                return cv2.blur(o, (1, max(1, int(160 * u * u) | 1)))
            f = B()
            off = int(H * .5 * (1 - out(u)))
            o = cv2.warpAffine(f, np.float32([[1, 0, 0], [0, 1, off]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
            if off > 4:
                o[:off] = (72, 50, 46)
            return cv2.blur(o, (1, max(1, int(160 * (1 - u) ** 2) | 1)))
        if kind == "page":  # turning the story back a page
            if before:
                return A()
            f, g = self._hold("page", A), B()
            e = ease(u)
            x = int(e * (W + 500)) - 60  # the fold, moving left to right
            o = f.copy()
            if x > 0:
                o[:, :min(x, W)] = g[:, :min(x, W)]
            w = int(420 * math.sin(e * math.pi)) + 6  # the lifted part of the page, seen from behind
            for i in range(0, w, 3):
                q = x + i
                if 0 <= q < W:
                    v = 214 + int(34 * math.sin(i / w * math.pi)) - int(40 * (i / w) ** 6)
                    o[:, q:q + 3] = (v, v - 5, v - 16)
            for i in range(0, 90, 3):  # shadow it throws on the new page
                q = x - i
                if 3 <= q < W:
                    o[:, q - 3:q] = cv2.convertScaleAbs(o[:, q - 3:q], alpha=.72 + .28 * i / 90)
            for q in (x, x + w):
                if 3 <= q < W:
                    cv2.line(o, (q, 0), (q, H), INK, 6, cv2.LINE_AA)
            return o
        if kind == "iris":  # a circle opens from where Khalid stands, onto the narrator
            if before:
                return A()
            f, g = self._hold("iris", A), B()
            m = np.zeros((H, W), np.uint8)
            c, r = (int(lerp(1425, 960, u)), int(lerp(610, 540, u))), int(1150 * ease(u) ** 1.3)
            cv2.circle(m, c, r, 255, -1, cv2.LINE_AA)
            o = np.where(m[..., None] > 127, g, f)
            cv2.circle(o, c, r, INK, 9, cv2.LINE_AA)
            return o
        if kind == "drop":  # his picture comes unstuck and falls
            if before:
                return A()
            f = self._hold("drop", A)
            k = Ink(t)
            k.im = B()
            g = u * u
            k.sprite(np.dstack([f, np.full((H, W), 255, np.uint8)]), 960 + 60 * u, 540 + 1500 * g, 1 - .04 * u, .3 * g)
            return k.im
        if kind == "fall":  # out of the dark crack, down with the little soldier into a new crowd
            if before:
                return A()
            f = B()
            off = int(H * (1 - out(u)))
            o = np.empty_like(f)
            o[:] = (52, 42, 44)
            o[off:] = f[:H - off]
            return cv2.blur(o, (1, max(1, int(140 * (1 - u)) | 1)))

    def _hold(self, key, fn):
        if not hasattr(self, "_h"):
            self._h = {}
        if key not in self._h:
            self._h[key] = fn()
        return self._h[key]

    def frame(self, t):
        for i, (cut, name) in enumerate(self.CUTS):
            if cut in self.TR:
                kind, pre, post = self.TR[cut]
                if cut - pre <= t < cut + post:
                    return self._cross(kind, t, cut, pre, post, self.CUTS[i - 1][1], name)
        name = [n for a, n in self.CUTS if a <= t + 1e-6][-1]
        return finish(getattr(self, name)(t))

    # ------------------------------------------------------------------ sound (kinds of sound; see sound.Library)
    @staticmethod
    def sounds():
        """Few and soft: one sound for each thing that matters, quiet around it. (moment, kind of sound, options)"""
        E = [(0, "wind", dict(length=5.2, fadein=.8, fade=1.4)), (10.6, "wind", dict(length=3.6, fadein=1.0, fade=1.2)), (.25, "march", dict(length=1.9, fade=.5))]
        E += [(at, kind, {}) for at, kind in (
            (3.45, "air"), (6.1, "deep"), (6.64, "thud"),  # into one soldier's head; the wall of wind; the helmet comes down
            (7.98, "thud"), (9.15, "page"), (13.55, "air"),  # chosen; the game was only paper; down the dune
            *((p[0], "thud") for p in Hook.PLANTS),
            (19.42, "deep"), (20.68, "page"), (22.16, "air"), (22.42, "thud"),  # he pulls the picture off; a page back; across the field; there he is
            (25.75, "deep"), (26.4, "thud"), (28.82, "thud"), (30.3, "deep"))]  # his picture falls; the crack; the little soldier lands; Khalid rises
        return E


def narrator_pictures(folder: Path, h=1500) -> dict:
    out_ = {}
    for key, f in (("idle", "stickman_01_neutral"), ("thinking", "stickman_02_thinking"), ("shocked", "stickman_04_shocked"),
                   ("pointing", "stickman_06_point_right"), ("pointing_l", "stickman_07_point_left")):
        im = Image.open(folder / f"{f}.png").convert("RGBA")
        im = im.crop(im.getchannel("A").getbbox())
        out_[key] = np.array(im.resize((int(im.width * h / im.height), h), Image.LANCZOS))
    return out_
