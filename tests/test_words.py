"""Arabic words: said properly, and explained in the picture."""
from __future__ import annotations

import hashlib
import json
import wave

import numpy as np
import pytest

from clipforge import config
from clipforge.bots import director, respeak, scenes as sc, story as st, studio, terms, voiceover

R = respeak.RATE


# ======================================================================= what is said
def test_signs_are_written_out():
    s = terms.said
    assert s("After the death of the Prophet Muhammad ﷺ, Abu Bakr became Caliph.") == "After the death of the Prophet Muhammad, peace be upon him, Abu Bakr became Caliph."
    assert s("the Prophet Muhammad ﷺ informed the people") == "the Prophet Muhammad, peace be upon him, informed the people"
    assert s("the Prophet Muhammad, ﷺ, had left") == "the Prophet Muhammad, peace be upon him, had left"
    assert s("He loved the Prophet ﷺ") == "He loved the Prophet, peace be upon him."
    assert s("Muhammad (PBUH) spoke.") == "Muhammad, peace be upon him, spoke."
    assert s("Umar (RA) saw it (as) I did.") == "Umar, may Allah be pleased with him, saw it (as) I did."
    assert s("حضرت محمد ﷺ نے فرمایا") == "حضرت محمد صلی اللہ علیہ وسلم نے فرمایا" and "सल्लल्लाहु" in s("पैगंबर मुहम्मद ﷺ ने कहा")
    assert s("Hazrat Muhammad ﷺ ne kaha", language="Urdu") == "Hazrat Muhammad, sallallahu alaihi wasallam, ne kaha"
    assert s("Nothing to change, here.") == "Nothing to change, here."


def test_a_voice_is_told_how_a_word_sounds():
    t = terms.said("After the Hijrah, near Mu'tah's hill, Umar read Sahih al-Bukhari.", marks=True)
    assert "[Hijrah](/hˈɪʤɹə/)," in t and "[Mu'tah's](/mˈutɑz/)" in t and "[Umar](/" in t and "[Sahih](/" in t and "[al-Bukhari](/" in t
    assert terms.said("So Abu Ubaydah ibn al-Jarrah read the Qur'an.", marks=True) == "So Abu [Ubaydah](/ubˈAdə/) ibn [al-Jarrah](/ˌælʤəɹˈɑ/) read the [Qur'an](/kʊɹˈɑn/)."
    assert all(set(p) <= set("AIOWYᵊTbdfhijklmnpstuvwzæðŋɑɔəɛɜɡɪɹʃʊʌʒʤʧθᵻˈˌ ") for p in terms.SAY.values())  # letters the voice knows
    assert terms.said("After the Hijrah.") == "After the Hijrah." and terms.said("An ordinary line.", marks=True) == "An ordinary line."


def test_only_voices_that_understand_it_get_the_sounds(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(voiceover, "synth", lambda cfg, text, voice, *a, **k: got.append(text) or _file(np.zeros(R), 24000))
    for story, voice in (({}, "am_liam"), ({"emotion": "dramatic"}, "am_liam"), ({}, "ur_mms")):
        voiceover.make_tts({}, story)("the Hijrah", voice, None, str(tmp_path / "x.wav"))
    assert got == ["the [Hijrah](/hˈɪʤɹə/)", "the Hijrah", "the Hijrah"]


def test_the_words_have_simple_meanings():
    assert len({v["id"] for v in terms.TABLE.values()}) > 80
    for k, v in terms.TABLE.items():
        assert k == terms.key(k) and 3 < len(v["means"]) <= 60, (k, v)
        assert not ("prophet" in v["means"].lower() and "ﷺ" not in v["means"]), k  # never his name without the blessing


# ======================================================================= which words are explained, and when
def say(text, t=0.0, per=.34):
    out = []
    for w in text.split():
        out.append({"word": w, "start": round(t, 3), "end": round(t + per * .85, 3)})
        t += per + (.4 if w[-1] in ".?!" else 0)
    return out


def test_a_name_that_is_only_said_better_is_not_explained_every_time():
    hard = {c["id"]: c["hard"] for c in terms.find(say("Saifullah of Quraysh at Badr after the Hijrah"))}
    assert hard == {"Saifullah": False, "Quraysh": False, "Badr": False, "Hijrah": True}


def test_the_longest_name_is_found():
    assert [c["show"] for c in terms.find(say("of the Banu Makhzum clan of Quraysh. The Treaty of Hudaybiyyah in Sahih al-Bukhari."))] == ["Banu Makhzum", "Quraysh", "Treaty of Hudaybiyyah", "Sahih al-Bukhari"]
    assert terms.find(say("a treaty of peace, sir, hijack the caliphs")) == []


def test_a_word_is_explained_again_much_later():
    w = say("the Quraysh came after the Hijrah.") + say("the Quraysh left after the Hijrah.", 60) + say("the Quraysh won.", 400)
    got = terms.cards(w, 420)
    assert [(c["show"], round(c["word"])) for c in got] == [("Quraysh", 0), ("Hijrah", 2), ("Hijrah", 62), ("Quraysh", 400)]  # voices stumble over Hijrah: it is shown every time
    assert all(a["until"] <= b["at"] for a, b in zip(got, got[1:])) and all(c["at"] <= c["word"] for c in got)


@pytest.fixture(scope="module")
def kit():
    return studio.setup(config.load(), {}, {}, (640, 360))


TEXT = ("Khalid ibn al-Walid came from the powerful Quraysh tribe. He fought in the third year after the Hijrah, near Madinah. The army marched towards Mu'tah, far away in the north. "
        "Khalid led them from the hill. And this was how Khalid became known as Saifullah, the Sword of Allah. The people talked about it for many years.")


def test_big_words_come_into_their_scenes(kit):
    words = say(TEXT)
    total = words[-1]["end"] + .6
    pics = studio.sc.Pics(kit["clips"]).names
    plan = director.plan(words, total, pics, studio.looks.Look.of(kit["look"]), log=lambda m: None)
    stage = studio.stage_for(kit)
    n = terms.show(plan, words, stage, log=lambda m: None)
    got = [(i, t) for i, s in enumerate(plan) for t in s["things"] if t["kind"] == "term"]
    assert {t["text"] for _, t in got} == {"Khalid ibn al-Walid", "Quraysh", "Hijrah", "Mu'tah", "Saifullah"} and n == 5
    assert next(t["means"] for _, t in got if t["text"] == "Hijrah") == "migration from one place to another"
    for word in ("Hijrah", "Mu'tah", "Saifullah"):
        said_at = next(w["start"] for w in words if terms.key(w["word"]) == terms.key(word))
        seen = [(plan[i]["start"] + max(0, t["at"]), min(plan[i]["end"], plan[i]["start"] + t["until"])) for i, t in got if t["text"] == word]
        assert seen[0][0] <= said_at + .35 and sum(b - a for a, b in seen) >= 1.9, (word, seen, said_at)  # there when it is said, and long enough to read
    for i, s in enumerate(plan):
        on = sorted((t["at"], t["until"]) for t in s["things"] if t["kind"] == "term")
        assert all(a[1] <= b[0] + .001 for a, b in zip(on, on[1:])), on  # never two at once
        assert not any(t["kind"] in ("big", "label") and terms.key(str(t["text"])) in ("saifullah", "hijrah") for t in s["things"])  # and the word isn't written twice
        assert director.clean(s, words, pics)["things"].count(None) == 0 and [t for t in director.clean(s, words, pics)["things"] if t["kind"] == "term"] == [t for t in s["things"] if t["kind"] == "term"]
    # drawn, and not over the picture: with and without the card, the things in the scene are still there
    for i, t in got:
        s = plan[i]
        at = min(s["dur"] - .05, max(t["at"], 0) + 1.2, t["until"] - .05)
        blank = stage.draw(dict(s, things=[]), at)
        card = terms._mask(stage.draw(dict(s, things=[t]), at), blank)
        rest = terms._mask(stage.draw(dict(s, things=[x for x in s["things"] if x["kind"] not in sc.WORDS]), at), blank)
        assert card.sum() > 300 and (card & rest).sum() < .25 * card.sum(), (t["text"], (card & rest).sum() / card.sum())
        assert not card[int(360 * .76):].any()  # the captions' place stays free
    again = json.dumps(plan)
    assert terms.show(plan, words, stage, log=lambda m: None) == 5 and json.dumps(plan).count('"term"') == again.count('"term"')  # doing it twice changes nothing


def test_the_approved_opening_stays_untouched(kit):
    words = say("the Hijrah and the Quraysh came first. " + TEXT)
    plan = [{"set": "khalid-hook", "start": 0.0, "end": 3.0, "dur": 3.0, "text": "", "place": "desert", "cam": "still", "in": "cut", "seed": 0, "things": []}]
    plan += [director.clean({"start": 3.0 + 2 * i, "end": 5.0 + 2 * i, "text": "", "place": "desert", "things": [{"kind": "tent", "x": .5}]}, [], set(), i) for i in range(16)]
    terms.show(plan, words, studio.stage_for(kit), log=lambda m: None)
    assert plan[0]["things"] == [] and any(t["kind"] == "term" for s in plan[1:] for t in s["things"])


def test_a_card_fits_every_picture(kit):
    for size in ((640, 360), (360, 640)):
        stage = studio.stage_for(dict(kit, size=size))
        for word, means in (("Hijrah", "migration from one place to another"), ("Treaty of Hudaybiyyah", "a peace agreement made near Makkah"), ("Caliph", "leader of the Muslims after the Prophet ﷺ")):
            s = {"place": "paper", "cam": "still", "in": "cut", "start": 0, "end": 5, "dur": 5.0, "seed": 1, "things": [{"kind": "term", "text": word, "means": means, "x": .5, "y": .2, "at": 0}]}
            m = terms._mask(stage.draw(s, 3), stage.draw(dict(s, things=[]), 3))
            ys, xs = np.nonzero(m)
            assert xs.min() > 2 and xs.max() < size[0] - 3 and ys.min() > 2 and ys.max() < size[1] * .6, (size, word)


def test_the_chat_can_write_and_remove_a_meaning(kit):
    plan = [director.clean({"start": 0, "end": 4, "text": "they stood together", "place": "town", "things": [{"kind": "crowd", "side": "muslims", "x": .5}, {"kind": "term", "text": "Hijrah", "means": "migration", "at": -1.0, "until": 2.0}]}, [], set())]
    look, cfg = studio.looks.PRESETS["doodle"], config.load()
    assert [t for t in plan[0]["things"] if t["kind"] == "term"][0]["at"] == -1.0
    new, _ = studio.change(plan, 0, 'write "Ummah (the whole Muslim community)"', [], set(), look, cfg)
    assert [(t["text"], t["means"]) for t in new["things"] if t["kind"] == "term"] == [("Ummah", "the whole Muslim community")]
    new, _ = studio.change(plan, 0, "show it differently", [], set(), look, cfg)
    assert any(t["kind"] == "term" for t in new["things"])  # a new picture, the same word
    new, _ = studio.change(plan, 0, "take the writing out", [], set(), look, cfg)
    assert not any(t["kind"] == "term" for t in new["things"])


# ======================================================================= the voice
def _file(x, rate=R) -> bytes:
    import io
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())
    return b.getvalue()


class Voices:
    """Stand-ins for a voice maker: the same text gives the same sound, every voice has its own colour, and one changed word
    changes the whole line a little, as in the real one. words = when each word is said in the last line."""
    COLOUR = {"am_one": (300, 1200), "am_two": (900, 3000), "af_three": (2200, 6000)}

    def __init__(self):
        self.asked, self.times = [], {}

    def __call__(self, text, voice, speed):
        self.asked.append((text, voice, speed))
        lo, hi = self.COLOUR[voice]
        out, t, times = [np.zeros(int(.2 * R))], .2, []
        for i, w in enumerate(text.split()):
            num = lambda s: int(hashlib.md5(s.encode()).hexdigest()[:8], 16)  # noqa: E731
            n = int((.12 + .035 * len(w)) / speed * R)
            f, rng, z = np.fft.rfftfreq(n, 1 / R), np.random.default_rng(num(f"{w.lower()}|{voice}|{text}|{speed}")), np.zeros(n)
            for q in range(3):  # a word has its own three sounds; how they come out depends on the whole line
                mid = lo + (hi - lo) * (num(f"{w.lower().strip('.,')}{q}") % 100) / 100
                a, b = n * q // 3, n * (q + 1) // 3
                z[a:b] = np.fft.irfft(np.fft.rfft(rng.normal(size=n)) * np.exp(-((f - mid) / 160) ** 2), n)[a:b]
            out.append(.3 * z / np.abs(z).max() * np.minimum(1, np.minimum(np.arange(n), n - np.arange(n)) / 200))
            times.append((t, t + n / R))
            t += n / R + (.18 if w[-1] in ",.;" else .03)
            out.append(np.zeros(int((.18 if w[-1] in ",.;" else .03) * R)))
        out.append(np.zeros(int(.3 * R)))
        self.times[text] = times
        return np.concatenate(out).astype(np.float32)


LINES = ["The story of a great commander begins here.", "People still talk about what he did next.", "After the death of the Prophet Muhammad ﷺ, Abu Bakr became the first Caliph.", "Nobody knew what would happen to them.",
         "He came to the city in the eighth year after the Hijrah.", "And that is how the long journey ended."]


def _recording(v, lines, voice="am_one", speed=1.1, noise=0.0, tmp=None):
    """A finished voiceover file, and the words a recogniser hears in it (ﷺ is read out as its code)."""
    x, heard, t = [], [], 0.0
    for ln in lines:
        y = v(ln, voice, speed) * .8
        for w, (a, b) in zip(ln.split(), v.times[ln]):
            if "ﷺ" in w:
                heard += [{"word": "letter", "start": t + a, "end": t + (a + b) / 2, "prob": .5}, {"word": "FDFA" + w.replace("ﷺ", ""), "start": t + (a + b) / 2, "end": t + b, "prob": .8}]
            else:
                heard.append({"word": w, "start": t + a, "end": t + b, "prob": .99})
        x.append(y)
        t += len(y) / R
    x = np.concatenate(x)
    if noise:
        x = x + np.random.default_rng(1).normal(size=len(x)) * noise
    f = tmp / "voice.wav"
    f.write_bytes(_file(np.repeat(x, 2), 48000))
    return f, st.misread_symbols(heard)[0]


def _samples(p):
    with wave.open(str(p)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)


def test_a_voice_maker_says_it_again_properly(tmp_path):
    v = Voices()
    f, heard = _recording(v, LINES, tmp=tmp_path)
    out = tmp_path / "work" / "story_1" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    path, words, n = respeak.mend({}, str(f), heard, " ".join(LINES).split(), out, log=lambda m: None, say=v, voices=list(v.COLOUR))
    assert n == 2 and path == str(out)
    assert json.loads((tmp_path / "work" / "voice.json").read_text()) == ["am_one", 1.1]  # whose voice it was
    text = " ".join(w["word"] for w in words)
    assert "the Prophet Muhammad, peace be upon him, Abu Bakr became" in text and "FDFA" not in text and "ﷺ" not in text
    assert all(a["start"] < b["start"] and a["end"] <= b["start"] + .021 for a, b in zip(words, words[1:]))
    # the new words are heard where they are written: compare with when the voice maker says them
    new = terms.said(LINES[2], marks=True)
    i = next(k for k, w in enumerate(words) if w["word"] == "peace")
    first = next(k for k, w in enumerate(words) if w["word"] == "After")
    t0 = words[first]["start"] - v.times[new][0][0]
    for k in range(4):
        a, b = v.times[new][i - first + k]
        assert abs(words[i + k]["start"] - t0 - a) < .16, (words[i + k], t0 + a)
    gap = words[i]["start"] - words[i - 1]["end"]
    assert gap < .3  # no hole after his name
    # everything outside the two lines is untouched, sample for sample
    a, b = _samples(f), _samples(out)
    e = int(2 * R * (heard[7]["end"] + .2))
    assert np.array_equal(a[:e], b[:e]) and abs(len(a) - len(b)) < 2 * R * .8
    tail = int(2 * R * 1.0)
    assert np.array_equal(a[-tail:], b[-tail:])
    # next time it knows the voice at once
    v.asked.clear()
    out2 = tmp_path / "work" / "story_2" / "voice_said.wav"
    out2.parent.mkdir()
    assert respeak.mend({}, str(f), heard, " ".join(LINES).split(), out2, log=lambda m: None, say=v, voices=list(v.COLOUR))[2] == 2
    assert {x[1] for x in v.asked} == {"am_one"}


def test_your_scripts_commas_are_used(tmp_path):
    """The recogniser writes 'well-connected' and hears no comma; the voice was given your script."""
    v = Voices()
    lines = ["He was well connected, of course.", "After the Hijrah, he was known as a well connected man.", "They all went home again that day.", "It was a very quiet evening for them."]
    f, heard = _recording(v, lines, tmp=tmp_path)
    for i, w in enumerate(heard):
        if w["word"] == "Hijrah,":
            w["word"] = "Hera"
            w["prob"] = .4
    j = [i for i, w in enumerate(heard) if w["word"] == "well"][1]
    heard[j:j + 2] = [dict(heard[j], word="well-connected", end=heard[j + 1]["end"])]
    out = tmp_path / "a" / "b" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    path, words, n = respeak.mend({}, str(f), heard, " ".join(lines).split(), out, log=lambda m: None, say=v, voices=["am_one", "am_two"])
    assert n == 1 and "After the Hijrah, he was known as a well connected man." in " ".join(w["word"] for w in words)


def test_a_comma_nobody_heard(tmp_path):
    """Without a script, the comma before 'and' isn't in what the recogniser writes; it is found by trying."""
    v = Voices()
    lines = ["The years went by, and he thought of the Hijrah.", "They all went home again that day.", "It was a very quiet evening for them.", "Nobody knew what would happen next."]
    f, heard = _recording(v, lines, tmp=tmp_path)
    for w in heard:
        w["word"] = w["word"].replace("by,", "by")
    out = tmp_path / "a" / "b" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    assert respeak.mend({}, str(f), heard, None, out, log=lambda m: None, say=v, voices=["am_one", "am_two"])[2] == 1


@pytest.mark.parametrize("with_script", [True, False])
def test_lines_a_recogniser_writes_differently(tmp_path, with_script):
    """A question, a list and a comma heard as something else, and two short lines heard as one: all are found."""
    v = Voices()
    lines = ["Nobody knew what would happen to them.", "What happened that day at Uhud?", "The army had three commanders: Zayd, Ubaydah, and Abdullah.", "That is the story of the man, may Allah be pleased with him.",
             "Saifullah.", "The Sword of Allah.", "They all went home again that day.", "It was a very quiet evening for them."]
    f, heard = _recording(v, lines, tmp=tmp_path)
    other = {"Uhud?": "Uhud.", "commanders:": "commanders,", "man,": "man.", "may": "May", "Saifullah.": "Saifullah,"}
    heard = [dict(w, word=other.get(w["word"], w["word"])) for w in heard]
    k = next(i for i, w in enumerate(heard) if w["word"] == "Saifullah,")
    heard[k + 1]["word"] = "the"
    out = tmp_path / "a" / "b" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    path, words, n = respeak.mend({}, str(f), heard, " ".join(lines).split() if with_script else None, out, log=lambda m: None, say=v, voices=["am_one", "am_two"])
    text = " ".join(w["word"] for w in words)
    assert n == 5 and "at Uhud? The army had three commanders: Zayd, Ubaydah, and Abdullah." in text and text.count("Saifullah. The Sword of Allah.") == 1, text
    a, b = _samples(f), _samples(out)
    assert np.array_equal(a[-2 * R:], b[-2 * R:])  # what comes after begins just as it did


def test_a_person_is_never_replaced(tmp_path):
    v = Voices()
    f, heard = _recording(v, LINES, noise=.01, tmp=tmp_path)
    out = tmp_path / "a" / "b" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    v.asked.clear()
    path, words, n = respeak.mend({}, str(f), heard, None, out, log=lambda m: None, say=v, voices=list(v.COLOUR))
    assert n == 0 and not v.asked  # it hears the room and doesn't even try
    # but the code words are cut out, and the hole is closed
    i = next(k for k, w in enumerate(words) if "ﷺ" in w["word"])
    assert words[i]["word"].startswith("Muhammad ﷺ") and words[i + 1]["start"] - words[i]["end"] < .25
    assert len(_samples(out)) < len(_samples(f)) - 2 * R * .15 and "FDFA" not in " ".join(w["word"] for w in words)


def test_another_voice_is_left_alone(tmp_path):
    v = Voices()
    f, heard = _recording(v, LINES, voice="af_three", tmp=tmp_path)
    out = tmp_path / "a" / "b" / "voice_said.wav"
    out.parent.mkdir(parents=True)
    said = []
    path, words, n = respeak.mend({}, str(f), heard, None, out, log=said.append, say=v, voices=["am_one", "am_two"])
    assert n == 0 and "cut out" in " ".join(said) and not (tmp_path / "a" / "voice.json").exists()

    def broken(*a):
        raise RuntimeError("the tool didn't start")
    path, words, n = respeak.mend({}, str(f), heard, None, out, log=said.append, say=broken, voices=["am_one"])
    assert n == 0 and "didn't start" in " ".join(said)


def test_a_voiceover_without_arabic_is_not_touched(tmp_path):
    v = Voices()
    f, heard = _recording(v, [LINES[0], LINES[1]], tmp=tmp_path)
    v.asked.clear()
    assert respeak.mend({}, str(f), heard, None, tmp_path / "x.wav", log=lambda m: None, say=v, voices=["am_one"]) == (str(f), heard, 0) and not v.asked


def test_the_narration_uses_it(tmp_path, monkeypatch):
    v = Voices()
    f, _ = _recording(v, LINES, tmp=tmp_path)
    # what the recogniser gives
    heard, t = [], 0.0
    for ln in LINES:
        ws = []
        for w, (a, b) in zip(ln.split(), v.times[ln]):
            ws += [{"word": "letter", "start": t + a, "end": t + (a + b) / 2, "prob": .5}, {"word": "FDFA,", "start": t + (a + b) / 2, "end": t + b, "prob": .8}] if "ﷺ" in w else [{"word": w, "start": t + a, "end": t + b, "prob": .99}]
        heard.append({"start": ws[0]["start"], "end": ws[-1]["end"], "text": ln, "words": ws})
        t += len(v(ln, "am_one", 1.1)) / R
    mend = lambda *a: respeak.mend({}, *a, log=lambda m: None, say=v, voices=list(v.COLOUR))  # noqa: E731
    script = {"title": "x", "lines": [{"text": ln, "visual": ""} for ln in LINES]}
    nar = st.narrate_from_file(script, str(f), tmp_path / "s" / "story_1", lambda p, c=None: heard, log=lambda m: None, mend=mend)
    assert nar["said"] == 2 and not nar["mute"] and nar["audio"].endswith("voice_said.wav")
    assert "Muhammad, peace be upon him, Abu Bakr" in " ".join(w["word"] for w in nar["words"]) and "peace be upon him" in " ".join(ln["text"] for ln in nar["lines"])
    assert abs(nar["duration"] - len(_samples(nar["audio"])) / 48000) < .02 and abs(nar["lines"][-1]["end"] - nar["duration"]) < .01
    # without it, nothing is different from before
    old = st.narrate_from_file(script, str(f), tmp_path / "t" / "story_1", lambda p, c=None: heard, log=lambda m: None)
    assert len(old["mute"]) == 1 and "ﷺ" in " ".join(w["word"] for w in old["words"])


def test_a_generated_voice_never_reads_the_sign(tmp_path):
    asked = []

    def tts(text, voice, rate, out):
        asked.append(text)
        open(out, "wb").write(_file(np.zeros(R)))
        return [{"word": w, "start": i * .1, "end": i * .1 + .08} for i, w in enumerate(text.split())]
    tts.suffix = ".wav"
    nar = st.narrate({"lines": [{"text": "The Prophet Muhammad ﷺ came to Madinah."}]}, {}, {}, tmp_path, tts=tts, log=lambda m: None)
    assert asked == ["The Prophet Muhammad, peace be upon him, came to Madinah."] and "peace be upon him," in " ".join(w["word"] for w in nar["words"])


def test_cuts_go_with_their_words(kit):
    old = say(TEXT)
    total = old[-1]["end"] + .6
    pics = studio.sc.Pics(kit["clips"]).names
    plan = director.plan(old, total, pics, studio.looks.Look.of(kit["look"]), log=lambda m: None)
    assert studio.retime(plan, old, old, total) == plan  # nothing said differently: nothing changes
    k = next(i for i, w in enumerate(old) if w["word"] == "Hijrah,")
    new = [dict(w) for w in old[:k + 1]] + [{"word": x, "start": old[k]["end"] + .2 * q, "end": old[k]["end"] + .2 * q + .15} for q, x in enumerate("peace be upon him,".split())] + [dict(w, start=w["start"] + .7, end=w["end"] + .7) for w in old[k + 1:]]
    got = studio.retime(plan, old, new, total + .7)
    assert len(got) == len(plan) and abs(got[-1]["end"] - total - .7) < .01
    assert all(abs(a["end"] - b["start"]) < .002 and abs(a["end"] - a["start"] - a["dur"]) < .002 for a, b in zip(got, got[1:]))
    for a, b in zip(plan, got):
        if a["end"] < old[k]["start"]:
            assert a == b
        elif a["start"] > old[k + 2]["start"]:
            assert abs(b["start"] - a["start"] - .7) < .03 and abs(b["dur"] - a["dur"]) < .04 and [t.get("at") for t in a["things"]] == pytest.approx([t.get("at") for t in b["things"]], abs=.04)
