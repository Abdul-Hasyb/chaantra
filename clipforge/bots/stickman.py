"""Stickman animation.

Your main character is a set of pictures, one per reaction (talking.png, shocked.png, ...),
in the project's "5 Characters/Main" folder. Side characters are drawn here, each one with
its own look (cap or turban, beard, robe colour, height) that stays the same in every scene,
unless you put your own pictures in "5 Characters/Others". Backgrounds come from
"6 Backgrounds" (matched by file name) or a plain background in your samples' colour.

Each script line gets a direction, written in the line's second column so you can edit it:
    shocked; with Khalid, Umar; at battlefield; label Battle of Uhud, 625
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..media import ffmpeg as ff

NAME = "Animator"
CHAR_DIR, MAIN_DIR, OTHERS_DIR, BG_DIR = "5 Characters", "Main", "Others", "6 Backgrounds"
FONT_NAME, FONT_FILE = "Patrick Hand", "PatrickHand-Regular.ttf"
PIC_EXT = {".png", ".webp"}
BG_EXT = {".png", ".jpg", ".jpeg", ".webp"}

REACTIONS = ["talking", "idle", "happy", "sad", "angry", "shocked", "thinking", "pointing",
             "praying", "laughing", "scared", "confused", "walking", "bored"]
ALIASES = {
    "talk": "talking", "speaking": "talking", "speak": "talking", "explain": "talking", "explaining": "talking",
    "neutral": "idle", "stand": "idle", "standing": "idle", "normal": "idle", "default": "idle",
    "smile": "happy", "smiling": "happy", "joy": "happy", "excited": "happy",
    "cry": "sad", "crying": "sad", "upset": "sad",
    "mad": "angry", "furious": "angry", "rage": "angry",
    "surprised": "shocked", "surprise": "shocked", "wow": "shocked", "shock": "shocked",
    "think": "thinking", "hmm": "thinking", "wondering": "thinking",
    "point": "pointing", "dua": "praying", "pray": "praying", "prayer": "praying",
    "laugh": "laughing", "lol": "laughing", "afraid": "scared", "fear": "scared", "scare": "scared",
    "confuse": "confused", "question": "confused", "walk": "walking",
}
# when the main character has no picture for a reaction, the closest one is used
NEAREST = {
    "shocked": ["scared", "confused", "talking"], "scared": ["shocked", "sad", "talking"],
    "confused": ["thinking", "shocked", "talking"], "thinking": ["confused", "idle", "talking"],
    "laughing": ["happy", "talking"], "happy": ["laughing", "talking"],
    "sad": ["bored", "idle", "talking"], "angry": ["pointing", "talking"], "pointing": ["talking"],
    "praying": ["happy", "idle", "talking"], "walking": ["idle", "talking"], "idle": ["talking"],
    "talking": ["idle", "pointing", "happy"], "bored": ["sad", "idle", "thinking"],
}
# never put a prophet on screen as a character; they are only mentioned
PROPHETS = {"muhammad", "mohammed", "muhammed", "prophet", "messenger", "musa", "moses", "isa", "jesus",
            "ibrahim", "abraham", "nuh", "noah", "yusuf", "joseph", "adam", "dawud", "david", "sulaiman",
            "solomon", "yunus", "jonah", "ayyub", "job", "yaqub", "jacob", "ismail", "ishmael", "ishaq",
            "isaac", "harun", "aaron", "idris", "hud", "salih", "shuayb", "lut", "zakariya", "yahya", "ilyas"}
# by default the best-known Companions are mentioned and labelled, not drawn as characters either
NOT_DRAWN = {"abu bakr", "umar", "uthman", "ali", "talhah", "zubayr", "abdur-rahman", "abdurrahman", "sa'd",
             "saad", "sa'id", "said", "abu ubaydah", "aisha", "khadijah", "fatimah", "hasan", "husayn", "hussain",
             # and the Prophet's own family
             "hamzah", "hamza", "ja'far", "jafar", "zayd", "zaid", "abbas", "aishah", "zaynab", "ruqayyah",
             "umm kulthum", "hafsah", "safiyyah", "maymunah", "usamah"}


def never_shown(name: str) -> bool:
    n = re.sub(r"\s+", " ", name.strip().lower())
    first = n.split(" ")[0] if n else ""
    two = " ".join(n.split(" ")[:2])
    return first in PROPHETS or n in PROPHETS or first in NOT_DRAWN or two in NOT_DRAWN


NOT_NAMES = {"i", "the", "a", "an", "and", "but", "so", "yes", "no", "he", "she", "they", "we", "you", "it",
             "his", "her", "their", "this", "that", "these", "those", "imagine", "well", "now", "then",
             "allah", "god", "islam", "islamic", "muslim", "muslims", "quran", "qur'an", "arab", "arabs",
             "arabia", "makkah", "mecca", "madinah", "medina", "sounds", "before", "after", "at", "in", "on",
             "one", "when", "what", "why", "how", "who", "where", "there", "here", "if", "because", "as",
             "today", "subhanallah", "alhamdulillah", "mashallah", "inshallah", "bismillah", "ramadan",
             "friday", "monday", "tuesday", "wednesday", "thursday", "saturday", "sunday", "rome", "roman",
             "romans", "persia", "persian", "persians", "byzantine", "byzantines", "quraysh", "uhud", "badr",
             "battle", "yarmouk", "syria", "iraq", "egypt", "jerusalem", "even", "just", "not", "only",
             "after", "everyone", "nobody", "people", "sword", "of", "for", "with", "by", "from", "to", "or",
             "hijrah", "hijra", "yemeni", "caliph", "caliphate", "mu'tah", "mutah", "yarmouk", "yamama", "ridda",
             "makhzum", "banu", "sahih", "bukhari", "islam", "empire", "byzantine", "sasanian", "persian", "jordan",
             "saifullah", "companions", "companion", "ansar", "muhajirun", "hudaybiyyah", "treaty", "conquest",
             "wars", "war", "ce", "ah", "absolutely", "sometimes", "despite", "because", "while", "during",
             "eventually", "perhaps", "years", "think", "just", "also", "however", "meanwhile", "suddenly"}

RULES = [  # reaction, words that suggest it (first match wins)
    ("laughing", ["funny", "joke", "laugh", "hilarious", "lol"]),
    ("shocked", ["!", "shock", "surpris", "unbeliev", "you heard that right", "wait", "crazy", "insane", "what?"]),
    ("scared", ["afraid", "fear", "scared", "terrif", "panic"]),
    ("sad", ["died", "death", "sad", "cried", "tears", "grief", "lost his", "martyr", "passed away"]),
    ("angry", ["angry", "furious", "enemy", "enemies", "fought against", "attack", "betray"]),
    ("praying", ["pray", "dua", "salah", "worship", "prostrat", "masjid", "mosque"]),
    ("happy", ["victory", "won ", "happy", "joy", "celebrat", "alhamdulillah", "amazing", "great news"]),
    ("pointing", ["this guy", "look at", "his name", "this man", "right there"]),
    ("thinking", ["?", "imagine", "think", "wonder", "why", "how did"]),
]

INK = (22, 22, 22, 255)
ROBES = ["#FFFFFF", "#E9DFC8", "#A9C1CF", "#CDB8A3", "#AEBF92", "#8C93A8", "#C4949E", "#8E7AA3",
         "#D9C27A", "#7FA99B"]
HEADWEAR = ["kufi", "turban", "keffiyeh", "none", "kufi", "turban", "keffiyeh"]


# ======================================================================= cast
def folders(pdir: Path) -> dict[str, Path]:
    """The project's character and background folders, made on first use."""
    root = Path(pdir) / CHAR_DIR
    f = {"main": root / MAIN_DIR, "others": root / OTHERS_DIR, "backgrounds": Path(pdir) / BG_DIR}
    for p in f.values():
        p.mkdir(parents=True, exist_ok=True)
    readme = root / "README.txt"
    if not readme.exists():
        readme.write_text(
            "Main: your main character. One transparent PNG per reaction, named by the reaction:\n"
            "  talking.png  idle.png  happy.png  sad.png  angry.png  shocked.png  thinking.png\n"
            "  pointing.png  praying.png  laughing.png  scared.png  confused.png  walking.png\n"
            "  Two pictures for talking (talking.png + talking_2.png) make the mouth move.\n"
            "  Missing reactions use the closest one you have; talking.png alone is enough to start.\n\n"
            "Others (optional): your own side characters. Either one picture per character\n"
            "  (Others/Khalid.png) or a folder per character with reaction pictures\n"
            "  (Others/Khalid/angry.png). Characters without pictures are drawn for you,\n"
            "  each with their own look.\n\n"
            "6 Backgrounds (next to this folder): backgrounds named by place, e.g. desert.png,\n"
            "  battlefield.jpg, masjid.png. A scene 'at battlefield' uses battlefield.jpg.\n", encoding="utf-8")
    return f


def reaction_of(stem: str) -> str:
    """'Talking_2' -> 'talking'; 'surprised' -> 'shocked'; unknown names stay as they are."""
    s = re.sub(r"[\s_-]*\d+$", "", stem.strip().lower())
    s = re.sub(r"[\s_-]+", " ", s).strip()
    return ALIASES.get(s, s)


PART_WORDS = {"arm", "arms", "leg", "legs", "head", "coat", "scarf", "collar", "tail", "hand", "hands", "foot",
              "feet", "body", "torso", "eye", "eyes", "mouth", "brow", "brows", "neck", "hat", "shoe", "shoes"}
PHRASES = {"head pop": "talking", "head bob": "talking", "mouth open": "talking", "mouth closed": "idle"}


def picture_reaction(stem: str) -> str:
    """What a picture file is: a reaction ('stickman_04_shocked' -> 'shocked', 'walk_right_07' ->
    'walking', 'stickman_05_head_pop' -> 'talking'), 'part' for a loose body part (front_arm_L_down),
    or '' when the name doesn't say."""
    words = re.findall(r"[a-z]+", stem.lower())
    text = " ".join(words)
    for ph, r in PHRASES.items():
        if ph in text:
            return r
    if set(words) & PART_WORDS:
        return "part"
    whole = reaction_of(stem)
    if whole in REACTIONS:
        return whole
    for w in words:
        r = ALIASES.get(w, w)
        if r in REACTIONS:
            return r
    return ""


def facing_left(path: str) -> bool:
    return "left" in re.findall(r"[a-z]+", Path(path).stem.lower())


def _pictures(folder: Path) -> dict[str, list[str]]:
    """Reaction -> pictures. Body parts and pictures whose name doesn't say a reaction are left out
    (the app asks which reaction they are). Right-facing versions are used when there are both."""
    out: dict[str, list[str]] = {}
    if folder.is_dir():
        for f in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
            if f.is_file() and f.suffix.lower() in PIC_EXT:
                r = picture_reaction(f.stem)
                if r and r != "part":
                    out.setdefault(r, []).append(str(f))
    for r, v in out.items():
        right = [x for x in v if not facing_left(x)]
        out[r] = right or v
    return out


def load_cast(pdir: Path) -> dict:
    f = folders(pdir)
    others: dict[str, dict[str, list[str]]] = {}
    for p in sorted(f["others"].iterdir(), key=lambda p: p.name.lower()):
        if p.is_dir():
            pics = _pictures(p)
            if pics:
                others[p.name] = pics
        elif p.suffix.lower() in PIC_EXT:
            others[p.stem] = {"idle": [str(p)]}
    bgs = {re.sub(r"[\s_-]+", " ", p.stem.lower()).strip(): str(p)
           for p in sorted(f["backgrounds"].iterdir()) if p.is_file() and p.suffix.lower() in BG_EXT}
    return {"main": _pictures(f["main"]), "others": others, "backgrounds": bgs}


def pick_reaction(want: str, have: list[str]) -> str:
    """The reaction to show: the one asked for, else the closest one available."""
    if not have or want in have:
        return want
    for alt in NEAREST.get(want, []) + ["talking", "idle"]:
        if alt in have:
            return alt
    return have[0]


# ======================================================================= drawn characters
def look_for(name: str) -> dict:
    """A side character's look, the same every time for the same name."""
    h = hashlib.sha1(name.strip().lower().encode()).digest()
    return {"headwear": HEADWEAR[h[0] % len(HEADWEAR)], "beard": h[1] % 4 != 0,
            "robe": ROBES[h[2] % len(ROBES)], "height": 0.9 + (h[3] % 13) / 100, "wide": 0.9 + (h[4] % 5) / 20,
            "band": ["#B23A3A", "#2F4F7F", "#3B6E4A", "#222222"][h[5] % 4]}


MAIN_LOOK = {"headwear": "kufi", "beard": True, "robe": "#FFFFFF", "height": 1.0, "wide": 1.0, "band": "#222222"}


def draw_character(look: dict, pose: str, height: int, mouth_closed: bool = False) -> Image.Image:  # noqa: ARG001
    """A stickman in a robe, facing right, `height` px from head to feet, feet at the bottom of the
    picture (with room above the head for marks). Drawn 3x and shrunk for smooth lines."""
    S = 3
    u = height * S / 100.0                     # 100 units = full height
    w = int(80 * u)
    im = Image.new("RGBA", (w, int(126 * u) + S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = w / 2
    lw = max(2, int(2.8 * u))
    P = lambda x, y: (cx + x * u, (y + 26) * u)  # noqa: E731  (room above the head for marks)

    def line(*pts, width=lw):
        d.line([P(*p) for p in pts], fill=INK, width=width, joint="curve")
        for p in (pts[0], pts[-1]):
            x, y = P(*p)
            r = width / 2
            d.ellipse([x - r, y - r, x + r, y + r], fill=INK)

    head_y = {"sad": 12.5, "praying": 11}.get(pose, 10)
    hr = 8.5
    # legs (below the robe)
    if pose == "walking":
        line((-3, 80), (-11, 99)); line((3, 80), (12, 99))
    else:
        line((-4, 80), (-6, 99)); line((4, 80), (6, 99))
    d.line([P(-9, 99), P(-6, 99)], fill=INK, width=lw)
    d.line([P(6, 99), P(9.5, 99)], fill=INK, width=lw)
    # robe
    k = look.get("wide", 1.0)
    robe = [P(-6.5 * k, 22), P(6.5 * k, 22), P(14 * k, 84), P(-14 * k, 84)]
    d.polygon(robe, fill=look["robe"], outline=INK)
    d.line(robe + [robe[0]], fill=INK, width=lw, joint="curve")
    d.line([P(0, 22), P(0, 40)], fill=INK, width=max(1, lw // 2))
    # arms: shoulder (x, 25) -> elbow -> hand
    sh = 6.0 * k
    arms = {
        "idle":     [((-sh, 25), (-12, 40), (-13, 54)), ((sh, 25), (12, 40), (13, 54))],
        "talking":  [((-sh, 25), (-12, 40), (-13, 54)), ((sh, 25), (17, 36), (25, 29))],
        "pointing": [((-sh, 25), (-12, 40), (-13, 54)), ((sh, 25), (20, 26), (33, 25))],
        "shocked":  [((-sh, 25), (-17, 16), (-15, 2)), ((sh, 25), (17, 16), (15, 2))],
        "scared":   [((-sh, 25), (-4, 36), (8, 24)), ((sh, 25), (14, 34), (20, 20))],
        "happy":    [((-sh, 25), (-18, 22), (-25, 12)), ((sh, 25), (18, 22), (25, 12))],
        "laughing": [((-sh, 25), (-14, 40), (-4, 46)), ((sh, 25), (14, 40), (4, 46))],
        "sad":      [((-sh, 25), (-10, 42), (-9, 57)), ((sh, 25), (10, 42), (9, 57))],
        "angry":    [((-sh, 25), (-17, 38), (-10, 50)), ((sh, 25), (17, 38), (10, 50))],
        "thinking": [((-sh, 25), (-12, 40), (-13, 54)), ((sh, 25), (14, 34), (5, 19))],
        "confused": [((-sh, 25), (-17, 16), (-8, 3)), ((sh, 25), (14, 36), (20, 30))],
        "praying":  [((-sh, 25), (-14, 38), (-9, 28)), ((sh, 25), (14, 38), (9, 28))],
        "walking":  [((-sh, 25), (-13, 38), (-19, 49)), ((sh, 25), (11, 39), (16, 51))],
    }.get(pose) or [((-sh, 25), (-12, 40), (-13, 54)), ((sh, 25), (12, 40), (13, 54))]
    for a in arms:
        line(*a)
    # head
    hx, hy = P(0, head_y)
    r = hr * u
    d.ellipse([hx - r, hy - r, hx + r, hy + r], fill=(255, 255, 255, 255), outline=INK, width=lw)
    if look.get("beard"):
        d.chord([hx - r * 0.92, hy - r * 0.05, hx + r * 0.92, hy + r * 1.55], 0, 180, fill=INK)
    # no face: eyes, nose and mouth are never drawn (the reactions show in the body and the marks)
    mw = max(1, lw // 2)
    # headwear
    hw = look.get("headwear")
    if hw == "kufi":
        d.chord([hx - r * 0.98, hy - r * 1.12, hx + r * 0.98, hy + r * 0.45], 180, 360,
                fill=(255, 255, 255, 255), outline=INK, width=mw)
        d.line([hx - r * 0.96, hy - r * 0.33, hx + r * 0.96, hy - r * 0.33], fill=INK, width=mw)
    elif hw == "turban":
        d.ellipse([hx - r * 1.12, hy - r * 1.45, hx + r * 1.12, hy - r * 0.15],
                  fill=look["band"], outline=INK, width=mw)
        for t in (0.35, 0.75):
            d.arc([hx - r * 1.05, hy - r * (1.45 - t), hx + r * 1.05, hy + r * (0.1 + t / 3)], 200, 340,
                  fill=INK, width=max(1, mw // 2 + 1))
    elif hw == "keffiyeh":
        d.polygon([(hx - r * 1.15, hy - r * 0.6), (hx - r * 1.3, hy + r * 2.0), (hx - r * 0.55, hy + r * 1.2),
                   (hx - r * 0.85, hy - r * 0.2)], fill=(250, 250, 250, 255), outline=INK)
        d.chord([hx - r * 1.15, hy - r * 1.2, hx + r * 1.15, hy + r * 0.25], 180, 360,
                fill=(250, 250, 250, 255), outline=INK, width=mw)
        d.line([hx - r * 1.12, hy - r * 0.5, hx + r * 1.12, hy - r * 0.5], fill=look["band"], width=lw)
    # little marks that make reactions readable from far away
    if pose in ("shocked", "scared"):
        for a in (-50, -90, -130):
            x1, y1 = hx + math.cos(math.radians(a)) * r * 1.5, hy + math.sin(math.radians(a)) * r * 1.5
            x2, y2 = hx + math.cos(math.radians(a)) * r * 2.1, hy + math.sin(math.radians(a)) * r * 2.1
            d.line([x1, y1, x2, y2], fill=INK, width=mw)
    elif pose in ("thinking", "confused"):
        for dx, dy, rr in [(1.35, -1.15, 1.0), (1.85, -1.85, 1.6), (2.55, -2.75, 2.6)]:
            x, y = hx + dx * r, hy + dy * r
            d.ellipse([x - rr * u, y - rr * u, x + rr * u, y + rr * u], fill=(255, 255, 255, 255),
                      outline=INK, width=mw)
        if pose == "confused":
            f = ImageFont.load_default(size=int(9 * u)) if hasattr(ImageFont, "load_default") else None
            x, y = hx + 2.55 * r, hy - 2.75 * r
            if f is not None:
                d.text((x, y), "?", font=f, fill=INK, anchor="mm")
    elif pose == "angry":
        x, y = hx + r * 1.25, hy - r * 1.25
        for a in (0, 90, 180, 270):
            d.arc([x - 1.6 * u, y - 1.6 * u, x + 1.6 * u, y + 1.6 * u], a + 20, a + 70, fill=(200, 40, 40, 255), width=lw)
    # not trimmed: every pose keeps the same size, body in the middle, feet on the bottom edge
    return im.resize((w // S, im.height // S), Image.LANCZOS)


def _rig_box(pics: dict[str, list[str]], cache: Path) -> tuple[int, int] | None:
    """When all of a character's pictures share one canvas (a drawn set), the common top and bottom,
    so every pose keeps the same size and the feet stay put."""
    files = sorted({f for v in pics.values() for f in v})
    if len(files) < 2:
        return None
    key = hashlib.sha1("|".join(f"{f}:{Path(f).stat().st_mtime}" for f in files).encode()).hexdigest()[:16]
    memo = cache / f"rig_{key}.json"
    if memo.exists():
        v = json.loads(memo.read_text())
        return tuple(v) if v else None  # type: ignore[return-value]
    sizes, top, bottom = set(), 10 ** 9, 0
    for f in files:
        with Image.open(f) as im:
            sizes.add(im.size)
            if len(sizes) > 1:
                break
            box = im.convert("RGBA").getchannel("A").getbbox()
            if box:
                top, bottom = min(top, box[1]), max(bottom, box[3])
    v = [top, bottom] if len(sizes) == 1 and bottom > top else None
    cache.mkdir(parents=True, exist_ok=True)
    memo.write_text(json.dumps(v))
    return tuple(v) if v else None  # type: ignore[return-value]


def recolour(im: Image.Image, name: str) -> Image.Image:
    """Give a copy of your stickman its own colours for a side character: clothes get a new colour,
    the bright accent (scarf) another one; black lines and the white head stay."""
    import numpy as np
    h = hashlib.sha1(name.strip().lower().encode()).digest()
    a = np.asarray(im.convert("RGBA")).astype(np.float32) / 255.0
    rgb, alpha = a[..., :3], a[..., 3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    coloured = (alpha > 0.05) & (mx > 0.25) & ~((mx > 0.9) & (sat < 0.08))
    cloth = coloured & (sat < 0.45)
    accent = coloured & (sat >= 0.45)
    out = rgb.copy()
    cloth_hue = [0.06, 0.09, 0.30, 0.42, 0.53, 0.60, 0.0, 0.72, 0.11][h[0] % 9]   # browns, greens, blues, red, purple, sand
    accent_hue = [0.0, 0.07, 0.13, 0.36, 0.58, 0.97, 0.50][h[1] % 7]
    for mask, hue, s_new in ((cloth, cloth_hue, 0.22 + (h[2] % 20) / 100), (accent, accent_hue, None)):
        if not mask.any():
            continue
        v = mx[mask]
        s2 = np.full_like(v, s_new) if s_new is not None else sat[mask]
        i = np.floor(hue * 6) % 6
        f = hue * 6 - np.floor(hue * 6)
        p, q, t = v * (1 - s2), v * (1 - f * s2), v * (1 - (1 - f) * s2)
        table = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][int(i)]
        out[mask] = np.stack(table, -1)
    res = np.concatenate([out, alpha[..., None]], -1)
    return Image.fromarray((res * 255).round().astype(np.uint8), "RGBA")


def frames_for(cast: dict, who: str, reaction: str, speaking: bool) -> tuple[list[str | None], float, str]:
    """The pictures a character cycles through in a scene, the time per picture, and the reaction
    actually shown. Walking plays the walk frames; talking flips between the talking pictures (or
    talking and idle); anything else is one picture."""
    pics = cast["main"] if who == "main" else (cast["others"].get(who) or cast["main"])  # side people: your stickman, recoloured
    if not pics:
        if speaking:
            return [None, None], 0.13, "talking"  # drawn: mouth open / shut
        return [None], 1.0, reaction
    r = pick_reaction(reaction, list(pics))
    v = pics[r]
    if r == "walking" and len(v) > 2:
        return list(v), 1 / 24, r
    if speaking and r == "talking":
        if len(v) > 1:
            return v[:2], 0.13, r
        if "idle" in pics:
            return [v[0], pics["idle"][0]], 0.18, r
    return [v[0]], 1.0, r


def picture_for(cast: dict, who: str, reaction: str, height: int, cache: Path, talking_frame: int = 0,
                src: str | None = None) -> str:
    """Path of a transparent PNG of `who` ("main" or a name) doing `reaction`, `height` px tall
    (head to feet). `src` picks one of the character's own pictures directly."""
    cache.mkdir(parents=True, exist_ok=True)
    borrowed = False
    if who == "main":
        pics, look = cast["main"], MAIN_LOOK
    else:
        pics, look = cast["others"].get(who) or {}, look_for(who)
        height = int(height * look["height"])
        if not pics and cast["main"]:
            pics, borrowed = cast["main"], True  # your own stickman in other colours, so the style matches
    if pics:
        if src is None:
            variants = pics[pick_reaction(reaction, list(pics))]
            src = variants[talking_frame % len(variants)]
        rig = _rig_box(pics, cache)
        key = hashlib.sha1(f"{src}|{Path(src).stat().st_mtime}|{height}|{rig}|{borrowed and who.lower()}".encode()).hexdigest()[:16]
        out = cache / f"pic_{key}.png"
        if not out.exists():
            im = Image.open(src).convert("RGBA")
            if rig:
                im = im.crop((0, rig[0], im.width, rig[1]))  # full width: the body stays in the middle
            else:
                box = im.getchannel("A").getbbox()
                if box:
                    im = im.crop(box)
            im = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
            if borrowed:
                im = recolour(im, who)
            im.save(out)
        return str(out)
    pose = reaction if reaction in REACTIONS else "talking"
    closed = bool(talking_frame % 2) and pose == "talking"  # mouth shut on every other frame
    key = hashlib.sha1(json.dumps([look, pose, height, closed], sort_keys=True).encode()).hexdigest()[:16]
    out = cache / f"drawn_{key}.png"
    if not out.exists():
        draw_character(look, pose, height, mouth_closed=closed).save(out)
    return str(out)


def has_talking_frames(cast: dict, who: str) -> bool:
    return len(frames_for(cast, who, "talking", True)[0]) > 1


# ======================================================================= directions
def parse_direction(text: str) -> dict:
    """'shocked; with Khalid, Umar; at battlefield; label Uhud, 625' -> scene dict."""
    sc = {"reaction": "", "others": [], "place": "", "label": "", "speaker": "main", "card": "", "ref": ""}
    for tok in [t.strip() for t in (text or "").split(";") if t.strip()]:
        low = tok.lower()
        m = re.match(r"(card|quote|scroll)\s*:?\s+(.+)", tok, re.I)
        if m:
            sc["card"] = m.group(2).strip().strip('"“”')
            continue
        m = re.match(r"(ref|source|reference)\s*:?\s+(.+)", tok, re.I)
        if m:
            sc["ref"] = m.group(2).strip()
            continue
        m = re.match(r"(prop|show|holding)\s*:?\s+(\w+)(?:\s+(\d+))?$", tok, re.I)
        if m:
            sc["prop"], sc["number"] = m.group(2).lower(), m.group(3) or ""
            continue
        if low in ("map", "battle map"):
            sc["map"] = True
            continue
        m = re.match(r"(with|and)\s+(.+)", tok, re.I)
        if m:
            sc["others"] += [n.strip() for n in re.split(r",|\band\b|&", m.group(2)) if n.strip()]
            continue
        m = re.match(r"(at|in|place:?)\s+(.+)", tok, re.I)
        if m:
            sc["place"] = m.group(2).strip()
            continue
        m = re.match(r"(label|title|text)\s*:?\s+(.+)", tok, re.I)
        if m:
            sc["label"] = m.group(2).strip()
            continue
        m = re.match(r"(?:speaker\s*:?\s*(.+)|(.+?)\s+(?:speaks|says|talks))$", tok, re.I)
        if m:
            sc["speaker"] = (m.group(1) or m.group(2)).strip()
            continue
        r = reaction_of(low)
        if r in REACTIONS and not sc["reaction"]:
            sc["reaction"] = r
        elif not sc["place"]:
            sc["place"] = tok
    if sc["speaker"].lower() in ("main", "me", "narrator", "you"):
        sc["speaker"] = "main"
    return sc


def is_direction(text: str) -> bool:
    """Whether a line's second column is already a stickman direction (and not footage words)."""
    t = (text or "").strip()
    if not t:
        return False
    first = t.split(";")[0].strip()
    if re.match(r"(with|and|at|in|label|title|text|speaker|card|quote|scroll|ref|source|prop|map)\b", first, re.I) or re.search(r"\s(speaks|says|talks)$", first, re.I):
        return True
    return reaction_of(first) in REACTIONS or reaction_of(first.split()[0]) in REACTIONS


def is_automatic(text: str) -> bool:
    """A direction the older engine wrote by itself ("shocked; with Khalid; at battlefield"), not something you asked for."""
    first, *rest = [t.strip() for t in (text or "").split(";")]
    return first.lower() in REACTIONS and all(re.match(r"(with|at|label|card|ref|prop)\b|map$|.+ speaks$", t) for t in rest)


def format_direction(sc: dict) -> str:
    parts = [sc.get("reaction") or "talking"]
    if sc.get("others"):
        parts.append("with " + ", ".join(sc["others"]))
    if sc.get("speaker") and sc["speaker"] != "main":
        parts.append(f"{sc['speaker']} speaks")
    if sc.get("place"):
        parts.append("at " + sc["place"])
    if sc.get("label"):
        parts.append("label " + sc["label"])
    if sc.get("card"):
        parts.append("card " + sc["card"].replace(";", ","))
    if sc.get("ref"):
        parts.append("ref " + sc["ref"])
    if sc.get("prop"):
        parts.append(f"prop {sc['prop']}" + (f" {sc['number']}" if sc.get("number") else ""))
    if sc.get("map"):
        parts.append("map")
    return "; ".join(parts)


def names_in(text: str) -> list[str]:
    """People named in a line ('Khalid ibn al-Walid' -> 'Khalid'), prophets left out."""
    words = [re.sub(r"['’]s$", "", w) for w in re.findall(r"[A-Za-z][\w'’-]*", text)]
    out = []
    prev = ""
    for i, w in enumerate(words):
        low = w.lower().strip("'’")
        first_of_sentence = i == 0 or re.search(re.escape(prev) + r"[.!?:\"]\s+" + re.escape(w), text)
        if w in ("Abu", "Umm", "Ibn", "Bin"):
            if i + 1 < len(words) and words[i + 1][0].isupper() and f"{w} {words[i + 1]}" not in out:
                out.append(f"{w} {words[i + 1]}")
        elif (w[0].isupper() and low not in NOT_NAMES and low not in PROPHETS and len(w) > 2
                and not first_of_sentence and prev.lower() not in ("prophet", "ibn", "bin", "bint", "al", "abu", "abi", "umm", "abd")
                and not low.startswith("al-") and w not in out):
            out.append(w)
        prev = w
    return out[:3]


REF_RE = re.compile(r"\b((?:Sahih|Sunan|Jami|Musnad)\s+(?:al-|an-|at-|as-|ibn\s)?[A-Z][\w'-]+(?:\s\d+)?|"
                    r"Surah\s+[A-Z][\w'-]+(?:\s\d+:\d+)?|Qur'?an\s+\d+:\d+)")
EVENT_RE = re.compile(r"\b((?:Battle|Treaty|Conquest|Siege|Expedition)\s+of\s+(?:the\s+)?[A-Z][\w'-]+(?:\s[A-Z][\w'-]+)?)")
YEAR_RE = re.compile(r"\b(\d{3,4}\s?(?:CE|AD|AH|BC))\b|\b((?:first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)"
                     r" year after the Hijrah)", re.I)
PEOPLE = {"soldier": "Soldier", "soldiers": "Soldier", "archer": "Archer", "archers": "Archer",
          "rider": "Rider", "riders": "Rider", "horsemen": "Rider", "blacksmith": "Blacksmith", "merchant": "Merchant"}
ASIDE = re.compile(r"^(imagine|think about|now,? (you|imagine|comes|this is)|so,|well,|yes,|but here'?s|and here'?s|"
                   r"and honestly|just imagine|sounds like|absolutely|trust me|if you enjoyed|because there are)", re.I)
ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "ninth": 9, "tenth": 10}


def auto_place(text: str, prev_place: str) -> str:
    """Where a line happens: a named event or city in it, else a kind of place its words suggest,
    else where the story already is."""
    from .scenery import WORDS, kind_of
    m = EVENT_RE.search(text)
    if m and starts_event(text, prev_place):
        return m.group(1)
    if m:  # only mentioned in passing ("...revenge for Badr"): the story stays where it is
        return prev_place or kind_of(m.group(1))
    for city in ("Makkah", "Madinah", "Mecca", "Medina", "Syria", "Iraq", "Jerusalem", "Damascus", "Yamama", "Arabia"):
        if re.search(rf"\b{city}\b", text):
            return city
    low = f" {text.lower()} "
    strong = ["battlefield", "battle", "army", "night", "home", "shop", "blacksmith", "camp", "tent", "desert", "city",
              "mountain", "sky", "garden", "died", "death"]
    if any(f" {w}" in low for w in strong):
        k = kind_of("", text)
        if k == "parchment":
            return prev_place or "desert"
        return prev_place if prev_place and kind_of(prev_place) == k else k  # same kind of place: stay
    return prev_place or ("desert" if any(any(f" {w} " in low for w in ws) for ws in WORDS.values()) else "")


def starts_event(text: str, prev_place: str) -> bool:
    """Whether a line takes the story to the event it names, or only mentions it."""
    if not EVENT_RE.match(prev_place or ""):
        return True
    m = EVENT_RE.search(text)
    if m and m.group(1).lower() == prev_place.lower():
        return True
    if m and re.search(r"\b(after|revenge|defeat|loss|lost|since|before|like|than|victory|won|remember(ed)?)\b[^.]{0,40}$",
                       text[:m.start()], re.I):
        return False  # "...revenge after its defeat at the Battle of Badr": looking back, not going there
    return bool(re.search(r"\b(took place|happened|began|broke out|came|known as|called|fought at|at the "
                          r"(battle|treaty|conquest|siege)|during the|then came|next)\b", text, re.I))


def auto_label(text: str, prev_place: str = "") -> str:
    m = EVENT_RE.search(text)
    if m and not starts_event(text, prev_place):
        m = None
    if m:
        y = YEAR_RE.search(text)
        if y and y.group(2):
            return f"{m.group(1)}, {ORDINAL[y.group(2).split()[0].lower()]} AH"
        return m.group(1) + (f", {y.group(1)}" if y and y.group(1) else "")
    y = YEAR_RE.search(text)
    if y and y.group(1):
        return y.group(1).upper().replace("  ", " ")
    return ""


def auto_card(text: str) -> tuple[str, str]:
    """A quote or reference in a line becomes a parchment card: (words, reference)."""
    ref = REF_RE.search(text)
    q = re.search(r"[\"“](.{12,220}?)[\"”]", text)
    if q:
        return q.group(1).strip(), ref.group(1) if ref else ""
    if ref:
        return re.sub(r"\s+", " ", text).strip(), ref.group(1)
    return "", ""


def rule_scene(text: str, have: list[str], prev_place: str = "") -> dict:
    low = text.lower()
    reaction = "talking"
    for r, words in RULES:
        if any(w in low for w in words):
            reaction = r
            break
    others = [n for n in names_in(text) if not never_shown(n)][:2]
    if len(others) < 2:  # unnamed people the line talks about
        for w, who in PEOPLE.items():
            if re.search(rf"\b{w}\b", low) and who not in others:
                others.append(who)
                if who in ("Soldier", "Archer", "Rider") and len(others) < 2:
                    others.append(f"{who} Two")
            if len(others) >= 2:
                break
    speaker = "main"
    if others and re.search(r"[\"“].+[\"”]", text) and re.search(r"\b(said|says|replied|told|shouted)\b", low):
        speaker = others[0]
    card, ref = auto_card(text)
    aside = bool(ASIDE.search(text.strip())) and not others and not card
    if aside:  # the narrator talking straight to you: on parchment, like a storybook page
        reaction = {"talking": "pointing"}.get(reaction, reaction) if "?" not in text else "thinking"
    from .scenery import prop_for, wants_map, kind_of
    place = "parchment" if aside else auto_place(text, prev_place)
    prop, number = ("", "") if card else prop_for(text)
    return {"reaction": pick_reaction(reaction, have) if have else reaction, "others": others[:2],
            "speaker": speaker, "place": place, "label": auto_label(text, prev_place), "card": card, "ref": ref,
            "aside": aside, "prop": prop, "number": number,
            "map": bool(not card and not aside and wants_map(text) and kind_of(place, text) == "battlefield")}


def plan_prompt(lines: list[str], main_reactions: list[str], others: list[str], story: dict) -> str:
    rows = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(lines))
    return f"""You are directing a stickman animation of a narrated video. The main character is the
narrator: a stickman who says every line to the camera. Side characters appear when the story is
about them. Plan what is on screen for each numbered line.

For every line give:
- "reaction": the main character's reaction, one of: {", ".join(main_reactions)}.
  Vary it with the meaning: shocked at surprises, thinking at questions, sad at deaths, happy at
  victories, praying at worship, pointing when introducing someone. Mostly "talking" otherwise.
- "others": names of the people physically in this scene (0 to 2), the same spelling every time.
  Only real people from the story, or unnamed ones ("Soldier", "Archer", "Rider"). NEVER show a prophet
  (Muhammad, Musa, Isa, Ibrahim, any prophet) as a character, and don't show Abu Bakr, Umar, Uthman,
  Ali or the other best-known Companions either: they are only mentioned (use a label instead). Known side characters: {", ".join(others) or "none yet"}.
- "speaker": "main", or a side character's name when the line is that person's own words.
- "place": where it happens: a named place or event ("Makkah", "Battle of Uhud") or one of desert,
  battlefield, city, camp, night, home, shop, mountains, meadow, sky - kept the same until the story moves.
  Each place is painted as a full illustrated scene.
- "card": when the line quotes someone or cites a source (a hadith, an ayah), the words to show on a
  parchment scroll, else "". "ref": the source to show under it ("Sahih al-Bukhari"), else "".
- "label": a short on-screen note ("Makkah, 610 CE", "Battle of Uhud") only on lines where the
  time or place changes; otherwise "".

Lines:
{rows}

Answer with only a JSON array of {len(lines)} objects in order, keys reaction, others, speaker,
place, label, card, ref. No other text."""


def plan_scenes(lines: list[str], cast: dict, cfg: dict, story: dict, llm=None, log=print) -> list[dict]:
    """A direction for every line: by the AI writer when it is set up, else by simple rules."""
    have = sorted(cast["main"]) or REACTIONS
    plans: list[dict | None] = [None] * len(lines)
    if llm is not None:
        others = sorted(cast["others"])
        for a in range(0, len(lines), 40):
            chunk = lines[a:a + 40]
            try:
                raw = llm(plan_prompt(chunk, have, others, story), cfg)
                m = re.search(r"\[.*\]", raw, re.S)
                got = json.loads(m.group(0)) if m else []
            except Exception as e:  # noqa: BLE001
                log(f"scene planning by AI failed ({str(e)[:120]}) - using simple rules")
                got = []
            for j, g in enumerate(got[:len(chunk)]):
                if not isinstance(g, dict):
                    continue
                o = [str(n).strip() for n in (g.get("others") or []) if str(n).strip()
                     and not never_shown(str(n))][:2]
                for n in o:
                    if n not in others:
                        others.append(n)
                sp = str(g.get("speaker") or "main").strip()
                plans[a + j] = {"reaction": pick_reaction(reaction_of(str(g.get("reaction") or "talking")), have),
                                "others": o, "speaker": sp if sp in o else "main",
                                "place": str(g.get("place") or "").strip()[:40],
                                "label": str(g.get("label") or "").strip()[:60],
                                "card": str(g.get("card") or "").strip()[:300],
                                "ref": str(g.get("ref") or "").strip()[:60]}
    place = ""
    for i, t in enumerate(lines):
        if plans[i] is None:
            plans[i] = rule_scene(t, sorted(cast["main"]), place)
        if plans[i]["place"] != "parchment" and not plans[i].get("card"):
            place = plans[i]["place"] or place
    return plans  # type: ignore[return-value]


def direct_script(script: dict, cast: dict, cfg: dict, story: dict, llm=None, log=print) -> tuple[dict, bool]:
    """Fill in directions for lines that don't have one yet. Returns (script, changed)."""
    todo = [i for i, l in enumerate(script["lines"]) if not is_direction(l.get("visual", ""))]
    if not todo:
        return script, False
    plans = dict(zip(todo, plan_scenes([script["lines"][i]["text"] for i in todo], cast, cfg, story,
                                        llm=llm, log=log)))
    place = ""
    for i, l in enumerate(script["lines"]):
        if i in plans:
            sc = plans[i]
            sc["place"] = sc["place"] or place  # stay where the story is until it moves
            l["visual"] = format_direction(sc)
        else:
            sc = parse_direction(l.get("visual", ""))
        if sc["place"] != "parchment" and not sc.get("card"):
            place = sc["place"] or place
    log(f"planned {len(todo)} scenes")
    return script, True


# ======================================================================= drawing a scene
def caption_style(e: dict, W: int, H: int) -> dict:
    """Handwritten captions: dark ink with a white edge, the spoken word in red."""
    long = W > H
    return {"caption_font": FONT_NAME, "caption_color": "&H00161616", "caption_highlight": "&H002B39C0",
            "caption_outline_color": "&H00FFFFFF", "caption_outline": 5, "caption_shadow": 0,
            "uppercase": False, "words_per_caption": 4 if long else 3,
            "caption_size": int(e["caption_size"] * (1.35 if long else 1.15)),
            "caption_y": 0.9 if long else 0.8}


def stage(W: int, H: int, kind: str = "") -> dict:
    """Where people stand. In a painted place they stand on its near ground, smaller, like
    characters in a storybook scene; on a card the narrator sits small in the corner."""
    long = W > H
    if kind in ("card", "map"):
        return {"ground": int(H * 0.97), "height": int(H * (0.3 if long else 0.18)), "main_x": W * 0.1,
                "solo_x": W * 0.1, "others_x": [], "max_others": 0}
    if kind and kind != "plain":
        return {"ground": int(H * (0.86 if long else 0.78)), "height": int(H * (0.4 if long else 0.26)),
                "main_x": W * (0.27 if long else 0.3), "solo_x": W * 0.42,
                "others_x": [W * 0.6, W * 0.74, W * 0.88] if long else [W * 0.66, W * 0.86],
                "max_others": 3 if long else 2}
    return {"ground": int(H * (0.80 if long else 0.70)), "height": int(H * (0.52 if long else 0.34)),
            "main_x": W * (0.28 if long else 0.30), "solo_x": W * 0.5,
            "others_x": [W * 0.62, W * 0.80, W * 0.92] if long else [W * 0.68, W * 0.86],
            "max_others": 3 if long else 2}


def _font(cfg: dict, size: int):
    p = Path(cfg["paths"]["fonts"]) / FONT_FILE
    try:
        return ImageFont.truetype(str(p), size)
    except OSError:
        return ImageFont.load_default()


def background(cast: dict, sc: dict, W: int, H: int, style: dict, cfg: dict, cache: Path) -> tuple[str, str]:
    """The scene's picture and its kind: a parchment card for a quote, your own picture for the
    place if you added one, else a painted place (desert, battlefield, city...).
    Places are a little wider than the frame so the camera can pan."""
    from . import scenery
    if sc.get("map"):
        return scenery.battle_map(W, H, cache, sc.get("variant", 0) % 3)[0], "map"
    if sc.get("card"):
        return scenery.card(sc["card"], sc.get("ref", ""), W, H, cache, str(Path(cfg["paths"]["fonts"]) / FONT_FILE),
                            style="arch" if sc.get("ref") else "scroll"), "card"
    place = (sc.get("place") or "").lower()
    src = None
    if place:
        words = set(re.findall(r"\w+", place))
        best = 0
        flat = re.sub(r"\W+", "", place)
        for name, path in cast["backgrounds"].items():
            nflat = re.sub(r"\W+", "", name)
            score = 3 if nflat == flat else 2 if (nflat in flat or flat in nflat) else \
                len(words & set(re.findall(r"\w+", name)))
            if score > best:
                best, src = score, path
    if src:
        key = hashlib.sha1(json.dumps([src, Path(src).stat().st_mtime, W, H]).encode()).hexdigest()[:16]
        out = cache / f"bg_{key}.png"
        if not out.exists():
            cache.mkdir(parents=True, exist_ok=True)
            ImageOps.fit(Image.open(src).convert("RGB"), (int(W * scenery.PAN) // 2 * 2, H), Image.LANCZOS).save(out)
        return str(out), "yours"
    return scenery.picture(sc.get("place", ""), sc.get("text", ""), W, H, cache, variant=sc.get("variant", 0))


def label_picture(text: str, W: int, H: int, cfg: dict, cache: Path) -> tuple[str, int, int, int, int] | None:
    """A handwritten note for the top corner ("Battle of Uhud, 3 AH"), underlined in red.
    Returns (png, x, y, width, height)."""
    text = (text or "").strip()
    if not text:
        return None
    key = hashlib.sha1(f"{text}|{W}|{H}".encode()).hexdigest()[:16]
    out = cache / f"label_{key}.png"
    f = _font(cfg, int(H * (0.075 if W > H else 0.042)))
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    tw = int(probe.textlength(text, font=f))
    pad = max(6, H // 120)
    w, h = tw + pad * 2, int(f.size * 1.45) + pad * 2
    if not out.exists():
        cache.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((pad, pad), text, font=f, fill=(20, 20, 20, 255), stroke_width=max(3, H // 240),
               stroke_fill=(255, 255, 255, 255))
        d.line([(pad, pad + f.size * 1.15), (pad + tw, pad + f.size * 1.1)], fill=(192, 57, 43, 255),
               width=max(3, H // 270))
        im.save(out)
    return str(out), int(W * 0.05) - pad, int(H * 0.06) - pad, w, h


def mark_picture(kind: str, H: int, cfg: dict, cache: Path) -> str:
    """A hand-drawn '!' or '?' that pops up over a character's head."""
    out = cache / f"mark_{kind}_{H}.png"
    if not out.exists():
        cache.mkdir(parents=True, exist_ok=True)
        f = _font(cfg, int(H * 0.11))
        im = Image.new("RGBA", (int(H * 0.09), int(H * 0.14)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.text((im.width / 2, im.height / 2), "!" if kind == "shock" else "?", font=f, anchor="mm",
               fill=(192, 57, 43, 255) if kind == "shock" else (30, 30, 30, 255),
               stroke_width=max(3, H // 260), stroke_fill=(255, 255, 255, 255))
        im.save(out)
    return str(out)


def placements(cast: dict, sc: dict, W: int, H: int, cache: Path, kind: str = "") -> list[dict]:
    """Who stands where: [{who, pics[], x (centre), ground, talking}] - main first."""
    g = stage(W, H, kind)
    others = [o for o in sc.get("others", []) if not never_shown(o)][:g["max_others"]]
    speaker = sc.get("speaker") or "main"
    main_x = g["main_x"] if others else g["solo_x"]
    out = []
    srcs, step, shown = frames_for(cast, "main", sc.get("reaction") or "talking", speaker == "main")
    out.append({"who": "main", "x": main_x, "talking": speaker == "main", "step": step, "walking": shown == "walking",
                "pics": [picture_for(cast, "main", shown, g["height"], cache, k, src=s) for k, s in enumerate(srcs)]})
    xs = g["others_x"][:len(others)] if len(others) > 1 else [W * (0.66 if W > H else 0.74)]
    for name, x in zip(others, xs):
        talking = speaker == name
        srcs, step, shown = frames_for(cast, name, "talking" if talking else "idle", talking)
        pics = [picture_for(cast, name, shown, int(g["height"] * 0.94), cache, j, src=s) for j, s in enumerate(srcs)]
        if name not in cast["others"]:
            # drawn ones face the main character
            flipped = []
            for p in pics:
                fp = Path(p).with_name(Path(p).stem + "_l.png")
                if not fp.exists():
                    ImageOps.mirror(Image.open(p)).save(fp)
                flipped.append(str(fp))
            pics = flipped
        out.append({"who": name, "x": x, "talking": talking, "pics": pics, "step": step, "walking": False})
    for o in out:
        o["ground"] = g["ground"]
    return out


def still(cast: dict, sc: dict, W: int, H: int, style: dict, cfg: dict, cache: Path) -> Image.Image:
    """One frame of a scene (for previews)."""
    bg, kind = background(cast, sc, W, H, style, cfg, cache)
    im = Image.open(bg).convert("RGBA")
    if im.width > W:
        x = (im.width - W) // 2
        im = im.crop((x, 0, x + W, H))
    for p in placements(cast, sc, W, H, cache, kind):
        c = Image.open(p["pics"][0])
        im.alpha_composite(c, (int(p["x"] - c.width / 2), int(p["ground"] - c.height)))
    lab = label_picture(sc.get("label", ""), W, H, cfg, cache)
    if lab:
        im.alpha_composite(Image.open(lab[0]), (max(0, lab[1]), max(0, lab[2])))
    return im.convert("RGB")


def render_scene(cast: dict, sc: dict, W: int, H: int, dur: float, style: dict, cfg: dict,
                 cache: Path, out: str, close: bool = False, prev: dict | None = None) -> str:
    """A short clip of one scene, all moving:
    - characters breathe; whoever speaks bobs (and flips between talking pictures); walk frames play
    - people new to the scene slide in from the side; the main character hops when his reaction changes
    - a red '!' or a '?' pops over his head when shocked or thinking
    - the corner note writes itself in from left to right
    - a new place or chapter starts with a quick fade from white
    - close=True snaps the camera in on the speaker (a camera change)
    `prev` is the scene before ({"others", "reaction", "place"}), to know what is new."""
    prev = prev or {}
    bg, kind = background(cast, sc, W, H, style, cfg, cache)
    places = placements(cast, sc, W, H, cache, kind)
    with Image.open(bg) as im:
        bw = im.width
    inputs = ["-i", bg]
    for p in places:
        for pic in p["pics"]:
            inputs += ["-i", pic]
    amp = H * 0.012
    if bw > W:  # the camera drifts slowly across the painted place, left or right
        right = int(hashlib.sha1(out.encode()).hexdigest(), 16) % 2 == 0
        f = f"t/{dur:.3f}" if right else f"(1-t/{dur:.3f})"
        chains = [f"[0:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba,"
                  f"crop={W}:{H}:x='(iw-{W})*({f})':y=0[b0]"]
    else:
        chains = ["[0:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba[b0]"]
    last, n = "b0", 1
    before = set(prev.get("others") or [])
    reaction_changed = bool(prev) and prev.get("reaction") != sc.get("reaction")
    main_head = None
    for pi, p in enumerate(places):
        phase = pi * 1.7
        if p["talking"]:
            y = f"{p['ground']}-h-{amp:.1f}*abs(sin(t*7.5+{phase:.1f}))"
        else:
            y = f"{p['ground']}-h+{amp * 0.25:.1f}*sin(t*1.6+{phase:.1f})"
        if p["who"] == "main" and reaction_changed:  # a little hop into the new pose
            y += f"-{H * 0.035:.1f}*sin(PI*min(t/0.3,1))"
        x = f"{p['x']:.1f}-w/2"
        if p["who"] != "main" and p["who"] not in before:  # walks on from the right edge
            x = f"{p['x']:.1f}-w/2+{W - p['x'] + W * 0.1:.1f}*pow(1-min(t/0.45,1),3)"
        if p.get("walking"):  # walk a little way across while the walk frames play
            x = f"{p['x']:.1f}-w/2+{W * 0.025:.1f}*t"
            y = f"{p['ground']}-h"
        k = len(p["pics"])
        step = p.get("step") or 0.13
        period = k * step
        for j in range(k):
            src = f"c{n}"
            chains.append(f"[{n}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba[{src}]")
            en = "" if k == 1 else \
                f":enable='gte(mod(t,{period:.4f}),{j * step:.4f})*lt(mod(t,{period:.4f}),{(j + 1) * step:.4f})'"
            nxt = f"b{n}"
            chains.append(f"[{last}][{src}]overlay=x='{x}':y='{y}':eof_action=repeat{en}[{nxt}]")
            last, n = nxt, n + 1
        if p["who"] == "main":
            with Image.open(p["pics"][0]) as im:
                box = im.getchannel("A").getbbox() or (0, 0, im.width, im.height)
                main_head = (p["x"] - im.width / 2 + box[2] * 0.8, p["ground"] - im.height + box[1])
    if kind == "map":  # the red arrow draws itself across the map
        from .scenery import arrow_steps
        steps = arrow_steps(W, H, cache, sc.get("variant", 0) % 3)
        grow = min(2.0, dur * 0.6)
        for k, pic in enumerate(steps):
            inputs += ["-i", pic]
            a0 = 0.3 + grow * k / len(steps)
            a1 = 0.3 + grow * (k + 1) / len(steps) if k < len(steps) - 1 else 99999
            chains.append(f"[{n}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba[a{n}]")
            chains.append(f"[{last}][a{n}]overlay=0:0:eof_action=repeat:enable='between(t,{a0:.3f},{a1:.3f})'[b{n}]")
            last, n = f"b{n}", n + 1
    elif sc.get("prop"):  # a doodled picture of what is said pops up beside the narrator
        from .scenery import prop_picture
        size = int(H * (0.22 if W > H else 0.14))
        pic = prop_picture(sc["prop"], size, cache, sc.get("number", ""), str(Path(cfg["paths"]["fonts"]) / FONT_FILE))
        main = places[0]
        free = [W * 0.68, W * 0.78] if W > H else [W * 0.75]
        px = free[int(hashlib.sha1(out.encode()).hexdigest(), 16) % len(free)] if len(places) == 1 else \
            (main["x"] + min(p["x"] for p in places[1:])) / 2
        py = stage(W, H, kind)["ground"] - stage(W, H, kind)["height"] * 1.05
        inputs += ["-i", pic]
        chains.append(f"[{n}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba[p{n}]")
        # pop: drops in with a small bounce, then floats gently
        chains.append(f"[{last}][p{n}]overlay=x='{px:.0f}-w/2':y='{py:.0f}-h/2-{H * 0.08:.1f}*pow(1-min((t-0.15)/0.35,1),2)"
                      f"*gte(t,0.15)+{H * 0.006:.1f}*sin(t*2.2)':eof_action=repeat:enable='gte(t,0.15)'[b{n}]")
        last, n = f"b{n}", n + 1
    # '!' or '?' over the head
    mark = {"shocked": "shock", "scared": "shock", "thinking": "think", "confused": "think"}.get(sc.get("reaction") or "")
    if mark and main_head:
        inputs += ["-i", mark_picture(mark, H, cfg, cache)]
        chains.append(f"[{n}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba[m{n}]")
        mx, my = main_head
        chains.append(f"[{last}][m{n}]overlay=x='{mx:.0f}':y='{my:.0f}-h*0.6-{H * 0.04:.1f}*sin(PI*min(t/0.25,1))'"
                      f":eof_action=repeat:enable='gte(t,0.12)'[b{n}]")
        last, n = f"b{n}", n + 1
    if close and kind not in ("map", "card"):  # snap in on the speaker over the first few frames, then hold steady
        who = next((p for p in places if p["talking"]), places[0])
        z = 1.25
        cx = min(max(who["x"], W / (2 * z)), W - W / (2 * z))
        cy = min(max(who["ground"] - H / z * 0.36, H / (2 * z)), H - H / (2 * z))
        chains.append(f"[{last}]zoompan=z='1+{z - 1:.3f}*min(on/5,1)':d=1:s={W}x{H}:fps=30:"
                      f"x='{cx:.1f}-iw/zoom/2':y='{cy:.1f}-ih/zoom/2'[zc]")
        last = "zc"
    # corner note, fading and sliding in
    lab = label_picture(sc.get("label", ""), W, H, cfg, cache)
    if lab:
        png, lx, ly, lw, lh = lab
        inputs += ["-i", png]
        chains.append(f"[{n}:v]loop=loop=-1:size=1:start=0,setpts=N/30/TB,format=rgba,"
                      f"fade=t=in:st=0:d=0.5:alpha=1[l{n}]")
        chains.append(f"[{last}][l{n}]overlay=x='{max(0, lx)}-{W * 0.03:.0f}*pow(1-min(t/0.5,1),2)':y={max(0, ly)}"
                      f":eof_action=repeat[b{n}]")
        last, n = f"b{n}", n + 1
    new_place = bool(prev) and (prev.get("place") or "") != (sc.get("place") or "")
    if not prev or new_place or lab:
        chains.append(f"[{last}]fade=t=in:st=0:d={0.4 if not prev else 0.25}:color=white[fd]")
        last = "fd"
    chains.append(f"[{last}]format=yuv420p[v]")
    ff.run([*inputs, "-filter_complex", ";".join(chains), "-map", "[v]", "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-r", "30", "-pix_fmt", "yuv420p", out])
    return out


def make_shots(script: dict, narration: dict, story: dict, style: dict, cfg: dict, pdir: Path,
               work: Path, log=print, progress=None) -> list[dict]:
    """One or more clips per line (a camera change every few seconds, at your samples' pace)."""
    from .story import frame, is_long
    W, H = frame(story)
    cast = load_cast(pdir)
    cache = Path(pdir) / ".work" / "stickman"
    shots_dir = Path(work) / "scenes"
    shots_dir.mkdir(parents=True, exist_ok=True)
    cuts = style.get("cuts_per_min") or (8 if is_long(story) else 16)
    cut_every = max(2.5, 60.0 / max(cuts, 3))
    lines = narration["lines"]
    shots, place, n, prev, placed, last_prop, mapped = [], "", 0, None, [], "", set()
    log(f"drawing {len(lines)} scenes with "
        + (f"your main character ({', '.join(sorted(cast['main']))})" if cast["main"] else "a drawn main character"))
    for i, ln in enumerate(lines):
        d = ln["span"] if "span" in ln else ln["end"] - ln["start"] + (0.12 if i < len(lines) - 1 else 0.6)
        sl = script["lines"][i] if i < len(script["lines"]) else {}
        sc = parse_direction(sl.get("visual", "")) if is_direction(sl.get("visual", "")) else \
            rule_scene(ln["text"], sorted(cast["main"]), place)
        sc["place"] = sc["place"] or place
        sc["text"] = ln["text"]
        if sc.get("prop") and not sc.get("number") and (sc["prop"] == last_prop or (
                placed and placed[-1] == sc["place"] and i % 2)):
            sc["prop"] = ""  # not a picture on every line, and not the same one twice: let lines breathe
        last_prop = sc.get("prop") or last_prop
        if sc.get("map"):  # one map for each battle is enough
            sc["map"] = sc["place"] not in mapped
            mapped.add(sc["place"])
        if sc["place"] != "parchment" and not sc.get("card"):
            place = sc["place"]
        same = [x for x in placed if x == sc["place"]]
        sc["variant"] = (len(same) // 3) % 4  # the same place, painted a little differently every few lines
        placed.append(sc["place"])
        k = max(1, int(round(d / cut_every))) if d > cut_every * 1.4 else 1
        for j in range(k):
            sd = d / k
            out = str(shots_dir / f"scene_{n:04d}.mp4")
            close = (j % 2 == 1) or (k == 1 and sc["reaction"] in ("shocked", "scared", "angry") and i % 2 == 0)
            shot = dict(sc, label=sc["label"] if j == 0 else "")
            render_scene(cast, shot, W, H, sd, style, cfg, cache, out, close=close, prev=prev)
            prev = {"others": sc.get("others") or [], "reaction": sc.get("reaction"), "place": sc.get("place")}
            shots.append({"src": out, "dur": sd})
            n += 1
        if progress:
            progress((i + 1) / len(lines), f"Drawing scenes ({i + 1} of {len(lines)})")
        if (i + 1) % 20 == 0:
            log(f"drew {i + 1}/{len(lines)} scenes")
    return shots
