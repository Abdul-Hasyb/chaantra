"""Arabic words: what they mean, how a voice has to say them, and the big lettering that explains them in the picture.

- `said` writes out what a voice can't read: ﷺ becomes "peace be upon him", and words an AI voice gets wrong (Hijrah
  comes out as "Hera") are spelled in sounds for it.
- `show` puts the word in big letters into the scene in which it is said, with its simple meaning in brackets, in a spot
  where the picture is calm, for as long as it takes to read. A word is explained again when it comes back much later."""
from __future__ import annotations

import re
import unicodedata

import numpy as np

NAME = "Words"

# the word (and how else it is written) | how it is shown | what it means, simply | how it is said, where AI voices get it wrong
WORDS = """
hijrah, hijra | Hijrah | migration from one place to another | hˈɪʤɹə
saifullah, sayfullah, saif allah, sayf allah | Saifullah | the Sword of Allah
sahih al bukhari, sahih bukhari | Sahih al-Bukhari | a trusted book of the sayings of the Prophet ﷺ
sahih muslim | Sahih Muslim | a trusted book of the sayings of the Prophet ﷺ
hadith, ahadith | Hadith | recorded sayings of the Prophet ﷺ
sunnah, sunna | Sunnah | the way of the Prophet ﷺ
seerah, sirah | Seerah | the life story of the Prophet ﷺ
sahabah, sahaba | Sahabah | the Companions of the Prophet ﷺ
sahabi | Sahabi | a Companion of the Prophet ﷺ
ansar | Ansar | the helpers, Muslims of Madinah
muhajirun, muhajirin, muhajireen, muhajiroon | Muhajirun | those who migrated from Makkah | muhˌɑʤɪɹˈun
rashidun | Rashidun | the rightly guided
caliph | Caliph | leader of the Muslims after the Prophet ﷺ
caliphate, khilafah, khilafat | Caliphate | the state led by the Caliph
ummah, umma | Ummah | the whole Muslim community
shahada, shahadah | Shahada | the Muslim declaration of faith
tawhid, tawheed | Tawhid | belief that Allah is One
salah, salat, salaah | Salah | the daily prayer
zakat, zakah | Zakat | yearly charity for those in need
sadaqah, sadaqa | Sadaqah | charity given freely | sˈɑdəkə
sawm | Sawm | fasting
hajj | Hajj | the great pilgrimage to Makkah
umrah, umra | Umrah | the smaller pilgrimage to Makkah
taqwa | Taqwa | being mindful of Allah
tawakkul | Tawakkul | putting your trust in Allah | təwˈɑkʊl
sabr | Sabr | patience
dhikr, zikr | Dhikr | remembering Allah
wudu, wudhu | Wudu | washing before prayer
adhan, azan | Adhan | the call to prayer
jannah | Jannah | Paradise
jahannam | Jahannam | Hell
akhirah | Akhirah | the life after death
barakah | Barakah | blessing
jihad | Jihad | striving for the sake of Allah
ghazwa, ghazwah | Ghazwa | a battle the Prophet ﷺ took part in
fatwa | Fatwa | a ruling given by a scholar
sharia, shariah | Sharia | Islamic law
fiqh | Fiqh | the study of Islamic law
ulama, ulema | Ulama | religious scholars
wahy | Wahy | revelation from Allah
surah | Surah | a chapter of the Quran
ayah | Ayah | a verse of the Quran
tafsir, tafseer | Tafsir | explanation of the Quran
khutbah, khutba | Khutbah | a sermon
masjid | Masjid | a mosque
qiblah, qibla | Qiblah | the direction of prayer
kaaba, kabah | Kaaba | the House of Allah in Makkah
zamzam | Zamzam | the well beside the Kaaba
munafiq, munafiqun, munafiqeen | Munafiq | a hypocrite, a false believer
bayah | Bay'ah | a pledge of loyalty
shura | Shura | deciding by consultation
jahiliyyah, jahiliyya, jahiliyah | Jahiliyyah | the time of ignorance before Islam
isra | Isra | the night journey
miraj | Mi'raj | the rising through the heavens
fitnah, fitna | Fitnah | a time of trial and trouble
janazah, janaza | Janazah | the funeral prayer
tahajjud | Tahajjud | prayer late in the night
laylatul qadr, laylat al qadr | Laylat al-Qadr | the Night of Power
inshallah, insha allah | Insha'Allah | if Allah wills
alhamdulillah | Alhamdulillah | all praise is for Allah | ælhˌæmdulɪlˈɑ
subhanallah, subhan allah | SubhanAllah | glory be to Allah | subhˌɑnəlˈɑ
mashallah, masha allah | MashaAllah | as Allah has willed
astaghfirullah | Astaghfirullah | I ask Allah for forgiveness | æstˌɑɡfɪɹˈʊlə
bismillah | Bismillah | in the name of Allah
allahu akbar | Allahu Akbar | Allah is the Greatest
ridda wars | Ridda Wars | ridda = turning back from Islam
ridda | Ridda | turning back from Islam
quraysh, quraish | Quraysh | the leading tribe of Makkah
banu makhzum, bani makhzum | Banu Makhzum | a powerful clan of the Quraysh
banu hashim, bani hashim | Banu Hashim | the clan of the Prophet ﷺ
khazraj | Khazraj | a tribe of Madinah
thaqif | Thaqif | the tribe of Ta'if
hawazin | Hawazin | a large Arab tribe
uhud | Uhud | a mountain near Madinah | ˈuhʊd
badr | Badr | a place southwest of Madinah
khandaq | Khandaq | the trench
treaty of hudaybiyyah, treaty of hudaybiyah, treaty of hudaibiyah, treaty of hudaibiyyah | Treaty of Hudaybiyyah | a peace agreement made near Makkah
hudaybiyyah, hudaybiyah, hudaibiyah, hudaibiyyah | Hudaybiyyah | a place just outside Makkah | hˌudAbˈijə
khaybar, khaibar | Khaybar | an oasis north of Madinah
hunayn, hunain | Hunayn | a valley near Makkah | hunˈAn
taif | Ta'if | a mountain city near Makkah
tabuk | Tabuk | a town in the far north of Arabia | tɑbˈuk
mutah | Mu'tah | a place in today's Jordan | mˈutɑ
yamama, yamamah | Yamama | a region in central Arabia
walaja | Walaja | a place in Iraq
qadisiyyah, qadisiyya, qadisiyah | Qadisiyyah | a place in southern Iraq
ajnadayn, ajnadain | Ajnadayn | a battlefield in Palestine
yarmouk, yarmuk | Yarmouk | a river by Syria and Jordan | jɑɹmˈuk
ain jalut, ayn jalut | Ain Jalut | the Spring of Goliath | ˈIn ʤəlˈut
al quds | Al-Quds | Jerusalem | æl kˈʊdz
al aqsa | Al-Aqsa | the farthest mosque, in Jerusalem
al andalus | Al-Andalus | Muslim Spain and Portugal
al siddiq, as siddiq | al-Siddiq | the truthful | æs sɪdˈik
al faruq, al farooq | al-Faruq | he who tells right from wrong
asadullah | Asadullah | the Lion of Allah | ˈæsədʊlˌɑ
mamluk, mamluks | Mamluks | slave soldiers who became rulers
"""
# words that need no explaining, only a voice that says them right
SOUNDS = {"makhzum": "mɑkzˈum", "bukhari": "bʊkˈɑɹi", "al bukhari": "ˌælbʊkˈɑɹi", "umar": "ˈumɑɹ", "madinah": "mədˈinə", "medina": "mədˈinə"}
# names and words that AI voices get nearly right: understood, but not how they are said ("Yoo-bay-duh", "Bill")
NAMES = """allah əlˈɑ | quran kʊɹˈɑn | quraysh quraish kʊɹˈAʃ | badr bˈɑdəɹ | saifullah sayfullah sˌIfʊlˈɑ | sahih səhˈi | salah səlˈɑ
sahabah sahaba səhˈɑbə | khaybar khaibar kˈIbɑɹ | qadisiyyah qadisiyya qadisiyah kˌɑdɪsˈijə | janazah janaza ʤənˈɑzə | barakah bˈɑɹəkə | akhirah ˈɑkɪɹə
jahiliyyah jahiliyya jahiliyah ʤˌɑhɪlˈijə | tahajjud təhˈɑʤʊd | faruq farooq fəɹˈuk | al-faruq al-farooq ˌælfəɹˈuk | jarrah ʤəɹˈɑ | al-jarrah ˌælʤəɹˈɑ
khattab kətˈɑb | al-khattab ˌælkətˈɑb | al-as ælˈɑs | abi ˈɑbi | talib tˈɑlɪb | abdullah ˌæbdʊlˈɑ | jafar jaafar ʤˈɑfɑɹ | rawahah rawaha ɹəwˈɑhɑ
ubaydah ubaidah ubayda ubaida ubˈAdə | aisha aishah ayesha ɑˈiʃə | fatimah fˈɑtɪmə | khadijah khadija kədˈiʤə | husayn hussain hussein husain husˈAn
bilal bɪlˈɑl | nur noor nˈuɹ | ziyad zijˈɑd | musa mˈusə | nusayr nusair nusˈAɹ | harun haroon hɑɹˈun | muawiyah muawiya muˈɑwijə | waqqas wəkˈɑs
musaylimah musaylima musˈAlɪmə | zubayr zubair zubˈAɹ | ibrahim ˌɪbɹəhˈim | isa ˈisə | yunus jˈunʊs | dawud dawood dɑwˈud | sulayman sulaiman sˌulAmˈɑn
nuh nˈu | ishaq ɪshˈɑk | yaqub yaqoob jɑkˈub | jibril jibreel ʤɪbɹˈil | najashi nəʤˈɑʃi | sumayyah sumˈIjə | umayr umair umˈAɹ | musab mˈusɑb
hurairah hurayrah hurayra huraira huɹˈAɹə | usamah usama usˈɑmə | suhayl suhail suhˈAl | umayyah umayya umˈIjə"""
AGAIN = 240.0  # a word is explained again when it was last shown this many seconds ago...
AGAIN_HARD = 20.0  # ...and one that voices stumble over nearly every time it is said
SIGNS = [  # the signs and short forms people write
    ("saw", r"\ufdfa|\((?:PBUH|pbuh|P\.B\.U\.H\.?|SAWS?|saws?|S\.A\.W\.?S?\.?)\)|\bPBUH\b|(?<=Muhammad )SAWS?\b|(?<=Prophet )SAWS?\b"),
    ("swt", r"\ufdfb|\((?:SWT|swt|S\.W\.T\.?)\)|(?<=Allah )SWT\b"), ("ra", r"\ufd41|\((?:RA|R\.A\.?)\)"), ("raha", r"\ufd42"), ("rahum", r"\ufd43"),
    ("as", r"\ufd47|\((?:AS|A\.S\.?)\)")]
BLESSINGS = {  # what is said there, by the letters the text is written in
    "english": {"saw": "peace be upon him", "swt": "glorified and exalted is He", "ra": "may Allah be pleased with him", "raha": "may Allah be pleased with her", "rahum": "may Allah be pleased with them", "as": "peace be upon him"},
    "roman": {"saw": "sallallahu alaihi wasallam", "swt": "subhanahu wa ta'ala", "ra": "radiyallahu anhu", "raha": "radiyallahu anha", "rahum": "radiyallahu anhum", "as": "alaihis salam"},
    "arabic": {"saw": "صلی اللہ علیہ وسلم", "swt": "سبحانہ و تعالیٰ", "ra": "رضی اللہ عنہ", "raha": "رضی اللہ عنہا", "rahum": "رضی اللہ عنہم", "as": "علیہ السلام"},
    "hindi": {"saw": "सल्लल्लाहु अलैहि वसल्लम", "swt": "सुब्हानहू व तआला", "ra": "रज़ियल्लाहु अन्हु", "raha": "रज़ियल्लाहु अन्हा", "rahum": "रज़ियल्लाहु अन्हुम", "as": "अलैहिस्सलाम"}}


def key(w: str) -> str:
    """'Mu’tah,' -> 'mutah'; "al-Bukhari's" -> 'al bukhari'."""
    w = re.sub(r"['’]s\b", "", unicodedata.normalize("NFKD", w)).lower().replace("-", " ")
    return " ".join(re.sub(r"[^a-z ]", "", w).split())


def _table() -> tuple[dict, int]:
    t: dict = {}
    for row in WORDS.strip().splitlines():
        c = [x.strip() for x in row.split("|")]
        for k in c[0].split(","):
            t[k.strip()] = {"show": c[1], "means": c[2], "say": c[3] if len(c) > 3 else "", "id": c[1]}
    for x in t.values():  # Mu'tah is hard to say; so "Treaty of Hudaybiyyah" is, too
        x["hard"] = bool(x["say"]) or any(p in SOUNDS or t.get(p, {}).get("say") for p in key(x["show"]).split())
    return t, max(len(k.split()) for k in t)


TABLE, LONGEST = _table()
SAY = {key(k): p for *ks, p in (x.split() for x in re.split(r"[|\n]", NAMES)) for k in ks} | {k: v["say"] for k, v in TABLE.items() if v["say"]} | SOUNDS  # word -> its sounds


# ======================================================================= for the voice
def _links(text: str) -> str:
    """[Hijrah](/hˈɪʤɹə/): the way Kokoro is told how a word sounds."""
    def one(m):
        w = m.group(0)
        core = re.sub(r"['’]s$", "", w)
        s = SAY.get(key(core))
        if not s and "-" in core and not key(core).startswith("al "):  # al-Bukhari is one word; Ain-Jalut two
            return w
        return f"[{w}](/{s}{'z' if core != w else ''}/)" if s else w
    for k in [k for k in SAY if " " in k]:  # "Ain Jalut"
        text = re.sub(r"(?<![\w\[-])" + k.replace(" ", "[ -]") + r"(?![\w-])", lambda m, k=k: f"[{m.group(0)}](/{SAY[k]}/)", text, flags=re.I)
    return "".join(p if p.startswith("[") else re.sub(r"[A-Za-z][\w’'-]*[A-Za-z]", one, p) for p in re.split(r"(\[[^\]]+\]\(/[^)]*/\))", text))


def _letters(text: str, language: str) -> str:
    n = {"arabic": len(re.findall(r"[\u0620-\u06d3]", text)), "hindi": len(re.findall(r"[\u0900-\u097f]", text)), "latin": len(re.findall(r"[A-Za-z]", text))}
    best = max(n, key=n.get)
    return best if best != "latin" else "roman" if language in ("Urdu", "Hindi") else "english"


def said(text: str, marks: bool = False, language: str = "English") -> str:
    """The text as it should be spoken: signs like ﷺ written out, and with marks also the sounds of words an AI voice gets wrong."""
    if any(re.search(rx, text) for _, rx in SIGNS):
        how = _letters(text, language)
        for which, rx in SIGNS:
            what = BLESSINGS[how][which]
            if how in ("arabic", "hindi"):
                text = re.sub(r"\s*(?:" + rx + ")", " " + what, text)
                continue
            text = re.sub(r"[ ,]*(?:" + rx + r")\s*([,;:.?!]?)", lambda m: f", {what}" + (m.group(1) or ("," if text[m.end():].strip() else ".")) + (" " if text[m.end():].strip() else ""), text)
        text = re.sub(r"  +", " ", text).strip()
    return _links(text) if marks else text


# ======================================================================= in the picture
def find(words: list[dict]) -> list[dict]:
    """Every known word in what is said: {id, show, means, hard, at, end}, the longest name first ('Banu Makhzum', not 'Makhzum')."""
    ks = [key(w["word"]) for w in words]
    out, i = [], 0
    while i < len(ks):
        for n in range(min(LONGEST, len(ks) - i), 0, -1):
            hit = TABLE.get(" ".join(k for k in ks[i:i + n] if k)) if all(ks[i:i + n]) else None
            if hit and n > 1 and any(re.search(r"[.?!,;:]['\"”]?$", w["word"]) for w in words[i:i + n - 1]):
                hit = None  # not across a pause
            if hit:
                out.append(dict(hit, at=words[i]["start"], end=words[i + n - 1]["end"], i=i, n=n))
                i += n - 1
                break
        i += 1
    return out


def _son(words: list[dict], hero: str) -> dict | None:
    """The first time the whole name of the person the story is about is said: 'Khalid ibn al-Walid' (Khalid, son of al-Walid)."""
    for i, w in enumerate(words[:-2]):
        if hero and key(w["word"]) == hero and key(words[i + 1]["word"]) in ("ibn", "bin", "bint"):
            n = 4 if key(words[i + 2]["word"]) in ("abi", "abu", "al") and i + 3 < len(words) else 3
            rest = " ".join(x["word"].strip(",.?!;:'\"“”") for x in words[i + 2:i + n])
            first = w["word"].strip(",.?!;:'\"“”")
            rest = re.sub(r"['’]s$", "", rest)
            return {"id": "ibn", "show": f"{first} {key(words[i + 1]['word'])} {rest}", "means": f"{first}, {'daughter' if key(words[i + 1]['word']) == 'bint' else 'son'} of {rest}", "hard": False,
                    "at": w["start"], "end": words[i + n - 1]["end"], "i": i, "n": n}
    return None


def cards(words: list[dict], total: float, start: float = 0.0, hero: str = "") -> list[dict]:
    """Which words are explained, from when to when: [{show, means, at, until}] in order."""
    last: dict[str, float] = {}
    got, before = [], -99.0
    all_ = find(words)
    name = _son([w for w in words if w["start"] >= start], hero)
    for c in sorted(all_ + ([name] if name else []), key=lambda c: c["at"]):
        if c["at"] < start or c["id"] == "Ridda" and "Ridda Wars" in last and c["at"] - last["Ridda Wars"] < AGAIN:
            continue
        ago = c["at"] - last.get(c["id"], -1e9)
        if ago < (AGAIN_HARD if c["hard"] else AGAIN) or (c["id"] in last and not c["hard"] and c["at"] - before < 4):
            continue
        last[c["id"]] = before = c["at"]
        n = len((c["show"] + " " + c["means"]).split())
        got.append(dict(show=c["show"], means=c["means"], word=c["at"], at=c["at"] - .12, until=max(c["at"] + min(4.2, 1.0 + .3 * n), c["end"] + .8)))
    for a, b in zip(got, got[1:] + [{"at": total + .01, "word": total}]):  # two close together: the first comes a little early, and goes when the next one comes
        short = a["until"] - b["at"]
        if short > 0:
            a["at"] -= min(.55, short)
            a["until"] = b["at"] - .02
    for a, b in zip(got, got[1:]):
        b["at"] = max(b["at"], a["at"] + 1.2)
        a["until"] = min(a["until"], b["at"] - .02)
    return [dict(c, at=round(max(start, c["at"]), 3), until=round(min(total, c["until"]), 3)) for c in got if c["until"] - c["at"] > .9]


def show(plan: list[dict], words: list[dict], stage, log=print, hero: str = "") -> int:
    """Put the cards into the scenes of a finished plan. Returns how many there are."""
    from . import scenes as sc
    from .director import hero_of
    for s in plan:
        s["things"] = [t for t in s["things"] if t["kind"] != "term"]
    start = max([s["end"] for s in plan if s.get("set")], default=0.0)
    got = cards(words, plan[-1]["end"], start, hero or hero_of(" ".join(s["text"] for s in plan)))
    before = 0.0
    for c, nxt in zip(got, got[1:] + [{"at": 1e9}]):
        i = next((i for i, s in enumerate(plan) if s["start"] <= c["at"] < s["end"]), len(plan) - 1)
        s = plan[i]
        left = s["end"] - c["at"]
        if left < .3 and i + 1 < len(plan):  # said across a cut: it comes with the new picture
            i, c["at"] = i + 1, s["end"]
        elif left < 1.5:  # its scene is nearly over: it comes a little before the word, so there is time to read it there
            c["at"] = max(c["at"] - .7, s["start"] + .15, s["end"] - 1.5, before + .02)
        need = c["until"] - c["word"]
        idx = [j for j in range(i, len(plan)) if not plan[j].get("set") and plan[j]["start"] < c["until"] - .3
               and (j == i or plan[j]["start"] - c["at"] < max(1.9, .72 * need))]  # (once it could be read, it goes with its picture)
        if not idx:
            continue
        end = plan[idx[-1]]["end"]
        if end - .02 <= nxt["at"] and end - c["until"] < 1.6:
            c["until"] = end + 1  # it stays until the picture changes
        before = min(c["until"], end)
        spot = _spot(plan, idx, c, stage, sc)
        for q, j in enumerate(idx):
            s = plan[j]
            s["things"].append(dict(kind="term", text=c["show"], means=c["means"], at=round(c["at"] - s["start"], 3), until=round(c["until"] - s["start"], 3), **spot))
            if q:  # it stands still while the picture behind it changes
                s["in"] = "cut"
    if got:
        log(f"wrote {len(got)} Arabic words big into their scenes, with the meaning in brackets")
    return len(got)


PLAIN = {"map", "page", "paper", "rays", "dusk", "night", "dark"}  # lines that may run behind some lettering: a border, a sun


def _twin(t: dict, c: dict, sc) -> bool:
    """Lettering that says the same word as the card."""
    if t["kind"] not in sc.WORDS or t["kind"] in ("term", "arabic"):
        return False
    a, b = f" {key(str(t.get('text')))} ", f" {key(c['show'])} "
    return bool(a.strip()) and (a in b or b in a)


def _mask(im: np.ndarray, blank: np.ndarray) -> np.ndarray:
    return np.abs(im.astype(np.int16) - blank.astype(np.int16)).sum(2) > 40


def _find(m: np.ndarray, shape: np.ndarray, want=(.5, 0.0), low=.74, side=.03) -> tuple[float, float, float]:
    """(how much it covers, middle x, middle y) of the calmest place for some lettering, near the wanted one if it can be."""
    h, w = m.shape
    bh, bw = shape.shape
    f, best = shape.astype(np.float32), None
    n = float(f.sum()) or 1.0
    for y in range(int(h * .04), max(int(h * .04) + 1, int(h * low) - bh), max(2, h // 90)):
        for x in range(int(w * side), max(int(w * side) + 1, int(w * (1 - side)) - bw), max(3, w // 60)):
            c = m[y:y + bh, x:x + bw]
            if c.shape != f.shape:
                continue
            over = float((c * f).sum()) / n
            cost = 3 * over + .06 * abs(y / h - want[1]) + .05 * abs((x + bw / 2) / w - want[0])
            if best is None or cost < best[0]:
                best = (cost, over, (x + bw / 2) / w, (y + bh / 2) / h)
    return best[1:] if best else (1.0, .5, .3)


def _shape(stage, thing: dict) -> tuple[np.ndarray, float]:
    """The room some lettering takes, line by line (nothing between a short word and the ends of the long line below it),
    and how far its middle is below its y."""
    page = {"place": "paper", "cam": "still", "in": "cut", "things": [], "dur": 9.0, "start": 0.0, "end": 9.0, "seed": 1}
    m = _mask(stage.draw(dict(page, things=[dict(thing, at=0, x=.5, y=.35)]), 6.0), stage.draw(page, 6.0))
    ys, xs = np.nonzero(m)
    if not len(ys):
        return np.ones((1, 1), bool), 0.0
    c = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    out = np.zeros_like(c)
    for r in range(len(c)):
        q = np.nonzero(c[max(0, r - 3):r + 4].any(0))[0]
        if len(q):
            out[r, max(0, q[0] - 2):q[-1] + 3] = True
    return out, float((ys.min() + ys.max() + 1) / 2 / stage.size[1] - .35)


def _spot(plan: list[dict], idx: list[int], c: dict, stage, sc) -> dict:
    """Where the card goes: a calm place that is free in every scene it is seen in, at the top in the middle if it can be.
    Other lettering moves out of its way, your stickman steps aside and points at it, and what reaches into the text is
    drawn a little smaller."""
    import cv2
    w, h = stage.size
    letters = [k for k in sc.WORDS if k != "term"]
    air = np.ones((h // 90 * 2 + 1, w // 160 * 2 + 1), np.uint8)
    solid = lambda s: [t for t in s["things"] if t["kind"] not in sc.WORDS and t["kind"] != "mark"]  # noqa: E731
    for i in idx:
        s = plan[i]
        s["things"] = [t for t in s["things"] if not _twin(t, c, sc)]
        if [t["kind"] for t in solid(s)] == ["narrator"]:
            solid(s)[0].update(x=.8, pose="point_left")
            for t in s["things"]:
                if t["kind"] == "mark":
                    t.update(x=.93, y=.2)

    def times(s):
        a, b = max(.05, c["at"] - s["start"]), min(s["dur"] - .05, c["until"] - s["start"])
        return sorted({round(a + (b - a) * f, 2) for f in (.1, .4, .7, 1)})

    def lines(blank):
        g = cv2.cvtColor(blank, cv2.COLOR_RGB2GRAY).astype(np.float32)
        return np.abs(g - cv2.blur(g, (9, 9)))

    def busy():  # things count in full, with a little air around them; the place's own lines (a palm, a window) less, faint ones hardly
        m = np.zeros((h, w), np.float32)
        for i in idx:
            s = plan[i]
            for t in times(s):
                blank = stage.draw(dict(s, things=[]), t)
                m = np.maximum(m, cv2.dilate(_mask(stage.draw(dict(s, things=solid(s)), t), blank).astype(np.float32), air))
                g = lines(blank)
                m = np.maximum(m, np.where(g > 42, .06 if s["place"] in PLAIN else .5, np.where(g > 14, .03, 0)).astype(np.float32))
        return m

    def at(shape, x, y):  # the lettering's room at this place
        out = np.zeros((h, w), bool)
        bh, bw = shape.shape
        y0, x0 = int(round(y * h - bh / 2)), int(round(x * w - bw / 2))
        a, b = max(0, y0), max(0, x0)
        cut = shape[a - y0:a - y0 + h - a, b - x0:b - x0 + w - b]
        out[a:a + cut.shape[0], b:b + cut.shape[1]] = cut
        return out
    card = {"kind": "term", "text": c["show"], "means": c["means"]}
    size, (shape, up) = 1.0, _shape(stage, card)
    m = busy()
    over, x, y = _find(m, shape)
    for _ in range(4):
        if over < .004:
            break
        room, smaller = at(shape, x, y), False
        for i in idx:  # what reaches into its place gets a little smaller
            s = plan[i]
            for t in solid(s):
                if any((cv2.dilate(_mask(stage.draw(dict(s, things=[t]), q), stage.draw(dict(s, things=[]), q)).astype(np.uint8), air).astype(bool) & room).any() for q in times(s)[::3] + times(s)[1:2]):
                    t["size"] = round(float(t.get("size") or 4) * .92, 2)
                    if t.get("up"):
                        t["up"] = round(t["up"] * .9, 2)
                    smaller = True
        if not smaller:
            break
        m = busy()
        over, x, y = _find(m, shape)
    for z in (.93, .86):  # still tight: a slightly smaller card, if that helps
        if over < .004:
            break
        less, up2 = _shape(stage, dict(card, size=z))
        got = _find(m, less)
        if got[0] < over * .6:
            size, shape, up, (over, x, y) = z, less, up2, got
    place = np.zeros((h, w), bool)  # nothing else is written in its box, nor right beside it
    bh, bw = shape.shape
    place[max(0, int(y * h - bh / 2) - h // 40):int(y * h + bh / 2) + h // 40, max(0, int(x * w - bw / 2) - w // 20):int(x * w + bw / 2) + w // 20] = True
    for i in idx:  # other lettering makes way for it, or goes
        s = plan[i]
        for t in [t for t in s["things"] if t["kind"] in letters]:
            q0 = min(s["dur"] - .05, float(t.get("at") or 0) + .8)
            blank = stage.draw(dict(s, things=[]), q0)
            if not (_mask(stage.draw(dict(s, things=[t]), q0), blank) & place).any():
                continue
            rest = place | (lines(blank) > 42)
            for q in (q0 - .5, q0, (q0 + s["dur"]) / 2, s["dur"] - .05):  # (somebody may be riding through)
                q = max(.05, q)
                rest = rest | _mask(stage.draw(dict(s, things=[z for z in s["things"] if z is not t]), q), stage.draw(dict(s, things=[]), q))
            rest = cv2.dilate(rest.astype(np.uint8), np.ones((h // 45 * 2 + 1, w // 90 * 2 + 1), np.uint8)).astype(np.float32)
            its, tu = _shape(stage, t)
            o, tx, ty = _find(rest, its, (float(t.get("x", .5)), float(t.get("y", .3))), .66, .07)
            if o < .02:
                t["x"], t["y"] = round(tx, 3), round(max(.05, ty - tu), 3)
            else:
                s["things"].remove(t)
    return {"x": round(x, 3), "y": round(max(.05, y - up), 3), **({"size": size} if size != 1 else {})}
