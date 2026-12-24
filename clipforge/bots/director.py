"""The Director: hears the voiceover and decides what is drawn, second by second.

1. `cut` splits the narration into scenes at natural pauses, at the pace of the chosen look.
2. `plan` fills every scene. With an AI writer set up, the AI stages them in the scene language; without
   one (or where the AI gives nothing usable) the recipes below do: visual metaphors matched to what is said.
3. `clean` checks every scene, whoever wrote it: only things that exist, everything inside the picture,
   action on the spoken word, and nobody drawn who must not be drawn."""
from __future__ import annotations

import json
import math
import re

from . import scenes as sc
from .stickman import NOT_DRAWN, PROPHETS

NAME = "Director"
CLAUSE = {"and", "but", "because", "so", "which", "who", "where", "when", "while", "during", "before", "after", "including", "for", "to", "that", "with", "if", "or"}


def bare(w: str) -> str:
    return re.sub(r"[^\w']+", "", w.lower())


# ======================================================================= 1. cutting
GLUE = CLAUSE | set("""a an the of his her their its my your our in on at by from into onto over under around through between against towards toward upon within without as than like about ibn bin bint abu al was were is are be been being am
had has have having would could should will can may might must did does do not no never very more most less least too also even just still already only nor how what why whose this these those every each any some all both one another
such own same other he she they we you i it there almost nearly simply really actually truly completely extremely especially highly later
mr mrs dr st king queen prophet caliph imam sultan emperor general""".split())


def cut(words: list[dict], total: float, pace: float = 2.7) -> list[dict]:
    """Scenes as {start, end, text, words, of}: they begin on a word, end where a speaker would breathe, are never too short
    to read or too long to stay interesting, and never leave a word or two over. of = the whole sentence a scene is part of."""
    ws = [w for w in words if bare(w["word"])]
    if not ws:
        return [{"start": 0.0, "end": total, "text": "", "words": [], "of": ""}]
    lo, hi = max(1.1, pace * .5), max(3.6, pace * 1.75)
    n = len(ws)
    start = [0.0] + [w["start"] for w in ws[1:]] + [total]
    ends = [bool(re.search(r"[.?!]['\"”]?$", w["word"])) for w in ws]
    ends[-1] = True
    name = [w["word"][:1].isupper() and not (i == 0 or ends[i - 1]) or bare(w["word"]) in ("ibn", "bin", "al") or "al-" in w["word"].lower() for i, w in enumerate(ws)]

    def strength(i):  # how natural a cut before word i is
        p = ws[i - 1]["word"]
        gap = ws[i]["start"] - ws[i - 1]["end"]
        if ends[i - 1]:
            return 3.0 + (.8 if gap > .28 else 0)
        q = 1.7 if re.search(r"[,;:—]$", p) else 0.0
        q += (.8 if gap > .28 else 0) + (.7 if bare(ws[i]["word"]) in CLAUSE else 0)
        if not re.search(r"[,;:—]$", p):
            q -= 3.2 if bare(p) in GLUE else 0
            q -= 4 if name[i - 1] and name[i] else 0  # never inside a name
        return q - (6 if bare(ws[i]["word"]) in ("allah", "ﷺ") or ws[i]["word"].startswith("ﷺ") else 0)

    def odd(i, j):  # a word or two left over from a sentence
        k = j - i
        whole = (i == 0 or ends[i - 1]) and ends[j - 1]
        return 0 if whole or k > 4 else (9, 9, 6, 3, 1)[k]
    best, back = [0.0] + [1e18] * n, [0] * (n + 1)
    for j in range(1, n + 1):
        gain = 3.0 if j == n else strength(j)
        for i in range(j - 1, -1, -1):
            d = start[j] - start[i]
            if d > hi * 1.6 and i < j - 1:
                break
            c = best[i] + ((d - pace) / pace) ** 2 * 2.2 + (6 * (lo - d) if d < lo else 0) + (4 * (d - hi) if d > hi else 0) + odd(i, j) - gain
            if c < best[j]:
                best[j], back[j] = c, i
    cuts, j = [], n
    while j > 0:
        cuts.append((back[j], j))
        j = back[j]
    out = []
    for a, b in reversed(cuts):
        x, y = a, b - 1
        while x > 0 and not ends[x - 1]:
            x -= 1
        while not ends[y]:
            y += 1
        out.append({"start": round(start[a], 3), "end": round(start[b], 3), "text": " ".join(w["word"] for w in ws[a:b]), "words": [dict(w) for w in ws[a:b]],
                    "of": " ".join(w["word"] for w in ws[x:y + 1])})
    return follow(out)


# ----------------------------------------------------------------------- who is who, at every point of the story
PEOPLES = (("quraysh", r"quraysh|\bbadr\b|\buhud\b|\bkhandaq\b|battle of the trench|makkans|makhzum|pagans"),
           ("rebels", r"rebelled|\brebels?\b|ridda|yamama|musaylima|false prophets?|apostas|several tribes"),
           ("byzantine", r"byzantin|\bromans?\b|yarmouk|mu'?tah|heracli"),
           ("persian", r"persian|sasan|walaja|qadisiyya|ctesiphon"),
           ("crusaders", r"crusad|\bfranks?\b|hattin|richard the lion"), ("mongols", r"mongol|hulagu|ain jalut|genghis|tatars?\b"))
LANDS_OF = (("byzantine", r"\bsyria\b|damascus|constantinople"), ("persian", r"\biraq\b|\bpersia\b"))  # only a hint, when nobody has been named yet
PROPHET = r"\bprophet\b(?!s)|\bmessenger\b|ﷺ|\bmuhammad\b(?! (al-fatih|ii|bin qasim|ibn qasim))"
SAD = r"\bdied\b|\bdeath\b|\bkilled\b|painful|passed away|martyr|\bgrief\b|wounded|\bend of his life|final days|\blost (its|their|his) |heartbr|mourn|funeral|buried"
NOBODY = set("""allah islam islamic muslim muslims quran prophet caliph caliphate caliphs battle treaty army empire empires king sultan emperor arab arabs arabia arabian god hijrah ramadan ce ah bc ad
january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday english youtube
makkah mecca madinah medina uhud badr yarmouk syria iraq yamama jordan persia egypt jerusalem damascus baghdad cairo spain andalus africa europe asia india china rome constantinople hudaybiyyah mu'tah walaja
quraysh byzantine byzantines persian persians sasanian roman romans turks mongol mongols crusader crusaders ridda sahih al-bukhari bukhari the this that his her he she they it we you i now so and but then""".split())


def hero_of(text: str) -> str:
    """The person the story is about: the name said most often, or ''."""
    n: dict[str, int] = {}
    prev = "."
    for w in text.split():
        b = bare(w)
        b = re.sub(r"'s$", "", b)
        if w.lstrip("“\"'(")[:1].isupper() and prev[-1:] not in ".?!:" and b not in NOBODY and len(b) > 2 and "-" not in w:
            n[b] = n.get(b, 0) + 1
        prev = w
    best = max(n, key=n.get, default="")
    size = len(text.split())
    return best if n.get(best, 0) >= (3 if size > 250 else 2) or best and size < 120 and re.search(rf"\b{best} (ibn|bin|al-)", text, re.I) else ""


AGAINST = r"\b(fought|fighting|battle|skills|opposition|led|struck|used)\b.{0,24}\bagainst (the muslims|them|islam)|wasn't (even )?a muslim|wasn't fighting alongside|\bagainst the muslims"
PRONOUN = r"\b(he|him|his|himself)\b"


def follow(cuts: list[dict]) -> list[dict]:
    """Walk through the story and note on every scene: whose side the hero is on, who stands against them, and whether
    somebody is being spoken of who must not be pictured ("He then mentioned...", after a line about the Prophet)."""
    full = " ".join(c["text"] for c in cuts)
    low = full.lower()
    hero = hero_of(full)
    islam = len(re.findall(r"muslims?\b|islam|prophet|caliph|sultan|allah\b|quran|mosque|makkah|madinah|hijrah|companions|ramadan|\bibn\b|sahaba|al-[a-z]+", low)) >= 2
    never = bool(hero) and unseen(" " + hero.title() + " ")
    us = "muslims" if islam else "people"
    turned = bool(re.search(r"before (becoming|he became|embracing|accepting)|fought against the muslims|fighting against the muslims", low))
    old = next((s for s, rx in PEOPLES if re.search(rx, low)), "enemy")
    now, foe, back, about, line = us, None, False, "hero", None
    for c in cuts:
        t, of = c["text"].lower(), c["of"].lower()
        if turned and re.search(r"go back|before (he|becoming|she)", of) and not back and not re.search(AGAINST, of):
            back, now = True, old
        if turned and re.search(r"(embraced|accepted|embracing|accepting) islam|(?<!before he )became (a )?muslim|made his decision", of) and not re.search(r"before (he|becoming)", of):
            back, now = False, us
        last = max(((m.start(), s) for s, rx in PEOPLES for m in re.finditer(rx, of)), default=None)
        foe = last[1] if last else foe or next((s for s, rx in LANDS_OF if re.search(rx, of)), None)
        hit = re.search(AGAINST, t) or (re.search(AGAINST, of) and of.find(t[:24]) <= re.search(AGAINST, of).start() and not re.search(r"becoming|\bnow\b|embraced|instead|joining|opposite", t))
        here = old if turned and hit and not re.search(r"instead", of) else now
        # whom is this sentence about? a pronoun carries on from the sentence before
        carried = bool(re.match(r"^\W*((and|but|then|so|now|also|when|as|because|after|perhaps|yes|later) )*(he|his|him)\b", of)) or bool(
            re.search(PRONOUN, of) and not (hero and hero in of) and not re.search(PROPHET, of) and not unseen(c["of"]))  # nobody named: still the one from before
        if of != line:
            line = of
            if not carried:
                first = min([(m.start(), 0, "prophet") for m in [re.search(PROPHET, of)] if m] + [(of.find(n), 1, "never") for n in _unseen_in(c["of"])] + ([(of.find(hero), 2, "hero")] if hero and hero in of else []), default=None)
                about = first[2] if first else about
        named = bool(hero) and hero in t
        others = re.search(r"\b(muslims|companions|army|armies|people|soldiers|enemy|tribes?|archers)\b", t)
        holy = ""
        if re.search(PROPHET, t) or ((re.search(PROPHET, of) or (carried and about == "prophet")) and not named and not others) or (len(t.split()) <= 3 and "allah" in t):
            holy = "prophet"  # (nothing with a figure in it beside His name, either)
        elif not named and (unseen(c["text"]) or (about == "never" and (carried or not others and not (hero and hero in of))) or (unseen(c["of"]) and (about == "never" or re.search(PRONOUN, t)))):
            holy = "named"
        c["who"] = {"us": us, "now": here, "foe": old if here != us or re.search(r"against the muslims", t) else foe or (old if turned else "enemy"), "holy": holy, "ban": never,
                    "hero": bool(hero) and not never and not holy and (named or (about == "hero" and bool(re.search(PRONOUN, t) or hero in of))),
                    "sad": bool(re.search(SAD, of)), "war": islam or bool(re.search(r"battle|army|soldier|war\b|empire", low))}
    return cuts


# ======================================================================= 2. recipes: pictures for what is said
class Ctx:
    """One line of the story, with everything a recipe may ask about it."""

    def __init__(self, scene, i, story):
        self.sc, self.i, self.st = scene, i, story
        self.t = scene["text"].lower()
        self.of = (scene.get("of") or scene["text"]).lower()
        self.dur = scene["end"] - scene["start"]
        who = scene.get("who") or {"us": "muslims" if story["war"] else "people", "now": "muslims" if story["war"] else "people", "foe": "enemy", "holy": "", "hero": False, "sad": False, "war": story["war"]}
        self.us, self.now, self.foe, self.holy, self.hero, self.sad, self.war = (who[k] for k in ("us", "now", "foe", "holy", "hero", "sad", "war"))
        self.v = i + story.get("turn", 0)
        self.flip = bool(self.v % 2)

    def has(self, rx):
        return re.search(rx, self.t)

    def at(self, *stems, default=.25):
        """When one of these words is said, in seconds from the scene's start."""
        for w in self.sc["words"]:
            if any(bare(w["word"]).startswith(s) for s in stems):
                return round(max(0.0, w["start"] - self.sc["start"] - .06), 2)
        return round(min(default, self.dur * .4), 2)

    def x(self, a):
        return round(1 - a if self.flip else a, 3)

    def face(self, a):
        """Someone at a faces the middle."""
        return "left" if self.x(a) > .5 else "right"

    def away(self, a):
        return "right" if self.x(a) > .5 else "left"

    def whose(self):
        """Whose army is meant?"""
        if self.us == "people" or self.has("muslim|companion"):
            return self.us
        named = next((k for k, rx in PEOPLES if re.search(rx, self.t)), None)
        return named or (self.foe if self.has(r"\b(its|their|enemy)\b") or re.search(r"empires?\b|kingdoms?\b", self.of) and "muslim" not in self.of else self.us)

    def one(self, x, size, **k):
        """The person the story is about, as a silhouette; where he can't be shown, his flag stands there."""
        if self.hero:
            return T("rider", x=x, size=size, side=k.pop("side", self.now), **k)
        k = {a: b for a, b in k.items() if a in ("at", "dy")}
        return T("flag", x=x, size=round(size * 1.05, 1), side=self.now, **k)


R: list[tuple] = []


def recipe(name, rx, weight):
    """A recipe gives one or more stagings for lines that match; the freshest one that fits is used."""
    def deco(fn):
        R.append((name, re.compile(rx, re.I), weight, fn))
        return fn
    return deco


T = lambda kind, **k: dict(kind=kind, **k)  # noqa: E731


def S(place, *things, cam="push", **k):
    return dict(place=place, cam=cam, things=[t for t in things if t], **k)


ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15}
NAME = r"(?:(?:Abu|Umm) )?[A-Z][\w'’-]+(?: (?:ibn|bin|bint)(?: (?:Abi|Abu|al))? [A-Z]?[\w'’-]*[A-Z]?[\w'’-]+)+"
PLACE_NAMES = {"Makkah": "city", "Mecca": "city", "Madinah": "town", "Medina": "town", "Damascus": "city", "Jerusalem": "city", "Baghdad": "city", "Cairo": "city", "Constantinople": "city", "Granada": "city", "Cordoba": "city"}
LANDS = ["Syria", "Iraq", "Arabia", "Jordan", "Persia", "Egypt", "Yemen", "Africa", "Spain", "Andalus", "India", "Anatolia", "Palestine", "Khorasan"]


# ---------------------------------------------------------------- dates, names, places
@recipe("date", r"\b(" + "|".join(ORDINAL) + r")\b.{0,12}\byear\b|\b\d{3,4} (ce|ad|ah|bc)\b|\b(in|year|around) \d{3,4}\b", 7.6)
def _(c):
    m = c.has(r"\b(" + "|".join(ORDINAL) + r")\b.{0,12}\byear\b")
    d = c.has(r"\b(\d{3,4}) ?(ce|ad|ah|bc)?\b")
    text = f"{ORDINAL[m.group(1)]} AH" if m and "hijrah" in c.of else f"year {ORDINAL[m.group(1)]}" if m else f"{d.group(1)} {(d.group(2) or 'CE').upper()}"
    a = c.at(m.group(1) if m else d.group(1), default=.5)
    if c.sad:
        return [S("night", T("lamp", x=.5, size=5, out=round(max(1.2, c.dur * .6), 2), at=0), T("label", text=text, x=.5, y=.16, at=a, light=True))]
    return [S("paper", T("timeline", x=.5, size=4.6, up=1.6, text=text, left=(c.v % 5) - 2, at=.05)),
            S("dusk", T("calendar", x=c.x(.4), size=5.2, at=.05), T("big", text=text, x=c.x(.74), y=.3, at=a)),
            S("page", T("timeline", x=.5, size=4.2, up=1.8, text=text, left=(c.v % 5) - 2, at=.05), cam="pan"),
            S("rays", T("hourglass", x=c.x(.32), size=5.2, do="spin", at=.05), T("big", text=text, x=c.x(.68), y=.34, at=a))]


@recipe("names", NAME, 7.9)
def _(c):
    """People who aren't pictured are named on their standards."""
    names = []
    for m in re.finditer(NAME, c.sc["text"]):
        n = re.sub(r"[’']s$", "", m.group(0).rstrip(".,?!;:"))
        if n not in names and not (c.st["hero"] and n.lower().startswith(c.st["hero"])):
            names.append(n)
    if not names:
        return []
    names = names[:3]
    xs = {1: (.5,), 2: (.3, .7), 3: (.2, .5, .8)}[len(names)]
    th = []
    for x, n in zip(xs, names):
        a = c.at(bare(n.split()[0]), default=.2)
        th += [T("flag", side=c.us, x=x, size=5, do="raise", at=a), T("label", text=n, x=x, y=.13, size=1 if len(names) == 1 else .82, at=round(a + .15, 2), max={1: .9, 2: .37, 3: .27}[len(names)])]
    crowd = T("crowd", side=c.us, n=8, x=.5, w=.9, size=2.4, do="look", hold="")
    return [S("desert", *th, crowd if len(names) == 1 else None), S("town", *th, crowd if len(names) == 1 else None), S("dusk", *th)]


ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("x x twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "x"}


def number_in(text: str) -> tuple[int, str, str] | None:
    """The first real number in a line: (value, its first word, the word after it)."""
    ws = re.findall(r"[\w'’,.%-]+", text.lower().replace("-", " "))
    for i, w in enumerate(ws):
        b = w.strip(".,").replace(",", "")
        if re.fullmatch(r"\d+%?", b):
            return int(b.rstrip("%")), b, "percent" if b.endswith("%") else (ws[i + 1].strip(".,") if i + 1 < len(ws) else "")
        if b in ONES or b in TENS or b in ("hundred", "thousand"):
            total, part, j = 0, 0, i
            while j < len(ws):
                q = ws[j].strip(".,")
                if q in ONES:
                    part += ONES[q]
                elif q in TENS:
                    part += TENS[q]
                elif q == "hundred":
                    part = (part or 1) * 100
                elif q in ("thousand", "million"):
                    total, part = total + (part or 1) * (1000 if q == "thousand" else 10 ** 6), 0
                elif not (q == "and" and j + 1 < len(ws) and ws[j + 1].strip(".,") in {**ONES, **TENS}):
                    break
                j += 1
                if ws[j - 1][-1:] in ".,":
                    break
            if total + part >= 4 or (j < len(ws) and ws[j].startswith("percent")):
                return total + part, b, ws[j].strip(".,") if j < len(ws) else ""
    return None


@recipe("number", r"\d|\b(" + "|".join([w for w in ONES if w not in ("zero", "one", "two")] + list(TENS) + ["hundred", "thousand", "percent"]) + r")\b", 5.9)
def _(c):
    n = number_in(c.sc["text"])
    if not n or c.has(r"\b\d{3,4} (ce|ad|ah|bc)\b|\b(in|year|around) \d{3,4}\b|commanders|nine swords|century"):
        return []
    v, word, after = n
    text, a = f"{v:,}" + ("%" if after.startswith("percent") else ""), c.at(bare(word), default=.2)
    big = T("number", text=text, x=.5, y=.3, at=a, red=True, size=min(1.0, 3.2 / max(3, len(text)) + .15))
    if after.startswith(("year", "day", "month", "week", "hour", "minute")):
        return [S("paper", T("calendar", x=c.x(.28), size=5, at=0), dict(big, x=c.x(.7), y=.36, size=.8)), S("dusk", T("hourglass", x=c.x(.28), size=5, do="spin", at=0), dict(big, x=c.x(.7), y=.36, size=.8))]
    if after.startswith(("men", "soldier", "warrior", "people", "muslim", "fighter", "horsem", "troop", "crusader")) or c.has("army|soldiers"):
        s = c.whose()
        return [S("desert", T("crowd", side=s, n=12, x=.5, w=1, size=2.6, do="wait"), dict(big, y=.24)), S("dusk", T("crowd", side=s, n=12, x=.5, w=1, size=2, do="march"), dict(big, y=.26), cam="pull")]
    return [S("rays", dict(big, y=.42)), S("paper", dict(big, y=.42)), S("page", dict(big, y=.42))]


@recipe("place", r"\b(" + "|".join(PLACE_NAMES) + r")\b", 4.2)
def _(c):
    n = next(k for k in PLACE_NAMES if k.lower() in c.t)
    pl, sign = PLACE_NAMES[n], T("label", text=n, x=.5, y=.13, at=c.at(n.lower()))
    out = [S(pl, T("crowd", side="people" if c.foe != "quraysh" or c.us == c.now else "quraysh", n=6, x=.5, do="talk", size=2.6, dy=.04, hold=""), sign, cam="pan"),
           S("map", T("ring", x=.62, size=3.4, up=1.4, at=c.at(n.lower(), default=.5)), T("label", text=n, x=.62, y=.535, at=.1), T("arrow", x=.36, size=3.4, to=1.7, bend=.5, up=2, at=.3))]
    return [S(pl, T("kaaba", x=.5, size=3.2), T("crowd", side="people", n=6, x=.5, do="wait", size=2.2, dy=.06, hold=""), sign), *out] if n in ("Makkah", "Mecca") else out


@recipe("lands", r"\b(" + "|".join(LANDS) + r")\b", 4.4)
def _(c):
    ns = [n for n in LANDS if re.search(rf"\b{n.lower()}\b", c.t)][:2]
    xs = (.5,) if len(ns) == 1 else (.28, .72)
    signs = [T("label", text=n, x=x, y=.2, at=c.at(n.lower())) for n, x in zip(ns, xs)]
    return [S("map", *[T("flag", side=c.us, x=x, size=4.2, do="raise", at=c.at(n.lower(), default=.3)) for n, x in zip(ns, xs)], *signs, cam="push"),
            S("page", T("path_map", x=.5, size=6, at=0), *[dict(t, y=.12) for t in signs]),
            S("desert", T("crowd", side=c.us, n=8, x=c.x(.2), do="march", size=3.2, face=c.face(.1)), *[dict(t, y=.13) for t in signs], cam="follow")]


# ---------------------------------------------------------------- this story's own moments
@recipe("nine", r"\bnine swords?\b|swords? had broken|had broken in his hand", 9)
def _(c):
    if c.has(r"\?|^nine swords"):
        return [S("rays", T("narrator", x=.3, pose="shocked"), T("number", text="9", x=.68, y=.36, at=.15, red=True)), S("paper", T("swords", x=.5, size=5.6, n=9, at=.02), T("number", text="9", x=.5, y=.24, at=.2, red=True, size=.8))]
    if c.has("broke"):
        return [S("dark", T("swords", x=.5, size=5.4, do="break", n=9, left=0, every=round(max(.1, min(.26, (c.dur - .9) / 9)), 2), at=.05), cam="shake")]
    return [S("paper", T("swords", x=.5, size=5.6, n=9, at=.05), T("number", text="9", x=.5, y=.24, at=c.at("nine"), red=True, size=.8))]


@recipe("lastsword", r"yemeni sword|sword remained", 8.6)
def _(c):
    return [S("dusk", T("sword", x=.5, size=6.6, do="drop", at=.1), T("label", text="one Yemeni sword", x=.5, y=.13, at=c.at("yemeni", "remain")))]


@recipe("smith", r"blacksmith|business model|into his shop|\border\b.*looks", 9)
def _(c):
    sm = lambda do, **k: T("man", x=c.x(.28), do=do, size=6, look=2, face=c.face(.28), **k)  # noqa: E731
    if c.has("looks"):
        return [S("room", T("anvil", x=c.x(.45), size=3), sm("look"), T("scroll", x=c.x(.74), size=5, do="slide", at=.1, seal=False), T("mark", text="?", x=c.x(.4), y=.18, at=c.at("looks")))]
    if c.has("business|quiet"):
        return [S("room", T("anvil", x=c.x(.45), size=3), sm("think"), T("chest", x=c.x(.76), size=3.4, at=.1), T("arrow", x=c.x(.76), size=2.4, to=1.2, bend=.4, up=4, at=c.at("business", "reconsider")), T("mark", text="?", x=c.x(.36), y=.16, at=.5))]
    if c.has("shop"):
        return [S("room", T("door", x=c.x(.78), size=6.4, at=0), T("anvil", x=c.x(.45), size=3), sm("turn"), T("mark", text="!", x=c.x(.36), y=.16, at=c.at("shop", default=.8), red=True))]
    return [S("room", T("anvil", x=c.x(.46), size=3), T("man", x=c.x(.3), do="work", hold="", size=6, look=2, face=c.face(.3)), T("sword", x=c.x(.8), size=5, turn=.2, at=c.at("smith", "black")))]


@recipe("title", r"sword of allah|swords of allah|saifullah", 8.2)
def _(c):
    eng, ar = c.has("saifullah"), c.has("swords? of allah")
    th = [T("big", text="Saifullah", x=.5, y=.13, at=c.at("saif")) if eng else None, T("arabic", text="سيف الله", x=c.x(.79), y=.38, at=c.at("sword", default=.8)) if ar else None]
    return [S("rays", T("sword", x=.5, size=6, do="drop", at=.1), *th), S("dusk", T("sword", x=.5, size=5.8, do="drop", at=.1), *th),
            S("dark", T("spotlight", x=.5, size=6.2), T("sword", x=.5, size=4.4, do="drop", at=.15), *[dict(t, light=True, x=.5, y=.12 if t["kind"] == "big" else .27 if eng else .16) for t in th if t]),
            S("page", T("sword", x=c.x(.34), size=5.6, turn=.12, at=.05), *[dict(t, x=c.x(.64)) if t and t["kind"] == "arabic" else t for t in th])]


@recipe("archers", r"archers|remain on a hill|on the hill\b", 8.4)
def _(c):
    if c.has("over|leave|left"):
        return [S("hill", T("crowd", side=c.us, n=4, x=.82, dy=-.31, do="leave", size=2.6, hold="", face="left", at=c.at("over", "believ", default=.3)), T("bubble", x=.24, size=3.2, up=3.4, text="We won?", at=.2))]
    if c.has("remain"):
        return [S("hill", T("crowd", side=c.us, n=4, x=.84, dy=-.31, do="wait", size=2.8, hold="spear", face="left"), T("label", text="Stay on the hill!", x=.34, y=.2, at=c.at("remain", "hill")), T("crowd", side=c.us, n=5, x=.26, size=2.4, do="wait"))]
    return [S("hill", T("crowd", side=c.us, n=4, x=.84, dy=-.31, do="wait", size=2.6, hold="spear", face="left"), T("bow", x=.26, size=4.8, at=c.at("archer")))]


@recipe("may", r"may allah be pleased", 9.5)
def _(c):
    return [S("dusk", T("arabic", text="رضي الله عنه", x=.5, y=.26, at=.15, size=1.3), cam="pull"), S("night", T("light", x=.5, size=4, up=.4), T("arabic", text="رضي الله عنه", x=.5, y=.18, at=.15, light=True, size=1.2))]


# ---------------------------------------------------------------- faith
@recipe("prophet", r"\bprophet\b|\bmessenger of\b|ﷺ", 9.2)
def _(c):
    """He is never drawn: light over the town, his name, the people listening."""
    if c.has(r"\bdeath\b|after the"):
        return [S("night", T("lamp", x=.5, size=4, out=round(max(1.0, c.dur * .5), 2)), T("crowd", side="muslims", n=4, x=.17, w=.28, do="kneel", size=2.6, hold="", face="right"), T("crowd", side="muslims", n=4, x=.83, w=.28, do="kneel", size=2.6, hold="", face="left"))]
    name = T("arabic", text="محمد ﷺ", x=.5, y=.11, at=c.at("muhammad", "ﷺ")) if c.has("muhammad|ﷺ") else None
    return [S("town", T("light", x=.5, size=4.8, up=1.7, do="grow", at=.05), T("crowd", side="muslims", n=6, x=.5, do="wait", size=2.8, hold=""), name),
            S("page", T("light", x=.5, size=6, up=.4, do="grow", at=0), dict(name, y=.42, size=1.5) if name else T("scroll", x=.5, size=4)),
            S("night", T("house", x=.24, size=3), T("house", x=.76, size=2.6), T("palm", x=.88, size=4.4), T("light", x=.5, size=5, up=1.4, do="grow", at=0), dict(name, light=True) if name else None),
            S("dusk", T("palm", x=.14, size=5), T("palm", x=.86, size=4.4), dict(name, y=.24, size=1.4) if name else None, cam="pull")]


@recipe("exile", r"driven out|forced to leave|persecution|exile|fled\b", 8.8)
def _(c):
    walk = None if c.holy == "prophet" else T("crowd", side="muslims", n=4, x=c.x(.42), do="march", size=3, hold="", face=c.away(.7))
    return [S("night", T("gate", x=c.x(.78), size=3.4), walk, T("footprints", x=.14 if c.x(.78) > .5 else .36, size=4.4, dy=.07), None if walk else T("light", x=c.x(.16), size=3.2, up=1.6, do="grow", at=.2), cam="follow"),
            S("dusk", T("gate", x=c.x(.8), size=3), T("footprints", x=.12 if c.x(.8) > .5 else .4, size=5, dy=.06), cam="pull"),
            S("desert", T("house", x=c.x(.84), size=2.4), T("house", x=c.x(.95), size=2), T("palm", x=c.x(.76), size=3), T("crowd", side="muslims", n=6, x=c.x(.42), do="march", size=2.6, hold="", face=c.away(.7)) if walk else T("footprints", x=.2, size=4.6, dy=.05), cam="pull")]


@recipe("spread", r"islam (had |was |has )?(first been preached|continued to spread|spread)|message of islam|growing influence|further .*expansion|strength and growing", 7.8)
def _(c):
    return [S("map", T("lights", x=.5, size=4.6, up=1.2, n=8, at=.05), cam="pull"), S("paper", T("sapling", x=.5, size=6, at=.05)),
            S("city" if "preached" in c.t else "town", T("light", x=.5, size=5, up=2, do="grow", at=.1), T("crowd", side="people", n=6, x=.5, do="look", size=2.6, dy=.05, hold="")), S("paper", T("ripples", x=.5, size=5.4, at=.05))]


@recipe("embrace", r"(embraced|accepted|embracing|accepting) islam|(became|becoming) (a )?muslim|the faith|to be the truth", 7.6)
def _(c):
    if c.has("before he|wasn't"):
        return []
    if c.has("travel"):
        return [S("town", c.one(c.x(.2), 4, do="march", face=c.face(.2)), T("light", x=c.x(.84), size=4, up=2.4, at=.2), T("label", text="Madinah", x=.5, y=.13, at=c.at("madinah")) if "madinah" in c.t else None, cam="follow")]
    him = T("rider", x=c.x(.3), size=3.8, side=c.now, face=c.face(.3)) if c.hero else None
    glow = S("night", T("light", x=c.x(.68), size=5.4, up=1.2, do="grow", at=.1), him or T("footprints", x=.14, size=4, dy=.06))
    door = S("paper", T("door", x=.5, size=7, at=c.at("embrac", "accept", "truth", "faith", default=.1)))
    if c.now != c.us or c.has("truth"):  # not there yet
        return [glow, door, S("dusk", T("bridge", x=.5, size=5, up=.6, at=.05))]
    return [glow, door, S("town", T("crowd", side="muslims", n=7, x=c.x(.62), do="cheer", size=3.2, hold=""), dict(him, x=c.x(.18)) if him else None, T("light", x=c.x(.62), size=3.4, up=3.6, at=.3)), S("dusk", T("bridge", x=.5, size=5, up=.6, at=.05))]


# ---------------------------------------------------------------- battles and armies
def _facing(c, a, b, big=None):
    return S("battlefield", T("banner", side=a, x=.23, size=5.4), T("banner", side=b, x=.77, size=5.4), T("crowd", side=a, n=4, x=.23, size=2.5, face="right"), T("crowd", side=b, n=4, x=.77, size=2.5, face="left"), T("big", text=big, x=.5, y=.12, at=c.at(bare(big))) if big else None, cam="pull")


@recipe("battle of", r"battle of (\w|')+|\bridda wars\b|campaign at \w+", 8)
def _(c):
    m = re.search(r"(?:[Bb]attle of|campaign at) (?:the )?([A-Z][\w'’-]+)|(Ridda) Wars", c.sc["text"])
    n = (m.group(1) or m.group(2)) if m else ""
    if not n:
        return []
    a, big = c.at(bare(n)), T("big", text="Ridda Wars" if n == "Ridda" else n, x=.5, y=.13, at=c.at(bare(n)))
    foe = c.foe
    if n == "Uhud":
        return [S("desert", T("mountain", x=.5, size=4.6, dy=-.04, at=0), big, T("crowd", side="muslims", n=4, x=.2, size=2, face="right"), T("crowd", side="quraysh", n=4, x=.8, size=2, face="left")), S("page", T("mountain", x=.5, size=4.4, up=1, at=0), big)]
    if n == "Badr":
        return [S("battlefield", T("flag", side="quraysh", x=c.x(.7), size=5.4, do="fall", at=a), T("crowd", side="quraysh", n=5, x=c.x(.62), do="retreat", size=3, face=c.face(.6)), T("label", text="Badr", x=c.x(.28), y=.18, at=a))]
    return [dict(_facing(c, c.us, foe, "Ridda Wars" if n == "Ridda" else n)), S("dusk", T("flag", side=c.us, x=.34, size=5, do="raise", at=.1), T("flag", side=foe, x=.66, size=5, do="raise", at=.25), big),
            S("map", T("arrow", x=.32, size=3.6, to=1.6, bend=.4, up=1.6, at=.1, col=[92, 132, 88]), T("arrow", x=.68, size=3.6, to=-1.6, bend=.4, up=1.6, at=.25), T("ring", x=.5, size=3, up=1.2, at=.6), dict(big, y=.16)),
            S("battlefield", T("crowd", side=c.us, n=5, x=.28, do="fight", size=3.6, face="right"), T("crowd", side=foe, n=5, x=.72, do="fight", size=3.6, face="left"), big, cam="shake")]


@recipe("against", AGAINST + r"|facing the|opposite side|fighting is still|confrontation", 6.8)
def _(c):
    a, b = c.us, c.foe
    old = c.now != c.us
    return [S("battlefield", T("crowd", side=a, n=5, x=c.x(.18), w=.36, do="wait", size=3.3, hold="shield", face=c.face(.2)), T("cavalry", side=b, n=3, x=c.x(.76), size=3, do="stand", lead=old and c.hero, face=c.face(.8))),
            S("desert", T("flag", side=a, x=.3, size=5, do="raise", at=.1), T("flag", side=b, x=.7, size=5, do="raise", at=.3), T("crowd", side=a, n=3, x=.2, size=3, face="right"), T("crowd", side=b, n=3, x=.8, size=3, face="left")),
            S("battlefield", T("crowd", side=a, n=5, x=.26, do="fight", size=3.5, face="right"), T("crowd", side=b, n=5, x=.74, do="fight", size=3.5, face="left"), cam="shake"),
            S("camp", T("banner", side=b, x=.42, size=4.4), T("cavalry", side=b, n=2, x=.2, size=2.8), c.one(.76, 4.4, face="left", at=0) if old else T("crowd", side=b, n=4, x=.76, size=3.4, face="left"))]


@recipe("flank", r"around the hill|cavalry attack|flank|struck from behind|from behind\b", 8.8)
def _(c):
    f = c.now if c.now != c.us else c.foe
    lead = c.st["hero"] and c.now != c.us and not c.holy
    if c.has("struck"):
        return [S("desert", T("crowd", side=c.us, n=5, x=c.x(.32), do="wait", size=3.2, hold="shield", face=c.away(.3)), T("cavalry", side=f, n=4, x=c.x(.8), do="run", enter=True, size=3.2, lead=lead, face=c.face(.8), at=c.at("struck", default=.15)), T("bolt", x=c.x(.52), size=3, up=3.6, at=c.at("struck", "behind")), cam="shake")]
    if c.has("cavalry|led"):
        return [S("desert", T("cavalry", side=f, n=4, x=c.x(.2), do="run", size=3.4, lead=lead, face=c.face(.1)), cam="follow")]
    return [S("map", T("crowd", side=c.us, n=4, x=.36, size=2.6, hold="shield", face="left"), T("arrow", x=.56, size=4.4, to=-2.0, bend=.9, up=2, at=c.at("behind", "attack", default=.3)), T("mark", text="!", x=.36, y=.2, at=c.at("behind"), red=True))]


@recipe("surround", r"surround|encircl|trapped|besieg|\bsiege\b|cut (them|him|it) off", 8)
def _(c):
    s = next((k for k, rx in PEOPLES if re.search(rx, c.t)), c.foe)
    return [S("map", T("crowd", side=s, n=4, x=.5, size=2.4, do="look"), *[T("arrow", x=x, size=3.2, to=t, bend=.4, up=u, at=a, col=[92, 132, 88]) for x, t, u, a in ((.2, 1.5, 2.2, .1), (.8, -1.5, 2.2, .3), (.22, 1.4, .2, .5), (.78, -1.4, .2, .65))]),
            S("desert", T("crowd", side=s, n=4, x=.5, size=2.8, do="look", hold="shield"), T("cavalry", side=c.us, n=3, x=.13, size=2.8, face="right"), T("cavalry", side=c.us, n=3, x=.87, size=2.8, face="left"))]


@recipe("burn", r"\b(on fire|burn(ed|ing|t)?|flames|lit the)\b", 7)
def _(c):
    return [S("battlefield", T("fire", x=.2, size=3.4, at=.1), T("fire", x=.44, size=4.6, at=c.at("fire", "burn", "flame", "lit")), T("fire", x=.72, size=3.8, at=.4), T("clouds", x=.5, up=4.6, size=4, at=.5)), S("dark", T("fire", x=.5, size=6.4, at=.1))]


@recipe("collapse", r"collapsed|surrender|was defeated|were defeated|fell apart|fell to", 7.6)
def _(c):
    s = next((k for k, rx in PEOPLES if re.search(rx, c.t)), c.foe)
    return [S("battlefield", T("flag", side=s, x=.5, size=5.6, do="fall", at=c.at("collaps", "surrend", "defeat", "fell")), T("crowd", side=s, n=6, x=c.x(.34), size=3, do="retreat", face=c.face(.3))), S("desert", T("dominoes", x=.5, size=5, n=8, at=.2)),
            S("dusk", T("flag", side=s, x=c.x(.3), size=5, do="fall", at=.3), T("flag", side=c.us, x=c.x(.68), size=5.6, do="raise", at=.7))]


@recipe("revenge", r"revenge|defeat at", 6.6)
def _(c):
    if c.has(NO):  # mercy: the sword is put down
        return [S("dusk", T("sword", x=.5, size=5.4, at=0), T("cross", x=.5, size=5.6, at=c.at("revenge", default=.6))), S("paper", T("scale", x=.5, size=6, tip=.9, left="sword", right="light", at=.05))]
    return [S("camp", T("fire", x=c.x(.18), size=3.6), T("crowd", side=c.foe, n=6, x=c.x(.6), do="march", size=3.5, face=c.away(.6)), cam="follow"), S("dark", T("fire", x=.5, size=6), T("crowd", side=c.foe, n=6, x=.5, size=2.8, dy=.05, do="wait"))]


@recipe("retreat", r"retreat|abandoned", 6.4)
def _(c):
    if c.has("abandon"):
        return [S("desert", T("scroll", x=.5, size=4.4, at=0), T("cross", x=.5, size=4.6, at=c.at("abandon")), T("crowd", side=c.foe, n=4, x=.14, do="leave", size=3, hold="", face="left", at=c.at("abandon"))),
                S("battlefield", T("flag", side=c.us, x=.5, size=5.4, do="fall", at=c.at("abandon")), T("crowd", side=c.foe, n=4, x=.76, do="leave", size=3.2, hold="", face="right", at=c.at("abandon")))]
    return [S("battlefield", T("crowd", side=c.foe, n=6, x=c.x(.6), do="retreat", size=3.3, face=c.face(.6)), T("crowd", side=c.us, n=4, x=c.x(.16), do="cheer", size=3, face=c.face(.1)), cam="follow")]


@recipe("rebels", r"rebelled|\brebels?\b|tribes .*(rebel|refus)", 7.6)
def _(c):
    return [S("desert", T("crowd", side="rebels", n=5, x=.3, do="cheer", size=3.3), T("crowd", side="rebels", n=5, x=.74, do="fight", size=3.3), T("fire", x=.52, size=3, at=c.at("rebel"))), S("map", T("flag", side="rebels", x=.26, size=4, do="raise", at=.2), T("flag", side="rebels", x=.52, size=4, do="raise", at=.5), T("flag", side="rebels", x=.78, size=4, do="raise", at=.8))]


@recipe("not", r"\b(did not|didn't|never|not) (start|turn|want|want to)\b", 7.8)
def _(c):
    if c.has("rebel"):
        return [S("paper", T("flag", side="rebels", x=.5, size=5.4, at=0), T("cross", x=.5, size=6, at=c.at("rebel")))]
    if c.has("turn against"):
        return [S("paper", T("flag", side=c.us, x=.3, size=5, at=0), T("flag", side=c.us, x=.7, size=5, at=0), T("bolt", x=.5, size=4, up=.8, at=.1), T("cross", x=.5, size=3.4, up=1.1, at=c.at("against")))]
    return []


@recipe("fallen", r"all three commanders|one after another|commanders? (are|were) (gone|killed)|(lost its|its lost) (appointed )?|leadership in the middle", 8.8)
def _(c):
    a = c.at("one", "all", "three", "lost", "command", default=.2)
    step = min(.75, max(.35, (c.dur - a - .8) / 3))
    return [S("dusk", *[T("flag", side=c.us, x=x, size=4.6, do="fall", at=round(a + q * step, 2)) for q, x in enumerate((.26, .5, .74))], cam="pull"),
            S("battlefield", T("flag", side=c.us, x=.5, size=5.6, do="fall", at=a), T("crowd", side=c.us, n=6, x=.5, w=.8, size=2.8, do="look", hold="shield")),
            S("dark", T("clouds", x=.5, up=4.4, size=4.6), T("crowd", side=c.us, n=6, x=.5, size=3, do="look", hold="shield"), T("crowd", side=c.foe, n=3, x=.1, size=3, do="fight", face="right"), T("crowd", side=c.foe, n=3, x=.9, size=3, do="fight", face="left")),
            S("dusk", T("helmet", x=.36, size=3.6, at=0), T("flag", side=c.us, x=.64, size=4, do="fall", at=a))]


@recipe("three", r"three (appointed )?commanders", 8.2)
def _(c):
    return [S("desert", *[T("flag", side=c.us, x=x, size=4.8, do="raise", at=round(.1 + q * .3, 2)) for q, x in enumerate((.24, .5, .76))], T("number", text="3", x=.5, y=.2, size=.7, at=c.at("three"))),
            S("dusk", *[T("helmet", x=x, size=2.6, do="drop", at=round(.1 + q * .3, 2)) for q, x in enumerate((.26, .5, .74))])]


@recipe("command", r"stepped forward|took command|appointed khalid|to lead forces|leading commander|commander(s)? protecting", 7.8)
def _(c):
    return [S("battlefield", T("crowd", side=c.us, n=6, x=c.x(.28), do="look", size=3.2, face=c.face(.3)), dict(c.one(c.x(.7), 5, face=c.face(.7), at=c.at("khalid", "stepped", "appoint", default=.15)), enter=True)),
            S("dusk", T("flag", side=c.us, x=c.x(.72), size=5.4, do="raise", at=c.at("command", "lead", default=.3)), c.one(c.x(.36), 4.8, face=c.face(.3), at=0) if c.hero else T("crowd", side=c.us, n=5, x=c.x(.34), size=2.8, do="look")),
            S("hill", dict(c.one(.84, 3.8, face="left", at=0), dy=-.31), T("crowd", side=c.us, n=7, x=.3, size=2.8, face="right", do="look"), fx=.8)]


@recipe("organize", r"organi[sz]ed|withdrawal|bringing the army back", 8)
def _(c):
    if c.has("organi"):
        return [S("battlefield", T("crowd", side=c.us, n=10, x=.5, w=.96, size=3.4, do="wait", hold="shield"), T("flag", side=c.us, x=c.x(.2), size=5.6, do="raise", at=c.at("organ", "reorgan")), cam="pan"), S("map", T("chess", x=.5, size=5.2))]
    if c.has("overwhelm"):
        return [S("dusk", T("wave", x=.3, size=6.4, at=0), T("crowd", side=c.us, n=5, x=.8, size=3, do="wait", hold="shield", face="left"), T("shield", x=.62, size=3, do="drop", at=c.at("overwhelm", default=.8)))]
    return [S("map", T("crowd", side=c.us, n=5, x=c.x(.62), do="march", size=2.8, face=c.away(.4)), T("arrow", x=c.x(.4), size=3.4, to=2.2 if c.flip else -2.2, bend=.9, at=.2, up=2.2, col=[92, 132, 88]), T("crowd", side=c.foe, n=3, x=c.x(.9), size=2.6, face=c.face(.9)))]


@recipe("soldier", r"being a soldier|soldiers?\b", 5)
def _(c):
    if c.has("believe"):
        return [S("town", T("crowd", side=c.us, n=7, x=.5, w=.85, size=3.4, do="think", hold=""), T("mark", text="?", x=.5, y=.18, at=.4))]
    return [S("battlefield", T("man", side=c.us, x=c.x(.22), size=4, do="wait", hold="shield", face=c.face(.2)), T("crowd", side=c.foe, n=9, x=c.x(.72), w=.5, size=3.4, do="march", face=c.face(.8)), T("clouds", x=c.x(.7), up=4.4, size=4)),
            S("dusk", T("helmet", x=c.x(.3), size=3.4, at=0), T("crowd", side=c.foe, n=6, x=c.x(.74), size=2, dy=-.03, do="march", face=c.face(.8)))]


@recipe("banner taken", r"banner had been taken|the banner", 8.6)
def _(c):
    return [S("battlefield", T("flag", side=c.us, x=.5, size=6.4, do="raise", at=c.at("banner", "taken")), T("crowd", side=c.us, n=6, x=.5, do="look", size=2.8))]


@recipe("victory", r"went well|well for the muslims|victory|victories|triumph|\bwon\b", 6)
def _(c):
    if c.has("not|behind|isn't"):
        return []
    return [S("desert", T("sun", x=.5, up=3, size=4, do="grow"), T("crowd", side=c.us, n=7, x=.5, do="cheer", size=3.4)), S("rays", T("flag", side=c.us, x=.5, size=6, do="raise", at=.1), T("crowd", side=c.us, n=8, x=.5, w=.9, do="cheer", size=2.6, at=.15)),
            S("dusk", *[T("flag", side=c.us, x=x, size=z, do="raise", at=a) for x, z, a in ((.2, 3.8, .3), (.36, 4.4, .15), (.52, 5.2, 0), (.68, 4.4, .2), (.84, 3.8, .35))], cam="pull"), S("battlefield", T("flag", side=c.foe, x=c.x(.7), size=5, do="fall", at=c.at("victor", "won")), T("flag", side=c.us, x=c.x(.3), size=5.6, do="raise", at=round(c.at("victor", "won") + .3, 2)), T("crowd", side=c.us, n=5, x=c.x(.28), size=2.6, do="cheer"))]


@recipe("looked like", r"successful battle became|(painful|difficult) .*moment", 7)
def _(c):
    if c.has("looked like"):
        return [S("desert", T("sun", x=.3, up=3.4, size=3.4), T("clouds", x=.62, up=4, size=4.6, do="slide", at=c.at("became", "difficult", default=1)), T("crowd", side=c.us, n=7, x=.5, size=2.8, do="look"))]
    return [S("dark", T("clouds", x=.5, up=4.2, size=4.8), T("flag", side=c.us, x=c.x(.82) if c.x(.82) < .5 else .66, size=4.4, do="fall", at=.3), T("crowd", side=c.us, n=5, x=c.x(.34) if c.x(.82) > .5 else .76, w=.4, size=2.8, do="kneel", hold=""))]


@recipe("pressure", r"under pressure|from a direction|hadn't expected|situation changed", 6.6)
def _(c):
    if c.has("changed"):
        return [S("desert", T("dominoes", x=.5, size=5, at=c.at("changed", default=.3), n=8), cam="shake"), S("paper", T("scale", x=.5, size=6.2, tip=-.9, left="stones", right="light", at=.1))]
    return [S("dark", T("crowd", side=c.us, n=6, x=.5, size=3.2, do="wait", hold="shield"), T("arrow", x=.2, size=2.6, to=1.4, up=1.6, at=.2), T("arrow", x=.8, size=2.6, to=-1.4, up=1.6, at=.45), cam="shake"),
            S("map", T("crowd", side=c.us, n=4, x=.5, size=2.6, hold="shield"), T("arrow", x=.76, size=3.6, to=-1.6, bend=.7, up=1.6, at=c.at("direction", "expect", "pressure"))),
            S("dusk", T("wave", x=.28, size=6, at=0), T("crowd", side=c.us, n=5, x=.8, size=2.8, hold="shield", face="left"))]


@recipe("notice", r"noticed an? |opportunit|he saw that|no longer .*guard|position protecting", 7.6)
def _(c):
    if c.has("guard"):
        return [S("hill", T("spotlight", x=.84, size=3.4, dy=-.31), T("crowd", side=c.us, n=5, x=.28, size=2.6, do="wait", hold="shield", face="left"), T("mark", text="!", x=.84, y=.2, at=c.at("no", "guard"), red=True, size=1.5), fx=.8)]
    if c.has("position"):
        return [S("hill", T("crowd", side=c.us, n=5, x=.3, size=2.8, do="wait", face="left"), T("ring", x=.84, size=3.6, dy=-.3, at=c.at("position")), T("crowd", side=c.us, n=2, x=.84, dy=-.31, size=2.4, hold="spear"), fx=.75)]
    if c.has("create"):
        return [S("paper", T("chess", x=.5, size=6)), S("road", T("door", x=.5, size=5.4, at=c.at("opportun")))]
    return [S("hill", dict(c.one(.8, 3.6, face="left", at=0), dy=-.31), T("mark", text="!", x=.66, y=.16, at=c.at("notic", "opportun", "saw"), size=1.5, red=True), T("crowd", side=c.us, n=4, x=.24, size=2.4, do="look", hold="", face="left"), fx=.8)]


@recipe("defend", r"defen[sc]e|protect", 5.4)
def _(c):
    return [S("battlefield", T("crowd", side=c.us, n=8, x=.5, w=.9, do="wait", hold="shield", size=3.6), T("shield", x=.5, up=3.6, size=2.6, do="drop", at=c.at("defen", "protect"))), S("paper", T("shield", x=.5, size=6, do="drop", at=.1), T("arrow", x=.22, size=2.4, to=1, up=2.4, at=c.at("defen", "protect", default=.5)), T("arrow", x=.78, size=2.4, to=-1, up=3, at=round(c.at("defen", "protect", default=.5) + .25, 2)))]


@recipe("march", r"march|sent an army|expedition|were returning|began campaigning|several important campaigns", 6.2)
def _(c):
    s = c.us
    to = "city" if c.has("makkah|mecca|return") else "desert"
    sign = next((T("label", text=n, x=.5, y=.13, at=c.at(n.lower())) for n in PLACE_NAMES if n.lower() in c.t), None)
    return [S(to, T("crowd", side=s, n=9, x=c.x(.22), w=.7, do="march", size=3.2, face=c.face(.1)), sign, cam="follow"), S("road", T("crowd", side=s, n=8, x=.5, w=.6, do="march", size=3.4), T("sun", x=.5, up=4, size=2.6, do="grow")),
            S("dusk", T("cavalry", side=s, n=5, x=c.x(.2), do="march", size=2.6, face=c.face(.1)), cam="pull"), S("page", T("path_map", x=.5, size=6.2, at=0), T("flag", side=s, x=.86, size=3, up=2, do="raise", at=1.2))]


@recipe("enter", r"\benter(ing)?\b|groups entering|conquest", 7.4)
def _(c):
    return [S("desert", T("gate", x=.5, size=4.2, open=True), T("crowd", side=c.us, n=6, x=.5, do="wait", size=2.6, dy=.05, hold="flag" if c.v % 2 else None)),
            S("map", T("ring", x=.5, size=3, up=1.4, at=0), *[T("arrow", x=x, size=2.8, to=t, bend=.3, up=u, at=a, col=col) for x, t, u, a, col in ((.2, 1.4, 2.6, .15, None), (.8, -1.4, 2.6, .3, None), (.26, 1.3, .6, .45, [92, 132, 88]), (.76, -1.3, .6, .6, None))]),
            S("city", T("crowd", side=c.us, n=7, x=c.x(.24), do="march", size=3, face=c.face(.2)), T("label", text="Makkah", x=.5, y=.13, at=c.at("makkah", default=.4)) if c.has("makkah|city") else None, cam="follow")]


@recipe("joined", r"joining them|on their side|wasn't alone|alongside", 6.8)
def _(c):
    if c.now != c.us:
        return [S("desert", T("crowd", side=c.us, n=5, x=c.x(.24), size=3.2, hold=""), c.one(c.x(.78), 4.2, face=c.away(.8), at=0), T("cross", x=.5, size=3.6, up=1.6, at=c.at("alongside", "wasn")))]
    come = dict(c.one(c.x(.2), 4.2, at=.1, face=c.face(.2)), enter=True)
    if c.has("alone"):
        return [S("road", T("cavalry", side=c.us, n=2, x=c.x(.74), size=3.4, face=c.away(.7)), c.one(c.x(.34), 4, face=c.face(.3), at=0))]
    return [S("town", T("crowd", side=c.us, n=6, x=c.x(.68), size=3.4, do="cheer" if "join" in c.t else "wait", hold=""), come, cam="follow"), S("battlefield", T("crowd", side=c.us, n=8, x=.5, w=.95, size=3, do="wait"), dict(c.one(.5, 4.6, at=0)), T("flag", side=c.us, x=c.x(.14), size=5)), S("desert", T("cavalry", side=c.us, n=4, x=c.x(.3), do="march", size=3.4, lead=c.hero, face=c.face(.1)), cam="follow")]


@recipe("army", r"\barmy\b|\barmies\b|\bforces\b|troops", 4)
def _(c):
    s = c.whose()
    return [S("desert", T("crowd", side=s, n=9, x=c.x(.28), w=.8, do="march", size=3.5, face=c.face(.2)), T("flag", side=s, x=c.x(.88), size=4.8), cam="follow"), S("camp", T("crowd", side=s, n=9, x=.5, w=.92, do="wait", size=3.6), cam="pull"),
            S("dusk", T("crowd", side=s, n=10, x=.5, w=.96, size=2.4, do="wait", hold="spear"), T("flag", side=s, x=.5, size=5), cam="pull"), S("desert", T("cavalry", side=s, n=5, x=c.x(.24), do="march", size=3, face=c.face(.1)), cam="follow")]


@recipe("battle", r"\bbattles?\b|battlefields?\b|warfare|\bfighting\b|\bwars?\b|conflicts?\b", 3.6)
def _(c):
    a, b = c.us, c.foe
    return [S("battlefield", T("crowd", side=a, n=5, x=.28, do="fight", size=3.5, face="right"), T("crowd", side=b, n=5, x=.72, do="fight", size=3.5, face="left"), cam="shake"),
            S("battlefield", T("shield", x=.4, size=5, do="drop", at=.1), T("sword", x=.63, size=6, turn=.35, do="drop", at=c.at("battle", "fight", "war", default=.4))),
            S("dusk", T("flag", side=a, x=.34, size=4.8), T("flag", side=b, x=.66, size=4.8), T("crowd", side=a, n=3, x=.22, size=2, do="wait"), T("crowd", side=b, n=3, x=.78, size=2, do="wait", face="left")),
            S("desert", T("cavalry", side=b, n=4, x=c.x(.74), do="stand", size=2.8, face=c.face(.7)), T("crowd", side=a, n=4, x=c.x(.18), do="wait", size=3.2, hold="shield", face=c.face(.2)), cam="pull"),
            S("battlefield", T("helmet", x=c.x(.3), size=3, at=0), T("sword", x=c.x(.6), size=5, turn=.2, at=.1), T("flag", side=a, x=c.x(.82), size=4.4)), S("map", T("chess", x=.5, size=5.4))]


@recipe("empire", r"empires?\b|kingdoms?\b|powers? of|enormous resources|traditions|its army had|resources", 6.4)
def _(c):
    s = c.foe if c.foe in ("byzantine", "persian") else "byzantine"
    if c.has("byzantin.*(sasan|persia)"):
        b, p = c.at("byzantin"), c.at("sasan", "persia", default=1.2)
        return [S("map", T("crown", x=.27, size=3.6, do="drop", at=b), T("crown", x=.73, size=3.6, do="drop", at=p), T("label", text="Byzantine", x=.27, y=.2, at=b), T("label", text="Persian", x=.73, y=.2, at=round(p + .1, 2)))]
    if c.has("two major|two great"):
        return [S("dusk", T("flag", side="byzantine", x=.3, size=6, do="raise", at=.1), T("flag", side="persian", x=.7, size=6, do="raise", at=.4), T("crowd", side=c.us, n=5, x=.5, size=1.8, dy=.05))]
    if c.has("not small|small"):
        return [S("paper", T("crown", x=.24, size=1.6, at=0), T("cross", x=.24, size=2.2, at=c.at("not", default=.4)), T("crown", x=.66, size=5.6, do="drop", at=c.at("kingdom", default=.8)))]
    if c.has("resources|enormous"):
        return [S("palace", T("chest", x=c.x(.3), size=4.4, at=c.at("enormous", "resourc")), T("crowd", side=s, n=6, x=c.x(.7), size=3.2, hold="spear")), S("paper", T("chest", x=.5, size=5.6, at=.05))]
    if c.has("army|armies|warfare|experience"):
        return [S("battlefield", T("crowd", side=s, n=10, x=.5, w=.98, size=3.4, do="wait", hold="spear"), T("flag", side=s, x=.5, size=5.6), cam="pan"), S("desert", T("cavalry", side=s, n=5, x=.5, size=3, do="march"), cam="follow")]
    return [S("palace", T("crown", x=.5, size=4.6, up=1.6, do="drop", at=.15), T("crowd", side=s, n=6, x=.5, size=3, hold="spear"), cam="pull"), S("palace", T("banner", side=s, x=.5, size=6), T("crowd", side=s, n=9, x=.5, size=3.2, w=.95)),
            S("desert", T("man", side=c.us, x=.14, size=2.4, face="right", do="look"), T("crowd", side=s, n=8, x=.66, size=4.2, w=.62, face="left"), cam="pull"), S("dusk", T("gate", x=.5, size=4, at=0), T("flag", side=s, x=.5, size=4, up=3.6))]


# ---------------------------------------------------------------- what happens to people
@recipe("news", r"\bnews\b|informed\b|\bletter\b|reached madinah", 6.4)
def _(c):
    run = T("man", side=c.us, x=c.x(.12), do="run", size=4.4, face=c.face(.1)) if not c.holy else T("cavalry", side=c.us, n=2, x=c.x(.1), do="run", size=2.6, face=c.face(.1))
    return [S("town", run, T("letter", x=c.x(.76), size=3.2, up=2.6, do="slide", at=c.at("news", "inform", "reach")), cam="follow"), S("town", T("crowd", side=c.us, n=8, x=.5, w=.9, size=3.2, do="look", hold=""), T("letter", x=.5, size=2.8, up=4, do="drop", at=.2))]


@recipe("removed", r"\bremoved\b|\breplace\b|placed in command", 7.4)
def _(c):
    if c.has("placed"):
        return []
    return [S("dusk", T("helmet", x=c.x(.34), size=3.8, do="drop", at=c.at("remov", "replac", default=.2)), T("flag", side=c.us, x=c.x(.7), size=5, at=0)), S("paper", T("letter", x=.5, size=5, do="drop", at=.1), T("stamp", text="Removed", x=.5, y=.24, at=c.at("remov", "replac", default=.8))),
            S("battlefield", T("flag", side=c.us, x=c.x(.66), size=5.4, do="slide", at=c.at("remov", "replac")), T("crowd", side=c.us, n=5, x=c.x(.3), size=2.8, do="look", hold=""))]


@recipe("placed", r"placed in command|became the first caliph|first caliph", 8.4)
def _(c):
    m = re.search(NAME + r"|Abu Bakr", c.sc["text"])
    return [S("town", T("flag", side="muslims", x=.5, size=4.8, do="raise", at=c.at("placed", "first", "command")), T("crowd", side="muslims", n=8, x=.5, w=.9, do="look", size=2.6, hold=""), T("label", text=m.group(0), x=.5, y=.12, at=.15) if m else None)]


@recipe("death", r"\bdied\b|passed away|end of his life|\bdeaths? of|final days|\bwere killed", 7.8)
def _(c):
    y = c.has(r"\b(\d{3,4}) ?(ce|ad|ah)?\b")
    y = T("label", text=f"{y.group(1)} {(y.group(2) or '').upper()}".strip(), x=.5, y=.14, at=c.at(y.group(1))) if y else None
    return [S("night", T("lamp", x=.5, size=4.6, out=round(max(1.1, c.dur * .6), 2), at=0), dict(y, light=True) if y else None), S("dusk", T("sword", x=.5, size=4.6, at=0), T("helmet", x=c.x(.74), size=2.6, at=0), y, cam="pull"), S("dusk", T("flag", side=c.us, x=.5, size=5.4, do="fall", at=c.at("died", "passed", "end", "death", default=.5)), cam="pull"),
            S("page", T("quill", x=.5, size=4.6, at=.05), T("lamp", x=c.x(.8), size=2.4, at=0))]


@recipe("wounds", r"wounded|scars|how much of his body", 8)
def _(c):
    return [S("dusk", T("shield", x=.5, size=5.2, at=0), T("arrow", x=.36, size=2.2, to=.9, up=2.4, at=c.at("wound", "scar", "body", default=.4)), T("arrow", x=.62, size=2.2, to=-.8, up=3.4, at=round(c.at("wound", "scar", "body", default=.4) + .3, 2))), S("room", T("shield", x=c.x(.34), size=4, at=0), T("sword", x=c.x(.6), size=5, turn=.15, at=0), T("lamp", x=c.x(.82), size=2.4, at=0))]


@recipe("human", r"human being|deeply human|emotional|\blove[ds]?\b|\bheart\b", 6.8)
def _(c):
    return [S("dusk", T("heart", x=.5, size=5, at=c.at("human", "emotion", "love", "heart", default=.1))), S("dark", T("spotlight", x=.5, size=6.2), T("heart", x=.5, size=3.6, up=.6, at=.25)), S("paper", T("helmet", x=c.x(.32), size=3.6, at=0), T("heart", x=c.x(.68), size=3.8, up=.6, at=c.at("human", "emotion", default=.5)))]


@recipe("grew", r"grown up|grew up|environment", 7)
def _(c):
    s = c.now if c.now != "people" else "people"
    if c.hero:  # growing up is told by what grows around him: he himself is never a figure among others
        return [S("desert", T("sapling", x=c.x(.24), size=4.8, at=0), T("cavalry", side=s, n=3, x=c.x(.68), size=3.2, at=.1)), S("camp", T("cavalry", side=s, n=3, x=c.x(.3), size=3), T("crowd", side=s, n=4, x=c.x(.76), size=3, do="fight", at=.3))]
    return [S("desert", T("man", side=s, x=.16, size=2.2, look=3), T("man", side=s, x=.34, size=3.4, at=.45, look=3), T("man", side=s, x=.55, size=4.6, at=.9, look=3), T("cavalry", side=s, n=2, x=.84, size=2.8))]


@recipe("family", r"family|wealthy|well-connected|\bclan\b|powerful .*tribe|respected", 7)
def _(c):
    s = c.now if c.now in ("quraysh", "muslims") else "people"
    if c.has("clan|tribe"):
        return [S("city", T("banner", side=s, x=.5, size=4.4, **({"text": "MAKHZUM"} if "makhzum" in c.t else {})), T("crowd", side=s, n=7, x=.5, w=.9, size=3, hold="")), S("town", T("crowd", side=s, n=9, x=.5, w=.95, size=3.4, do="talk", hold=""))]
    return [S("palace", T("chest", x=c.x(.24), size=3.8, do="drop", at=c.at("wealth", default=.6)), T("crowd", side=s, n=5, x=c.x(.68), size=3.8, hold=""))]


@recipe("suddenly", r"suddenly decided|become a .* one day", 6.6)
def _(c):
    if c.has("become"):
        return [S("paper", T("man", side="people", x=.28, size=5, look=4, do="point"), T("helmet", x=.68, size=4, do="drop", at=c.at("command", "become")))]
    return [S("room", T("man", side="people", x=.36, size=5.6, look=4, do="think"), T("light", x=.62, size=3, up=4, at=c.at("sudden", "decid"))), S("rays", T("man", side="people", x=.5, size=6, look=4, do="point"), T("mark", text="!", x=.68, y=.18, at=c.at("sudden"), red=True))]


# ---------------------------------------------------------------- ideas
@recipe("changed", r"everything changed|life (had )?changed|how much had changed|remarkable change|imagine the change|changed the balance|changed completely", 7)
def _(c):
    a = c.at("chang", default=.4)
    if c.has("balance"):
        return [S("map", T("scale", x=.5, size=6, tip=.9, left="stones", right="light", at=.1))]
    return [S("paper", T("scale", x=.5, size=6.2, tip=.9, left="sword", right="light", at=.1)), S("page", T("flag", side=c.st["old"], x=.26, size=5, do="fall", at=.15), T("arrow", x=.5, size=4, to=.9, up=2, bend=.4, at=.4), T("flag", side=c.us, x=.74, size=5, do="raise", at=a)) if c.st["old"] != c.us else S("desert", T("dominoes", x=.5, size=5, n=8, at=a)),
            S("desert", T("dominoes", x=.5, size=5, n=8, at=min(a, .5))), S("paper", T("ripples", x=.5, size=5.4, at=max(.05, a - .3))), S("dusk", T("bridge", x=.5, size=5, up=.6, at=.05)), S("paper", T("sapling", x=.5, size=6, at=.05))]


@recipe("decide", r"reconsider|made his decision|turning point|\bdecisions?\b|\bchoices?\b|wrong side|which way", 6.4)
def _(c):
    pick = "right" if c.flip else "left"
    return [S("road", T("fork", x=.5, size=6.2, pick=pick, at=.05), T("mark", text="?", x=.5, y=.11, at=c.at("reconsider", "decision", "choice", "wrong", default=.6))), S("night", T("door", x=c.x(.68), size=5.6, at=c.at("decision", "turning", "reconsider", default=.3)), c.one(c.x(.3), 3.8, face=c.face(.3)) if c.hero else T("footprints", x=.16, size=4, dy=.06)),
            S("desert", T("footprints", x=.1, size=5, dy=.05), T("arrow", x=.62, size=4, to=-1.8, bend=.9, up=1.6, at=c.at("wrong", "turning", "reconsider"))), S("paper", T("scale", x=.5, size=6, tip=-.5 if c.flip else .6, left="stones", right="light", at=.05))]


@recipe("realize", r"reali[sz]e|recogni[sz]e|understood that his|understand\b|awareness", 5.2)
def _(c):
    return [S("paper", T("puzzle", x=.5, size=6, at=max(0, c.at("reali", "recogni", "underst", "aware") - .5))), S("rays", T("light", x=.5, size=6, up=.6, do="grow", at=c.at("reali", "recogni", "underst", "aware"))),
            S("night", T("light", x=c.x(.7), size=4.4, up=2, do="grow", at=c.at("reali", "recogni", "underst", "aware")), c.one(c.x(.32), 4, face=c.face(.3)) if c.hero else T("crowd", side=c.us, n=5, x=c.x(.3), size=3, do="look", hold="")), S("dark", T("magnifier", x=.5, size=6, up=.4), T("path_map", x=.5, size=5, up=.6) if False else None)]


@recipe("away", r"further away|continued opposition|opposition to", 9.4)
def _(c):
    return [S("road", T("light", x=.5, size=3.4, up=4, at=0), T("footprints", x=.22, size=5, dy=.04), cam="pull"), S("night", T("light", x=.8, size=3.6, up=2.6, at=0), T("arrow", x=.4, size=4.4, to=-2.2, up=1.4, at=.3)), S("dark", T("wall", x=.4, size=5, at=0), T("light", x=.82, size=4, up=1.6, at=.2))]


@recipe("important", r"important\b|major\b|decisive|essential|\bkey\b|defining|one of the most", 3.4)
def _(c):
    a = c.at("important", "major", "decisive", "essential", "key", "defin", "most")
    return [S("rays", T("key", x=.5, size=5.6, at=a)), S("dark", T("spotlight", x=.5, size=6.4, at=0), T("flag", side=c.now, x=.5, size=4.6, do="raise", at=a)), S("map", T("flag", side=c.now, x=.58, size=3.6, up=1, do="raise", at=.1), T("ring", x=.62, size=4.4, up=.8, at=a)),
            S("paper", T("ripples", x=.5, size=5.4, at=max(.02, a - .35))), S("page", T("magnifier", x=.5, size=6, at=.05)), S("desert", T("dominoes", x=.5, size=4.8, n=7, at=a)), S("paper", T("puzzle", x=.5, size=5.8, at=max(0, a - .5)))]


@recipe("explain", r"different explanations|explanation|misunderstood|might be wondering|wondering why|\bwhy would\b|why\b.*\?|popular claim|treated carefully|statistic|documented", 7.2)
def _(c):
    if c.has("claim|careful"):
        return [S("page", T("scroll", x=.42, size=5.4, at=0, seal=False), T("magnifier", x=.62, size=4.4, up=1, at=c.at("careful", "claim")))]
    if c.has("statistic|documented"):
        return [S("page", T("scroll", x=c.x(.4), size=5.6, do="draw", at=.05), T("mark", text="?", x=c.x(.74), y=.28, at=c.at("statistic", "perfect"), size=1.8, red=True))]
    if c.has("wonder|why"):
        return [S("rays", T("narrator", x=.5, pose="thinking"), T("mark", text="?", x=.3, y=.24, at=.35, size=1.3), T("mark", text="?", x=.71, y=.2, at=.65, size=1.6, red=True)), S("dark", T("crowd", side=c.us, n=5, x=.5, do="look", size=3.2, hold=""), T("mark", text="?", x=.3, y=.26, at=.3, light=True), T("mark", text="?", x=.7, y=.2, at=.6, size=1.5, red=True)), S("paper", T("puzzle", x=.44, size=6, missing=True, at=0), T("mark", text="?", x=.78, y=.2, at=.5, size=1.5, red=True))]
    return [S("paper", T("puzzle", x=.44, size=6, missing=True, at=0), T("mark", text="?", x=.76, y=.2, at=.6, size=1.5, red=True)), S("page", T("scroll", x=.3, size=4.4, do="slide", at=.05, seal=False), T("scroll", x=.7, size=4.4, do="slide", at=.4, seal=False), T("mark", text="?", x=.5, y=.2, at=.8, red=True)), S("paper", T("knot", x=.5, size=5.6, at=0), T("mark", text="?", x=.72, y=.22, at=.5, red=True)), S("page", T("scroll", x=.4, size=5.4, at=0, seal=False), T("magnifier", x=.62, size=4.4, up=1, at=.4))]


@recipe("nobody", r"nobody knows|what will happen|how did he go|so how\b|what happened", 6.8)
def _(c):
    return [S("dark", T("crowd", side=next((k for k, rx in PEOPLES if re.search(rx, c.t)), c.us), n=5, x=.5, do="look", size=3.4), T("clouds", x=.5, up=4.2, size=4.2, do="float", at=.1), T("mark", text="?", x=.28, y=.24, at=.4, light=True), T("mark", text="?", x=.7, y=.18, at=.75, size=1.5, red=True)),
            S("paper", T("knot", x=.5, size=5.6, at=0), T("mark", text="?", x=.72, y=.22, at=.4, size=1.5, red=True)), S("rays", T("narrator", x=.5, pose="thinking"), T("mark", text="?", x=.3, y=.24, at=.35, size=1.3), T("mark", text="?", x=.71, y=.2, at=.65, size=1.6, red=True)),
            S("battlefield", T("helmet", x=.5, size=3.4, at=0), T("mark", text="?", x=.66, y=.3, at=.3, size=1.5, red=True))]


@recipe("twist", r"\btwist\b|here's something|what makes the story interesting|interesting part", 6)
def _(c):
    return [S("rays", T("narrator", x=.5, pose="shocked"), T("mark", text="!", x=.72, y=.22, at=.3, size=1.5, red=True)), S("paper", T("knot", x=.5, size=5.8, at=0), T("mark", text="!", x=.7, y=.2, at=c.at("twist", "interest", "something"), size=1.5, red=True)), S("page", T("magnifier", x=.5, size=6, at=.05)), S("paper", T("puzzle", x=.44, size=6, missing=True, at=0))]


@recipe("strategy", r"timing|coordination|discipline|strateg|intelligence|experience|\bskill(s|ed)?\b|abilit|horsemanship|discipline|coordination|timing|positioning|conditions|\bspeed\b|adapt|quickly|fast-moving|use horses|cavalry", 5.4)
def _(c):
    s = c.now
    if c.has("speed|quickly|fast|horses|horsemanship|cavalry"):
        w = [x for x in [S("desert", T("horse", x=c.x(.34), size=5.6, face=c.face(.3), at=0), T("horse", x=c.x(.74), size=4.4, n=2, face=c.face(.7), at=.4))] if c.has("horse")]
        a = [S("desert", T("cavalry", side=s, n=5, x=c.x(.12), do="run", size=3.2, face=c.face(.1)), cam="follow"), S("dusk", T("cavalry", side=s, n=4, x=c.x(.1), do="run", size=2.8, face=c.face(.1)), cam="follow"), S("page", T("horse", x=.5, size=7.4, face=c.face(.3), at=0))]
        return w + a
    if c.has("timing"):
        return [S("paper", T("hourglass", x=c.x(.3), size=5.2, do="spin", at=c.at("timing")), T("chess", x=c.x(.7), size=4, at=c.at("position", default=.9)))]
    if c.has("coordination|discipline"):
        return [S("battlefield", T("crowd", side=c.us, n=12, x=.5, w=.98, size=3.2, do="march", hold="spear"), T("flag", side=c.us, x=c.x(.14), size=5), cam="pan"), S("map", T("arrow", x=.3, size=3.4, to=1.6, bend=.5, up=2.4, at=.1, col=[92, 132, 88]), T("arrow", x=.3, size=3.4, to=1.6, bend=-.2, up=.8, at=.35, col=[92, 132, 88]), T("target", x=.72, size=3, up=1.2, at=0))]
    if c.has("adapt"):
        return [S("paper", T("knot", x=.5, size=5.6, do="untie", at=0)), S("road", T("fork", x=.5, size=6, pick="right", at=0))]
    if c.has("conditions|understand"):
        return [S("map", T("clouds", x=.7, up=3.2, size=3.4, at=.3), T("path_map", x=.44, size=5, at=0)), S("page", T("path_map", x=.5, size=5.8, at=0), T("magnifier", x=.64, size=3.4, up=1.6, at=.6))]
    if c.has("intelligence|strateg"):
        return [S("paper", T("chess", x=.5, size=6.2, at=0)), S("map", T("arrow", x=.34, size=4, to=1.6, bend=.8, up=1.8, at=.1), T("target", x=.66, size=3, up=1, at=.05), T("arrow", x=.6, size=3.4, to=-1.2, bend=-.6, up=.4, at=.5, col=[92, 132, 88]))]
    return [S("desert", T("target", x=c.x(.8), size=3.8), T("man", side=s, x=c.x(.34), size=5, do="fight", hold="spear", face=c.face(.3)), T("man", side=s, x=c.x(.14), size=4.4, do="look", face=c.face(.1), look=5)) if not c.holy else None,
            S("battlefield", T("sword", x=.38, size=5.4, turn=-.2, do="drop", at=.1), T("shield", x=.6, size=4.2, do="drop", at=.35)), S("paper", T("chess", x=.5, size=6, at=0)), S("paper", T("stairs", x=.5, size=5.4, at=0))]


@recipe("valued", r"valued|\bservice\b|\bgave\b|dedicate", 5)
def _(c):
    return [S("dark", T("spotlight", x=.5, size=6.2, at=0), T("sword", x=.5, size=4.6, do="drop", at=c.at("valued", "service", "gave", default=.2))), S("city" if c.now == "quraysh" else "town", T("crowd", side=c.now, n=8, x=.5, w=.9, size=3.2, hold=""), T("shield", x=.5, up=4, size=2.4, do="drop", at=c.at("serv", "gave", "dedicat"))), S("dusk", T("flag", side=c.now, x=.5, size=5.6, do="raise", at=.1), T("crowd", side=c.now, n=8, x=.5, w=.9, size=2.2, do="look"))]


@recipe("hard", r"dangerous|\bdifficult\b|challenges?\b|biggest test|\btest\b|danger\b|dangers\b|responsibility", 5)
def _(c):
    a = c.at("difficult", "challenge", "danger", "test", "responsib", default=.2)
    return [S("desert", T("wall", x=.6, size=5.8, do="drop", at=a), c.one(.2, 3.4, face="right") if c.hero and not c.holy else T("crowd", side=c.us, n=3, x=.2, size=2.8, do="look", face="right", hold="")), S("dark", T("clouds", x=.5, up=4.4, size=4.8, at=0), T("crowd", side=c.us, n=6, x=.5, do="wait", hold="shield", size=3.2), cam="shake"),
            S("dusk", T("wave", x=.3, size=6.2, at=0), T("crowd", side=c.us, n=4, x=.82, size=2.8, hold="shield", face="left")), S("battlefield", T("crowd", side=c.us, n=4, x=.5, size=3, hold="shield"), T("crowd", side=c.foe, n=4, x=.12, do="fight", size=3.2, face="right"), T("crowd", side=c.foe, n=4, x=.88, do="fight", size=3.2, face="left")),
            S("paper", T("knot", x=.5, size=5.8, at=0))]


@recipe("allah", r"victories came from allah", 9)
def _(c):
    return [S("night", T("scale", x=.5, size=5.8, tip=.9, left="sword", right="light", at=.1))]


@recipe("depend", r"depended? entirely|relying on|individual commander", 8)
def _(c):
    return [S("paper", T("crowd", side=c.us, n=6, x=c.x(.3), do="point", size=3.2, face=c.face(.3), hold=""), T("flag", side=c.us, x=c.x(.76), size=5.2), T("mark", text="?", x=.5, y=.2, at=c.at("depend", "rely", default=.6))), S("dark", T("spotlight", x=.5, size=6, at=0), T("flag", side=c.us, x=.5, size=4.6), T("crowd", side=c.us, n=8, x=.5, w=.96, size=1.8, dy=.07, do="look", hold=""), T("cross", x=.5, size=5.6, at=c.at("not", "rely", "depend", default=.8)) if c.has("not") else None)]


@recipe("unity", r"\bunity\b|united|together|community|the people\b|serving", 5)
def _(c):
    return [S("town", T("crowd", side=c.us, n=10, x=.5, w=.95, do="wait", size=3.2, hold=""), T("flag", side=c.us, x=.5, size=5.6, at=0), cam="pan"), S("dusk", T("bridge", x=.5, size=4.8, up=.5, at=0)), S("road", T("crowd", side=c.us, n=8, x=.5, w=.7, do="march", size=3.4, hold=""), T("light", x=.5, up=4, size=3.4, at=.1)), S("paper", T("puzzle", x=.5, size=6, at=0)), S("paper", T("sapling", x=.5, size=6, at=0))]


@recipe("mercy", r"mercy|forgave|forgive|in safety|spared|ransom|the poor\b|charity|generous|kindness|\bgave away", 6.6)
def _(c):
    return [S("dusk", T("gate", x=c.x(.76), size=3.4, open=True), T("crowd", side="people", n=5, x=c.x(.34), do="march", size=2.8, hold="", face=c.away(.7))), S("paper", T("chest", x=c.x(.3), size=4.4, at=0), T("heart", x=c.x(.7), size=3.6, up=.8, at=.4)),
            S("town", T("crowd", side="people", n=8, x=.5, w=.9, size=3, do="cheer", hold=""), T("light", x=.5, up=4, size=3.2, do="grow", at=.1))]


@recipe("sleep", r"\b(sleep|asleep|dreams?|wake up|woke|midnight)\b", 5.8)
def _(c):
    bed = T("pic", name="bed", x=.5, size=4.6, at=0)
    return [S("night", T("house", x=c.x(.3), size=4.4), T("light", x=c.x(.72), size=3, up=3.4, do="grow", at=.3)) if c.war else S("room", bed, T("clouds", x=.5, up=4.4, size=2.6, do="float", at=c.at("dream", default=.4)), night=True), S("night", T("clouds", x=.5, up=2, size=4.6, do="float", at=c.at("dream", "sleep", default=.1)))]


@recipe("lead", r"leadership|believe is right|disagree|accepting", 5.6)
def _(c):
    if c.has("believe is right"):
        return [S("road", T("light", x=.5, up=4.2, size=3.6, do="grow", at=.1), T("footprints", x=.36, size=3, dy=.06))]
    if c.has("disagree"):
        return [S("paper", T("arrow", x=.27, size=4, to=-1.2, bend=.3, up=3, at=.1), T("arrow", x=.73, size=4, to=1.2, bend=.3, up=1, at=c.at("disagree"), col=[92, 132, 88])), S("road", T("fork", x=.5, size=6, pick="left", at=0))]
    return [S("paper", T("scale", x=.5, size=6, tip=.7, left="sword", right="light", at=.05)), S("desert", T("flag", side=c.us, x=c.x(.8), size=5.4), T("crowd", side=c.us, n=8, x=c.x(.34), w=.6, size=3, do="march", face=c.face(.3)), cam="follow"), S("paper", T("stairs", x=.5, size=5.6, at=0))]


@recipe("better than", r"not more important|more important than", 7)
def _(c):
    return [S("paper", T("scale", x=.5, size=6.2, tip=.9, left="sword", right="stones", at=.1))]


@recipe("famous", r"famous|legendary|reputation|remember\b|remembered|greatest|never lost|achieve|extraordinary|remarkable|became known|his name|successful", 4.6)
def _(c):
    a = c.at("famous", "legend", "reputation", "remember", "great", "achiev", "extraord", "remark", "name", "success")
    if not c.war:
        return [S("page", T("quill", x=.5, size=5.4, at=.05)), S("paper", T("puzzle", x=.5, size=6, at=0)), S("paper", T("stairs", x=.5, size=5.6, at=0)), S("dark", T("spotlight", x=.5, size=6.2, at=0), T("heart", x=.5, size=3.4, up=.6, at=a))]
    return [S("paper", T("stairs", x=.5, size=5.6, at=0)), S("dusk", c.one(.5, 5, at=0), cam="pull") if c.hero else S("dusk", T("flag", side=c.us, x=.5, size=6, do="raise", at=a), T("crowd", side=c.us, n=8, x=.5, w=.9, size=2, do="look")),
            S("hill", dict(c.one(.84, 4, face="left", at=0), dy=-.31), T("crowd", side=c.us, n=7, x=.3, size=2.8, face="right", do="point", hold=""), fx=.8), S("page", T("quill", x=.5, size=5.2, at=.05)), S("dark", T("spotlight", x=.5, size=6.4, at=0), T("helmet", x=.5, size=3.6, do="drop", at=a)),
            S("dusk", *[T("flag", side=c.us, x=x, size=z, do="raise", at=q) for x, z, q in ((.2, 3.6, .3), (.36, 4.2, .15), (.5, 5, 0), (.64, 4.2, .2), (.8, 3.6, .35))], cam="pull"), S("page", T("book", x=.5, size=5.6, do="draw", at=0))]


@recipe("source", r"bukhari|recorded in|historical reports|traditional accounts|according to|accounts\b|reported\b|reports\b|\bsaid that\b", 5.8)
def _(c):
    st = T("stamp", text="Sahih al-Bukhari", x=.5, y=.24, at=c.at("sahih", "bukhari")) if "bukhari" in c.t else None
    return [S("page", T("book", x=.5, size=5.4, do="draw", at=0), st), S("page", T("quill", x=.5, size=5, at=.05), st), S("page", T("scroll", x=.5, size=5.8, do="draw", at=.05, seal=False), st), S("room", T("book", x=c.x(.42), size=3.6, do="draw", at=0), T("lamp", x=c.x(.76), size=2.8, at=0))]


@recipe("time", r"need to go back|years? (later|passed)|next few years|not long after|early years|years ago|centuries|during this period|soon after|at this point|spen(t|ding)\b", 5.6)
def _(c):
    return [S("paper", T("calendar", x=c.x(.42), size=5.4, at=.05)), S("dusk", T("hourglass", x=.5, size=5, do="spin", at=.05)), S("paper", T("sapling", x=.5, size=5.8, at=.05)), S("road", T("footprints", x=.14, size=5, dy=.04), T("sun", x=.5, up=4, size=2.6))]


@recipe("treaty", r"treaty|negotiat|hudaybiyyah|\bagreed\b", 7.6)
def _(c):
    b = c.foe
    m = re.search(r"Treaty of [A-Z][\w'’-]+", c.sc["text"])
    if m:
        return [S("desert", T("scroll", x=.5, size=5, do="draw", at=.05), T("flag", side=c.us, x=.18, size=4.6), T("flag", side=b, x=.82, size=4.6), T("label", text=m.group(0), x=.5, y=.13, at=c.at("treaty")))]
    return [S("desert", T("man", side=c.us, x=.24, size=4.8, face="right", do="talk"), T("man", side=b, x=.76, size=4.8, face="left", do="wait"), T("scroll", x=.5, size=4.4, do="draw", at=c.at("negoti", default=.15))), S("dusk", T("bridge", x=.5, size=5, up=.4), T("flag", side=c.us, x=.12, size=3), T("flag", side=b, x=.88, size=3))]


@recipe("story", r"\bstor(y|ies)\b|\bhistory\b|chapter|beginning\b|to be told", 4)
def _(c):
    a = c.at("stor", "histor", "chapter", "begin")
    if c.has("beginning"):
        return [S("dusk", T("door", x=.5, size=6, at=.1)), S("paper", T("sapling", x=.5, size=6, at=.05))]
    return [S("page", T("book", x=.5, size=5.8, do="draw", at=0), T("rider", x=.5, dy=-.38, size=2, at=a) if c.hero else None), S("page", T("quill", x=.5, size=5.2, at=.05)), S("night", T("fire", x=.5, size=2.8), T("crowd", side="people", n=4, x=.22, size=3.2, do="look", face="right", hold=""), T("crowd", side="people", n=4, x=.78, size=3.2, do="wait", face="left", hold=""), T("book", x=.5, size=2.4, up=3.6, do="float", at=a)),
            S("dusk", T("book", x=.5, size=4.4, at=0), *[T("flag", side=c.us, x=x, size=2.6, up=2.4, do="raise", at=q) for x, q in ((.36, .4), (.5, .6), (.64, .8))])]


@recipe("subscribe", r"subscribe|you enjoyed", 9.4)
def _(c):
    if "subscribe" in c.t:
        return [S("rays", T("narrator", x=.28, pose="point_right"), T("stamp", text="Subscribe", x=.66, y=.4, at=c.at("subscri"), size=1.2))]
    return [S("paper", T("narrator", x=.3, pose="point_right"), T("heart", x=.68, size=3.6, up=1.6, at=c.at("enjoy")))]


@recipe("bye", r"trust me|only getting started|just getting started", 9.4)
def _(c):
    return [S("dusk", T("narrator", x=.3, pose="point_right"), T("cavalry", side=c.us, n=4, x=.74, size=2, dy=-.02, do="march", face="right") if c.war else T("sun", x=.7, size=3, up=2), cam="pull")]


@recipe("charge", r"charged forward|hoped for the best", 7.8)
def _(c):
    return [S("battlefield", T("man", x=.2, size=4.4, do="run", hold="spear", face="right", look=6), T("wall", x=.78, size=5, at=0), T("mark", text="!", x=.6, y=.24, at=.7, red=True), cam="shake"), S("paper", T("man", x=.3, size=5, do="run", hold="spear", face="right", look=6, at=0), T("cross", x=.5, size=6, at=c.at("hoped", "best", default=.8)))]


SPEAKS = re.compile(r"^(but )?(and )?(now,? |well,? |so,? |yes,? )?(imagine|think about|just imagine|you might|here'?s|you heard|get comfortable|this is where|there is something|honestly|trust me|absolutely|jokes aside|at this point|there was another|in simple words)|trust me|you enjoyed|might be wondering|deserves? (attention|to be told)|the story of|important to remember|things to remember|get comfortable|in simple words", re.I)
# things a story can name and how they are shown: @ is one of our own drawings, the rest are traced pictures
THINGS = {
    "@tent": "tent tents", "@house": "house houses home hut village", "@palm": "palm palms oasis dates", "@gate": "gate gates fortress fort castle walls", "@book": "book books quran library lessons",
    "@scroll": "scroll document contract agreement law laws", "@sword": "sword blade", "@swords": "swords weapons", "@shield": "shield shields armor armour", "@bow": "bow arrow arrows archer", "@horse": "horse horses stallion",
    "@crown": "crown throne king kings queen", "@door": "door doors", "@key": "key keys", "@lamp": "lamp candle candles", "@fire": "fire flames flame burned burning", "@letter": "letter letters message",
    "@path_map": "map maps route", "@chain": "chain chains prison prisoner prisoners slave slaves captives", "@mountain": "mountain mountains", "@wall": "wall", "@bridge": "bridge",
    "@chest": "gold coins money wealth treasure treasury riches rich tax taxes", "@helmet": "helmet helmets", "@hourglass": "clock hourglass", "@heart": "love loved heart hearts", "@sapling": "tree seed seeds plant garden",
    "@wave": "flood waves", "@bolt": "lightning thunder", "@clouds": "storm clouds", "@anvil": "blacksmith iron", "@stairs": "stairs steps", "@quill": "ink poem poems writer scholar scholars", "@magnifier": "clue clues evidence",
    "@chess": "chess", "@puzzle": "puzzle mystery", "coin": "coin", "ship": "ship ships fleet", "sailboat": "boat boats sail", "mosque": "mosque mosques masjid minaret", "globe-showing-europe-africa": "world earth globe",
    "trophy": "trophy prize champion", "droplet": "water rain drop tears crying cried", "flatbread": "bread", "pot-of-food": "food pot meal soup cooked", "cut-of-meat": "meat", "brain": "brain mind",
    "mobile-phone": "phone smartphone", "laptop": "computer laptop internet", "racing-car": "car cars", "airplane": "plane airplane flight", "rocket": "rocket spacecraft", "school": "school university", "hospital": "hospital",
    "stethoscope": "doctor doctors medicine", "movie-camera": "camera movie", "factory": "factory factories", "train": "train trains railway", "sunflower": "flower flowers", "red-apple": "fruit apple",
    "grapes": "grapes vineyard", "axe": "axe", "newspaper": "newspaper headline", "telescope": "telescope astronomer", "microscope": "scientist scientists experiment experiments laboratory", "volcano": "volcano eruption",
    "snowflake": "snow ice winter", "balloon": "balloon", "umbrella": "umbrella", "bed": "bed sleep sleeping asleep", "notebook": "notebook diary", "pencil": "pencil", "alarm-clock": "alarm", "television": "television tv",
    "office-building": "office company", "shopping-cart": "shop store market supermarket", "credit-card": "credit bank", "light-bulb": "invention invented bulb", "rock": "stone stones rock rocks",
    "balance-scale": "justice court judge", "handshake": "deal alliance allies peace", "anchor": "anchor harbor harbour port", "world-map": "countries continents", "satellite": "satellite", "hammer-and-pick": "mine miners",
    "brick": "bricks", "basket": "basket", "ladder": "ladder", "jar": "jar", "honey-pot": "honey", "olive": "olive olives", "abacus": "numbers mathematics math", "test-tube": "chemistry chemical", "battery": "battery energy",
    "wheel": "wheel", "parachute": "parachute", "tractor": "farm farmer farmers", "bus": "bus", "bicycle": "bicycle bike", "ambulance": "ambulance", "police-car": "police", "fuel-pump": "oil petrol fuel", "crescent-moon": "moon",
    "star": "stars star", "sun": "sun"}
WORD_PICS = {w: k for k, ws in THINGS.items() for w in ws.split()}


def _speaker(c):
    """The storyteller, only where he really speaks to the viewer."""
    pose = "thinking" if re.search(r"\?|think|imagine|wonder", c.t) else "shocked" if re.search(r"!|heard|twist|crazy|incredible|insane", c.t) else ("point_right" if c.v % 2 else "point_left")
    x = {"point_right": .3, "point_left": .7}.get(pose, .5)
    th = [T("narrator", x=x, pose=pose)]
    if pose == "thinking":
        th += [T("mark", text="?", x=.3, y=.24, at=.4, size=1.3), T("mark", text="?", x=.7, y=.2, at=.7, size=1.5, red=True)]
    elif pose == "shocked":
        th += [T("mark", text="!", x=.72, y=.22, at=.35, size=1.5, red=True)]
    else:
        key = keyphrase(c.sc["text"])
        if key and " " in key:
            th += [T("big", text=key, x=1 - x + (.04 if x < .5 else -.04), y=.36, at=min(.9, c.at(bare(key.split()[0]), default=.35)), size=.8, max=.5)]
        elif c.has("stor|histor"):
            th += [T("book", x=1 - x, size=4.2, do="draw", at=.2)]
        else:
            th = [T("narrator", x=.5, pose="idle"), T("mark", text="!", x=.72, y=.22, at=.35, size=1.4, red=True)]
    return dict(place=("rays", "paper", "page")[c.v % 3], things=th)


DULL = set("""a an of in on at to by as is or so if no up out off me my he we us be been do this that with from have were they them their there then than when what which would could should about into over just some because most more very being been
the and for but his her was not one had who how why all any can did does you your our its it's here here's isn't wasn't didn't doesn't also ever even still already only every really actually
honestly perhaps become became becoming became making made make said say says tell told know knew while after before during around between through under again another these those will
would might must own same such much many few lot thing things something someone people person part way kind sort simply well now look looks""".split())


def keyphrase(text: str, most: int = 3) -> str:
    """The two or three words of a line worth writing large, or nothing. Never across a comma."""
    best, score = [], .9
    for part in re.split(r"[,;:.!?—]+", text):
        ws = re.findall(r"[\w'’-]+", part)
        for a in range(len(ws)):
            for n in range(1, most + 1):
                g = ws[a:a + n]
                if len(g) < n or len(" ".join(g)) > 24 or any(bare(w) in DULL or w.lower().endswith(("ly", "'s", "’s")) or "n't" in w.lower() for w in (g[0], g[-1])):
                    continue
                s = sum((len(w) > 5) * .8 + 1.0 * (w[0].isupper() and a > 0) - 1.2 * (bare(w) in DULL) for w in g) - .3 * n
                if s > score:
                    best, score = g, s
    return " ".join(best)


NO = r"\b(not|no|never|without|nor|nothing|cannot|\w+n't)\b"


def _pictures(c, pics):
    """The things a line names, on their words; crossed out where the line says there were none."""
    hits, seen, before = [], set(), ""
    for w in c.sc["words"]:
        b = re.sub(r"'s$", "", bare(w["word"]))
        n = WORD_PICS.get(b)
        if n and (n[0] == "@" or n in pics) and n not in seen:
            seen.add(n)
            a = round(max(0, w["start"] - c.sc["start"] - .06), 2)
            hits.append((a, dict(kind=n[1:]) if n[0] == "@" else dict(kind="pic", name=n), bool(re.search(NO + r"(?:\W+\w+){0,2}\W*$", before))))
        before += " " + bare(w["word"])
    if not hits:
        return []
    hits = hits[:3]
    small = {"horse", "gate", "wall", "wave", "bridge", "mountain", "knot", "path_map", "swords", "chain", "clouds", "chess"}  # wide things
    if len(hits) == 1:
        a, t, no = hits[0]
        z = 4.6 if t["kind"] in small else 5.4
        x_ = [T("cross", x=.5, size=6, at=round(a + .3, 2))] if no else []
        one = S("paper", dict(t, x=.5, size=z, do="drop", at=a, **({"up": 3} if t["kind"] == "clouds" else {})), *x_)
        two = S("town" if c.war else "desert", T("crowd", side=c.us, n=6, x=.5, do="look", size=2.8, hold=""), dict(t, x=.5, size=3.4, up=3.8, do="float", at=a))
        man = S("rays", T("man", side=c.us, x=c.x(.26), size=5.4, do="point", face=c.face(.2), look=c.v % 9), dict(t, x=c.x(.68), size=4.4, at=a))
        if no:
            return [one]
        return [one, two] if c.hero or c.holy or re.search(PRONOUN, c.t) else [man, one, two]  # "he" is never an ordinary little man
    xs = {2: (.3, .72), 3: (.2, .5, .8)}[len(hits)]
    row = []
    for q, (x, (a, t, no)) in enumerate(zip(xs, hits)):
        z = {2: 4.2, 3: 3.4}[len(hits)] * (.8 if t["kind"] in small else 1)
        row += [dict(t, x=x, size=round(z, 1), up=.6, do="drop" if q % 2 else "pop", at=a)] + ([T("cross", x=x, size=round(z * 1.1, 1), up=.4, at=round(a + .3, 2))] if no else [])
    return [S("paper", *row), S("page", *row), S("rays", *row)]


def _world(c) -> list[tuple[float, dict]]:
    """Moments from the story's own world, for lines that name nothing to draw: (how well it fits, the staging)."""
    x, f, me = c.x, c.face, c.now
    talk = bool(c.has(r"people|describe|known|called|talk|think|understand|believe|mention|explain|say\b"))
    if not c.war:  # plain people and plain ideas
        L = c.v % 9
        return [(1.6 if talk else 1, S("town", T("crowd", side="people", n=5, x=.5, size=4, do="talk", hold=""), cam="pan")), (1.2, S("paper", T("man", x=x(.3), size=5.8, do="think", look=L, face=f(.3)), T("light", x=x(.72), up=1.6, size=4, do="grow", at=.5))),
                (1.1, S("road", T("man", x=.5, size=4.4, do="march", look=L))), (1, S("room", T("man", x=.28, size=5.2, do="talk", face="right", look=L), T("man", x=.72, size=4.8, do="look", face="left", look=(L + 4) % 9))),
                (1, S("paper", T("scale", x=.5, size=6, tip=.8 if c.v % 2 else -.8, left="stones", right="light"))), (.9, S("night", T("man", x=x(.4), size=4.4, do="look", look=L, face=f(.4)), T("house", x=x(.8), size=3.4))),
                (1, S("page", T("path_map", x=.5, size=6))), (.9, S("paper", T("door", x=.5, size=6.4, at=.1), T("man", x=.24, size=4, do="look", look=L, face="right"))), (.9, S("dusk", T("crowd", side="people", n=5, x=.5, size=2.4, do="look", hold=""), cam="pull")),
                (1, S("paper", T("puzzle", x=.5, size=6, at=0))), (1, S("page", T("magnifier", x=.5, size=6, at=0))), (1, S("paper", T("dominoes", x=.5, size=5, at=.1))), (1, S("paper", T("stairs", x=.5, size=5.4, at=0)))]
    fight = bool(c.has(r"battle|war|fight|army|enemy|attack|command|forces|military|campaign"))
    out = [(1.0, S("camp", T("fire", x=.5, size=2.6), T("crowd", side=me, n=3, x=.26, size=3.6, do="talk", hold="", face="right"), T("crowd", side=me, n=3, x=.74, size=3.6, do="wait", hold="", face="left"))),
           (1.7 if fight or talk else .7, S("room", T("path_map", x=.5, size=3.8, up=2.6, at=.05), T("man", side=me, x=.17, size=4.8, do="think", face="right", look=1), T("man", side=me, x=.83, size=4.8, do="talk", face="left", look=2)) if not c.holy else S("page", T("path_map", x=.5, size=6, at=0))),
           (1.7 if fight else .6, S("battlefield", T("crowd", side=me, n=9, x=.5, w=1.0, size=3.8, do="wait", hold="spear"), T("flag", side=me, x=x(.2), size=5.4), cam="pan")),
           (1.6 if talk else .8, S("town", T("crowd", side="people", n=4, x=.28, size=3.6, do="talk", face="right", hold=""), T("crowd", side="people", n=4, x=.72, size=3.6, do="think", face="left", hold=""), cam="pan")),
           (1.0, S("camp", T("crowd", side=me, n=6, x=x(.24), do="march", size=3.4, face=f(.2)), T("tent", x=x(.86), size=3.4), cam="follow")),
           (1.0, S("desert", T("sun", x=x(.7), up=2.2, size=3.6), T("crowd", side=me, n=7, x=x(.3), size=2.2, dy=-.06, do="march", face=f(.2)), cam="pull")),
           (1.4 if fight else .9, S("desert", T("cavalry", side=me, n=3, x=x(.14), do="march", size=3.6, face=f(.1), lead=c.hero), T("palm", x=x(.84), size=4), cam="follow")),
           (.9, S("dusk", T("palm", x=.12, size=5), T("palm", x=.9, size=4), T("crowd", side=me, n=5, x=.5, size=2.2, do="march", hold=""), cam="pull")),
           (.9, S("night", T("tent", x=.24, size=3.4), T("tent", x=.8, size=2.8), T("fire", x=.52, size=2.6), T("crowd", side=me, n=3, x=.6, size=2.8, do="wait", hold=""))),
           (1.2 if talk else .8, S("page", T("quill", x=.5, size=5.2, at=.05)))]
    if c.hero:
        out += [(1.5, S("hill", T("rider", x=.84, dy=-.31, size=3.8, side=me, face="left"), T("crowd", side=me, n=5, x=.26, size=2.6, do="wait", face="right"), fx=.8)), (1.4, S("road", T("rider", x=.5, size=4.2, side=me), T("sun", x=.5, up=4, size=2.6, do="grow"))),
                (1.4, S("dusk", T("rider", x=x(.44), size=4.8, side=me), cam="pull")), (1.4, S("night", T("rider", x=x(.34), size=4, side=me, face=f(.3)), T("tent", x=x(.8), size=3.2), T("fire", x=x(.62), size=2))), (1.3, S("desert", T("rider", x=x(.2), size=4.2, side=me, do="march", face=f(.2)), T("palm", x=x(.8), size=4.4), T("palm", x=x(.92), size=3.4), cam="follow"))]
    return out


PEOPLE = {"crowd", "man", "cavalry", "rider"}
OUTSIDE = {"desert", "town", "city", "camp", "battlefield", "hill", "road", "room"}


def _sig(s: dict) -> str:
    """What a picture is made of, whatever its colours, sides and places."""
    return ",".join(sorted(f"{t['kind']}:{t.get('do') or ''}:{t.get('name') or ''}" for t in s["things"] if t["kind"] not in sc.WORDS and t["kind"] != "mark"))


def _main(s: dict) -> str:
    """The one thing you would remember of a picture."""
    solid = [t for t in s["things"] if t["kind"] not in sc.WORDS and t["kind"] not in ("mark", "arrow", "ring", "cross", "palm", "sun", "clouds", "footprints", "tent", "house", "spotlight", "fire")]
    things = [t for t in solid if t["kind"] not in PEOPLE and t["kind"] not in ("flag", "banner", "light")]
    best = max(things or solid or s["things"], key=lambda t: float(t.get("size") or 4))
    return best["kind"] + (best.get("name") or "") + ((best.get("do") or "stand") if best["kind"] in PEOPLE | {"flag"} else "")


def ideas(c, pics) -> list[tuple[float, dict]]:
    """Every staging that fits a line, with how well it fits (before asking what was shown lately)."""
    out = []
    for name, rx, wt, fn in R:
        if rx.search(c.t):
            for q, s in enumerate(x for x in fn(c) or [] if x and x["things"]):
                out.append((wt - .12 * q, dict(s, idea=name)))
    if c.hero and c.st["hero"] in c.t:  # his name is said: there he is
        full = re.search(rf"{c.st['hero']}(?: (?:ibn|bin) [\w'’-]+)*", c.sc["text"], re.I).group(0)
        reveal = bool(c.has(r"\bman was\b|name was|the story of"))
        name = T("big", text=full, x=.5, y=.12, at=c.at(c.st["hero"]), size=.8) if " " in full else None
        for q, s in enumerate((S("dusk", T("rider", x=.5, size=4.6, side=c.now, do="rise", at=.05), name if reveal else None), S("rays", T("rider", x=.5, size=4.6, side=c.now, at=0), name if reveal else None),
                               S("hill", T("rider", x=.84, dy=-.31, size=3.6, side=c.now, face="left"), T("crowd", side=c.now, n=6, x=.28, size=2.6, do="look", face="right"), dict(name, x=.36, y=.2) if reveal and name else None, fx=.8),
                               S("desert", T("cavalry", side=c.now, n=4, x=c.x(.3), do="march", size=3.4, lead=True, face=c.face(.1)), cam="follow"))):
            out.append(((8.4 if reveal else 3.7) - .12 * q, dict(s, idea="hero")))
    out += [((6.8 if any(t["kind"] == "cross" for t in s["things"]) else 5.3) - .1 * q, dict(s, idea="named thing")) for q, s in enumerate(_pictures(c, pics))]
    return out + [(w, dict(s, idea="world")) for w, s in _world(c)]


def _start(cuts: list[dict], full: str) -> dict:
    low = full.lower()
    return {"war": len(re.findall(r"battle|army|armies|muslims?|commander|caliph|empire|soldiers?|war\b|tribe|sword", low)) >= 4, "hero": hero_of(full),
            "old": next((c["who"]["now"] for c in cuts if c.get("who") and c["who"]["now"] != c["who"]["us"]), (cuts[0].get("who") or {}).get("us", "people")) if cuts else "people"}


def by_rules(cuts: list[dict], pics: set) -> list[dict]:
    """Stage every scene with the recipes: for each line, the best idea that hasn't been seen lately."""
    if any("who" not in c for c in cuts):
        cuts = follow([dict(c, of=c.get("of") or c["text"]) for c in cuts])
    st = _start(cuts, " ".join(c["text"] for c in cuts))
    out, sigs, mains, spoke, places = [], {}, {}, -99, []
    for i, s in enumerate(cuts):
        c = Ctx(s, i, st)
        options = ideas(c, pics)
        if SPEAKS.search(s["text"].strip()) and i - spoke >= 5 and not c.holy:
            options.append((5.9 if c.has("imagine") else 6.3, dict(_speaker(c), idea="narrator")))

        def fresh(o):
            w, x = o
            ago, seen = i - sigs.get(_sig(x), -99), i - mains.get(_main(x), -99)
            w -= 6 * math.exp(-ago / 22) + 3.2 * math.exp(-seen / 9)
            w -= .7 * (x["place"] == (places[-1] if places else "")) + .4 * (x["place"] in places[-3:])
            return w - (5 if o[0] < 9 and any(t["kind"] == "narrator" for t in x["things"]) and i - spoke < 5 else 0)
        got = max(options, key=fresh)[1]
        if c.has(r"\b(night|midnight|moonlight)\b") and got["place"] in OUTSIDE:
            got = dict(got, night=True)
        sigs[_sig(got)] = mains[_main(got)] = i
        places = (places + [got["place"]])[-4:]
        if any(t["kind"] == "narrator" for t in got["things"]):
            spoke = i
        out.append(dict(got, start=s["start"], end=s["end"], text=s["text"], of=s.get("of"), who=s.get("who")))
    return out


def another(cut_: dict, k: int, full: str, pics: set) -> dict:
    """A different staging of one line: the k-th of the director's ideas for it."""
    if not cut_.get("who"):
        cut_ = follow([dict(cut_, of=cut_.get("of") or cut_["text"])])[0]
    st = dict(_start([cut_], full), turn=k)
    c = Ctx(cut_, 0, st)
    seen, all_ = set(), []
    for w, s in sorted(ideas(c, pics), key=lambda z: -z[0]):
        if _sig(s) not in seen:
            seen.add(_sig(s))
            all_.append(s)
    got = all_[k % len(all_)]
    return clean(dict(got, start=cut_["start"], end=cut_["end"], text=cut_["text"], of=cut_.get("of"), who=cut_.get("who")), cut_["words"], pics, k * 13 + 5)


# ======================================================================= 2b. the AI stages it
SIGNS = re.compile(r"button|arrow|oclock|thirty|-circle|-square|heart|-sign$|^input|^japanese|diamond|-suit$|^no-|mark|speaker|symbol|medal$|speech|thought|bubble$|blood|letters|-moon$|^sun-|umbrella-|mailbox|globe-|emblem|"
                   r"^(zzz|dizzy|dvd|plus|minus|divide|multiply|infinity|copyright|registered|wireless|antenna-bars|curly-loop|double-curly-loop|wavy-dash|circled-m|information|link|water-closet|trackball|baggage-claim|left-luggage|"
                   r"passport-control|busts?-in-silhouette|performing-arts|moon-viewing-ceremony|carp-streamer|piata|flute|maracas|postal-horn|coffin|funeral-urn|fleur-de-lis|biohazard|bookmark-tabs|bus-stop|clapper-board|collision|"
                   r"cl-|control-knobs|cricket-game|cyclone|dna|e-mail|end-|fish-cake-with-swirl|hole|hundred-points|ice|label|level-slider|litter-in-bin-sign|name-badge|optical-disk|pager|placard|place-of-worship|potable-water|non-potable-water|"
                   r"reminder-ribbon|roll-of-paper|rosette|round-pushpin|safety-pin|seat|soap|sponge|sparkler?|sparkles|toilet|videocassette|warning|x-ray|briefs|barber-pole|bright-|children-crossing|dim-|hair-pick|muted-|part-alternation-mark)$")
KEEP = {"red-heart", "broken-heart", "gem-stone", "crescent-moon", "full-moon", "globe-showing-asia-australia", "globe-showing-europe-africa", "stop-sign", "hole", "ice", "umbrella", "military-medal"}


def shelf(pics) -> list[str]:
    """The pictures worth telling an AI about: things, not signs, buttons and symbols."""
    return sorted(n for n in pics if n in KEEP or not SIGNS.search(n))


def guide(look, pics) -> str:
    return f"""SCENE LANGUAGE (JSON). A scene: {{"place": ..., "night": true (optional: the same place after dark), "cam": ..., "in": ..., "things": [...]}}
place: {"; ".join(f"{k} = {v}" for k, v in sc.PLACES.items())}
cam: {", ".join(sc.CAMS)}. in (how it arrives; mostly "cut", something else about every 3rd scene, chosen for its meaning): {", ".join(sc.INS)}
things, back to front, each {{"kind", "x": 0..1, "size": tenths of the picture's height, "at": the spoken word it appears on, or seconds, "do", "face": "left"|"right", "enter": true = comes in from the side, "up": lift in tenths}}
   on the hill: "dy": -0.31 with x 0.78-0.92 stands someone on its top; without dy they stand at its foot, x under 0.5.
 people: {"; ".join(f"{k} = {v}" for k, v in sc.ACTORS.items())}. do: {", ".join(sc.DOES)}. side: {", ".join(sc.SIDES)}. crowd takes n and w; hold: spear, shield, flag or "".
   narrator takes pose: idle, thinking, shocked, point_right, point_left. Typical sizes: crowd 3-4, man 4-6, rider 4-6, narrator 8.
 objects: {"; ".join(f"{k} = {v[1]}" for k, v in sc.OBJECTS.items())}. do: {", ".join(sc.OBJ_DOES)}. Typical size 4-6.
 setting: {"; ".join(f"{k} = {v}" for k, v in sc.SET.items())}
 lettering: {"; ".join(f"{k} = {v}" for k, v in sc.WORDS.items())}; {{"kind": "mark", "text": "?" or "!"}}; these take "y": 0..0.6 (0 = top), "text"
   (Arabic words the app knows get their "term" by itself; use it only for other words the viewer may not know)
 pic = a traced picture, {{"kind": "pic", "name": one of the PICTURES}}
 draw = your own drawing when nothing above fits: {{"kind": "draw", "x", "size", "do", "parts": [{{"pts": [[x, y], ...], "fill": "#rrggbb" or null, "w": 6, "closed": true, "curve": true}}]}},
   points in a 100x100 box standing on y=100, parts painted in order, 3-14 parts, simple and bold. Never a face.
PICTURES: {", ".join(shelf(pics))}
EXAMPLES
"nine swords had broken in his hand": {{"place": "dark", "cam": "shake", "in": "cut", "things": [{{"kind": "swords", "n": 9, "do": "break", "left": 0, "x": 0.5, "size": 5.4, "at": "nine"}}]}}
"the hill was no longer guarded": {{"place": "hill", "cam": "push", "in": "whip", "things": [{{"kind": "crowd", "side": "muslims", "n": 5, "x": 0.28, "size": 2.6, "do": "wait", "face": "left"}}, {{"kind": "mark", "text": "!", "x": 0.84, "y": 0.2, "at": "longer", "red": true}}]}}
"he did not start a rebellion": {{"place": "paper", "cam": "still", "in": "cut", "things": [{{"kind": "flag", "side": "rebels", "x": 0.5, "size": 5.4}}, {{"kind": "cross", "x": 0.5, "size": 6, "at": "rebellion"}}]}}"""


RULES = """STAGE IT LIKE A GREAT ANIMATED EXPLAINER
- Show the idea, don't illustrate the word: a decision is a road that splits, a lost commander is a falling flag, trust is a bridge. One clear idea in each scene, readable in half a second, with something happening in it.
- The key action lands on the spoken word: use that word as "at".
- Never two scenes in a row with the same place or the same composition. Mix scales: huge, tiny, wide, close.
- Little lettering: at most one short text in a scene, and none in most.
- The narrator only where he speaks to the viewer directly, at most one scene in six.
- The bottom fifth is for captions: keep lettering above y 0.6.
RESPECT (always)
- Nobody ever has a face.
- Never show the Prophet (peace be upon him), any prophet, or the best-known Companions (Abu Bakr, Umar, Uthman, Ali and the like) in any form. Use light, a town, a flag, the people listening, or their written name.
- Another honoured person is only "rider": a calm dark silhouette, never in a joke. Muslims are shown with dignity. Humour is only for unnamed people and things.
- A death is a lowered flag, a candle going out or a setting sun."""


def facts(c: dict) -> str:
    """What the story tracker knows about a line, in a few words for the AI."""
    w = c.get("who") or {}
    f = ["nobody can be pictured alone here, use light, places, flags or a listening crowd"] if w.get("holy") else []
    if w.get("war"):
        f.append(f"enemy: {w['foe']}")
        if w["now"] != w["us"]:
            f.append(f"the rider is still with the {w['now']}")
    return f"  [{'; '.join(f)}]" if f else ""


def ask_ai(cuts: list[dict], pics: set, look, llm, cfg: dict, log=print, progress=None) -> list[dict | None]:
    """Every scene staged by the AI, a dozen at a time; None where it gave nothing usable."""
    from .story import SPLIT
    out: list[dict | None] = [None] * len(cuts)
    story = " ".join(c["text"] for c in cuts)[:16000]
    # this part is the same every time, so it is sent once and remembered
    fixed = f"""You are the director of a hand-drawn explainer video. For every numbered scene of the voiceover, stage what is drawn, in this language.

{guide(look, pics)}

{RULES}
{("- The style to work in: " + look.brief) if look.brief else ""}

THE WHOLE STORY, for context: {story}"""
    size = 14
    for a in range(0, len(cuts), size):
        part = cuts[a:a + size]
        before = [f"{(o or {}).get('place')}: " + ", ".join(str(t.get("kind")) for t in (o or {}).get("things", [])[:4]) for o in out[max(0, a - 6):a]]
        rows = "\n".join(f"{i + 1}. ({c['end'] - c['start']:.1f}s) {c['text']}{facts(c)}" + (f"  [the owner asks for: {c['wish']}]" if c.get("wish") else "") for i, c in enumerate(part))
        prompt = f"""{fixed}{SPLIT}JUST BEFORE THESE (don't repeat them): {"; ".join(before) or "this is the start"}

Answer with only a JSON array, exactly {len(part)} objects in order, one for each scene.

SCENES
{rows}"""
        try:
            raw = llm(prompt, cfg, 12000)
            got = _array(raw)
        except Exception as e:  # noqa: BLE001
            log(f"the AI didn't stage scenes {a + 1}-{a + len(part)} ({str(e)[:120]}); the built-in director did")
            got = []
        for j, g in enumerate(got[:len(part)]):
            if isinstance(g, dict) and isinstance(g.get("things"), list) and g["things"]:
                out[a + j] = dict(g, start=part[j]["start"], end=part[j]["end"], text=part[j]["text"], of=part[j].get("of"), who=part[j].get("who"), by="ai")
        if progress:
            progress(min(1.0, (a + size) / len(cuts)), f"Staging the scenes with AI ({min(a + size, len(cuts))} of {len(cuts)})")
    return out


def _array(raw: str) -> list:
    """The JSON array in an answer; a cut-off one still gives its whole objects."""
    m = re.search(r"\[", raw)
    if not m:
        return []
    try:
        got, _ = json.JSONDecoder().raw_decode(raw[m.start():])
        return got if isinstance(got, list) else []
    except json.JSONDecodeError:
        out, pos, dec = [], m.start() + 1, json.JSONDecoder()
        while True:
            b = raw.find("{", pos)
            if b < 0:
                return out
            try:
                o, n = dec.raw_decode(raw[b:])
            except json.JSONDecodeError:
                return out
            out.append(o)
            pos = b + n


# ======================================================================= 3. every scene is checked
def _num(v, lo, hi, d):
    try:
        return round(min(hi, max(lo, float(v))), 3)
    except (TypeError, ValueError):
        return d


def _hex(v):
    if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        return [int(v[i:i + 2], 16) for i in (1, 3, 5)]
    return [int(_num(c, 0, 255, 0)) for c in v[:3]] if isinstance(v, (list, tuple)) and len(v) >= 3 else None


WORDS_TOO = {"said", "job"}  # names that are also everyday words: only counted with a capital inside a sentence


def _unseen_in(text: str) -> list[str]:
    t = " " + re.sub(r"[^\w' ]+", " ", re.sub(r"['’]s\b", "", text)) + " "
    low = t.lower()
    return [n for n in PROPHETS | NOT_DRAWN if n not in WORDS_TOO and f" {n} " in low] + [m.group(1).lower() for m in re.finditer(r"\w (Said(?= ibn)|Job) ", t)]


def unseen(text: str) -> bool:
    """Does this name someone who is never drawn?"""
    return bool(_unseen_in(text))


BLANK = {"paper", "page", "dark", "rays"}  # places with nothing in them until something is drawn
LIGHTING = {"spotlight", "light", "lights", "sun", "moon", "clouds"}  # it lights something; alone it says little


def clean(s: dict, words: list[dict], pics: set, seed: int = 0) -> dict:
    """A scene that is safe to draw, whatever was written."""
    dur = round(max(.3, s["end"] - s["start"]), 3)
    ws = [w for w in words if s["start"] - .02 <= w["start"] < s["end"] - .02]

    def when(v, q):
        if isinstance(v, str):
            b = bare(v.split()[0]) if v.split() else ""
            for w in ws:
                if b and (bare(w["word"]) == b or (len(b) > 3 and bare(w["word"]).startswith(b[:6]))):
                    return round(max(0, w["start"] - s["start"] - .06), 3)
            v = .15 + q * .25
        return _num(v, 0, max(0, dur - .45), 0.0)
    text = s.get("text") or " ".join(w["word"] for w in ws)
    who = s.get("who") or {}
    named = bool(re.search(PROPHET, text.lower()))
    holy = who.get("holy") or ("prophet" if named else "named" if unseen(text) and not re.search(r"khalid|soldier|enemy|army", text.lower()) else "")
    hero = who.get("hero", True) and not holy and not who.get("ban")  # may the honoured rider be in this picture?
    us, now = who.get("us") or "muslims", who.get("now")
    folk = any(isinstance(t, dict) and t.get("kind") == "crowd" for t in s.get("things") or [])
    out = {"start": s["start"], "end": s["end"], "dur": dur, "text": text, "seed": int(s.get("seed", seed)),
           "place": s.get("place") if s.get("place") in sc.PLACES else "desert", "cam": s.get("cam") if s.get("cam") in sc.CAMS else "push",
           "in": s.get("in") if s.get("in") in sc.INS else "cut", "things": []}
    if s.get("by"):
        out["by"] = s["by"]
    if s.get("fx") is not None:
        out["fx"] = _num(s["fx"], .1, .9, .5)
    lettering, terms = 0, []
    for q, t in enumerate(s.get("things") or []):
        if not isinstance(t, dict):
            continue
        kind = str(t.get("kind") or "")
        if kind == "term":  # a word with its meaning: it may still be there from the scene before (at < 0)
            word, means = str(t.get("text") or "").strip()[:40], str(t.get("means") or "").strip(" ()")[:80]
            if word and means:
                at = t.get("at", 0)
                terms.append({"kind": "term", "text": word, "means": means, "x": _num(t.get("x"), .05, .95, .5), "y": _num(t.get("y"), .05, .62, .16), "at": when(at, q) if isinstance(at, str) else _num(at, -9, max(0, dur - .1), 0.0),
                              **({"until": _num(t["until"], .2, 99, 99)} if t.get("until") is not None else {}), **({"size": _num(t["size"], .5, 1.4, 1)} if t.get("size") is not None else {})})
            continue
        if kind in pics and kind not in sc.OBJECTS and kind not in sc.WORDS and kind not in sc.ACTORS and kind not in sc.SET and kind != "mark":
            t, kind = dict(t, name=kind), "pic"
        n = {"kind": kind, "x": _num(t.get("x"), -.1, 1.1, .5), "at": when(t.get("at", 0), q)}
        if t.get("size") is not None:
            n["size"] = _num(t["size"], .3, 9, 4)
        for f in ("up", "dy", "turn", "w", "y"):
            if t.get(f) is not None:
                n[f] = _num(t[f], *{"up": (-1, 7), "dy": (-.5, .12), "turn": (-1.6, 1.6), "w": (.05, 1.1), "y": (.05, .62)}[f], 0)
        if t.get("face") in ("left", "right"):
            n["face"] = t["face"]
        if t.get("enter"):
            n["enter"] = True
        label = " ".join(str(t.get(f) or "") for f in ("who", "name", "label"))
        if kind in sc.ACTORS:
            n["do"] = t.get("do") if t.get("do") in sc.DOES + ["rise"] else "stand"
            if t.get("side") in sc.SIDES:
                n["side"] = t["side"]
            elif kind in ("rider", "cavalry") and t.get("side"):
                n["side"] = "muslims"
            if kind in ("crowd", "cavalry"):
                n["n"] = int(_num(t.get("n"), 1 if kind == "crowd" else 2, 12 if kind == "crowd" else 8, 5))
            if t.get("hold") in ("spear", "shield", "flag", "rod", ""):
                n["hold"] = t["hold"]
            if t.get("look") is not None:
                n["look"] = int(_num(t["look"], 0, 40, 1))
            if n.get("side") == "muslims" and n["do"] in ("shake", "retreat"):  # they stand firm; nobody makes fun of them
                n.update(do="wait" if n["do"] == "shake" else "march", **({"hold": "shield"} if n["do"] == "shake" else {}))
            if who.get("sad") and n["do"] == "cheer" and n.get("side") in (us, None):
                n["do"] = "wait"
            flag = {"kind": "flag", "side": now or us if (now or us) in sc.SIDES else "people", "x": n["x"], "at": n["at"], "size": 5, "do": "raise", **({"dy": n["dy"], "size": 3.4} if n.get("dy", 0) < -.2 else {})}
            if unseen(label):
                continue  # someone who is never drawn
            if kind == "narrator":
                if holy == "prophet":
                    continue  # nobody stands where he is spoken of
                n["pose"] = t.get("pose") if t.get("pose") in ("idle", "thinking", "shocked", "point_right", "point_left") else "idle"
            elif kind == "cavalry":
                if t.get("lead") and not holy and not who.get("ban"):
                    n["lead"] = True
                if holy == "prophet" and named:
                    continue
            elif kind in ("man", "rider") and holy == "prophet":  # a lone figure beside his name could be taken for him
                if folk:
                    continue
                folk = True
                n.update(kind="crowd", side="muslims", n=5, size=3, do="wait", hold="", x=.5)
                n.pop("dy", None)
            elif kind == "man" and holy or kind == "rider" and not hero:  # his flag, his light or his footsteps stand for him
                n = flag if who.get("war", True) and kind == "rider" or who.get("foe") not in (None, "enemy") else {"kind": "footprints", "x": .16, "at": n["at"], "size": 4.4, "dy": .06, "do": "pop"} if n["do"] in ("march", "run", "leave") else \
                    {"kind": "lamp", "x": n["x"], "at": n["at"], "size": 2.6, "do": "pop"}
                if any(x["kind"] == n["kind"] for x in out["things"]):
                    continue
            elif kind == "rider" and now and n.get("side") and n["side"] != now:
                n["side"] = now  # he rides under his own side's flag, as it was at that point of the story
        elif kind in sc.WORDS or kind == "mark":
            n["text"] = str(t.get("text") or "").strip()[:36]
            if not n["text"]:
                continue
            if kind != "mark":
                lettering += 1
                if lettering > 3:
                    continue
            for f in ("red", "light"):
                if t.get(f):
                    n[f] = True
            if t.get("max"):
                n["max"] = _num(t["max"], .15, .95, .8)
        elif kind == "pic":
            if t.get("name") not in pics:
                continue
            n["name"], n["do"] = t["name"], t.get("do") if t.get("do") in sc.OBJ_DOES else "pop"
        elif kind == "draw":
            parts = []
            for p in (t.get("parts") or [])[:24]:
                pts = [[_num(a[0], -30, 130, 50), _num(a[1], -30, 130, 50)] for a in (p.get("pts") or [])[:60] if isinstance(a, (list, tuple)) and len(a) >= 2] if isinstance(p, dict) else []
                if len(pts) >= 2:
                    fill = _hex(p.get("fill")) if len(pts) > 2 else None
                    parts.append({"pts": pts, "fill": fill, "w": _num(p.get("w"), 0, 24, 5), "closed": bool(p.get("closed", fill is not None)), "curve": bool(p.get("curve", True)), **({"ink": _hex(p["ink"])} if _hex(p.get("ink")) else {})})
            if not parts:
                continue
            n["parts"], n["do"] = parts, t.get("do") if t.get("do") in sc.OBJ_DOES else "pop"
        elif kind in sc.OBJECTS or kind in sc.SET:
            n["do"] = t.get("do") if t.get("do") in sc.OBJ_DOES else "pop"
            if t.get("side") in sc.SIDES:
                n["side"] = t["side"]
            for f, lo, hi in (("n", 1, 12), ("left", 0, 12), ("every", .08, 1), ("tip", -1, 1), ("out", .2, 30), ("to", -3, 3), ("bend", -1.6, 1.6), ("dur", .2, 4)):
                if isinstance(t.get(f), (int, float)) and not isinstance(t.get(f), bool):
                    n[f] = _num(t[f], lo, hi, 0)
            for f in ("left", "right"):
                if t.get(f) in ("stones", "sword", "light"):
                    n[f] = t[f]
            if t.get("pick") in ("left", "right"):
                n["pick"] = t["pick"]
            for f in ("open", "missing"):
                if t.get(f):
                    n[f] = True
            if kind == "scroll" and t.get("seal") is False:
                n["seal"] = False
            if t.get("text"):
                n["text"] = str(t["text"])[:26]
            if kind == "timeline" and not n.get("text"):
                continue
            if _hex(t.get("col")):
                n["col"] = _hex(t["col"])
        else:
            continue
        out["things"].append(n)
    out["things"] = out["things"][:9] + terms[:2]
    if s.get("of"):
        out["of"] = s["of"]
    if who:
        out["who"] = who
    if s.get("night") and out["place"] in OUTSIDE:
        out["night"] = True
    if any(re.search(r"allah|muhammad|quran|islam|الله|محمد", str(t.get("text") or ""), re.I) or t["kind"] == "kaaba" or t.get("name") in ("mosque", "kaaba") for t in out["things"]):
        out["things"] = [t for t in out["things"] if t["kind"] != "cross"]  # nothing holy is ever crossed out
    for x in [t for t in out["things"] if t["kind"] == "cross"]:  # and neither is anything of our own side
        reach = .05 * float(x.get("size") or 4) * .45 + .03
        for t in [t for t in out["things"] if t is not x and (t.get("side") == us or t["kind"] == "rider") and abs(t["x"] - x["x"]) < reach + (.09 if t["kind"] in ("flag", "man") else .2)]:
            if t["kind"] == "flag" and abs(t["x"] - x["x"]) < .08:
                t.update(kind="helmet", size=round(float(t.get("size") or 4) * .7, 1), do="pop")
                t.pop("side", None)
            elif t["kind"] == "flag":
                x["size"], x["up"] = min(3.4, float(x.get("size") or 4)), max(.6, float(x.get("up") or 0))
            elif t["kind"] == "crowd":
                t.update(x=.17, w=.26, n=min(5, t.get("n", 5)), face="right")
            elif x in out["things"]:
                out["things"].remove(x)
    alone = [t for t in out["things"] if t["kind"] == "man" and t.get("side") in (us, now)]
    if hero and who.get("hero") and len(alone) == 1 and not any(t["kind"] == "rider" or t.get("lead") for t in out["things"]):
        t = alone[0]  # one figure of his side, in a line about him, would be taken for him: then it is the silhouette
        t.update(kind="rider", side=now or us, size=round(max(3.2, t.get("size", 4.4) * .85), 2), do=t["do"] if t["do"] in ("march", "run", "rise") else "stand")
        t.pop("hold", None), t.pop("look", None)
    solid = [t for t in out["things"] if t["kind"] not in sc.WORDS and t["kind"] not in sc.OVER and t["kind"] != "mark"]
    for t in solid:  # the action waits for its word, but not until the scene is nearly over
        t["at"] = min(t["at"], round(dur * (.42 if t.get("do") == "drop" else .62), 3))
    lead = [t for t in solid if t["kind"] not in LIGHTING] or solid or [t for t in out["things"] if t["kind"] in sc.WORDS]
    if lead:  # an empty page is never what you see first
        first, read = min(lead, key=lambda t: t["at"]), any(t["kind"] in sc.WORDS and t["at"] <= .12 for t in out["things"])
        first["at"] = min(first["at"], round(dur * .35, 3) if read else .1 if out["place"] in BLANK else .35)
    if not out["things"]:
        key = keyphrase(text) or " ".join(text.split()[:3]) or "..."
        out["things"] = [{"kind": "big", "text": key[:36], "x": .5, "y": .38, "at": .1}]
        out["place"] = "paper"
    return out


def joins(scenes: list[dict]) -> list[dict]:
    """Choose how scenes change when nobody did: mostly clean cuts, a real transition now and then."""
    since = 9
    for i, s in enumerate(scenes):
        if i == 0:
            s["in"] = "cut"
            continue
        if s["in"] == "cut" and s.get("by") != "ai":
            p, t = scenes[i - 1], s["text"].lower()
            want = "cut"
            if s["dur"] > 1.3 and p["dur"] > 1.0 and since >= 2:
                if re.search(r"years|before|earlier|go back|later", t):
                    want = "page"
                elif re.search(r"suddenly|but here|noticed|attack|struck", t):
                    want = "whip"
                elif any(x["kind"] == "narrator" for x in s["things"]):
                    want = "iris"
                elif re.search(r"eventually|then|now\b", t):
                    want = "wipe"
                elif s["place"] in ("dusk", "night") and p["place"] != s["place"]:
                    want = "tilt"
                elif since >= 4:
                    want = ("punch", "drop", "wipe", "tilt")[(i + s["seed"]) % 4]
            s["in"] = want
        since = 0 if s["in"] != "cut" else since + 1
        a, b = sc.SPAN[s["in"]]
        if scenes[i - 1]["dur"] < a + .5 or s["dur"] < b + .4:
            s["in"] = "cut"
    return scenes


def plan(words: list[dict], total: float, pics: set, look, cfg: dict | None = None, llm=None, log=print, progress=None,
         wishes: list[tuple[float, float, str]] | None = None) -> list[dict]:
    """wishes: (from, to, what you asked to see) for the lines where you wrote it down."""
    cuts = cut(words, total, look.pace)
    for a, b, w in wishes or []:
        for c in cuts:
            if a <= (c["start"] + c["end"]) / 2 < b:
                c["wish"] = w
    base = by_rules(cuts, pics)
    if llm is not None:
        ai = ask_ai(cuts, pics, look, llm, cfg or {}, log, progress)
        n = sum(a is not None for a in ai)
        log(f"{n} of {len(cuts)} scenes staged by the AI" + ("" if n == len(cuts) else ", the rest by the built-in director"))
        base = [a or b for a, b in zip(ai, base)]
    out = [clean(s, words, pics, i * 7 + 3) for i, s in enumerate(base)]
    for s, c in zip(out, cuts):
        if c.get("wish"):
            s["wish"] = c["wish"]
    return joins(out)
