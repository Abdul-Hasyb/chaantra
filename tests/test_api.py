"""API smoke tests for the new interface's backend."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import server
    from clipforge import config
    base = tmp_path_factory.mktemp("api")
    orig = config.load

    def load(path=None):
        c = orig(base / "none.yaml")
        c["paths"].update(workspace=str(base / "ws"), database=str(base / "ws" / "db.sqlite"),
                          projects=str(base / "ws" / "Projects"), secrets=str(base / "secrets"))
        return c
    kept, orig_save = {}, config.save_ui_setting

    def load_(path=None):  # what a test saves stays in the test, never in your own ui_settings.yaml
        c = load(path)
        for (a, b), v in kept.items():
            c.setdefault(a, {})[b] = v
        return c
    server.config.load = load_
    server.config.save_ui_setting = lambda section, key, value: kept.__setitem__((section, key), value)
    orig_bg = server.bg
    server.bg = lambda *a: None      # don't start real background bots in tests
    yield TestClient(server.app)
    server.config.load, server.config.save_ui_setting = orig, orig_save
    server.bg = orig_bg


def test_project_flow(client):
    r = client.post("/api/projects", json={"name": "GTA 6 Clips", "project_type": "shorts", "channel_key": "gta",
                                           "timetable": {"enabled": True, "slots": {"mon": ["06:00"]}}})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert client.post("/api/projects", json={"name": "GTA 6 Clips"}).status_code == 409
    assert client.get("/api/projects").json()[0]["name"] == "GTA 6 Clips"
    p = client.get(f"/api/projects/{pid}").json()
    assert p["timetable"]["slots"]["mon"] == ["06:00"]
    assert client.patch(f"/api/projects/{pid}", json={"description": "Speed clips"}).json()["description"] == "Speed clips"
    assert len(client.get(f"/api/schedule/preview?project={pid}&n=3").json()) == 3
    from server import db
    vid = db().insert("clips", {"project_id": pid, "channel_key": "gta", "status": "verified", "title": "x",
                                "start": 0, "end": 20, "score": 1, "created": time.time()})
    v = client.patch(f"/api/videos/{vid}", json={"action": "approve", "title": "New title"}).json()
    assert v["group"] == "scheduled" and v["title"] == "New title"
    t = time.time() + 5 * 86400
    v2 = client.patch(f"/api/videos/{vid}", json={"publish_at": t}).json()
    assert abs(v2["publish_at"] - t) < 1
    assert client.patch(f"/api/videos/{vid}", json={"publish_at": time.time()}).status_code == 400
    cal = client.get(f"/api/calendar?start={t - 86400}&end={t + 86400}").json()
    assert [c["id"] for c in cal] == [vid]
    assert client.get("/api/videos?group=scheduled").json()[0]["id"] == vid
    assert client.get("/api/overview").json()["totals"]["scheduled"] == 1
    assert client.get("/api/search?q=New").json()["videos"][0]["id"] == vid
    assert "per_day" in client.get(f"/api/analytics?project={pid}").json()
    assert client.get("/api/channels").json()[0]["key"] == "gta"
    assert client.patch("/api/settings", json={"learner.max_per_day": 3}).status_code == 200
    assert client.get("/api/integrations").status_code == 200


def test_spa_fallback(client):
    assert client.get("/some/deep/link").status_code in (200, 500)
    assert client.get("/api/nope").status_code == 404


def test_short_and_long_form_projects(client):
    r = client.post("/api/projects", json={"name": "Lost rivers", "project_type": "long", "channel_key": "geo",
                                           "story": {"tts": "voiceover", "voice": "am_michael", "emotion": "dramatic",
                                                     "minutes": 10, "script_mode": "own"}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["kind"] == "story" and p["project_type"] == "long"
    assert p["story"]["format"] == "horizontal" and p["story"]["emotion"] == "dramatic"
    s = client.post("/api/projects", json={"name": "Facts", "project_type": "short", "channel_key": "geo"}).json()
    assert s["story"]["format"] == "vertical"
    assert client.post(f"/api/projects/{p['id']}/scripts/own", json={"text": "  "}).status_code == 400
    v = client.post(f"/api/projects/{p['id']}/scripts/own",
                    json={"title": "The river", "text": "The Indus moved.\n\nNobody saw it coming. | river aerial"}).json()
    assert v["status"] == "script_ok" and [l["visual"] for l in v["script"]["lines"]][-1] == "river aerial"
    voices = client.get("/api/tts/voices").json()
    assert "am_michael" in voices["voiceover"]["groups"]["American male"] and "Urdu" in voices["edge"]
    assert "voiceover" in client.get("/api/integrations").json()


def test_project_without_channel_then_add_it(client, monkeypatch):
    import server
    r = client.post("/api/projects", json={"name": "No channel yet", "project_type": "short", "channel_key": ""})
    p = r.json()
    assert r.status_code == 200 and p["channel_key"] == ""
    d = server.db()
    cid = d.insert("clips", {"project_id": p["id"], "channel_key": "", "status": "approved", "title": "waiting",
                             "path": "x.mp4", "created": 0})
    server.daemon.plan_round(d, server.cfg(), log=lambda m: None)
    assert d.one("SELECT status, publish_at FROM clips WHERE id=?", (cid,))["status"] == "approved"  # not scheduled
    assert client.patch(f"/api/projects/{p['id']}", json={"channel_key": "later"}).status_code == 200
    row = d.one("SELECT status, channel_key, publish_at FROM clips WHERE id=?", (cid,))
    assert row["channel_key"] == "later" and row["status"] == "scheduled" and row["publish_at"]


def test_change_script_with_ai(client, monkeypatch):
    import json as _json
    import server
    from clipforge.bots import story as st
    p = client.post("/api/projects", json={"name": "Funny", "project_type": "short", "channel_key": "x"}).json()
    v = client.post(f"/api/projects/{p['id']}/scripts/own", json={"title": "Rivers", "text": "Rivers move.\nNobody noticed."}).json()
    seen = {}

    def fake_llm(prompt, cfg, max_tokens=8000):
        seen["prompt"] = prompt
        return 'Sure! {"title": "Rivers (but funny)", "lines": [{"text": "Rivers move. Like my cousin at a wedding.", "visual": "river aerial"},' \
               ' {"text": "Nobody noticed."}], "changes": "Added a joke to the first line."}'
    monkeypatch.setattr(st, "call_llm", fake_llm)
    r = client.post(f"/api/videos/{v['id']}/script/rewrite", json={"instruction": "add humour"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert "add humour" in seen["prompt"] and out["title"] == "Rivers (but funny)" and len(out["lines"]) == 2
    assert out["lines"][1]["visual"] and out["changes"].startswith("Added")
    # nothing saved until you press Save
    row = server.db().one("SELECT script_json FROM clips WHERE id=?", (v["id"],))
    assert _json.loads(row["script_json"])["title"] == "Rivers"
    assert client.post(f"/api/videos/{v['id']}/script/rewrite", json={"instruction": " "}).status_code == 400


def test_stickman_project_cast_preview_and_delete_script(client):
    import server
    p = client.post("/api/projects", json={"name": "Stick API", "project_type": "long", "channel_key": "",
                                           "story": {"genre": "stickman"}}).json()
    assert p["story"]["genre"] == "stickman"
    cast = client.get(f"/api/projects/{p['id']}/stickman").json()
    assert cast["main"] == [] and "talking" in cast["reactions"]
    r = client.get(f"/api/projects/{p['id']}/stickman/preview", params={"direction": "happy; with Bilal; label Makkah"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and len(r.content) > 5000
    # two scripts; delete the one you don't need
    a = client.post(f"/api/projects/{p['id']}/scripts/own", json={"title": "Keep", "text": "Khalid rode out. | angry; with Khalid"}).json()
    b = client.post(f"/api/projects/{p['id']}/scripts/own", json={"title": "Drop", "text": "Something else."}).json()
    assert a["script"]["lines"][0]["visual"] == "angry; with Khalid"  # your direction kept
    assert client.delete(f"/api/videos/{b['id']}").status_code == 200
    ids = [v["id"] for v in client.get(f"/api/videos?project={p['id']}").json()]
    assert ids == [a["id"]]
    server.db().update("clips", a["id"], video_id="yt123")
    assert client.delete(f"/api/videos/{a['id']}").status_code == 400  # on YouTube: not deleted here


def test_bulk_delete_from_videos_list(client):
    import server
    p = client.post("/api/projects", json={"name": "Bulk del", "project_type": "short", "channel_key": ""}).json()
    d = server.db()
    a = d.insert("clips", {"project_id": p["id"], "channel_key": "", "status": "rejected", "title": "a", "created": 0})
    b = d.insert("clips", {"project_id": p["id"], "channel_key": "", "status": "rejected", "title": "b", "created": 0})
    c = d.insert("clips", {"project_id": p["id"], "channel_key": "x", "status": "posted", "title": "c", "video_id": "yt", "created": 0})
    r = client.post("/api/videos/bulk", json={"ids": [a, b, c], "action": "delete"}).json()
    assert r == {"done": 2, "skipped": 1}
    assert [v["id"] for v in client.get(f"/api/videos?project={p['id']}").json()] == [c]


def test_stickman_zip_upload_rename_and_voiceover_name(client):
    import io
    import zipfile
    from PIL import Image
    p = client.post("/api/projects", json={"name": "Zip stick", "project_type": "long", "channel_key": "",
                                           "story": {"genre": "stickman"}}).json()

    def png():
        b = io.BytesIO(); Image.new("RGBA", (60, 120), (0, 0, 0, 255)).save(b, "PNG"); return b.getvalue()
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("My Stickman/Talking.png", png())
        zf.writestr("My Stickman/3.png", png())
        zf.writestr("My Stickman/notes.txt", "hi")
        zf.writestr("__MACOSX/My Stickman/._Talking.png", "junk")
        zf.writestr("../evil.png", png())
    r = client.post(f"/api/projects/{p['id']}/stickman/upload?who=main", files={"files": ("pack.zip", z.getvalue(), "application/zip")})
    assert r.status_code == 200, r.text
    assert sorted(r.json()["saved"]) == ["3.png", "Talking.png", "evil.png"] and r.json()["skipped"] == ["notes.txt"]
    f = client.get(f"/api/projects/{p['id']}/stickman/files").json()
    known = {m["file"]: m["known"] for m in f["main"]}
    assert known == {"3.png": False, "Talking.png": True, "evil.png": False}
    assert client.post(f"/api/projects/{p['id']}/stickman/rename", json={"file": "3.png", "reaction": "shocked"}).json()["file"] == "shocked.png"
    assert client.post(f"/api/projects/{p['id']}/stickman/rename", json={"file": "evil.png", "reaction": "talking"}).json()["file"] == "talking_2.png"
    assert client.get(f"/api/projects/{p['id']}/stickman/picture", params={"who": "main", "file": "shocked.png"}).status_code == 200
    assert client.get(f"/api/projects/{p['id']}/stickman/picture", params={"who": "main", "file": "../../clipforge.db"}).status_code == 404
    assert client.delete(f"/api/projects/{p['id']}/stickman/picture", params={"who": "main", "file": "shocked.png"}).status_code == 200
    cast = client.get(f"/api/projects/{p['id']}/stickman").json()
    assert cast["main"] == ["talking"] and cast["mouth"] is True


def test_assistant_only_proposes_real_operations(client):
    import re as _re
    import server
    ask = lambda t, pid=None: client.post("/api/assistant", json={"text": t, "project": pid}).json()  # noqa: E731
    routes = [(m, _re.compile("^" + _re.sub(r"\\{[^}]+\\}", "[^/]+", _re.escape(r.path)) + "$"))
              for r in server.app.routes if getattr(r, "methods", None) for m in r.methods]
    before = len(client.get("/api/projects").json())
    r = ask("Create a project for clipping IShowSpeed livestreams. I want to connect two YouTube channels, "
            "automatically find interesting moments and schedule five Shorts daily.")
    s = r["steps"][0]
    assert s["call"]["body"]["name"] == "IShowSpeed Clips" and s["call"]["body"]["project_type"] == "clips"
    assert len(s["call"]["body"]["timetable"]["slots"]["mon"]) == 5
    assert any(x.get("open") == "/channels" for x in r["steps"]) and "one channel" in r["reply"]
    assert len(client.get("/api/projects").json()) == before  # asking changes nothing by itself
    p = client.post(s["call"]["url"], json=s["call"]["body"]).json()  # running the step does
    assert p["name"] == "IShowSpeed Clips" and p["timetable"]["enabled"]
    for t in ("post 3 a day", "learn this style https://youtu.be/abc", "find clips https://twitch.tv/videos/1", "approve everything",
              "plan the schedule", "run the uploader", "sync to drive", "relearn the style", "what's happening", "why did it fail",
              "how are my videos doing", "open the calendar", "change captions"):
        r = ask(t, p["id"])
        assert r["reply"] or r["steps"], t
        for x in r["steps"]:
            if "call" in x:
                assert any(m == x["call"]["method"] and rx.match(x["call"]["url"]) for m, rx in routes), x
    assert ask("post 3 a day", p["id"])["steps"][0]["confirm"] and ask("run the uploader")["steps"][0]["confirm"]
    client.post("/api/projects", json={"name": "A second one"})
    assert "Which project" in ask("post 3 a day")["reply"]
    assert "didn't understand" in ask("purple banana quantum")["reply"]


def test_command_box_changes_and_finds_settings(client):
    """'turn off captions', 'change the time zone to Dubai', 'where is ...': real calls, the value it has now, and never a guess."""
    from clipforge import knobs
    from server import db
    ask = lambda t, pid=None: client.post("/api/assistant", json={"text": t, "project": pid}).json()  # noqa: E731
    a = client.post("/api/projects", json={"name": "Night Clips", "project_type": "clips", "edit": {"layout": "split", "captions": True}}).json()["id"]
    s = client.post("/api/projects", json={"name": "Old Maps", "project_type": "long", "story": {"genre": "stickman"}}).json()["id"]
    r = ask("turn off captions", a)["steps"][0]
    assert r["call"]["url"] == f"/api/projects/{a}" and r["call"]["body"]["edit"] == {"layout": "split", "captions": False} and "on" in r["confirm"]  # the rest of the look stays
    client.patch(r["call"]["url"], json=r["call"]["body"])
    assert "already off" in ask("turn off captions in night clips")["reply"]  # a project named in the sentence is enough
    assert "always have captions" in ask("turn off captions", s)["reply"]
    many = ask("post 3 videos a day")
    assert "Which project" in many["reply"] and many["ideas"] and not many["steps"]
    assert ask(many["ideas"][0])["steps"][0]["call"]["url"].startswith("/api/projects/")  # pressing one is a complete request
    assert ask("post 3 videos a day in Old Maps")["steps"][0]["call"]["url"] == f"/api/projects/{s}"
    assert ask("change the time zone to Dubai")["steps"][0]["call"]["body"] == {"learner.timezone": "Asia/Dubai"}
    z = ask("change the time zone")
    assert z["steps"][0]["open"] == "/settings?at=Time zone" and "Asia/Karachi" in z["reply"] and not any("call" in x for x in z["steps"])
    assert ask("where do I change the caption font")["steps"][0]["open"] == "/settings?at=Caption font"
    assert ask("never more than 5 videos a day")["steps"][0]["call"]["body"] == {"learner.max_per_day": 5}
    assert "kids" in ask("mark my videos as made for kids")["steps"][0]["confirm"]
    made = ask("make a new long video project about the silk road")["steps"][0]["call"]["body"]
    assert made["name"] == "Silk Road" and made["project_type"] == "long"
    whole = ask("Create a project for clipping Kai streams. I want to connect two YouTube channels, upload reference videos, configure captions and schedule five Shorts daily.")
    assert [x.get("open") for x in whole["steps"][1:]] == ["/p/{project}/references", "/p/{project}/settings?at=Captions", "/channels", "/p/{project}/generate"]
    assert whole["steps"][0]["call"]["body"]["edit"]["captions"] is True and len(whole["ideas"]) == 1
    # every setting it can point at really is on a page, under that name
    pages = "".join(open(f"web/src/pages/{f}.tsx", encoding="utf-8").read() for f in ("Settings", "ProjectSettings", "Integrations")) + open("web/src/components/voice.tsx", encoding="utf-8").read()
    for name, *_ in [*knobs.APP.values(), *knobs.PROJECT.values()]:
        assert f'label="{name}"' in pages or f'name="{name}"' in pages or f'data-setting="{name}"' in pages, name
    # what goes out is read from the schedule
    d = db()
    assert "Nothing goes out" in ask("what is scheduled this week", s)["reply"]
    d.insert("clips", {"project_id": s, "channel_key": "", "status": "scheduled", "title": "The long road #shorts", "publish_at": time.time() + 26 * 3600, "start": 0, "end": 9, "score": 1, "created": time.time()})
    w = ask("what is scheduled this week", s)["reply"]
    assert w.startswith("1 video goes out") and "The long road" in w and "#" not in w
    chat = client.post("/api/chat", json={"text": "turn off captions", "project": s}).json()
    assert "always have captions" in chat["reply"]


def test_an_ai_cannot_set_nonsense(client, monkeypatch):
    from clipforge import knobs
    for key, v in (("layout", "sideways"), ("learner.timezone", "Middle Earth"), ("youtube.category_id", "99"), ("nope", 1)):
        with pytest.raises(ValueError):
            knobs.valid(key, v)
    assert knobs.valid("words_per_caption", 99) == 5 and knobs.valid("captions", "off") is False
    import server
    monkeypatch.setattr(server.pipeline, "writer_llm", lambda c: (lambda *a: '{"reply":"Sure.","ops":[{"do":"set","what":"layout","value":"sideways"},{"do":"set","what":"secret","value":1},{"do":"format_disk"}]}'))
    r = client.post("/api/assistant", json={"text": "make it sideways"}).json()
    assert not any("call" in x for x in r["steps"]) and "can't" in r["reply"]


def test_results_compare_with_the_time_before(client):
    from server import db
    d, now = db(), time.time()
    p = client.post("/api/projects", json={"name": "Compare", "project_type": "clips", "channel_key": "cmp"}).json()["id"]
    for age, views in ((1.5, 300), (3, 500), (9, 100), (12, 200)):
        c = d.insert("clips", {"project_id": p, "channel_key": "cmp", "status": "posted", "title": f"v{age}", "video_id": f"x{age}", "publish_at": now - age * 86400, "start": 0, "end": 20, "score": 1, "created": now})
        d.insert("stats", {"clip_id": c, "video_id": f"x{age}", "taken_at": now, "hours": 24, "views": views, "likes": 1, "comments": 0})
    a = client.get(f"/api/analytics?project={p}&days=7").json()
    assert a["period"]["videos"] == 2 and a["period"]["views"] == 800 and a["period"]["typical"] == 400
    assert a["before"]["videos"] == 2 and a["before"]["views"] == 300 and a["before"]["day1"] == 150
    assert [x["views"] for x in a["line"]] == [500, 300] and a["projects"][0]["name"] == "Compare"
    assert client.get(f"/api/analytics?project={p}&days=30").json()["before"] is None  # nothing to compare with is said, not invented
    row = next(x for x in client.get("/api/projects").json() if x["id"] == p)
    assert row["counts"]["making"] == 0 and row["counts"]["sources"] == 0 and row["drawn"] is False


def test_nothing_changes_while_a_video_is_being_uploaded(client, monkeypatch):
    """What YouTube gets and what the app says stay the same; and a second press can't send it again."""
    import server
    from clipforge import daemon, locks
    started = []
    monkeypatch.setattr(server, "bg", lambda *a: started.append(a))
    monkeypatch.setattr(server.publisher, "channels", lambda c: {"up"})
    d = server.db()
    pid = client.post("/api/projects", json={"name": "Up", "project_type": "clips", "channel_key": "up"}).json()["id"]
    row = dict(project_id=pid, channel_key="up", title="one", start=0, end=20, score=1, created=time.time())
    a = d.insert("clips", dict(row, status="verified"))
    r = client.post(f"/api/videos/{a}/publish-now")
    assert r.status_code == 200 and r.json()["said"] == "Uploading now. It goes public in about 15 minutes" and started == [("upload", str(a))]
    assert (d.one("SELECT slot_arm FROM clips WHERE id=?", (a,))["slot_arm"] or "").startswith("week")  # its posting hour counts when learning
    d.update("clips", a, progress=.46, progress_note=daemon.UPLOADING)
    assert client.get(f"/api/videos/{a}").json()["progress"] is None  # nobody is sending it: that mark is left over
    with locks.lock(server.cfg(), f"upload_{a}"):
        v = client.get(f"/api/videos/{a}").json()
        assert v["progress"] == .46 and v["progress_note"] == "Uploading to YouTube"
        for call in (lambda: client.patch(f"/api/videos/{a}", json={"title": "two"}), lambda: client.patch(f"/api/videos/{a}", json={"action": "reject"}),
                     lambda: client.patch(f"/api/videos/{a}", json={"publish_at": time.time() + 86400}), lambda: client.post(f"/api/videos/{a}/publish-now"),
                     lambda: client.delete(f"/api/videos/{a}"), lambda: client.post(f"/api/videos/{a}/retry"), lambda: client.patch(f"/api/projects/{pid}", json={"channel_key": "other"})):
            r = call()
            assert r.status_code == 409 and "being uploaded" in r.json()["detail"], r.text
        assert client.post("/api/videos/bulk", json={"ids": [a], "action": "delete"}).json() == {"done": 0, "skipped": 1}
        assert client.get(f"/api/projects/{pid}").json()["channel_key"] == "up"
    assert len(started) == 1 and client.patch(f"/api/videos/{a}", json={"title": "two"}).json()["title"] == "two"
    client.patch(f"/api/projects/{pid}", json={"upload_mode": "live"})
    assert client.post(f"/api/videos/{a}/publish-now").json()["said"] == "Uploading now. It's public as soon as it's up"
    client.patch(f"/api/videos/{a}", json={"visibility": "unlisted"})
    assert client.post(f"/api/videos/{a}/publish-now").json()["said"] == "Uploading now. It stays unlisted"
    client.patch("/api/settings", json={"youtube.uploads_per_day": 0})
    r = client.post(f"/api/videos/{a}/publish-now")
    assert r.status_code == 400 and "used up" in r.json()["detail"]
    client.patch("/api/settings", json={"youtube.uploads_per_day": 6})


def test_a_second_press_does_not_make_it_twice(client, monkeypatch):
    import server
    started = []
    monkeypatch.setattr(server, "bg", lambda *a: started.append(a))
    d = server.db()
    pid = client.post("/api/projects", json={"name": "Twice", "project_type": "long"}).json()["id"]
    v = d.insert("clips", dict(project_id=pid, channel_key="", status="script_ok", title="film", start=0, end=0, created=time.time(), note="It was stopped before it was finished."))
    assert client.post("/api/videos/bulk", json={"ids": [v], "action": "produce"}).json() == {"done": 1, "skipped": 0}
    for action in ("produce", "remake"):
        assert client.post("/api/videos/bulk", json={"ids": [v], "action": action}).json() == {"done": 0, "skipped": 1}
    assert started == [("produce", str(v))]
    out = client.get(f"/api/videos/{v}").json()
    assert (out["group"], out["status"], out["progress_note"], out["note"]) == ("processing", "waiting", "Waiting to start", None)
    c = client.get(f"/api/projects/{pid}").json()["counts"]
    assert c["making"] == 1 and c["drafts"] == 0


def test_a_search_that_stopped_can_go_on(client, monkeypatch):
    import server
    started = []
    monkeypatch.setattr(server, "bg", lambda *a: started.append(a))
    d = server.db()
    pid = client.post("/api/projects", json={"name": "Stopped search", "project_type": "clips"}).json()["id"]
    old = "Traceback (most recent call last):\n  File \"x.py\", line 1\nyt_dlp.utils.DownloadError: This video is private"
    j = d.insert("jobs", dict(project_id=pid, url="u", status="failed", stage="transcribe", error=old, created=time.time()))
    k = d.insert("jobs", dict(project_id=pid, url="u2", status="failed", stage="hunt", error="It was stopped.\n\nTraceback", created=time.time()))
    why = {x["id"]: x["why"] for x in client.get(f"/api/projects/{pid}/jobs").json()}
    assert why == {j: "This video is private", k: "It was stopped."}
    assert client.post(f"/api/jobs/{j}/retry").json() == {"started": True} and started == [("run-jobs", str(j))]
    assert client.post(f"/api/jobs/{j}/retry").status_code == 400  # already going
    assert client.post("/api/jobs/99999/retry").status_code == 404


def test_learning_the_style_really_learns(client, monkeypatch):
    """'Learn again' did nothing when no video was added; and 86 ready videos had no button at all."""
    import json
    import server
    from clipforge import locks
    started = []
    monkeypatch.setattr(server, "bg", lambda *a: started.append(a))
    d = server.db()
    pid = client.post("/api/projects", json={"name": "Styled", "project_type": "clips"}).json()["id"]
    ask = lambda t: client.post("/api/assistant", json={"text": t, "project": pid}).json()  # noqa: E731
    r = ask("Learn the style")
    assert "no sample videos yet" in r["reply"] and not any("call" in s for s in r["steps"]) and r["steps"][0]["open"] == f"/p/{pid}/references"
    d.insert("samples", dict(project_id=pid, url="u", path="x.mp4", status="ready", title="t", thumb="/gone.jpg", created=time.time()))
    p = client.get(f"/api/projects/{pid}").json()
    assert p["samples_ready"] == 1 and p["learning"] is False and not p["style"]
    assert client.get(f"/api/projects/{pid}/samples").json()[0]["has_thumb"] is False  # its picture was deleted: no broken image
    assert ask("Learn the style")["steps"][0]["label"] == "Learn Styled's style"
    d.update("projects", pid, style_json=json.dumps({"n_refs": 3, "layout": "split", "signature": "abc"}))
    assert ask("Learn the style again")["steps"][0]["label"] == "Learn Styled's style again"
    assert client.post(f"/api/projects/{pid}/relearn").json() == {"started": True} and started == [("samples", str(pid))]
    style = client.get(f"/api/projects/{pid}").json()["style"]
    assert style["layout"] == "split" and style["signature"] is None  # still in use, but it will be learned again
    with locks.lock(server.cfg(), f"style_{pid}"):
        assert client.get(f"/api/projects/{pid}").json()["learning"] is True


def test_problems_are_told_in_plain_words(client):
    from server import _problem, db
    e = "'import-channel 1 --url https://www.youtube.com/@x' failed: FFmpegError: could not grab frame at 5.3s from E:\\Abdul Haseeb\\coding\\clipforge\\1 Samples\\Youtube_dk.mp4 | Traceback (most recent call last):\n  File"
    assert _problem(e) == "Bringing in your channel's videos stopped: Youtube_dk.mp4 has a damaged spot"
    bot = "sample failed: https://youtube.com/shorts/a - \x1b[0;31mERROR:\x1b[0m [youtube] a: Sign in to confirm you’re not a bot. This helps"
    assert _problem(bot).startswith("A style video couldn't be downloaded: YouTube is asking for a sign-in")
    assert _problem("job 7 failed: No space left on device") == "A search for clips stopped: the disk is full"
    assert _problem("“Khalid” was cut off before it was finished. It can go on") == "“Khalid” was cut off before it was finished. It can go on"
    assert _problem("sample failed: https://y/1 - ERROR: Unable to rename file: [WinError 32] The process cannot access the file because it is being used by another process: 'a.part' -> 'a'") == "A style video couldn't be downloaded: its file was in use or not complete"
    assert _problem("'connect a' failed: AccessDeniedError: (access_denied)") == "Connecting a channel stopped: Google didn't give access. Choose the account again and press Allow"
    sid = db().insert("samples", dict(project_id=1, url="z", status="failed", created=time.time()))
    for i in range(3):
        db().log("Downloader", bot.replace("shorts/a", f"shorts/{i}"), level="error")
    n = [x for x in client.get("/api/notifications").json()["errors"] if x["bot"] == "Downloader"]
    assert len(n) == 1 and n[0]["times"] == 3
    db().update("samples", sid, status="ready")  # it worked in the end: nothing to tell any more
    assert not [x for x in client.get("/api/notifications").json()["errors"] if x["bot"] == "Downloader"]


def test_notes_on_a_video_are_told_in_plain_words(client):
    from server import _note, db
    pid = client.post("/api/projects", json={"name": "Plain notes", "project_type": "clips", "channel_key": "main"}).json()["id"]
    vid = db().insert("clips", dict(project_id=pid, channel_key="main", title="a", status="scheduled", publish_at=time.time() + 9e5, created=time.time(),
                                    note='upload failed: The request cannot be completed because you have exceeded your <a href="/youtube">quota</a>.'))
    v = client.get(f"/api/videos/{vid}").json()
    assert v["upload_failed"] and v["note"] == "The upload didn't work: the daily limit of your Google project is used up. It goes on tomorrow"
    db().update("clips", vid, note=None)
    v = client.get(f"/api/videos/{vid}").json()
    assert not v["upload_failed"] and v["note"] is None
    assert _note("missed its slot (not uploaded in time) - re-planned") == "It missed its time, so it got a new one."
    assert "Press Connect again" in _note("upload failed: login for 'main' expired - reconnect it under Channels")
    assert _note("Sent with Upload now. It goes public at 5.") == "Sent with Upload now. It goes public at 5."
    sid = db().insert("samples", dict(project_id=pid, url="z", status="failed", created=time.time(), error="[WinError 32] The process cannot access the file"))
    assert next(s for s in client.get(f"/api/projects/{pid}/samples").json() if s["id"] == sid)["error"] == "its file was in use or not complete"


def test_only_the_interface_folder_is_handed_out(client):
    import server
    secret = server.ROOT / "requirements.txt"
    assert secret.exists()
    for u in ("/..%2f..%2frequirements.txt", "/%2e%2e/%2e%2e/requirements.txt", "/assets/..%2f..%2f..%2frequirements.txt", "/" + str(secret).replace("/", "%2f").replace("\\", "%5c")):
        assert "fastapi" not in client.get(u).text, u
    assert client.get("/icon.svg").text.startswith("<svg")


def test_websites_cannot_use_the_app():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app, client=("127.0.0.1", 5000), base_url="http://127.0.0.1:8765")
    assert c.get("/api/version").json()["app"] == "chaantra" and c.get("/api/version", headers={"host": "localhost:8765"}).status_code == 200
    assert c.get("/api/version", headers={"host": "evil.com:8765"}).status_code == 403  # a website's name that points to this computer
    for origin in ("https://evil.com", "null", "http://127.0.0.1:9999"):
        assert c.post("/api/app/quit", headers={"origin": origin}).status_code == 403
    assert c.post("/api/app/quit", headers={"origin": "http://127.0.0.1:8765"}).status_code == 400  # allowed, but there is no window here


def test_a_newer_version_is_noticed_and_can_be_started(client, monkeypatch):
    import server
    from clipforge import daemon, locks
    assert client.get("/api/version").json()["old"] is False and client.get("/api/version").json()["can_restart"] is False
    assert client.post("/api/app/restart").status_code == 400
    monkeypatch.setattr(server, "STARTED_WITH", server._changed() - 100)  # the files changed since it started
    done = []
    monkeypatch.setattr(server.app.state, "restart", lambda: done.append("restart"), raising=False)
    monkeypatch.setattr(server.app.state, "quit", lambda: done.append("quit"), raising=False)
    v = client.get("/api/version").json()
    assert v["old"] and v["can_restart"] and (v["screen"] or "assets/index-").startswith("assets/index-")
    d = server.db()
    pid = client.post("/api/projects", json={"name": "Busy upload", "project_type": "clips"}).json()["id"]
    vid = d.insert("clips", dict(project_id=pid, channel_key="x", title="a", status="scheduled", progress=.5, progress_note=daemon.UPLOADING, created=time.time()))
    with locks.lock(server.cfg(), f"upload_{vid}"):
        assert client.post("/api/app/restart").status_code == 409 and not done
    assert client.post("/api/app/restart").json()["ok"] and done == ["restart"]
    assert client.post("/api/app/quit").json()["ok"]
    time.sleep(.5)
    assert done == ["restart", "quit"]


def test_a_page_that_fails_is_written_down(client):
    from server import db
    assert client.post("/api/problem", json={"where": "/analytics", "error": "x is undefined", "stack": "at Analytics"}).json()["ok"]
    assert "x is undefined" in db().one("SELECT message FROM events ORDER BY id DESC LIMIT 1")["message"]
    assert "A page couldn't be shown (/analytics). The details are under Activity" in [e["text"] for e in client.get("/api/notifications").json()["errors"]]
