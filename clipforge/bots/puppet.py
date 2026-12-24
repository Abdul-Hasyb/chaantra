"""Your stickman, exactly as you drew him, with only a little life: he breathes, sways very slightly, and
settles softly when his pose changes. Nothing on him is redrawn."""
from __future__ import annotations

from .doodle import *  # noqa: F401,F403

CX, FEET = 865, 2165  # where he stands in your pictures: every pose lines up on this point
POSES = {"idle": "stickman_01_neutral", "thinking": "stickman_02_thinking", "shocked": "stickman_04_shocked",
         "point_right": "stickman_06_point_right", "point_left": "stickman_07_point_left"}


def _half(a):
    f = a.astype(np.float32)
    f[..., :3] *= f[..., 3:] / 255
    f = cv2.resize(f, (a.shape[1] // 2, a.shape[0] // 2), interpolation=cv2.INTER_AREA)
    f[..., :3] = np.where(f[..., 3:] > 1, f[..., :3] * 255 / np.maximum(f[..., 3:], 1), 0)
    return np.clip(f, 0, 255).astype(np.uint8)


class Narrator:
    def __init__(self, folder: Path):
        self.pic = {k: _half(np.array(Image.open(Path(folder) / f"{v}.png").convert("RGBA"))) for k, v in POSES.items()}

    def draw(self, ink: Ink, x, y, h, poses, t):
        """poses: [(from time, name), ...]. Feet at (x, y), h tall."""
        at, name = [p for p in poses if p[0] <= t or p is poses[0]][-1]
        v = max(0.0, t - at)
        settle = 0.022 * math.exp(-v * 7) * math.cos(v * 13) if at > poses[0][0] else 0.0
        breathe = 0.0045 * math.sin(t * 2.6)
        sq = 1 + breathe - settle
        im = self.pic[name]
        hh, ww = im.shape[:2]
        ink.sprite(im, x, y, h / 2025 * 2, 0.007 * math.sin(t * 1.7), 1 / math.sqrt(sq), sq, anchor=(CX / 2 / ww, FEET / 2 / hh))


class AnyNarrator:
    """The same quiet acting for any set of full-body pictures, whatever their names and sizes."""
    WANT = {"idle": ("idle", "talking", "happy"), "thinking": ("thinking", "idle"), "shocked": ("shocked", "scared", "happy", "idle"), "point_right": ("pointing", "talking", "idle")}

    def __init__(self, reactions: dict):
        self.pic = {}
        first = next(iter(reactions.values()))[0]
        for pose, names in self.WANT.items():
            f = next((reactions[n][0] for n in names if reactions.get(n)), first)
            self.pic[pose] = self._load(f)
        im, cx = self.pic["point_right"]
        self.pic["point_left"] = (im[:, ::-1].copy(), im.shape[1] - cx)

    @staticmethod
    def _load(f):
        im = Image.open(f).convert("RGBA")
        b = im.getchannel("A").getbbox() or (0, 0, *im.size)
        im = im.crop(b)
        im = im.resize((max(1, int(im.width * 1000 / im.height)), 1000), Image.LANCZOS)
        a = np.array(im)
        feet = np.nonzero(a[-160:, :, 3] > 80)[1]  # he stands on the middle of his feet
        return a, int(np.median(feet)) if len(feet) else a.shape[1] // 2

    def draw(self, ink: Ink, x, y, h, poses, t):
        at, name = [p for p in poses if p[0] <= t or p is poses[0]][-1]
        v = max(0.0, t - at)
        sq = 1 + 0.0045 * math.sin(t * 2.6) - (0.022 * math.exp(-v * 7) * math.cos(v * 13) if at > poses[0][0] else 0)
        im, cx = self.pic.get(name) or self.pic["idle"]
        ink.sprite(im, x, y, h / 1000, 0.007 * math.sin(t * 1.7), 1 / math.sqrt(sq), sq, anchor=(cx / im.shape[1], 1.0))


def narrator(cast: dict):
    """Your stickman from the project's pictures, or None when there are none yet."""
    main = {k: v for k, v in (cast.get("main") or {}).items() if v}
    if not main:
        return None
    folder = Path(next(iter(main.values()))[0]).parent
    if all((folder / f"{v}.png").exists() for v in POSES.values()):
        return Narrator(folder)
    return AnyNarrator(main)


def key(t, *ks):
    """Smooth movement through (time, value) keys."""
    if t <= ks[0][0]:
        return ks[0][1]
    for (a, va), (b, vb) in zip(ks[:-1], ks[1:]):
        if t < b:
            return lerp(va, vb, ease((t - a) / (b - a)))
    return ks[-1][1]
