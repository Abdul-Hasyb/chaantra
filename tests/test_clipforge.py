"""End-to-end tests on synthetic media. Run:  python -m pytest -q"""
from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from clipforge import config, daemon, pipeline
from clipforge.bots import analyst, checker, editor, hunter, learner
from clipforge.db import DB
from clipforge.media import ffmpeg as ff
from clipforge.media.embed import Embedder
from tests.fixtures import LOUD, fake_transcript, make_reference, make_stream

TMP = Path(__file__).parent / "_tmp"


@pytest.fixture(scope="session")
def cfg():
    TMP.mkdir(exist_ok=True)
    c = config.load(TMP / "none.yaml")
    c["paths"]["workspace"] = str(TMP / "ws")
    c["paths"]["database"] = str(TMP / "ws" / "test.db")
    c["paths"]["projects"] = str(TMP / "ws" / "Projects")
    c["edit"]["preset"] = "veryfast"
    c["precision"] = "balanced"
    c["detect"]["top_k"] = 4
    return c


@pytest.fixture(scope="session")
def media():
    (TMP / "refs").mkdir(parents=True, exist_ok=True)
    s = make_stream(TMP / "stream.mp4")
    make_reference(TMP / "refs" / "r1.mp4", 24)
    make_reference(TMP / "refs" / "r2.mp4", 30)
    return s


@pytest.fixture(scope="session")
def profile(cfg, media):
    return analyst.build_profile(str(TMP / "refs"), str(TMP / "style"), cfg,
                                 transcriber=lambda p: fake_transcript(28))


def test_style_analyst(profile):
    assert profile["layout"] == "blur_fill"
    assert 23 <= profile["duration_median"] <= 31
    assert 0.45 <= profile["peak_position"] <= 0.75
    a, b = profile["content_band"]
    assert abs(a - 0.28) < 0.05 and abs(b - 0.72) < 0.05


def test_hunter_finds_the_loud_moments(cfg, media, profile):
    emb = Embedder(log=lambda m: None)
    clips = hunter.hunt(str(media), fake_transcript(), [], profile, cfg, embedder=emb,
                        ref_vectors=np.load(profile["vectors_path"]), log=lambda m: None)
    peaks = [c["peak"] for c in clips[:2]]
    for a, b in LOUD:
        assert any(a - 2 <= p <= b + 2 for p in peaks), (peaks, LOUD)
    for c in clips:
        assert cfg["detect"]["min_len"] * 0.9 <= c["end"] - c["start"] <= cfg["detect"]["max_len"] + 3


def test_chat_signal_shifts_back():
    msgs = [[100 + i * 0.05, "W"] for i in range(200)]
    sig = hunter.chat_signal(msgs, 300, delay=6)["chat"]
    assert 92 <= int(np.argmax(sig)) <= 106


def test_editor_and_checker(cfg, media, profile):
    clip = {"id": 99, "start": 50.0, "end": 72.0, "peak": 61.0, "source_url": "x"}
    proj = {"style": profile, "edit": {"captions": True, "punch_zoom": "on"}}
    path = editor.render(clip, str(media), fake_transcript(), proj, cfg, str(TMP / "out"), log=lambda m: None)
    rep = checker.check(path, clip, fake_transcript(), [], cfg)
    assert rep["passed"], rep
    dup = checker.check(path, clip, fake_transcript(), [dict(clip, id=1)], cfg)
    assert not dup["passed"]


@pytest.mark.parametrize("layout", ["center_crop", "split"])
def test_other_layouts(cfg, media, profile, layout):
    clip = {"id": f"l_{layout}", "start": 10.0, "end": 24.0, "peak": 15.0}
    proj = {"style": profile, "edit": {"layout": layout, "facecam_rect": [0.7, 0.05, 0.28, 0.3]}}
    path = editor.render(clip, str(media), [], proj, cfg, str(TMP / "out"), log=lambda m: None)
    info = ff.probe(path)
    assert (info["width"], info["height"]) == (1080, 1920)


def _fake_db(cfg, name):
    p = TMP / f"{name}.db"
    if p.exists():
        p.unlink()
    return DB(str(p))


def test_learner_finds_best_slot(cfg):
    db = _fake_db(cfg, "learn")
    lc = dict(cfg["learner"])
    pid = db.insert("projects", {"name": "s", "channel_key": "chA", "created": 0})
    rng = np.random.default_rng(1)
    best = "weekday 14-16h"
    for i, arm in enumerate(learner.all_arms(2) * 3):
        views = int(rng.lognormal(9 if arm == best else 6, 0.4))
        cid = db.insert("clips", {"project_id": pid, "channel_key": "chA", "video_id": f"v{i}",
                                  "slot_arm": arm, "moment_type": "chat" if i % 2 else "loudness",
                                  "status": "uploaded", "publish_at": 0})
        db.insert("stats", {"clip_id": cid, "video_id": f"v{i}", "hours": 24, "views": views,
                            "likes": views // 30, "comments": 0, "taken_at": 0})
    # Monday 10:00 local -> the horizon contains weekday 14-16h blocks
    now = datetime(2027, 1, 4, 10, 0, tzinfo=ZoneInfo(lc["timezone"])).timestamp()
    picks = Counter()
    for k in range(30):
        for ts, arm in learner.plan(db, "chA", 1, lc, now=now, rng=np.random.default_rng(k)):
            picks[arm] += 1
    assert picks.most_common(1)[0][0] == best, picks
    # other channels learn separately
    assert learner.summary(db, "chB", lc)["videos_scored"] == 0


def test_plan_respects_gap_and_daily_cap(cfg):
    db = _fake_db(cfg, "plan")
    lc = dict(cfg["learner"])
    slots = learner.plan(db, "chX", 20, lc, rng=np.random.default_rng(0))
    ts = sorted(t for t, _ in slots)
    assert all(b - a >= lc["min_gap_hours"] * 3600 - 1 for a, b in zip(ts, ts[1:]))
    tz = ZoneInfo(lc["timezone"])
    per_day = Counter(datetime.fromtimestamp(t, tz).date() for t in ts)
    assert max(per_day.values()) <= lc["max_per_day"]


def test_scheduler_plans_uploads_and_ticks_posted(cfg, media):
    db = _fake_db(cfg, "sched")
    c2 = dict(cfg, schedule={"upload_ahead_hours": 24 * 40})  # upload everything planned, for the test
    pid = db.insert("projects", {"name": "streamer", "channel_key": "main", "created": 0})
    for i in range(3):
        db.insert("clips", {"project_id": pid, "channel_key": "main", "status": "approved",
                            "path": str(media), "title": f"t{i}", "score": i, "start": 0, "end": 20})
    db.insert("clips", {"project_id": pid, "channel_key": "other", "status": "approved",
                        "path": str(media), "title": "nope", "score": 0})
    # 1) planning fills the calendar without needing YouTube
    assert daemon.plan_round(db, c2, log=lambda m: None) == 4
    planned = db.q("SELECT * FROM clips WHERE status='scheduled'")
    assert len(planned) == 4 and all(c["publish_at"] > time.time() for c in planned)
    uploads = []

    def fake_service(c, ch):
        if ch == "other":
            from clipforge.bots.publisher import NotConnected
            raise NotConnected("other is not connected")
        return object()

    def fake_upload(yt, path, title, desc, tags, ts, c, synthetic=False, log=print, visibility="public"):
        uploads.append((title, ts))
        return f"vid{len(uploads)}"

    # 2) upload: connected channel only, with the planned publish time
    daemon.upload_round(db, c2, log=lambda m: None, svc_factory=fake_service, uploader=fake_upload)
    assert len(uploads) == 3
    assert {r["status"] for r in db.q("SELECT status FROM clips WHERE channel_key='main'")} == {"uploaded"}
    # 3) after its time, YouTube says public -> posted ✅ (and one stays private -> flagged)
    db.x("UPDATE clips SET publish_at=? WHERE video_id IS NOT NULL", (time.time() - 30 * 3600,))
    fetch = lambda yt, ids: {i: {"views": 1000, "likes": 50, "comments": 2,
                                 "privacy": "private" if i == "vid3" else "public"} for i in ids}
    daemon.stats_round(db, c2, log=lambda m: None, svc_factory=fake_service, fetch=fetch)
    st = Counter(r["status"] for r in db.q("SELECT status FROM clips WHERE channel_key='main'"))
    assert st == {"posted": 2, "stuck_private": 1}
    assert db.one("SELECT COUNT(*) n FROM stats")["n"] == 3
    daemon.stats_round(db, c2, log=lambda m: None, svc_factory=fake_service, fetch=fetch)
    assert db.one("SELECT COUNT(*) n FROM stats")["n"] == 3  # no duplicate checkpoint
    # 4) a planned video whose time passed without upload is re-planned, not lost
    db.x("UPDATE clips SET publish_at=? WHERE channel_key='other'", (time.time() - 60,))
    daemon.plan_round(db, c2, log=lambda m: None)
    o = db.one("SELECT * FROM clips WHERE channel_key='other'")
    assert o["status"] == "scheduled" and o["publish_at"] > time.time()


def test_samples_and_project_folders(cfg, media):
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"Folders {time.time():.0f}", "kind": "clips",
                                 "channel_key": "x", "created": 0})
    p = db.project(pid)
    d = pipeline.project_dir(cfg, p)
    assert {x.name for x in d.iterdir()} >= {"1 Samples", "2 Sources", "3 Clips"}
    import shutil
    shutil.copy(TMP / "refs" / "r1.mp4", pipeline.folder(cfg, p, "samples") / "my sample.mp4")
    assert pipeline.register_local_samples(db, cfg, pid) == 1
    assert pipeline.register_local_samples(db, cfg, pid) == 0
    s = db.one("SELECT * FROM samples WHERE project_id=?", (pid,))
    assert s["status"] == "ready" and Path(s["thumb"]).exists()
    n = pipeline.add_sample_links(db, cfg, pid, "https://youtube.com/shorts/abc\n\"https://youtube.com/shorts/abc\"\nnot a link")
    assert n == 1


def test_db_migrates_old_database(tmp_path):
    import sqlite3
    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.execute("CREATE TABLE clips (id INTEGER PRIMARY KEY, title TEXT)")
    c.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT, channel_key TEXT)")
    c.commit(); c.close()
    db = DB(str(old))
    cols = {r["name"] for r in db.q("PRAGMA table_info(clips)")}
    assert {"thumb", "note", "script_json"} <= cols


def test_story_studio(cfg):
    from clipforge.bots import story as st
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"Geo {time.time()}", "kind": "story", "channel_key": "geo",
                                 "story_json": json.dumps({"language": "English"}), "created": 0})
    pdir = pipeline.project_dir(cfg, db.project(pid))
    ff.run(["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=5", "-c:v", "libx264",
            "-preset", "ultrafast", str(pipeline.folder(cfg, db.project(pid), "broll") / "ocean waves.mp4")])

    def llm(prompt, c):
        assert "original" in prompt.lower()
        return "```json\n" + json.dumps([{"title": f"Ocean fact {i}", "lines": [
            {"text": "The ocean hides mountains taller than Everest.", "visual": "ocean waves"},
            {"text": "Mauna Kea rises over ten kilometres from its base.", "visual": "volcano"}],
            "description": "d", "tags": ["ocean"]} for i in range(5)]) + "\n```"

    ids = pipeline.write_story_batch(db, cfg, pid, "ocean facts", 7, llm=llm)
    assert len(ids) == 5  # duplicates by title are dropped, never repeated

    def tts(text, voice, rate, mp3):
        w = text.split()
        ff.run(["-f", "lavfi", "-i", f"sine=frequency=500:duration={0.3*len(w)}", "-c:a", "libmp3lame", mp3])
        return [{"start": i * 0.3, "end": i * 0.3 + 0.25, "word": x} for i, x in enumerate(w)]

    pipeline.produce_story(db, cfg, ids[0], tts=tts)
    c = db.one("SELECT * FROM clips WHERE id=?", (ids[0],))
    assert c["status"] == "verified", c["verify_json"]


def test_parse_scripts_handles_messy_output():
    from clipforge.bots.story import parse_scripts
    txt = 'Sure! Here you go:\n[{"title":"A","lines":[{"text":"x","visual":"y"}]}] hope it helps'
    assert parse_scripts(txt)[0]["title"] == "A"
    assert parse_scripts('{"scripts":[{"title":"B","lines":[{"text":"x"}]}]}')[0]["title"] == "B"


def test_transcribe_chunks_and_gpu_fallback(media, monkeypatch, tmp_path):
    """Chunks get stream-time offsets; a GPU failure mid-job switches to CPU."""
    import sys, types
    from types import SimpleNamespace as NS
    from clipforge.media import transcribe as tr

    calls = []

    class FakeModel:
        def __init__(self, name, device, compute_type):
            self.device = device

        def transcribe(self, wav, **kw):
            calls.append(self.device)
            if self.device == "cuda":
                raise RuntimeError("cublas64_12.dll not found")
            w = NS(start=1.0, end=1.4, word="hello", probability=0.9)
            return iter([NS(start=1.0, end=1.4, text="hello", words=[w])]), NS(language="en")

    monkeypatch.setitem(sys.modules, "faster_whisper", types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setattr(tr, "_cuda_available", lambda: True)
    monkeypatch.setattr(tr, "CHUNK_SEC", 60)
    segs = tr.transcribe(str(media), str(tmp_path / "t.json"), "small", "auto", ["int8"], log=lambda m: None)
    assert [round(s["start"]) for s in segs] == [1, 61, 121]
    assert calls[0] == "cuda" and set(calls[1:]) == {"cpu"}
    assert (tmp_path / "t.json").exists()


def test_learner_learns_posts_per_day(cfg):
    """Days with 2 posts earned the most total views -> it should mostly plan 2 a day."""
    db = _fake_db(cfg, "perday")
    lc = dict(cfg["learner"])
    tz = ZoneInfo(lc["timezone"])
    pid = db.insert("projects", {"name": "s", "channel_key": "c", "created": 0})
    rng = np.random.default_rng(3)
    total_by_n = {1: 2000, 2: 9000, 3: 4000, 4: 3000}   # 3-4/day cannibalise each other
    day0 = datetime(2026, 11, 1, 9, 0, tzinfo=tz).timestamp()
    v = 0
    for d in range(40):
        n = d % 4 + 1
        for k in range(n):
            v += 1
            cid = db.insert("clips", {"project_id": pid, "channel_key": "c", "video_id": f"v{v}",
                                      "status": "uploaded", "slot_arm": "weekday 18-20h",
                                      "publish_at": day0 + d * 86400 + k * 4 * 3600})
            views = int(total_by_n[n] / n * rng.uniform(0.8, 1.2))
            db.insert("stats", {"clip_id": cid, "video_id": f"v{v}", "hours": 24, "views": views,
                                "likes": 0, "comments": 0, "taken_at": 0})
    post = learner.daily_posterior(db, "c", lc)
    assert max(post, key=lambda a: post[a]["mean"]) == "2", post
    caps = learner.daily_caps(db, "c", lc, 200, np.random.default_rng(0))
    assert Counter(caps).most_common(1)[0][0] == 2
    # planning 12 videos over 3 days follows the learned rhythm (mostly 2/day)
    now = datetime(2027, 1, 4, 0, 30, tzinfo=tz).timestamp()
    slots = learner.plan(db, "c", 12, lc, now=now, rng=np.random.default_rng(5))
    per_day = Counter(datetime.fromtimestamp(t, tz).date() for t, _ in slots)
    assert max(per_day.values()) <= lc["max_per_day"]


def test_align_finds_short_in_stream():
    from clipforge.media import align
    rng = np.random.default_rng(0)
    vocab = "the a we go push left right enemy bro no way chat look jump what is that run".split()
    src, t = [], 0.0
    for i in range(4000):
        w = vocab[rng.integers(len(vocab))] + str(rng.integers(30))
        src.append({"start": t, "end": t + 0.3, "word": w})
        t += 0.4
    words = align.flat_words([{"words": src}])
    # the Short = source words 2500..2560 with a couple of transcription differences
    short = [dict(w) for w in src[2500:2560]]
    short[10]["word"] = "garbled"
    short[30]["word"] = "different"
    short = [dict(w, start=w["start"] - src[2500]["start"], end=w["end"] - src[2500]["start"]) for w in short]
    a, b, conf = align.locate([{"words": short}], words)
    assert abs(a - src[2500]["start"]) < 0.01 and abs(b - src[2559]["end"]) < 0.01 and conf > 0.5
    unrelated = [{"start": i * 0.4, "end": i * 0.4 + 0.3, "word": f"zz{i}"} for i in range(40)]
    assert align.locate([{"words": unrelated}], words) is None


def test_hunter_respects_start_point(cfg, media, profile):
    clips = hunter.hunt(str(media), fake_transcript(), [], profile, cfg, log=lambda m: None, min_time=100)
    assert clips and all(c["start"] >= 100 for c in clips)
    assert any(125 <= c["peak"] <= 136 for c in clips)   # the second loud moment, after 100s


def test_import_channel_history(cfg, monkeypatch):
    from clipforge.bots import publisher
    db = DB(cfg["paths"]["database"])
    key = f"cliprush{time.time()}"
    pid = db.insert("projects", {"name": f"ClipRush {time.time()}", "kind": "clips",
                                 "channel_key": key, "created": 0})
    now = time.time()
    run = int(time.time() * 1000)
    vids = [{"id": f"yt{run}_{i}", "title": f"Speed moment {i}", "description": "", "published": now - (20 - i) * 86400,
             "duration": 30.0, "views": 1000 * (i + 1), "likes": 40, "comments": 3, "privacy": "public",
             "thumb_url": None} for i in range(12)]
    monkeypatch.setattr(publisher, "service", lambda c, ch: object())
    monkeypatch.setattr(publisher, "list_channel_videos", lambda yt, **k: vids)
    assert pipeline.import_channel(db, cfg, pid, log=lambda m: None) == 12
    assert pipeline.import_channel(db, cfg, pid, log=lambda m: None) == 0      # no duplicates
    rows = db.q("SELECT * FROM clips WHERE project_id=?", (pid,))
    assert all(r["status"] == "posted" and r["slot_arm"] for r in rows)
    assert db.one("SELECT COUNT(*) n FROM samples WHERE project_id=?", (pid,))["n"] == 12
    s = learner.summary(db, key, cfg["learner"])
    assert s["videos_scored"] == 12     # the Learner trains on the imported history right away


def test_learner_uses_old_snapshots():
    lc = {"reward_hours": 24, "likes_weight": 0.3}
    r_day = learner.clip_reward_raw([{"hours": 24, "views": 1000, "likes": 0}], lc)
    r_month = learner.clip_reward_raw([{"hours": 24 * 30, "views": 3000, "likes": 0}], lc)
    assert r_day is not None and r_month is not None and r_month < np.log1p(3000)


def test_full_job_continues_after_last_posted_short(cfg, media, monkeypatch):
    """Posted Short is found in the stream; new clips start after it and never overlap it."""
    import shutil
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"Continue {time.time()}", "kind": "clips",
                                 "channel_key": "cr", "created": 0})
    p = db.project(pid)
    stream_tr = fake_transcript()
    # a posted Short = the stream's first loud moment (~60s)
    short_src = [s for s in stream_tr if 55 <= s["start"] <= 70]
    t0 = short_src[0]["start"]
    short_tr = [dict(s, start=s["start"] - t0, end=s["end"] - t0,
                     words=[dict(w, start=w["start"] - t0, end=w["end"] - t0) for w in s["words"]])
                for s in short_src]
    sample = pipeline.folder(cfg, p, "samples") / "YoutubeShorts_abc123.mp4"
    shutil.copy(TMP / "refs" / "r1.mp4", sample)
    db.insert("samples", {"project_id": pid, "url": "https://www.youtube.com/shorts/abc123", "path": str(sample),
                          "status": "ready", "created": 0})
    db.insert("clips", {"project_id": pid, "channel_key": "cr", "video_id": "abc123", "status": "posted",
                        "title": "speed blame yoga", "publish_at": time.time() - 86400, "start": 0, "end": 30})

    def fake_transcriber(c, log):
        return lambda path, cache=None: short_tr if "abc123" in str(path) else (
            stream_tr if "stream" in str(path) else fake_transcript(28))
    monkeypatch.setattr(pipeline, "transcriber_for", fake_transcriber)
    jid = db.insert("jobs", {"project_id": pid, "url": str(media), "status": "queued", "created": 0,
                             "options_json": json.dumps({"start": "after_last"})})
    pipeline.run_clip_job(db, cfg, jid, log=lambda m: None)
    posted = db.one("SELECT * FROM clips WHERE video_id='abc123'")
    assert posted["source_url"] == str(media) and 50 <= posted["start"] <= 62, posted
    new = db.q("SELECT * FROM clips WHERE job_id=?", (jid,))
    assert new and all(c["start"] >= posted["end"] - 0.5 for c in new), [(c["start"], c["end"]) for c in new]
    assert any(125 <= c["peak"] <= 136 for c in new)
    assert posted["moment_type"] or db.one("SELECT moment_type FROM clips WHERE video_id='abc123'")["moment_type"]


def test_lock_blocks_double_runs(cfg):
    with pipeline.lock(cfg, "t1"):
        with pytest.raises(pipeline.Busy):
            with pipeline.lock(cfg, "t1"):
                pass
    with pipeline.lock(cfg, "t1"):   # released again
        pass


def test_style_skips_broken_and_audio_only_files(cfg, media, tmp_path):
    import shutil
    d = tmp_path / "s"
    d.mkdir()
    shutil.copy(TMP / "refs" / "r1.mp4", d / "Youtube_abc.mp4")
    ff.run(["-f", "lavfi", "-i", "sine=d=3", "-c:a", "libopus", str(d / "Youtube_abc.f251.webm")])
    ff.run(["-f", "lavfi", "-i", "sine=d=3", "-c:a", "aac", str(d / "audio_only.mp4")])
    (d / "broken.mp4").write_bytes(b"not a video")
    assert [f.name for f in analyst.reference_files(str(d))] == ["Youtube_abc.mp4", "audio_only.mp4", "broken.mp4"]
    prof = analyst.build_profile(str(d), str(tmp_path / "st"), cfg, log=lambda m: None)
    assert prof["n_refs"] == 1


def test_add_finished_videos_with_titles_file(cfg, media, tmp_path):
    import shutil
    db = DB(cfg["paths"]["database"])
    key = f"fin{time.time()}"
    pid = db.insert("projects", {"name": f"Finished {time.time()}", "kind": "clips", "channel_key": key, "created": 0})
    src = tmp_path / "shorts"
    src.mkdir()
    # a finished 1080x1920 Short
    ok = tmp_path / "ok.mp4"
    ff.run(["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=20", "-f", "lavfi",
            "-i", "sine=frequency=300:duration=20", "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-af", "volume=3", "-shortest", str(ok)])
    for name in ["h06b_speed_blamed_yago.mp4", "h03d_dr_bill.mp4", "h06c_gps_lady.mp4", "h07a_plane.mp4"]:
        shutil.copy(ok, src / name)
    (src / "titles_descriptions.txt").write_text(
        "=== h03d ===\nTITLE: Dr. Bill knocked himself out 💀 #shorts\nDESCRIPTION:\nDr Bill\n\n#gta6\n\n"
        "=== h06b ===\nTITLE: Speed blamed Yago for the crash 💀 #shorts\nDESCRIPTION:\nyago\n\n"
        "=== h06c ===\nTITLE: Speed told the GPS lady to shut up 😤 #shorts\nDESCRIPTION:\nline one\nline two\n\n"
        "=== h07a ===\nTITLE: Speed got a plane off the ground in GTA 6 ✈️ #shorts\nDESCRIPTION:\nplane\n",
        encoding="utf-8")
    db.insert("clips", {"project_id": pid, "channel_key": key, "video_id": "x1", "status": "posted",
                        "title": "Speed blamed Yago for the crash 💀 #shorts", "publish_at": 1})
    res = pipeline.add_finished_videos(db, cfg, pid, str(src), log=lambda m: None)
    assert res["skipped"] == ["Speed blamed Yago for the crash 💀 #shorts"]
    assert len(res["added"]) == 3, res
    rows = db.q("SELECT * FROM clips WHERE project_id=? AND video_id IS NULL ORDER BY score DESC", (pid,))
    assert [r["title"][:10] for r in rows] == ["Speed told", "Speed got ", "Dr. Bill k"]   # after the last posted first
    assert rows[0]["description"] == "line one\nline two"
    assert all(r["status"] == "verified" and Path(r["path"]).exists() for r in rows)
    again = pipeline.add_finished_videos(db, cfg, pid, str(src), log=lambda m: None)
    assert again["added"] == []


def test_add_finished_start_from(cfg, tmp_path):
    import shutil
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"SF {time.time()}", "kind": "clips", "channel_key": f"sf{time.time()}", "created": 0})
    src = tmp_path / "s"
    src.mkdir()
    ok = tmp_path / "ok.mp4"
    ff.run(["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30:duration=15", "-f", "lavfi",
            "-i", "sine=frequency=300:duration=15", "-c:v", "libx264", "-preset", "ultrafast",
            "-c:a", "aac", "-af", "volume=3", "-shortest", str(ok)])
    for n in ["h03d_a.mp4", "h06b_b.mp4", "h06c_c.mp4", "h12b_d.mp4"]:
        shutil.copy(ok, src / n)
    res = pipeline.add_finished_videos(db, cfg, pid, str(src), log=lambda m: None, start_from="h06c")
    assert res["added"] == ["C", "D"]


def test_project_timetable_overrides_learning(cfg):
    db = _fake_db(cfg, "tt")
    lc = cfg["learner"]
    tt = {"enabled": True, "slots": {"mon": ["06:00", "12:00"], "wed": ["18:30"]}}
    pid = db.insert("projects", {"name": "tt", "channel_key": "c", "created": 0,
                                 "timetable_json": json.dumps(tt)})
    for i in range(4):
        db.insert("clips", {"project_id": pid, "channel_key": "c", "status": "approved", "title": f"t{i}",
                            "score": 10 - i})
    daemon.plan_round(db, cfg, log=lambda m: None)
    tz = ZoneInfo(lc["timezone"])
    times = [datetime.fromtimestamp(r["publish_at"], tz) for r in
             db.q("SELECT publish_at FROM clips ORDER BY publish_at")]
    assert len(times) == 4
    assert all((t.strftime("%a"), t.strftime("%H:%M")) in {("Mon", "06:00"), ("Mon", "12:00"), ("Wed", "18:30")}
               for t in times)


class _FakeVoiceoverTool:
    """Stands in for the user's Voiceover Tool: /api/voices and /api/line -> WAV (a tone)."""

    def __init__(self):
        import http.server, threading, io, wave
        self.lines = []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype):
                self.send_response(code)
                self.send_header("content-type", ctype)
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/voices":
                    self._send(200, json.dumps({"groups": {"American male": ["am_michael"], "Urdu": ["ur_mms"]},
                                                "labels": {"am_michael": "Michael", "ur_mms": "Urdu: MMS baseline"},
                                                "emotions": {"dramatic": "Dramatic"}, "default": "am_michael"}).encode(),
                               "application/json")
                else:
                    self._send(200, b'{"state": "ready"}', "application/json")

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                outer.lines.append(body)
                secs = 0.3 * len(body["text"].split()) / body["speed"]
                t = np.arange(int(24000 * secs)) / 24000
                buf = io.BytesIO()
                with wave.open(buf, "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                    w.writeframes((0.3 * np.sin(2 * np.pi * 300 * t) * 32767).astype(np.int16).tobytes())
                self._send(200, buf.getvalue(), "audio/wav")

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


def test_long_form_own_script_with_voiceover_tool(cfg):
    """Your own script -> your Voiceover Tool (with emotion) -> a 1920x1080 long-form video."""
    from clipforge.bots import voiceover
    tool = _FakeVoiceoverTool()
    c = dict(cfg, voiceover=dict(cfg["voiceover"], url=tool.url))
    db = DB(c["paths"]["database"])
    story = {"language": "English", "format": "horizontal", "tts": "voiceover", "voice": "am_michael",
             "emotion": "dramatic", "speed": 1.1, "minutes": 1}
    pid = db.insert("projects", {"name": f"Long {time.time()}", "kind": "story", "project_type": "long",
                                 "channel_key": "long", "story_json": json.dumps(story), "created": 0})
    assert voiceover.voices(c)["running"] and voiceover.voices(c)["groups"]["Urdu"] == ["ur_mms"]
    text = ("The Indus once flowed somewhere else.\n\nUnder the Thar desert, scientists found its old bed. "
            "It was buried for thousands of years, and nobody knew it was there.\n"
            "Then the satellites looked down. | satellite earth view")
    cid = pipeline.add_own_script(db, c, pid, "The lost river", text,
                                  llm=lambda p, cc: '{"1": "river aerial", "2": "desert dunes"}')
    row = db.one("SELECT * FROM clips WHERE id=?", (cid,))
    script = json.loads(row["script_json"])
    assert row["status"] == "script_ok" and len(script["lines"]) == 3
    assert script["lines"][0]["visual"] == "river aerial" and script["lines"][-1]["visual"] == "satellite earth view"

    pipeline.produce_story(db, c, cid)
    row = db.one("SELECT * FROM clips WHERE id=?", (cid,))
    assert row["status"] == "verified", row["verify_json"]
    info = ff.probe(row["path"])
    assert (info["width"], info["height"]) == (1920, 1080)
    assert len(tool.lines) == 3 and all(l["emotion"] == "dramatic" and l["voice"] == "am_michael"
                                        and abs(l["speed"] - 1.1) < 1e-6 for l in tool.lines)


def test_voiceover_tool_offline_and_word_timings(cfg):
    from clipforge.bots import voiceover
    c = dict(cfg, voiceover=dict(cfg["voiceover"], url="http://127.0.0.1:9", dir=str(cfg["paths"]["workspace"])))
    v = voiceover.voices(c)
    assert not v["running"] and "am_michael" in v["groups"]["American male"]
    with pytest.raises(RuntimeError, match="not found"):
        voiceover.ensure_running(c)
    w = voiceover.estimate_words("Hello there, world.", 2.0)
    assert [x["word"] for x in w] == ["Hello", "there,", "world."]
    assert all(a["end"] <= b["start"] for a, b in zip(w, w[1:])) and w[-1]["end"] <= 2.0
    assert voiceover.rate_to_speed("+10%") == pytest.approx(1.1)


def test_upload_at_post_time_and_uploader_comparison(cfg):
    """'Upload at post time' waits for the slot and posts public; learning compares you vs Chaantra."""
    from clipforge.bots import learner
    db = DB(cfg["paths"]["database"])
    ch = f"live{time.time_ns()}"
    pid = db.insert("projects", {"name": f"Live {ch}", "kind": "clips", "channel_key": ch,
                                 "upload_mode": "live", "created": 0})
    now = time.time()
    soon = db.insert("clips", {"project_id": pid, "channel_key": ch, "status": "scheduled", "title": "soon",
                               "path": "x.mp4", "publish_at": now + 30, "created": now})
    later = db.insert("clips", {"project_id": pid, "channel_key": ch, "status": "scheduled", "title": "later",
                                "path": "x.mp4", "publish_at": now + 3 * 3600, "created": now})
    got = []
    db.x("UPDATE clips SET status='rejected' WHERE status IN ('scheduled','approved') AND project_id<>?", (pid,))
    cfg = dict(cfg, youtube=dict(cfg["youtube"], uploads_per_day=10 ** 6))  # other tests' uploads count today too

    def fake_upload(yt, path, title, desc, tags, ts, c, synthetic=False, log=print, visibility="public"):
        if title in ("soon", "later") and path == "x.mp4" and synthetic is False:
            got.append((title, ts))
        return f"v{time.time_ns()}{ch}"
    daemon.upload_round(db, cfg, log=lambda m: None, svc_factory=lambda c, k: object(), uploader=fake_upload)
    assert got == [("soon", None)]  # only the due one, and with no publishAt = public right away
    assert db.one("SELECT status FROM clips WHERE id=?", (soon,))["status"] == "posted"
    assert db.one("SELECT status FROM clips WHERE id=?", (later,))["status"] == "scheduled"
    assert (later, now + 3 * 3600) not in daemon.pressing(db, cfg, now + 900)  # it can wait

    for i, (note, views) in enumerate([("imported from the channel", 1000), ("imported from the channel", 3000),
                                       (None, 500), (None, None)]):
        c = db.insert("clips", {"project_id": pid, "channel_key": ch, "status": "posted", "video_id": f"x{i}{ch}",
                                "note": note, "publish_at": now - 86400, "created": now})
        if views is not None:
            db.insert("stats", {"clip_id": c, "video_id": f"x{i}{ch}", "taken_at": now, "hours": cfg["learner"]["reward_hours"],
                                "views": views, "likes": 0, "comments": 0})
    w = {x["who"]: x for x in learner.by_uploader(db, ch, cfg["learner"])}
    assert w["you"]["videos"] == 2 and w["you"]["median_views"] == pytest.approx(2000)
    assert w["chaantra"]["videos"] == 1 and w["chaantra"]["waiting"] >= 2


def test_align_script_to_what_was_heard():
    from clipforge.bots import story as st
    lines = [{"text": "The Indus once flowed somewhere else."}, {"text": "Nobody knew, until satellites looked."}]
    # the recogniser mishears two words and misses one
    heard = [{"start": 0.5 + 0.4 * i, "end": 0.8 + 0.4 * i, "word": w} for i, w in enumerate(
        "the in this once flowed somewhere else nobody knew until satellite looked".split())]
    words = st.align_script(lines, heard, 6.0)
    assert [w["word"] for w in words] == "The Indus once flowed somewhere else. Nobody knew, until satellites looked.".split()
    assert all(a["start"] <= b["start"] for a, b in zip(words, words[1:]))
    assert words[6]["line"] == 1 and words[6]["start"] == pytest.approx(heard[7]["start"])
    assert st.align_script(lines, [{"start": 0, "end": 1, "word": "unrelated"}], 6.0) is None


def test_long_form_from_your_own_voiceover_file(cfg, monkeypatch, tmp_path):
    """Your AI voiceover file + script -> scenes timed to the recording, rendered in parts and joined."""
    from clipforge.bots import story as st
    monkeypatch.setattr(st, "PART_SHOTS", 3)
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"VO {time.time_ns()}", "kind": "story", "project_type": "long",
                                 "channel_key": "vo", "created": 0,
                                 "story_json": json.dumps({"format": "horizontal", "language": "English"})})
    sentences = ["The Indus once flowed somewhere else.", "Under the desert, scientists found its old bed.",
                 "It was buried for thousands of years.", "Then the satellites looked down.",
                 "And the map changed forever.", "Nobody saw it coming."]
    vo = tmp_path / "my voiceover.mp3"
    ff.run(["-f", "lavfi", "-i", "sine=frequency=220:duration=40", "-ar", "44100", str(vo)])
    heard, t = [], 1.0
    for snt in sentences:
        for w in snt.split():
            heard.append({"start": t, "end": t + 0.4, "word": w.lower().strip(".,")})
            t += 0.5
        t += 2.5  # pauses so scenes are several seconds
    monkeypatch.setattr(pipeline, "transcriber_for", lambda c, log: (lambda path, cache=None: [{"start": 0, "end": 40, "text": "", "words": heard}]))
    cid = pipeline.add_own_script(db, cfg, pid, "", "\n".join(sentences), voiceover=str(vo),
                                  llm=lambda p, c: "{}")
    row = db.one("SELECT * FROM clips WHERE id=?", (cid,))
    script = json.loads(row["script_json"])
    assert row["title"] == "my voiceover" and Path(script["voiceover"]).exists() and len(script["lines"]) == 6
    pipeline.produce_story(db, cfg, cid)
    row = db.one("SELECT * FROM clips WHERE id=?", (cid,))
    assert row["status"] == "verified", row["verify_json"]
    info = ff.probe(row["path"])
    assert (info["width"], info["height"]) == (1920, 1080) and abs(info["duration"] - 40) < 0.5
    assert not list(Path(row["path"]).parent.glob(".*_parts"))  # parts cleaned up

    # voiceover only, no script: scenes and captions come from what was heard
    cid2 = pipeline.add_own_script(db, cfg, pid, "Heard only", "", voiceover=str(vo), llm=lambda p, c: "{}")
    pipeline.produce_story(db, cfg, cid2)
    row2 = db.one("SELECT * FROM clips WHERE id=?", (cid2,))
    assert row2["status"] == "verified", row2["verify_json"]
    assert len(json.loads(row2["script_json"])["lines"]) == 6


def test_stickman_video_from_your_characters_and_voiceover(cfg, monkeypatch, tmp_path):
    """Stickman project: your main character's reaction pictures, a drawn side character, your
    background, directions in the script, your voiceover -> a drawn 16:9 video with captions."""
    from PIL import Image
    from clipforge.bots import stickman as sm
    from clipforge.bots import story as st
    monkeypatch.setattr(st, "PART_SHOTS", 4)
    db = DB(cfg["paths"]["database"])
    pid = db.insert("projects", {"name": f"Stick {time.time_ns()}", "kind": "story", "project_type": "long",
                                 "channel_key": "", "created": 0,
                                 "story_json": json.dumps({"format": "horizontal", "language": "English",
                                                           "genre": "stickman"})})
    pdir = pipeline.project_dir(cfg, db.project(pid))
    f = sm.folders(pdir)
    for pose, name in (("talking", "Talking.png"), ("idle", "talking_2.png"), ("shocked", "surprised.png")):
        sm.draw_character(sm.MAIN_LOOK, pose, 400).save(f["main"] / name)
    sm.draw_character(sm.look_for("Umar"), "idle", 380).save(f["others"] / "Umar.png")
    Image.new("RGB", (640, 360), (230, 200, 150)).save(f["backgrounds"] / "battle field.jpg")
    cast = sm.load_cast(pdir)
    assert sorted(cast["main"]) == ["shocked", "talking"] and len(cast["main"]["talking"]) == 2
    assert sm.pick_reaction("scared", sorted(cast["main"])) == "shocked"
    assert sm.pick_reaction("praying", sorted(cast["main"])) == "talking"

    sentences = ["Imagine a man so feared that armies trembled.",
                 "His name was Khalid ibn al-Walid. | shocked; with Khalid, Umar; at battlefield; label Uhud, 625 CE",
                 "Before becoming a Muslim, Khalid actually fought against the Muslims!",
                 "Then everything changed. | at night, one flag"]
    vo = tmp_path / "vo.mp3"
    ff.run(["-f", "lavfi", "-i", "sine=frequency=200:duration=24", "-ar", "44100", str(vo)])
    heard, t = [], 0.5
    for snt in sentences:
        for w in snt.split("|")[0].split():
            heard.append({"start": t, "end": t + 0.35, "word": w.lower().strip(".,!")})
            t += 0.45
        t += 2.0
    monkeypatch.setattr(pipeline, "transcriber_for", lambda c, log: (lambda path, cache=None: [{"start": 0, "end": 24, "text": "", "words": heard}]))
    cid = pipeline.add_own_script(db, cfg, pid, "Khalid", "\n".join(sentences), voiceover=str(vo),
                                  llm=lambda p, c: "not json")
    script = json.loads(db.one("SELECT script_json FROM clips WHERE id=?", (cid,))["script_json"])
    assert [l["visual"] for l in script["lines"]] == ["", "shocked; with Khalid, Umar; at battlefield; label Uhud, 625 CE", "", "at night, one flag"]  # only what you wrote yourself

    pipeline.produce_story(db, cfg, cid)
    row = db.one("SELECT * FROM clips WHERE id=?", (cid,))
    assert row["status"] == "verified", row["verify_json"]
    info = ff.probe(row["path"])
    assert (info["width"], info["height"]) == (1920, 1080) and abs(info["duration"] - 24) < 0.5
    work = pipeline.folder(cfg, db.project(pid), "work") / f"story_{cid}" / "scenes"
    assert list(work.glob("*.mp4")) and not list(work.glob("*.part.mp4"))  # kept, so one scene can be changed later
    script = json.loads(row["script_json"])
    assert len(script["scenes"]) >= 4 and script["scenes"][-1]["end"] == pytest.approx(24, abs=.2)
    last = [x for x in script["scenes"] if x.get("wish")]
    assert last and all(x["wish"] == "at night, one flag" for x in last) and last[0]["place"] == "night"  # your note was followed; the old automatic one wasn't taken for a note
    # every moment shows a drawing on the dull-white paper (never glaring white), and the pace is quick
    for t in (0.5, 9.5, 18.0):
        frame = ff.grab_frame(row["path"], t, width=320)
        assert frame.std() > 8 and frame[5, 5].mean() < 245
    assert any("a new one every" in e["message"] for e in db.q("SELECT message FROM events ORDER BY id DESC LIMIT 40"))

    # nothing is uploaded without a channel, and the script can be deleted when not needed
    assert row["channel_key"] == ""


def test_acting_engine_scenes_pictures_and_ai_plan(tmp_path):
    """The drawn-story engine: lines become scenes, quick picture cut-aways at the words that have a
    picture, the narrator only for the hook and asides; an AI plan (when there is one) is followed."""
    import json as _json
    from pathlib import Path as P
    from clipforge.bots import acting as ac, stickman as sm
    fonts = str(P(__file__).resolve().parents[1] / "assets" / "fonts")
    pdir = tmp_path / "proj"
    f = sm.folders(pdir)
    for pose, name in (("talking", "talk.png"), ("idle", "idle.png"), ("shocked", "shocked.png"),
                       ("thinking", "think.png"), ("pointing", "point.png")):
        sm.draw_character(sm.MAIN_LOOK, pose, 300).save(f["main"] / name)
    cast = sm.load_cast(pdir)
    kit = ac.Kit(640, 360, cast, tmp_path / "cache", fonts, lines=["Khalid fought.", "Khalid won."])
    assert kit.subject == "Khalid" and kit.clips.names and kit.clips.match("battle") == "crossed-swords"
    assert kit.clips.match("strategist") == "light-bulb" and kit.clips.match("the") == ""
    assert not ac.NO_MATCH.search(kit.clips.match("army"))
    words = [{"start": 0.1 + 0.5 * k, "end": 0.5 + 0.5 * k, "word": w} for k, w in
             enumerate("He was a brilliant strategist known for intelligence and courage on the battlefield".split())]
    shots = ac.shots_for_line(kit, " ".join(w["word"] for w in words), 7.0, 20, 40, 5, words=words)
    assert abs(sum(s.dur for s in shots) - 7.0) < 1e-6 and len(shots) >= 3  # a new picture every couple of seconds
    assert any(getattr(s, "clip", False) for s in shots)
    # narrator only for the hook / asides
    assert ac.is_narrator("Imagine going into battle.", 0, 40) and not ac.is_narrator("The army marched north.", 9, 40)
    # each shot draws real frames
    fr = shots[0].frame(0.5)
    assert fr.shape == (360, 640, 3) and fr.std() > 5
    # a quote becomes a card
    card = ac.shots_for_line(kit, 'He said "I have tried to die in battle many times" - Sahih al-Bukhari 4262', 4.0,
                             10, 40, 3, words=[])
    assert len(card) == 1 and card[0].keep
    # the AI director's plan is followed: its scene, big words and pictures at their words
    llm = lambda prompt, cfg: _json.dumps([{"scene": "faceoff", "titles": ["two armies"],  # noqa: E731
                                            "pictures": [{"word": "courage", "picture": "flexed-biceps"},
                                                         {"word": "x", "picture": "not-a-picture"}]}])
    plans = ac.plan_with_ai(["line one"], llm, {}, kit.clips, "Khalid")
    assert plans[0]["scene"] == "faceoff" and plans[0]["titles"] == ["TWO ARMIES"]
    assert plans[0]["pictures"] == [("courage", "flexed-biceps")]
    hits = ac.hits_from_plan(plans[0], words)
    assert hits and hits[0][1] == "flexed-biceps" and abs(hits[0][0] - words[9]["start"]) < 1e-6
    # sound effects line up with the shots
    ev = ac.sfx_events(shots, 10.0)
    assert ev and all(10.0 <= t < 17.0 for t, _, _ in ev)
    from clipforge.bots import sfx
    wav = sfx.track(ev, 18.0, str(tmp_path / "fx.wav"))
    assert P(wav).stat().st_size > 18 * 48000 * 2 * 0.9


def test_stickman_directions_and_names():
    from clipforge.bots import stickman as sm
    sc = sm.parse_direction("Angry; with Abu Sufyan and Hind; Hind speaks; in Makkah; label Makkah, 610 CE")
    assert sc == {"reaction": "angry", "others": ["Abu Sufyan", "Hind"], "place": "Makkah",
                  "label": "Makkah, 610 CE", "speaker": "Hind", "card": "", "ref": ""}
    assert sm.format_direction(sc) == "angry; with Abu Sufyan, Hind; Hind speaks; at Makkah; label Makkah, 610 CE"
    assert not sm.is_direction("questioning reputation imagine") and sm.is_direction("thinking")
    assert sm.names_in("The Prophet Muhammad sent Khalid ibn al-Walid to meet Umar.") == ["Khalid", "Umar"]
    assert sm.reaction_of("Talking_2") == "talking" and sm.reaction_of("surprised") == "shocked"
    a, b = sm.look_for("Khalid"), sm.look_for("khalid ")
    assert a == b  # the same look every time


def test_stickman_plans_places_props_and_maps_by_itself(tmp_path):
    """The app plans each scene from the words alone: where it happens, a doodled picture of what
    is said, a battle map when the line is about a manoeuvre, and quotes on cards."""
    from PIL import Image
    from clipforge.bots import stickman as sm, scenery
    assert sm.names_in("Khalid's army turned. Then Abu Ubaydah and Abu came.") == ["Abu Ubaydah"]
    assert "Talib" not in sm.names_in("the commanders were Zayd ibn Harithah, Ja'far ibn Abi Talib and Abdullah")
    assert sm.never_shown("Ja'far") and sm.never_shown("Zayd") and not sm.never_shown("Khalid")
    have = ["talking", "shocked", "thinking", "pointing"]
    sc = sm.rule_scene("The Battle of Uhud took place in the third year after the Hijrah.", have, "Makkah")
    assert sc["place"] == "Battle of Uhud" and sc["label"] == "Battle of Uhud, 3 AH"
    sc = sm.rule_scene("The Quraysh army had come seeking revenge after its defeat at the Battle of Badr.", have,
                       "Battle of Uhud")
    assert sc["place"] == "Battle of Uhud" and not sc["label"]  # only looking back at Badr
    sc = sm.rule_scene("He led the cavalry around the hill and struck from behind.", have, "Battle of Uhud")
    assert sc["map"]
    assert sm.rule_scene("He said that nine swords had broken in his hand.", have, "x")["prop"] == "broken_sword"
    assert sm.rule_scene("He said that nine swords had broken in his hand.", have, "x")["number"] == "9"
    sc = sm.rule_scene("Well, get comfortable.", have, "Battle of Uhud")
    assert sc["place"] == "parchment" and sc["aside"]
    sc = sm.rule_scene('He said "I have tried to die in battle many times" - Sahih al-Bukhari 4262', have, "x")
    assert sc["card"].startswith("I have tried") and sc["ref"] == "Sahih al-Bukhari 4262"
    assert sm.parse_direction("talking; prop crown 3; map")["prop"] == "crown"
    assert sm.format_direction(sm.parse_direction("talking; prop crown 3; map")) == "talking; prop crown 3; map"
    # backgrounds are doodles on dull white paper - never glaring white
    for kind in ("desert", "battlefield", "parchment"):
        png, k = scenery.picture(kind, "", 480, 270, tmp_path, kind=kind)
        im = Image.open(png).convert("L")
        mean = sum(im.getdata()) / (im.width * im.height)
        assert k == kind and im.width > 480 and 190 < mean < 242
    m, a = scenery.battle_map(480, 270, tmp_path)
    assert len(scenery.arrow_steps(480, 270, tmp_path)) == scenery.ARROW_STEPS
    assert Image.open(scenery.prop_picture("sword", 64, tmp_path)).size == (64, 64)


def test_stickman_pack_with_body_parts_walk_frames_and_side_people(tmp_path):
    """A drawn pack like yours: full poses on one canvas, loose body parts, walk frames."""
    from PIL import Image, ImageDraw
    from clipforge.bots import stickman as sm
    assert sm.picture_reaction("stickman_04_shocked") == "shocked"
    assert sm.picture_reaction("stickman_01_neutral") == "idle"
    assert sm.picture_reaction("stickman_05_head_pop") == "talking"
    assert sm.picture_reaction("front_arms_think") == "part" and sm.picture_reaction("side_leg_far") == "part"
    assert sm.picture_reaction("walk_right_07") == "walking" and sm.picture_reaction("stickman_09_side_left") == ""
    f = sm.folders(tmp_path)

    def pose(name, top, colour=(150, 170, 190)):
        im = Image.new("RGBA", (300, 400), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([110, top, 190, top + 80], fill="white", outline="black", width=4)
        d.rectangle([115, 120, 185, 300], fill=colour, outline="black", width=4)
        d.line([150, 300, 150, 380], fill="black", width=6)
        im.save(f["main"] / name)
    pose("stickman_01_neutral.png", 40)
    pose("stickman_05_head_pop.png", 20)   # head higher: same scale kept
    pose("front_arm_L_down.png", 40)
    for i in range(1, 5):
        pose(f"walk_right_{i:02d}.png", 40)
        pose(f"walk_left_{i:02d}.png", 40)
    cast = sm.load_cast(tmp_path)
    assert sorted(cast["main"]) == ["idle", "talking", "walking"]
    assert all("right" in p for p in cast["main"]["walking"])  # faces the side characters
    srcs, step, shown = sm.frames_for(cast, "main", "talking", True)
    assert shown == "talking" and len(srcs) == 2 and step > 0.1  # head pop <-> neutral
    srcs, step, shown = sm.frames_for(cast, "main", "walking", False)
    assert shown == "walking" and len(srcs) == 4 and step < 0.05
    cache = tmp_path / "cache"
    a = Image.open(sm.picture_for(cast, "main", "idle", 300, cache))
    b = Image.open(sm.picture_for(cast, "main", "talking", 300, cache))
    assert a.size == b.size  # one canvas: poses don't jump in size
    k = Image.open(sm.picture_for(cast, "Khalid", "idle", 300, cache))
    coat_main, coat_k = a.getpixel((a.width // 2, a.height // 2)), k.getpixel((k.width // 2, k.height // 2))
    assert coat_main[:3] != coat_k[:3]  # side person: your stickman in other colours
    assert not sm.is_direction("front arm l down; with Khalid") and sm.is_direction("walking; at desert")


def test_upload_progress_is_kept_with_the_video_and_cleared_after(cfg):
    """The bar on the Uploads page is the uploader's own percentage, and never stays behind."""
    db = DB(cfg["paths"]["database"])
    ch = f"bar{time.time_ns()}"
    now = time.time()
    pid = db.insert("projects", {"name": f"Bar {ch}", "kind": "clips", "channel_key": ch, "created": 0})
    db.x("UPDATE clips SET status='rejected' WHERE status IN ('scheduled','approved') AND project_id<>?", (pid,))
    row = dict(project_id=pid, channel_key=ch, status="scheduled", path="x.mp4", publish_at=now + 3600, created=now)
    good, bad = db.insert("clips", dict(row, title="good")), db.insert("clips", dict(row, title="bad", publish_at=now + 7200, progress=.4, progress_note="Uploading to YouTube"))
    seen = []

    def up(yt, path, title, desc, tags, ts, c, synthetic=False, log=print, visibility="public"):
        seen.append((title, db.one("SELECT progress FROM clips WHERE id=?", (good if title == "good" else bad,))["progress"]))
        log("uploading 37%")
        now_at = db.one("SELECT progress, progress_note FROM clips WHERE id=?", (good if title == "good" else bad,))
        assert now_at["progress"] == .37 and now_at["progress_note"] == "Uploading to YouTube"
        if title == "bad":
            raise RuntimeError("connection lost")
        return f"y{time.time_ns()}"
    daemon.upload_round(db, dict(cfg, youtube=dict(cfg["youtube"], uploads_per_day=10 ** 6)), log=lambda m: None, svc_factory=lambda c, k: object(), uploader=up)
    assert seen == [("good", 0.0), ("bad", 0.0)]  # a number left from an upload that was cut off is gone
    a, b = (db.one("SELECT * FROM clips WHERE id=?", (i,)) for i in (good, bad))
    assert a["status"] == "uploaded" and a["progress"] is None and a["progress_note"] is None
    assert b["status"] == "scheduled" and b["progress"] is None and "connection lost" in b["note"]
