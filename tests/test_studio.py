"""The drawing studio: planning, reviewing, looks, scene changes and the side chat."""
from __future__ import annotations

import json
import shutil
import time
import wave
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw

from clipforge import config
from clipforge.bots import critic, director, look as looks, scenes as sc, story as st, studio
from clipforge.bots.doodle import finish
from clipforge.bots.sound import RATE, Library, loudness, read, speech

TEXT = ("Before becoming a Muslim, Khalid fought against the Muslims. At Uhud he led a cavalry attack around the hill. "
        "Then the Prophet Muhammad informed the people. One after another, all three commanders were killed. Umar replaced him. "
        "He said nine swords had broken in his hand. Think about that for a second. Everything changed. Subscribe for more.")


def spoken(text=TEXT, per=.36):
    out, t = [], 0.0
    for w in text.split():
        out.append({"word": w, "start": round(t, 2), "end": round(t + per * .85, 2)})
        t += per + (.35 if w[-1] in ".?!" else 0)
    return out, round(t + .4, 2)


@pytest.fixture(scope="module")
def cfg():
    c = config.load()
    return c


@pytest.fixture(scope="module")
def kit(cfg, tmp_path_factory):
    d = tmp_path_factory.mktemp("cast")
    im = Image.new("RGBA", (200, 400), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((60, 10, 140, 90), fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=5)
    ImageDraw.Draw(im).line((100, 90, 100, 390), fill=(0, 0, 0, 255), width=10)
    im.save(d / "talking.png")
    return studio.setup(cfg, {"main": {"talking": [str(d / "talking.png")]}}, {}, (640, 360))


def test_cutting_covers_every_moment():
    words, total = spoken()
    cuts = director.cut(words, total)
    assert cuts[0]["start"] == 0 and cuts[-1]["end"] == total
    assert all(abs(a["end"] - b["start"]) < 1e-6 for a, b in zip(cuts, cuts[1:]))
    assert all(.8 < c["end"] - c["start"] < 7 for c in cuts) and " ".join(c["text"] for c in cuts) == TEXT


def test_who_is_never_drawn():
    pics = {"coin"}
    s = lambda text, *things: director.clean({"start": 0, "end": 3, "text": text, "place": "town", "things": list(things)}, [], pics)["things"]  # noqa: E731
    man, rider = {"kind": "man", "x": .5}, {"kind": "rider", "x": .5}
    assert [t["kind"] for t in s("the Prophet Muhammad spoke", man)] == ["crowd"]  # a lone figure could be taken for him
    assert [t["kind"] for t in s("Umar replaced him", rider)] == ["flag"] and [t["kind"] for t in s("Khalid rode in", rider)] == ["rider"]
    assert all(t["kind"] != "man" for t in s("a great leader", dict(man, who="Abu Bakr")))


def plan_of(kit, cfg, text):
    words, total = spoken(text)
    return studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)[0]


def test_it_knows_who_he_is(kit, cfg):
    """A pronoun carries on from the sentence before: nobody is pictured in a line that is about the Prophet or a Companion."""
    alone = {"man", "rider", "narrator"}
    text = ("Khalid was a commander. Khalid rode fast. When the news reached Madinah, the Prophet Muhammad informed the people about the battle. "
            "He then mentioned that a banner had been taken by a soldier. He was silent for a long time. That man was Khalid. Khalid rode home.")
    for s in plan_of(kit, cfg, text):
        if s["of"].startswith(("When the news", "He then", "He was silent")):
            assert not alone & {t["kind"] for t in s["things"]}, s["text"]
    night = "Umar ibn al-Khattab was the second Caliph. One night, he walked through the streets alone. He heard children crying in a tent. He carried the food himself. Then he stayed until they laughed."
    for s in plan_of(kit, cfg, night):
        assert not alone & {t["kind"] for t in s["things"]}, s["text"]


def test_everyone_is_on_the_right_side(kit, cfg):
    text = ("Before becoming a Muslim, Khalid fought against the Muslims at Uhud. To understand his story we need to go back before he became Muslim. Khalid led the Quraysh cavalry. "
            "Then Khalid accepted Islam. Khalid rode with the Muslims now. Several tribes across Arabia rebelled. Khalid fought them in the Ridda Wars. After that the Byzantine Empire sent an army. Its army had experience. Khalid led the Muslims at Yarmouk.")
    seen = {}
    for s in plan_of(kit, cfg, text):
        seen.setdefault(s["of"][:18], s["who"])
        for t in s["things"]:
            if t["kind"] == "rider":
                assert t.get("side") in (None, s["who"]["now"]), s["text"]
    at = lambda start: next(v for k, v in seen.items() if k.startswith(start))  # noqa: E731
    assert at("Khalid led the Qur")["now"] == "quraysh" and at("Khalid rode with")["now"] == "muslims"
    assert at("Several tribes")["foe"] == "rebels" and at("After that")["foe"] == "byzantine" and at("Khalid led the Mus")["foe"] == "byzantine"


def test_no_means_no(kit, cfg):
    plan = plan_of(kit, cfg, "The army of the Sultan entered the city after the battle. He did not take revenge. They marched for days without any water. Saifullah means the Sword of Allah.")
    line = lambda w: next(s for s in plan if w in s["text"])  # noqa: E731
    assert not any(t["kind"] == "crowd" and t.get("do") == "march" for t in line("revenge")["things"])
    assert "cross" in [t["kind"] for t in line("water")["things"]]
    bad = director.clean({"start": 0, "end": 3, "text": "not born as the Sword of Allah", "place": "paper", "things": [{"kind": "sword", "x": .5}, {"kind": "arabic", "text": "سيف الله"}, {"kind": "cross", "x": .5}]}, [], set())
    assert "cross" not in [t["kind"] for t in bad["things"]]  # nothing holy is ever crossed out


def test_scenes_never_end_on_a_loose_word():
    words, total = spoken("In the year 642 he died in his bed, far away from any battlefield. The people of Homs, Damascus and Madinah remembered him as the Sword of Allah, and his name is known even today.")
    cuts = director.cut(words, total)
    ends = {w["word"] for w in words if w["word"][-1] in ".?!"}
    for a, b in zip(cuts, cuts[1:]):
        first, last = b["text"].split(), a["text"].split()
        assert len(first) >= 3 or first[-1] in ends and last[-1] in ends, b["text"]
        assert director.bare(last[-1]) not in ("the", "of", "a", "his", "in") and not first[0].startswith("Allah")


def test_numbers_are_read():
    n = director.number_in
    assert n("ninety five percent of them")[0::2] == (95, "percent") and n("an army of 3,000 men")[0] == 3000 and n("two hundred thousand soldiers")[0] == 200000
    assert n("one of the three") is None and n("nothing here") is None


def test_whatever_the_ai_writes_is_safe_to_draw(kit):
    words, total = spoken()
    junk = [{"place": "moonbase", "cam": 7, "in": "explode", "things": [{"kind": "crowd", "n": 900, "x": 44, "size": "big", "at": "cavalry", "side": "aliens"}, {"kind": "nonsense"}, "text", {"kind": "draw", "parts": [{"pts": [[0, 0], [100, 0], [50, 100]], "fill": "#ff0000"}, {"pts": "x"}]},
                                                                      {"kind": "swords", "n": "many", "do": "break", "left": 2}, {"kind": "big", "text": "x" * 200, "y": 5}, {"kind": "scale", "tip": 50, "left": "gold"}]}]

    def llm(prompt, cfg, n):
        assert "SCENE LANGUAGE" in prompt and "Nobody ever has a face" in prompt
        return "Here you go: " + json.dumps(junk * 20)[:-30]  # cut off in the middle, as long answers can be
    pics = sc.Pics(kit["clips"]).names
    plan = director.plan(words, total, pics, looks.PRESETS["doodle"], {}, llm, log=lambda m: None)
    assert plan[0]["by"] == "ai" and plan[0]["place"] == "desert"
    stage = studio.stage_for(kit)
    for s in plan[:3]:
        im = stage.draw(s, s["dur"] * .8)
        assert im.shape == (360, 640, 3) and im.std() > 4


def test_every_object_place_and_action_draws(kit):
    stage = studio.stage_for(kit)
    base = {"start": 0, "end": 2, "dur": 2.0, "text": "", "seed": 3, "cam": "push", "in": "cut", "place": "paper"}
    empty = stage.draw(dict(base, things=[]), 1.5).astype(int)
    for k in list(sc.OBJECTS) + list(sc.SET):
        assert np.abs(stage.draw(dict(base, things=[{"kind": k, "x": .5, "size": 5, "at": 0}]), 1.5) - empty).max() > 60, k
    for p in sc.PLACES:
        stage.draw(dict(base, place=p, seed=999, things=[]), 1)
    for a in sc.DOES:
        for side in sc.SIDES:
            stage.draw(dict(base, things=[{"kind": "crowd", "side": side, "n": 3, "x": .5, "do": a, "at": 0}]), 1)


def test_reviewer_fixes_what_it_sees(kit):
    stage = studio.stage_for(kit)
    mk = lambda i, **k: dict({"start": i * 2.0, "end": i * 2 + 2.0, "dur": 2.0, "text": "the army rode out", "seed": 3, "cam": "still", "in": "cut", "place": "desert"}, **k)  # noqa: E731
    plan = [mk(0, things=[{"kind": "rider", "x": .5, "size": 14, "at": 0}]), mk(1, things=[{"kind": "rider", "x": .5, "size": 4, "at": 0}, {"kind": "light", "x": .5, "up": 3, "size": 3, "at": 0}]),
            mk(2, things=[{"kind": "book", "x": .5, "size": .4, "at": 0}])]
    out, found = critic.review(plan, stage, [], sc.Pics(kit["clips"]).names, log=lambda m: None)
    said = " ".join(f["problem"] for f in found)
    assert "cut off" in said and "light sat on the rider" in said and ("too small" in said or "almost nothing" in said)
    x = {t["kind"]: t["x"] for t in out[1]["things"]}
    assert "light" not in x or abs(x["light"] - x["rider"]) > .1


def test_a_look_is_learned_from_a_video(kit, tmp_path):
    want = looks.PRESETS["chalk"]
    stage = sc.Stage(kit["fonts"], sc.Pics(kit["clips"]), None, (1280, 720), want)
    p = studio._pipe(tmp_path / "v.mp4", (1280, 720))
    plan = [dict(place=pl, seed=i, dur=1.0, cam="push", things=[{"kind": "crowd", "side": sd, "n": 5, "x": .5, "size": 4, "do": "fight", "at": 0}]) for i, (pl, sd) in enumerate((("desert", "quraysh"), ("paper", "byzantine"), ("camp", "persian"), ("town", "people")))]
    for s in plan:
        for f in range(30):
            p.stdin.write(finish(stage.draw(s, f / 30)).tobytes())
    p.stdin.close()
    p.wait()
    got = looks.learn(str(tmp_path / "v.mp4"), "test", log=lambda m: None)
    assert np.abs(np.array(got.colours["paper"]) - want.colours["paper"]).max() < 16 and min(got.colours["ink"]) > 180
    assert got.colours["red"][0] > got.colours["red"][2]
    again = looks.Look.of(json.loads(json.dumps(got.data())))  # survives being saved
    assert again.colours == got.colours
    looks.keep(tmp_path, looks={"c1": got.data()}, current="c1")
    assert looks.named(tmp_path)["name"] == "test"
    looks.use(looks.PRESETS["doodle"])


def test_film_draws_only_what_changed(kit, cfg, tmp_path):
    words, total = spoken("The army marched. Then everything changed. He was alone.")
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    small = dict(kit, size=(320, 180))
    shots = studio.draw(plan, small, tmp_path, log=lambda m: None, workers=1)
    assert abs(sum(s["dur"] for s in shots) - total) < .05
    stamp = {s["src"]: (tmp_path / s["src"]).stat().st_mtime_ns for s in shots}
    pics = sc.Pics(kit["clips"]).names
    new, did = studio.change(plan, 0, "put it at night and make it bigger", words, pics, looks.PRESETS["doodle"], cfg)
    assert (new["place"] == "night" or new["night"]) and "bigger" in did
    with pytest.raises(ValueError, match="already night"):
        studio.change([new], 0, "at night", words, pics, looks.PRESETS["doodle"], cfg)
    with pytest.raises(ValueError):
        studio.change(plan, 0, "purple banana", words, pics, looks.PRESETS["doodle"], cfg)
    plan[0] = new
    again = studio.draw(plan, small, tmp_path, log=lambda m: None, workers=2)
    assert again[0]["src"] != shots[0]["src"] and again[-1]["src"] == shots[-1]["src"]
    assert (tmp_path / again[-1]["src"]).stat().st_mtime_ns == stamp[shots[-1]["src"]]


LIES_UNDER = ("wind", "sea", "fire", "march", "gallop")


def sounds_root(cfg):
    return Path(cfg["paths"]["fonts"]).parent / "sounds"


def test_sounds_stay_few_and_soft(cfg, kit):
    words, total = spoken()
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    ev = [e for e in sc.scene_sounds(plan) if e[1] not in LIES_UNDER]
    assert ev and all(b[0] - a[0] >= sc.APART or {a[1], b[1]} == {"thud"} for a, b in zip(ev, ev[1:])) and len(ev) < total / sc.APART
    known = set(Library(sounds_root(cfg)).kinds)
    from clipforge.bots.hook import Hook
    assert {e[1] for e in sc.scene_sounds(plan) + Hook.sounds()} <= known  # every sound that is asked for exists


def scene(start, dur, *things, place="paper", into="cut"):
    return {"start": start, "end": start + dur, "dur": dur, "place": place, "in": into, "things": [dict({"x": .5, "at": 0}, **t) for t in things]}


def test_what_makes_a_sound_and_what_does_not():
    heard = lambda *a, words=True: [k for _, k, _ in sc.scene_sounds(list(a), words)]  # noqa: E731
    word = {"kind": "term", "text": "Hijrah", "means": "migration", "at": .5}
    assert heard(scene(0, 3, word)) == ["word"] and heard(scene(0, 3, word), words=False) == []
    assert heard(scene(0, 3, dict(word, at=-1.5))) == []  # it is still there from the scene before
    assert heard(scene(0, 3, {"kind": "narrator", "at": .4}, {"kind": "mark", "text": "?", "at": .6}, {"kind": "label", "text": "Makkah", "at": 1})) == []
    assert heard(scene(0, 3, {"kind": "chess", "do": "pop"})) == []  # simply there when the picture opens
    assert heard(scene(0, 3, {"kind": "helmet", "do": "drop", "at": .2})) == ["thud"]
    assert heard(scene(0, 3, {"kind": "crowd", "do": "march"})) == ["march"] and heard(scene(0, 3, {"kind": "cavalry", "do": "run"})) == ["gallop"]
    assert heard(scene(0, 3), scene(3, 3, into="tilt")) == ["air"]
    ev = sc.scene_sounds([scene(0, 6, {"kind": "swords", "do": "break", "n": 9, "left": 1})])
    assert [k for _, k, _ in ev] == ["thud"] * 4  # nine swords break one after another


def test_the_wind_does_not_go_on_and_off():
    places = ["desert", "paper", "road", "hill", "page", "desert", "map", "dusk", "town", "desert", "battlefield"]
    ev = sc.around([scene(i * 2.5, 2.5, place=p) for i, p in enumerate(places)])
    assert [k for _, k, _ in ev] == ["wind"] and ev[0][2]["length"] > len(places) * 2.5
    assert sc.around([scene(0, 2.5, place="desert"), scene(2.5, 20)]) == []  # too short to be worth starting
    two = sc.around([scene(0, 12, place="sea"), scene(12, 12, place="desert")])
    assert [k for _, k, _ in two] == ["sea", "wind"] and two[1][0] > 11


def speak(path, spans, total, level=.1):
    """A stand-in for a voice: noise like speech where it speaks, silence elsewhere."""
    rng, x = np.random.default_rng(3), np.zeros(int(total * RATE), np.float32)
    for a, b in spans:
        n = int((b - a) * RATE)
        x[int(a * RATE):int(a * RATE) + n] = np.convolve(rng.normal(0, 1, n), np.ones(40) / 40, "same") * level * 6
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE), w.writeframes((np.clip(x, -1, 1) * 32700).astype(np.int16).tobytes())
    return str(path)


def test_every_sound_is_quiet_and_none_is_sharp(cfg):
    lib = Library(sounds_root(cfg))
    raw = json.loads((lib.root / "sounds.json").read_text(encoding="utf-8"))["sounds"]
    assert len(raw) == len(lib.sounds) >= 30 and all(len(lib.kinds[k]) >= 3 for k in ("word", "air", "deep", "page", "thud"))
    for s in raw:
        x = lib.get(s["id"])
        under = -loudness(x) - s["gain"]  # how far it stays below the voice
        assert abs(len(x) / RATE - s["length"]) < .1 and 0 <= s["sync"] < s["length"] and 11 < under < 45, (s["id"], under)
        assert s["sone"] <= 3 and s["sharpness"] <= 1.5 and s["page"].startswith("http")  # (the old ones went up to 7 and 2.9)


def test_sounds_are_as_loud_everywhere(cfg, tmp_path):
    lib = Library(sounds_root(cfg))
    voice = speak(tmp_path / "v.wav", [(0, 20)], 40)
    cues = [(3, "thud", {}), (8, "thud", {}), (13, "thud", {}), (18, "thud", {}), (30, "thud", {})]
    x = read(lib.mix(cues, 40, voice, tmp_path / "fx.wav"))
    assert abs(len(x) / RATE - 40) < .01 and [n for _, n, _ in lib.cast(cues)] == ["thud-1", "thud-2", "thud-3", "thud-4", "thud-5"]  # never the same one twice in a row
    say = speech(voice)[0]
    at = lambda f, t: loudness(f[int((t - .3) * RATE):int((t + .8) * RATE)])  # noqa: E731
    extra = [at(x, t) - (say + loudness(lib.get(n)) + lib.sounds[n]["gain"]) for t, n, _ in lib.cast(cues)]  # more or less than the file says
    assert max(extra[:4]) - min(extra[:4]) < .8 and 2.5 < extra[0] - extra[4] < 5.5  # the same everywhere under the voice, softer where nobody speaks
    lower = read(lib.mix(cues[:1], 40, voice, tmp_path / "l.wav", volume=-4))
    assert 3.6 < at(x, 3) - at(lower, 3) < 4.4


def test_sound_effects_can_be_softer_or_off(cfg, tmp_path):
    plan = [scene(0, 4, {"kind": "term", "text": "Uhud", "at": .5}), scene(4, 4, {"kind": "helmet", "do": "drop", "at": .4})]
    voice, out = speak(tmp_path / "v.wav", [(0, 7)], 8), tmp_path / "fx.wav"
    assert studio.effects(plan, cfg, 8, voice, out, "off") == (None, 0)
    on, n = studio.effects(plan, cfg, 8, voice, out)
    x = read(on)
    assert n == 2 and np.abs(x[int(.3 * RATE):int(1.8 * RATE)]).max() > .002
    soft = read(studio.effects(plan, cfg, 8, voice, tmp_path / "s.wav", "soft")[0])
    assert np.abs(soft).max() < np.abs(x).max() * .7
    quiet, n = studio.effects(plan, cfg, 8, voice, out, "scenes")
    assert n == 1 and np.abs(read(quiet)[:int(3.5 * RATE)]).max() == 0  # the big word stays silent
    ok = critic.quiet_check(str(out), voice)[0]
    assert ok["ok"] and "below the voice" in ok["detail"] and not critic.quiet_check(voice, voice)[0]["ok"]  # (as loud as the voice: that is too loud)


@pytest.fixture()
def app(tmp_path, monkeypatch):
    import server
    from fastapi.testclient import TestClient
    orig = config.load

    def load(path=None):
        c = orig(tmp_path / "none.yaml")
        c["paths"].update(workspace=str(tmp_path / "ws"), database=str(tmp_path / "ws/db.sqlite"), projects=str(tmp_path / "ws/P"), secrets=str(tmp_path / "s"))
        return c
    ran = []
    monkeypatch.setattr(server.config, "load", load)
    monkeypatch.setattr(server, "bg", lambda *a: ran.append(a))
    return TestClient(server.app), server, ran


def test_chat_changes_the_open_video(app, cfg, kit):
    c, server, ran = app
    pid = c.post("/api/projects", json={"name": "Story", "project_type": "long", "story": {"genre": "stickman"}}).json()["id"]
    words, total = spoken()
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    d = server.db()
    vid = d.insert("clips", {"project_id": pid, "channel_key": "", "title": "T", "status": "verified", "start": 0, "end": total, "created": time.time(), "script_json": json.dumps({"title": "T", "lines": [{"text": "a"}], "scenes": plan})})
    work = server.pipeline.folder(server.cfg(), d.project(pid), "work") / f"story_{vid}"
    work.mkdir(parents=True)
    (work / "nar.json").write_text(json.dumps({"words": words}), encoding="utf-8")
    ask = lambda t, **k: c.post("/api/chat", json={"text": t, "project": pid, "video": vid, **k}).json()  # noqa: E731
    routes = [(m, __import__("re").compile("^" + __import__("re").sub(r"\{[^}]+\}", "[^/]+", r.path) + "$")) for r in server.app.routes if getattr(r, "methods", None) for m in r.methods]
    for t in ("scene 2 at night", "undo", "make the changes", "use the whiteboard look", "copy this animation style https://youtu.be/x", "plan everything again", "what's happening", "scene 99 different"):
        a = ask(t)
        assert a["reply"] or a["steps"], t
        for s in a["steps"]:
            assert "call" not in s or any(m == s["call"]["method"] and rx.match(s["call"]["url"]) for m, rx in routes), s
    s = ask("scene 2, put it at night")["steps"][0]
    before = c.get(f"/api/videos/{vid}/scenes").json()
    r = c.post(s["call"]["url"], json=s["call"]["body"])
    assert r.status_code == 200, r.text
    after = c.get(f"/api/videos/{vid}/scenes").json()
    assert after["changed"] == 1 and after["scenes"][1]["key"] != before["scenes"][1]["key"] and after["scenes"][2]["key"] == before["scenes"][2]["key"]
    assert c.get(f"/api/videos/{vid}/scenes/1/still").headers["content-type"] == "image/jpeg"
    v = c.get(f"/api/videos/{vid}").json()
    assert "scenes" not in v["script"] and v["script"]["drawn"] == len(plan)
    c.patch(f"/api/videos/{vid}", json={"script": v["script"]})  # saving the text keeps the drawn scenes
    assert len(c.get(f"/api/videos/{vid}/scenes").json()["scenes"]) == len(plan)
    assert c.post(f"/api/videos/{vid}/scenes/undo").status_code == 200
    assert c.get(f"/api/videos/{vid}/scenes").json()["scenes"][1]["key"] == before["scenes"][1]["key"]
    assert c.post(f"/api/videos/{vid}/scenes/apply").status_code == 200 and ran[-1] == ("produce", str(vid))
    assert c.post(f"/api/videos/{vid}/scenes/apply").status_code == 400  # already on its way
    d.update("clips", vid, status="uploaded", video_id="abc")
    assert "already on YouTube" in ask("scene 2 different")["reply"] and c.post(f"/api/videos/{vid}/scenes/1/change", json={"wish": "x"}).status_code == 400
    assert len(c.get(f"/api/chat?project={pid}").json()["messages"]) >= 18


def test_the_chat_sets_the_sound_effects(app, cfg, kit):
    c, server, ran = app
    pid = c.post("/api/projects", json={"name": "Story", "project_type": "long", "story": {"genre": "stickman", "minutes": 12}}).json()["id"]
    words, total = spoken()
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    d = server.db()
    vid = d.insert("clips", {"project_id": pid, "channel_key": "", "title": "T", "status": "verified", "start": 0, "end": total, "created": time.time(), "script_json": json.dumps({"title": "T", "lines": [{"text": "a"}], "scenes": plan})})
    ask = lambda t, **k: c.post("/api/chat", json={"text": t, "project": pid, "video": vid, "scene": 1, **k}).json()  # noqa: E731
    now = lambda: json.loads(d.project(pid)["story_json"])  # noqa: E731
    for t, want in (("the sound effects are too loud", "soft"), ("no sound on the big words please", "scenes"), ("turn off the sound effects", "off"), ("turn the sound effects back on", "on")):
        steps = ask(t)["steps"]
        assert [s["call"]["method"] for s in steps] == ["PATCH", "POST"] and steps[0]["call"]["body"]["story"]["effects"] == want, (t, steps)  # the setting first, then the mix
        assert steps[1]["call"]["url"] == f"/api/videos/{vid}/scenes/apply" and all(s["confirm"] for s in steps)
        assert c.patch(steps[0]["call"]["url"], json=steps[0]["call"]["body"]).status_code == 200
        assert now()["effects"] == want and now()["minutes"] == 12 and now()["genre"] == "stickman"
    a = ask("the sound effects are irritating, use other ones")
    assert [s["call"]["url"] for s in a["steps"]] == [f"/api/videos/{vid}/scenes/apply"] and "softer" in a["reply"]
    assert c.post(a["steps"][0]["call"]["url"]).status_code == 200 and ran[-1] == ("produce", str(vid))
    d.update("clips", vid, status="verified")
    assert [s["call"]["url"] for s in ask("mix the sound again")["steps"]] == [f"/api/videos/{vid}/scenes/apply"]
    a = ask("sound effects off", video=None, scene=None)  # no video open: only the setting
    assert len(a["steps"]) == 1 and a["steps"][0]["call"]["body"]["story"]["effects"] == "off"
    assert ask("scene 2, make it bigger")["steps"][0]["call"]["url"].endswith("/scenes/1/change")  # a scene is still a scene
    assert "are on in Story" in ask("where are the sound effects?", video=None, scene=None)["reply"]
    clips = c.post("/api/projects", json={"name": "Clips", "project_type": "clips"}).json()["id"]
    a = c.post("/api/chat", json={"text": "turn off the sound effects", "project": clips}).json()
    assert not a["steps"] and "keep the sound of the stream" in a["reply"]


def test_chat_with_an_ai_talks_and_acts(app, monkeypatch):
    c, server, _ = app
    pid = c.post("/api/projects", json={"name": "S2", "project_type": "long"}).json()["id"]
    seen = []

    def llm(prompt, cfg, n=0):
        seen.append(prompt)
        return json.dumps({"reply": "Chalk would suit this story.", "ops": [{"do": "set_look", "look": "chalk"}, {"do": "delete_everything"}]})
    monkeypatch.setattr(server.pipeline, "writer_llm", lambda cfg: llm)
    a = c.post("/api/chat", json={"text": "what style fits?", "project": pid}).json()
    assert a["reply"].startswith("Chalk would") and len(a["steps"]) == 1 and a["steps"][0]["call"]["url"].endswith("/look")
    c.post("/api/chat", json={"text": "why?", "project": pid})
    assert "what style fits?" in seen[-1]  # it remembers
    monkeypatch.setattr(server.pipeline, "writer_llm", lambda cfg: lambda *a: 1 / 0)
    b = c.post("/api/chat", json={"text": "use the crayon look", "project": pid}).json()
    assert "didn't answer" in b["note"] and b["steps"]  # still works when the AI doesn't


def test_a_note_in_the_script_is_followed(kit, cfg):
    words, total = spoken("The army marched at dawn. They waited in silence. Then everything changed.")
    said = []
    ends = [w["end"] for w in words if w["word"].endswith(".")]
    lines = [{"start": 0, "end": ends[0], "text": "", "visual": "at night"}, {"start": ends[0], "end": ends[1], "text": "", "visual": "shocked; with Khalid; at battlefield"}, {"start": ends[1], "end": total, "text": "", "visual": "a purple banana"}]
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": lines}, kit, {}, cfg, log=said.append)
    assert (plan[0]["place"] == "night" or plan[0].get("night")) and plan[0]["wish"] == "at night"
    assert [s.get("wish") for s in plan if s["start"] > ends[0] and s["end"] <= ends[1] + .3] in ([None], [])  # what the old engine wrote by itself is no wish
    assert any("1 of 2" in m and "purple banana" in m for m in said)  # it says what it couldn't do


def test_changing_a_scene_with_an_ai(kit, cfg):
    words, total = spoken()
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    pics, look = sc.Pics(kit["clips"]).names, looks.PRESETS["doodle"]
    seen = []

    def llm(prompt, c, n):
        seen.append(prompt)
        return 'Sure! {"did": "Put a candle in a dark room.", "scene": {"place": "room", "cam": "push", "things": [{"kind": "candle", "x": 0.5, "size": 4, "at": 0}]}}'
    new, did = studio.change(plan, 1, "something quiet with a candle", words, pics, look, cfg, llm)
    assert did == "Put a candle in a dark room." and new["place"] == "room" and new["things"][0]["kind"] == "candle" and new["start"] == plan[1]["start"]
    assert "something quiet" in seen[0].split(st.SPLIT)[1] and "SCENE LANGUAGE" in seen[0].split(st.SPLIT)[0]  # the fixed part comes first, so it is cached
    broken = lambda *a: 1 / 0  # noqa: E731
    new, did = studio.change(plan, 1, "put it at night", words, pics, look, cfg, broken)
    assert (new["place"] == "night" or new.get("night")) and "didn't answer" in did  # done without the AI, and it says so
    with pytest.raises(ValueError, match="didn't answer"):
        studio.change(plan, 1, "purple banana", words, pics, look, cfg, broken)


def test_talking_to_claude(cfg, monkeypatch):
    """Against a stand-in for the service: thinking is skipped, busy is retried, refusals and empty answers are said."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    asked, script = [], []

    class Fake(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            code, body = script.pop(0)
            self.send_response(code)
            self.end_headers()
            if code != 200:
                self.wfile.write(json.dumps({"type": "error", "error": {"type": "x", "message": body}}).encode())
                return
            think, text, why = body
            ev = [{"type": "message_start", "message": {}}, {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": think}}]
            ev += [{"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": t}} for t in text]
            ev += [{"type": "message_delta", "delta": {"stop_reason": why}}, {"type": "message_stop"}]
            self.wfile.write("".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in ev).encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(st, "CLAUDE", f"http://127.0.0.1:{srv.server_port}/v1/messages")
    waited = []
    monkeypatch.setattr(st.time, "sleep", waited.append)
    c = json.loads(json.dumps(cfg))
    c["story"]["llm"] = "anthropic"
    try:
        script += [(529, "Overloaded"), (200, ("hmm, let me see", ["[1, ", "“two”]"], "end_turn"))]
        assert st.call_llm("fixed" + st.SPLIT + "now", c, 2000) == "[1, “two”]" and waited == [2]
        head, body = asked[-1]
        assert body["stream"] and body["max_tokens"] == 14000 and body["output_config"] == {"effort": "low"} and {k.lower(): v for k, v in head.items()}["x-api-key"] == "test-key"
        assert not {"temperature", "top_p", "top_k", "thinking"} & set(body)
        assert body["messages"][0]["content"] == [{"type": "text", "text": "fixed", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "now"}]
        script += [(400, "output_config: effort is not supported by this model"), (200, ("", ["fine"], "end_turn"))]
        assert st.call_llm("q", c, 9000) == "fine" and "output_config" not in asked[-1][1]
        script += [(200, ("", ["{"], "refusal"))]
        with pytest.raises(RuntimeError, match="declined"):
            st.call_llm("q", c)
        script += [(200, ("long thoughts", [], "max_tokens"))]
        with pytest.raises(RuntimeError, match="ran out of room"):
            st.call_llm("q", c)
        script += [(401, "invalid x-api-key")]
        n = len(asked)
        with pytest.raises(RuntimeError, match="invalid x-api-key"):
            st.call_llm("q", c)
        assert len(asked) == n + 1  # a wrong key isn't tried again
        script += [(200, ("", ["a sheet"], "end_turn"))]
        assert st.see("rules" + st.SPLIT + "look", [np.zeros((20, 30, 3), np.uint8)], c) == "a sheet"
        assert [b["type"] for b in asked[-1][1]["messages"][0]["content"]] == ["text", "image", "text"]
    finally:
        srv.shutdown()


def test_a_scene_idea_for_one_line(app):
    c, server, _ = app
    pid = c.post("/api/projects", json={"name": "Idea", "project_type": "long", "story": {"genre": "stickman"}}).json()["id"]
    ask = lambda **k: c.get(f"/api/projects/{pid}/stickman/preview", params=k)  # noqa: E731
    a, b = ask(text="The army marched at dawn."), ask(text="The army marched at dawn.", n=1)
    assert a.status_code == b.status_code == 200 and a.headers["content-type"] == "image/jpeg" and a.content != b.content
    assert ask(text="The army marched at dawn.", direction="at night").content != a.content
    assert ask(text="The army marched at dawn.", direction="shocked; with Khalid; at battlefield").content == a.content  # the old automatic words change nothing
    r = ask(text="The army marched at dawn.", direction="a purple banana")
    assert r.status_code == 400 and "couldn't work out" in r.json()["detail"]


def test_the_chat_remembers_what_happened(app, monkeypatch):
    c, server, _ = app
    pid = c.post("/api/projects", json={"name": "S3", "project_type": "long", "story": {"genre": "stickman"}}).json()["id"]
    a = c.post("/api/chat", json={"text": "use the chalk look", "project": pid}).json()
    assert c.post(f"/api/chat/{a['id']}/result", json={"results": [{"state": "ok", "text": "Now drawing in chalk"}]}).status_code == 200
    past = c.get(f"/api/chat?project={pid}").json()["messages"][-1]["past"]
    assert past[0]["ok"] is True and past[0]["said"] == "Now drawing in chalk"
    seen = []

    def llm(prompt, cfg, n=0):
        seen.append(prompt)
        return "I only have words this time."
    monkeypatch.setattr(server.pipeline, "writer_llm", lambda cfg: llm)
    b = c.post("/api/chat", json={"text": "did it work?", "project": pid}).json()
    assert "done (Now drawing in chalk)" in seen[-1] and b["reply"] == "I only have words this time." and not b["steps"]
    assert c.post(f"/api/chat/{a['id'] + 999}/result", json={"results": []}).status_code == 404


def test_a_small_ai_gets_only_what_it_can_read():
    from clipforge import chat
    plan = [{"start": i * 2.0, "end": i * 2 + 2.0, "text": f"sentence number {i}" + (" about elephants" if i == 200 else ""), "place": "desert", "things": []} for i in range(300)]
    got = chat.nearby(plan, 50, "scene 101, and where are the elephants?")
    assert {46, 50, 54, 96, 100, 104, 200} <= set(got) and len(got) < 45
    assert chat.nearby(plan, None, "hi") == list(range(16))


def test_captions_are_repaired_with_the_script():
    """What the recogniser swallowed, misheard or made up is put right with your script; what you really said stays."""
    def seg(text, t0, probs=None):
        ws = text.split()
        return {"words": [{"word": w, "start": t0 + i * .3, "end": t0 + i * .3 + .28, "prob": (probs or {}).get(w, .99)} for i, w in enumerate(ws)]}
    segs = [seg("At one point he was on the opposite side of the battlefield.", 0), seg("battlefield.", 3.7, {"battlefield.": .04}), seg("What earned him the title Sayfula, meaning the", 4.2, {"Sayfula,": .6, "the": .82}),
            seg("of Allah? He sent an army towards Mudda, in the north.", 7, {"Mudda,": .5}), seg("But jokes aside, mudda was one of the hardest days.", 11, {"mudda": .6}), seg("he won at Yuhud.", 15, {"Yuhud.": .89})]
    script = "At one point he was on the opposite side of the battlefield. What earned him the incredible title Saifullah, meaning the Sword of Allah? He sent an army towards Mu'tah, in the north. He won at Uhud."
    sw = script.split()
    heard = [{"start": w["start"], "end": w["end"], "word": w["word"], "prob": w["prob"], "first": k == 0} for sg in st.drop_ghosts(segs) for k, w in enumerate(sg["words"])]
    out = st.fix_names(st.respell(heard, sw), sw)
    text = " ".join(w["word"] for w in out)
    assert text == ("At one point he was on the opposite side of the battlefield. What earned him the title Saifullah, meaning the Sword of Allah? "
                    "He sent an army towards Mu'tah, in the north. But jokes aside, Mu'tah was one of the hardest days. He won at Uhud."), text
    assert all(a["start"] <= b["start"] and a["end"] > a["start"] for a, b in zip(out, out[1:]))


def test_the_free_ai_is_set_up_without_commands(app, monkeypatch):
    c, server, _ = app
    import io
    import urllib.request
    have, asked = [], []

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        url = req if isinstance(req, str) else req.full_url
        if url.endswith("/api/tags"):
            if have == ["off"]:
                raise OSError("refused")
            return R(json.dumps({"models": [{"name": n} for n in have]}).encode())
        asked.append(json.loads(req.data))
        have.append(asked[-1]["model"])
        return R(b'{"status":"pulling manifest"}\n{"status":"pulling","total":2000000000,"completed":1000000000}\n{"status":"success"}\n')
    from clipforge.bots import voiceover
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setattr(voiceover, "listening", lambda url: True)
    have.append("off")
    assert c.get("/api/integrations/ollama").json()["needs"] == "app" and c.post("/api/integrations/ollama/download").status_code == 400
    have.clear()
    assert c.get("/api/integrations/ollama").json()["needs"] == "model"
    assert c.post("/api/integrations/ollama/download").json()["state"] in ("working", "done")
    for _ in range(50):
        if c.get("/api/integrations/ollama").json()["download"].get("state") == "done":
            break
        time.sleep(.05)
    f = c.get("/api/integrations/ollama").json()
    assert f["ready"] and f["download"]["state"] == "done" and asked[0]["model"] == f["model"]


def test_a_program_that_is_not_running_is_noticed_at_once():
    import socket
    from clipforge.bots import voiceover
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        url = f"http://127.0.0.1:{s.getsockname()[1]}"
        assert voiceover.listening(url) and voiceover.listening(url + "/api")
    t = time.time()
    assert not voiceover.listening(url) and voiceover.info({"voiceover": {"url": url}}) is None and time.time() - t < 1.5


def test_a_style_from_a_file_on_this_computer(app):
    c, server, ran = app
    pid = c.post("/api/projects", json={"name": "Looks", "project_type": "long", "story": {"genre": "stickman"}}).json()["id"]
    r = c.post(f"/api/projects/{pid}/look/file", files={"file": ("My reference #1.mp4", b"\0" * 5000, "video/mp4")})
    assert r.status_code == 200 and ran[-1][0] == "learn-look" and ran[-1][2].endswith("My reference _1.mp4") and __import__("pathlib").Path(ran[-1][2]).stat().st_size == 5000
    assert c.get(f"/api/projects/{pid}/look").json()["job"]["state"] == "working"
    assert c.post(f"/api/projects/{pid}/look/file", files={"file": ("a.txt", b"x")}).status_code == 400


def test_a_style_with_clean_lines_and_many_backgrounds(tmp_path):
    """A flat cartoon that isn't ours: even lines and a new background for every scene must both be noticed."""
    p, bgs = studio._pipe(tmp_path / "v.mp4", (640, 360)), [(112, 196, 232), (255, 214, 92), (240, 120, 110), (150, 214, 140)]
    for f in range(30 * 16):
        k, im = f // 60, np.full((360, 640, 3), bgs[f // 60 % 4], np.uint8)
        for i in range(3):
            x, c = 130 + i * 190 + int(9 * np.sin(f / 9 + i)), [(230, 60, 60), (60, 90, 220), (255, 150, 30)][(i + k) % 3]
            for col, r in (((24, 24, 28), 0), (c, 5)):
                cv2.rectangle(im, (x - 38 + r, 120 + r), (x + 38 - r, 300 - r), col, -1, cv2.LINE_AA)
                cv2.circle(im, (x, 80), 36 - r, col if r == 0 else (255, 226, 196), -1, cv2.LINE_AA)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    p.wait()
    film, run = tmp_path / "v.mp4", __import__("subprocess").run
    if "libsvtav1" in run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout:  # what YouTube mostly serves, and OpenCV can't open
        run(["ffmpeg", "-v", "error", "-y", "-i", str(film), "-c:v", "libsvtav1", "-preset", "12", "-crf", "30", str(tmp_path / "av1.mp4")], check=True, capture_output=True)
        film = tmp_path / "av1.mp4"
    got = looks.learn(str(film), "toon", log=lambda m: None)
    assert got.wobble < .3 and got.outline and got.fill == "flat" and len(got.papers) >= 3
    assert got.colours["red"][0] - got.colours["red"][1] > 120 and got.colours["blue"][2] - got.colours["blue"][0] > 100
    again = looks.Look.of(json.loads(json.dumps(got.data())))
    towns = {tuple(again.at(pl).colours["paper"]) for pl in ("desert", "town", "camp", "road", "hill")}
    assert len(towns) > 1 and again.at("town") is again.at("town")  # each place keeps its own background
    for pl in ("desert", "town", "camp", "road"):  # and no side sinks into it
        c = again.at(pl).colours
        assert all(np.abs(looks._lab(c[n]) - looks._lab(c["paper"])).sum() > 40 for n in ("red", "ochre", "green", "blue"))
    assert "papers" not in looks.PRESETS["doodle"].data()


def test_nothing_starts_on_an_empty_page(kit, cfg):
    for text in (TEXT, "The puzzle was hard. But one battle in particular would become especially famous. He recognized the truth. It was only the beginning."):
        for s in plan_of(kit, cfg, text):
            seen = [t for t in s["things"] if t["kind"] not in director.LIGHTING and t["kind"] != "mark"] or s["things"]
            assert min(t["at"] for t in seen) <= max(.36, s["dur"] * .36), s
            if s["place"] in director.BLANK and not any(t["kind"] in sc.WORDS for t in s["things"]):
                assert min(t["at"] for t in seen) <= .1, s


def test_one_figure_beside_his_name_is_the_silhouette():
    who = {"us": "muslims", "now": "muslims", "foe": "enemy", "holy": "", "ban": False, "hero": True, "sad": False, "war": True}
    man = {"kind": "man", "side": "muslims", "x": .3, "do": "look"}
    s = lambda **k: director.clean({"start": 0, "end": 3, "text": "Khalid would face a hard time", "place": "desert", "things": [dict(man)], **k}, [], set())["things"]  # noqa: E731
    assert [t["kind"] for t in s(who=who)] == ["rider"]
    assert [t["kind"] for t in s(who=who, things=[dict(man), dict(man, x=.7)])] == ["man", "man"]  # two soldiers talking are soldiers
    assert [t["kind"] for t in s(who=dict(who, hero=False), text="A soldier stood there")] == ["man"]


def test_it_watches_the_finished_film_and_mends_it(kit, cfg, tmp_path):
    words, total = spoken("The army marched on. Then everything changed for them. He was alone at last. They all came home again.")
    plan, _ = studio.make_plan({"words": words, "duration": total, "lines": []}, kit, {}, cfg, log=lambda m: None)
    small, bad = dict(kit, size=(640, 360)), 1
    plan[bad].update(place="paper", things=[{"kind": "puzzle", "x": .5, "size": 6, "do": "pop", "at": round(plan[bad]["dur"] * .8, 2)}], **{"in": "cut"})

    def film():
        shots = studio.draw(plan, small, tmp_path / "scenes", log=lambda m: None, workers=1)
        (tmp_path / "list.txt").write_text("".join(f"file '{s['src']}'\n" for s in shots))
        __import__("subprocess").run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(tmp_path / "list.txt"), "-c", "copy", str(tmp_path / "film.mp4")], check=True)
        return critic.watch(str(tmp_path / "film.mp4"), plan)
    first = film()
    assert [b["scene"] for b in first["bad"]] == [bad] and first["bad"][0]["for"] > .5 and not critic.watched(first, plan)[0]["detail"].startswith("0:")
    done = critic.mend(plan, first["bad"], words, sc.Pics(kit["clips"]).names)
    assert done[0]["scene"] == bad + 1 and plan[bad]["things"][0]["at"] == .05
    second = film()
    assert not second["bad"] and all(c["ok"] for c in critic.watched(second, plan))
    assert not critic.watched(dict(second, seen=2.0), plan)[0]["ok"]  # a film that stops early is not passed
    assert not critic.watched(dict(second, late=.8), plan)[1]["ok"]  # nor one whose pictures lag behind the voice
    again = critic.mend(plan, first["bad"], words, sc.Pics(kit["clips"]).names)  # still empty: then another idea
    assert again[0]["fixed"] == "staged it again" and [t["kind"] for t in plan[bad]["things"]] != ["puzzle"]


def test_the_chat_says_what_was_checked():
    from clipforge import chat
    clip = {"verify_json": json.dumps({"checks": [{"name": "length", "ok": True, "detail": "", "hard": True}, {"name": "Watched to the end", "ok": True, "detail": "", "hard": True}]}),
            "script_json": json.dumps({"review": [{"scene": 42, "problem": "something was cut off at the top", "fixed": "made it fit"}]})}
    assert chat.checked(clip) == "All 2 checks passed. I put 1 thing right on the way: scene 42, something was cut off at the top (made it fit)."
    clip["verify_json"] = json.dumps({"checks": [{"name": "Watched to the end", "ok": False, "detail": "nothing in the picture at 2:44 for 1.2s", "hard": True}]})
    assert "Not right yet: Watched to the end (nothing in the picture at 2:44" in chat.checked(clip)
    assert "isn't finished" in chat.checked({})
    for t in ("is this ok?", "did you check it", "what did you fix", "any mistakes?", "is everything right"):
        assert chat.ASKS.search(t), t
    for t in ("make scene 4 bigger", "write a new script", "show me my views"):
        assert not chat.ASKS.search(t), t
    assert chat.small_talk("Assalamu alaikum", None).startswith("Wa alaikum") and "scene 12" in chat.small_talk("what can you do?", [1])
    assert chat.small_talk("thanks bro", None) and not chat.small_talk("write three scripts about Baghdad", None)


def test_our_own_side_is_never_crossed_out():
    who = {"us": "muslims", "now": "muslims", "foe": "enemy", "holy": "", "ban": False, "hero": False, "sad": False, "war": True}
    flag, cross = {"kind": "flag", "side": "muslims", "x": .5, "size": 4.6}, {"kind": "cross", "x": .5, "size": 5.6}
    s = lambda *t: director.clean({"start": 0, "end": 3, "text": "not from relying on one commander", "place": "dark", "who": who, "things": [dict(x) for x in t]}, [], set())["things"]  # noqa: E731
    assert [t["kind"] for t in s(flag, cross)] == ["helmet", "cross"]
    crowd = next(t for t in s(flag, {"kind": "crowd", "side": "muslims", "x": .5, "n": 8}, cross) if t["kind"] == "crowd")
    assert crowd["x"] < .3  # moved out from under it
    assert [t["kind"] for t in s({"kind": "rider", "side": "muslims", "x": .5}, cross)].count("cross") == 0 or all(t["kind"] != "rider" for t in s({"kind": "rider", "side": "muslims", "x": .5}, cross))
    assert [t["kind"] for t in s(dict(flag, side="rebels"), cross)] == ["flag", "cross"]  # the other side's may be


def test_a_banner_stays_inside_the_picture(kit):
    """Long names shrink; also when the camera has moved in, both poles are to be seen."""
    st_ = studio.stage_for(kit, (1920, 1080))
    base = dict(place="battlefield", seed=5, dur=3.0, cam="pull")
    s = dict(base, things=[{"kind": "banner", "side": "rebels", "x": .77, "size": 5.4, "at": 0}])
    d = np.abs(st_.draw(s, .1).astype(np.int16) - st_.draw(dict(base, things=[]), .1)).sum(2) > 60
    assert not d[:, -12:].any() and d[:, 1500:1880].any()


def test_a_video_from_the_old_engine_is_offered_again(app, monkeypatch):
    c, server, ran = app
    pid = c.post("/api/projects", json={"name": "Old", "project_type": "long", "story": {"genre": "stickman", "format": "horizontal"}}).json()["id"]
    d = server.db()
    vid = d.insert("clips", {"project_id": pid, "channel_key": "", "title": "Khalid", "status": "verified", "created": 0, "script_json": json.dumps({"title": "Khalid", "lines": [{"text": "Khalid rode.", "visual": ""}]})})
    a = c.post("/api/chat", json={"text": "scene 3, put it at night", "project": pid, "video": vid, "scene": None}).json()
    step = a["steps"][0]
    assert "made before scenes could be changed" in a["reply"] and step["confirm"] and step["call"]["body"] == {"ids": [vid], "action": "remake"}
    assert c.request(step["call"]["method"], step["call"]["url"], json=step["call"]["body"]).json()["done"] == 1
    assert ran[-1][0] == "produce" and d.one("SELECT status FROM clips WHERE id=?", (vid,))["status"] == "script_ok"
    assert "isn't made yet" in c.post("/api/chat", json={"text": "change scene 2", "project": pid, "video": vid, "scene": None}).json()["reply"]
