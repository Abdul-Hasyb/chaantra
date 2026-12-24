"""Uploading, locks and work that was cut off: the things that must not go wrong behind your back."""
from __future__ import annotations

import copy
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from clipforge import config, daemon, locks, pipeline
from clipforge.db import DB

ROOT = Path(__file__).resolve().parent.parent
SAID: list[str] = []


@pytest.fixture
def cfg(tmp_path):
    c = copy.deepcopy(config.load(tmp_path / "none.yaml"))
    c["paths"].update(workspace=str(tmp_path), database=str(tmp_path / "x.db"), projects=str(tmp_path / "P"))
    c["youtube"]["uploads_per_day"] = 50
    return c


@pytest.fixture
def db(cfg):
    return DB(cfg["paths"]["database"])


def project(db, name="Ahead", mode="ahead", **x):
    return db.insert("projects", dict(dict(name=name, kind="clips", channel_key=name.lower(), upload_mode=mode, created=time.time()), **x))


def clip(db, pid, title, at=None, **x):
    p = db.project(pid)
    return db.insert("clips", dict(dict(project_id=pid, channel_key=p["channel_key"], status="scheduled", title=title, path="x.mp4", publish_at=at, start=0, end=20, score=1, created=time.time()), **x))


def upload(db, cfg, sent, only=None, slow=0.0, between=None):
    def up(yt, path, title, desc, tags, ts, c, synthetic=False, log=print, visibility="public"):
        log("uploading 10%")
        time.sleep(slow)
        sent.append((title, ts))
        if between:
            between(title)
        return f"id_{title}_{len(sent)}"
    daemon.upload_round(db, cfg, log=SAID.append, svc_factory=lambda c, k: object(), uploader=up, only=only)


def at(db, cid):
    return db.one("SELECT * FROM clips WHERE id=?", (cid,))


def another_program(code="import time; time.sleep(60)"):
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT)


# ---------------------------------------------------------------- times that are kept
def test_upload_now_goes_public_when_the_app_said(cfg, db):
    """It used to count as "missed" one second later and got another time, hours away."""
    a = clip(db, project(db), "now", time.time() + 15 * 60)
    was = at(db, a)["publish_at"]
    time.sleep(0.05)
    daemon.plan_round(db, cfg, log=SAID.append)
    assert at(db, a)["publish_at"] == was and at(db, a)["status"] == "scheduled"
    sent = []
    upload(db, cfg, sent)
    assert sent == [("now", was)] and at(db, a)["status"] == "uploaded"


def test_upload_at_post_time_really_goes_out(cfg, db):
    p = project(db, "Live", "live")
    now = time.time()
    due, waking, later, missed = clip(db, p, "due", now + 40), clip(db, p, "waking", now - 600), clip(db, p, "later", now + 1200), clip(db, p, "missed", now - 3 * 3600)
    daemon.plan_round(db, cfg, log=SAID.append)
    assert at(db, due)["publish_at"] == now + 40 and at(db, waking)["publish_at"] == now - 600  # going out now
    assert at(db, missed)["publish_at"] > now  # the PC was off for hours: a new time
    sent = []
    upload(db, cfg, sent)
    assert sorted(sent) == [("due", None), ("waking", None)]  # no time given to YouTube: public at once
    assert at(db, due)["status"] == "posted" and at(db, later)["status"] == "scheduled"


def test_a_missed_time_gets_a_new_one_with_room_to_change_your_mind(cfg, db):
    a = clip(db, project(db), "off", time.time() - 7200)
    daemon.plan_round(db, cfg, log=SAID.append)
    assert at(db, a)["status"] == "scheduled" and at(db, a)["publish_at"] >= time.time() + 1700


def test_a_video_moved_to_soon_is_not_left_waiting(cfg, db):
    """The scheduler looks up while it rests: a time you just set comes before its next round."""
    p, live = project(db), project(db, "Live", "live")
    failed_before = clip(db, p, "tried", time.time() + 300)  # the round before couldn't send it: no hurry now
    far, l = clip(db, p, "far", time.time() + 86400), clip(db, live, "live", time.time() + 7200)
    naps = []

    def nap(s):
        naps.append(s)
        if len(naps) == 3:
            db.update("clips", far, publish_at=time.time() + 11 * 60)
        assert len(naps) < 5, "it should have looked up"
    daemon.rest(db, cfg, log=SAID.append, nap=nap)
    assert len(naps) == 3 and max(naps) <= 20
    naps.clear()

    def nap2(s):
        naps.append(s)
        if len(naps) == 2:
            db.update("clips", l, publish_at=time.time() + 30)
        assert len(naps) < 4
    daemon.rest(db, cfg, log=SAID.append, nap=nap2)
    assert len(naps) == 2 and at(db, failed_before)["status"] == "scheduled"


def test_settings_changed_in_the_app_count_for_the_next_round(cfg, db, monkeypatch):
    seen = []
    monkeypatch.setattr(daemon, "upload_round", lambda d, c, log=print: seen.append(c["learner"]["max_per_day"]))
    changed = copy.deepcopy(cfg)
    changed["learner"]["max_per_day"] = 9
    daemon.loop(db, cfg, once=True, log=SAID.append, fresh=lambda: changed)
    daemon.loop(db, cfg, once=True, log=SAID.append, fresh=lambda: 1 / 0)  # unreadable: goes on with what it has
    assert seen == [9, cfg["learner"]["max_per_day"]]


# ---------------------------------------------------------------- nothing goes up twice, or against your will
def test_two_uploaders_never_send_the_same_video(cfg, db):
    p = project(db)
    ids = [clip(db, p, f"v{i}", time.time() + 3600 + i) for i in range(4)]
    sent: list = []
    ts = [threading.Thread(target=upload, args=(db, cfg, sent), kwargs=dict(slow=0.3)) for _ in range(3)] + [threading.Thread(target=upload, args=(db, cfg, sent), kwargs=dict(only=ids[0], slow=0.3))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(t for t, _ in sent) == ["v0", "v1", "v2", "v3"]
    assert {at(db, i)["status"] for i in ids} == {"uploaded"} and db.uploads_today(__import__("datetime").datetime.now(__import__("zoneinfo").ZoneInfo(cfg["learner"]["timezone"])).strftime("%Y-%m-%d")) == 4


def test_a_video_you_take_back_while_others_upload_stays_here(cfg, db):
    p = project(db)
    a, b, c = (clip(db, p, x, time.time() + 3600 + i) for i, x in enumerate("abc"))
    sent = []

    def meanwhile(title):
        if title == "a":
            db.update("clips", b, status="rejected", publish_at=None)
            db.x("DELETE FROM clips WHERE id=?", (c,))
    upload(db, cfg, sent, between=meanwhile)
    assert [t for t, _ in sent] == ["a"] and at(db, b)["status"] == "rejected"


def test_upload_now_sends_only_that_one_and_respects_the_daily_limit(cfg, db):
    p = project(db)
    a, b = clip(db, p, "a", time.time() + 900), clip(db, p, "b", time.time() + 7200)
    sent = []
    upload(db, cfg, sent, only=a)
    assert [t for t, _ in sent] == ["a"] and at(db, b)["status"] == "scheduled"
    cfg["youtube"]["uploads_per_day"] = 1
    upload(db, cfg, sent)
    assert len(sent) == 1 and at(db, b)["status"] == "scheduled"
    live = clip(db, project(db, "Live", "live"), "live", time.time() + 900)
    cfg["youtube"]["uploads_per_day"] = 9
    upload(db, cfg, sent, only=live)
    assert sent[-1] == ("live", None) and at(db, live)["status"] == "posted"  # now means now


def test_a_missing_file_says_so(cfg, db):
    a = clip(db, project(db), "gone", time.time() + 900)

    def up(*args, **k):
        raise FileNotFoundError(2, "No such file")
    daemon.upload_round(db, cfg, log=SAID.append, svc_factory=lambda c, k: object(), uploader=up)
    assert at(db, a)["status"] == "failed" and "isn't on this computer" in at(db, a)["note"]


def test_an_expired_sign_in_is_shown_on_the_video(cfg, db):
    from clipforge.bots import publisher
    a = clip(db, project(db), "a", time.time() + 900)

    def no(c, k):
        raise publisher.NotConnected("Channel 'ahead' needs you to sign in again")
    daemon.upload_round(db, cfg, log=SAID.append, svc_factory=no, uploader=None, only=a)
    assert at(db, a)["note"] == "upload failed: Channel 'ahead' needs you to sign in again" and at(db, a)["status"] == "scheduled"


# ---------------------------------------------------------------- locks
def test_a_program_that_is_gone_holds_nothing(cfg):
    f = locks._file(cfg, "gpu")
    f.parent.mkdir(parents=True)
    alive = another_program()
    try:
        f.write_text(str(alive.pid))
        assert locks.held(cfg, "gpu")
        with pytest.raises(pipeline.Busy), pipeline.lock(cfg, "gpu"):
            pass
        os.utime(f, (time.time() - 7200, time.time() - 7200))  # the claim is older than the program: only its number is the same
        assert not locks.held(cfg, "gpu")
        f.write_text(str(alive.pid))
    finally:
        alive.kill()
        alive.wait()
    assert not locks.held(cfg, "gpu")  # the PC was turned off in the middle of a video
    with pipeline.lock(cfg, "gpu", wait=True, stale_hours=48):  # no waiting for two days
        assert f.read_text() == str(os.getpid())
    assert not f.exists()


def test_when_unsure_a_lock_is_believed(cfg, monkeypatch):
    f = locks._file(cfg, "x")
    f.parent.mkdir(parents=True)
    f.write_text("4")

    def no_idea(pid):
        raise OSError("not allowed to look")
    monkeypatch.setattr(locks, "_began", no_idea)
    assert locks.held(cfg, "x")
    os.utime(f, (time.time() - 300,) * 2)
    assert locks.held(cfg, "x")
    os.utime(f, (time.time() - 700,) * 2)
    assert not locks.held(cfg, "x")  # a program that works renews its claim every minute


def test_a_working_program_renews_its_claims(cfg):
    with pipeline.lock(cfg, "long"):
        f = locks._file(cfg, "long")
        os.utime(f, (time.time() - 500,) * 2)
        locks._renew()
        assert time.time() - f.stat().st_mtime < 5 and any(t.name == "claims" for t in threading.enumerate())
    locks._renew()  # nothing left to renew, and the file doesn't come back
    assert not f.exists()


def test_a_lock_is_never_taken_from_its_new_owner(cfg):
    with pipeline.lock(cfg, "a"):
        locks._file(cfg, "a").write_text("999999")  # someone took it over in between
    assert locks._file(cfg, "a").read_text() == "999999"


def test_claims_take_only_what_is_free(cfg):
    with pipeline.lock(cfg, "clip_2"):
        with pipeline.claims(cfg, ["clip_1", "clip_2", "clip_3", "clip_3"]) as mine:
            assert mine == ["clip_1", "clip_3"] and locks.held(cfg, "clip_1")
    assert not locks.held(cfg, "clip_1") and not locks.held(cfg, "clip_2")


@pytest.mark.skipif(os.name != "nt", reason="the Windows way of asking")
def test_windows_knows_its_own_programs():
    began = locks._began(os.getpid())
    assert began and time.time() - 86400 < began <= time.time() and locks._began(4 * 10 ** 6) is None


def test_the_windows_way_of_asking_reads_the_answer_right(monkeypatch):
    """Checked against a stand-in for the Windows calls: running, ended, never existed, not allowed to look."""
    import ctypes
    import types
    from ctypes import wintypes as w
    state = {}

    class F:
        def __init__(self, f):
            self.f = f

        def __call__(self, *a):
            assert len(a) == len(self.argtypes)
            return self.f(*a)
    closed = []

    def times(h, born, *rest):
        v = int((state["began"] + 11644473600) * 1e7)
        born._obj.dwLowDateTime, born._obj.dwHighDateTime = v & 0xFFFFFFFF, v >> 32
        return 1

    def code(h, c):
        c._obj.value = state["code"]
        return 1
    k = types.SimpleNamespace(OpenProcess=F(lambda access, inherit, pid: state["handle"]), GetExitCodeProcess=F(code), GetProcessTimes=F(times), CloseHandle=F(lambda h: closed.append(h) or 1))
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, use_last_error=False: k, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: state["error"], raising=False)
    monkeypatch.setattr(locks.os, "name", "nt")
    state.update(handle=77, code=259, began=1_700_000_000.0)
    assert abs(locks._began(1) - 1_700_000_000.0) < 1e-3 and closed == [77]
    state["code"] = 0
    assert locks._began(1) is None and closed == [77, 77]
    state.update(handle=None, error=87)
    assert locks._began(1) is None
    state["error"] = 5
    with pytest.raises(OSError):
        locks._began(1)
    assert w.FILETIME


# ---------------------------------------------------------------- work that was cut off
def test_work_that_was_cut_off_is_freed_and_running_work_is_left_alone(cfg, db):
    s, c = project(db, "Story", kind="story"), project(db, "Clips")
    job = lambda st: db.insert("jobs", dict(project_id=c, url="u", status=st, stage=st, created=time.time()))
    dead, queued, going = job("running"), job("queued"), job("running")
    made = clip(db, s, "half made", status="producing", progress=.46, progress_note="Drawing scenes")
    waiting = clip(db, s, "never began", status="script_ok", progress=0, progress_note=daemon.WAITING)
    resting = clip(db, s, "not asked for", status="script_ok", path=None)
    recut = clip(db, c, "re-cut", status="candidate", job_id=dead)
    empty = clip(db, c, "no picture yet", status="candidate", job_id=dead, path=None)
    busy = clip(db, c, "being cut", status="candidate", job_id=going, path=None)
    smp = db.insert("samples", dict(project_id=s, url="y", status="downloading", created=time.time()))
    bar = clip(db, c, "sending stopped", time.time() + 86400, progress=.3, progress_note=daemon.UPLOADING)
    with pipeline.lock(cfg, f"job_{going}"):
        assert daemon.recover(db, cfg, log=SAID.append) == 0  # they may still be starting
        assert at(db, made)["status"] == "producing" and at(db, bar)["progress"] is None
        for k in daemon._nobody:
            daemon._nobody[k] -= 130
        assert daemon.recover(db, cfg, log=SAID.append) == 7
    a = at(db, made)
    assert (a["status"], a["progress"], a["progress_note"]) == ("script_ok", None, None) and "turned off" in a["note"]
    assert at(db, waiting)["progress_note"] is None and at(db, resting)["note"] is None
    assert at(db, recut)["status"] == "failed" and at(db, empty) is None and at(db, busy)["status"] == "candidate"
    st = {j["id"]: j["status"] for j in db.q("SELECT id, status FROM jobs")}
    assert st == {dead: "failed", queued: "failed", going: "running"}
    assert db.one("SELECT status FROM samples WHERE id=?", (smp,))["status"] == "failed"
    assert len(db.q("SELECT * FROM events WHERE level='error' AND message LIKE '%cut off%'")) == 5  # under the bell
    daemon._nobody.clear()


def test_work_whose_program_died_is_freed_at_once(cfg, db):
    s, c = project(db, "Story", kind="story"), project(db, "Clips")
    j = db.insert("jobs", dict(project_id=c, url="u", status="running", stage="edit 2/5", created=time.time()))
    half, empty = clip(db, s, "half made", status="producing", progress=.4), clip(db, c, "no picture yet", status="candidate", job_id=j, path=None)
    starting = clip(db, s, "just asked for", status="script_ok", progress=0, progress_note=daemon.WAITING)
    gone = another_program("pass")
    gone.wait()
    (Path(cfg["paths"]["workspace"]) / "locks").mkdir()
    for name in (f"clip_{half}", f"job_{j}"):
        locks._file(cfg, name).write_text(str(gone.pid))
    assert daemon.recover(db, cfg, log=SAID.append) == 3
    assert at(db, half)["status"] == "script_ok" and at(db, empty) is None and db.one("SELECT status FROM jobs WHERE id=?", (j,))["status"] == "failed"
    assert at(db, starting)["progress_note"] == daemon.WAITING  # that one gets its two minutes
    assert not list((Path(cfg["paths"]["workspace"]) / "locks").glob("*.lock"))
    daemon._nobody.clear()


def test_the_same_video_is_not_made_twice(cfg, db, tmp_path):
    """Two presses on Make: two programs start, one makes it, the other finds nothing left to do."""
    p = project(db, "Story", kind="story")
    v = clip(db, p, "once", status="script_ok")
    code = f"""
import sys, time
sys.path.insert(0, {str(ROOT)!r}); sys.argv = ['clipforge', 'produce', '{v}']
from clipforge import __main__ as m, config, pipeline
import copy
c = copy.deepcopy(config.load('none.yaml')); c['paths'].update(workspace={cfg['paths']['workspace']!r}, database={cfg['paths']['database']!r})
config.load = lambda *a: c
def make(db, cfg, cid, tts=None):
    open({str(tmp_path / 'made.txt')!r}, 'a').write('x'); db.update('clips', cid, status='producing'); time.sleep(2.5); db.update('clips', cid, status='verified')
pipeline.produce_story = make
m.main()
"""
    a, b = another_program(code), another_program(code)
    assert a.wait(60) == 0 and b.wait(60) == 0
    assert (tmp_path / "made.txt").read_text() == "x" and at(db, v)["status"] == "verified"
    assert another_program(code).wait(60) == 0  # and pressed again after it was done
    assert (tmp_path / "made.txt").read_text() == "x"
    assert not list((tmp_path / "locks").glob("*.lock"))


# ---------------------------------------------------------------- one bad file
def test_one_damaged_sample_does_not_stop_the_learning(cfg, db, tmp_path, monkeypatch):
    """A damaged spot in one of 86 videos stopped the style learning, and with it every search for clips."""
    from clipforge.bots import analyst
    from clipforge.media import ffmpeg as ff
    from tests.fixtures import make_reference
    refs = tmp_path / "refs"
    refs.mkdir()
    for n in ("good", "damaged", "dead"):
        make_reference(refs / f"{n}.mp4", 12)
    (refs / "empty.mp4").write_bytes(b"")
    real = ff.grab_frame

    def grab(path, t, width=None):
        if "dead" in path or ("damaged" in path and 5 < t < 9):
            raise ff.FFmpegError(f"could not grab frame at {t}s from {path}")
        return real(path, t, width)
    monkeypatch.setattr(ff, "grab_frame", grab)
    said = []
    prof = analyst.build_profile(str(refs), str(tmp_path / "out"), cfg, log=said.append)
    assert prof["n_refs"] == 2 and prof["layout"] == "blur_fill"
    assert any("skipped dead.mp4: no picture" in s for s in said) and any("skipped empty.mp4" in s for s in said)
    # and when nothing can be read, clips are still cut, in the standard look
    pid = project(db, "Clips")
    p = db.project(pid)
    folder = pipeline.folder(cfg, p, "samples")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "x.mp4").write_bytes(b"nothing")
    assert pipeline.ensure_style(db, cfg, p, said.append)["duration_median"] == 30
    assert "couldn't learn the style of Clips" in db.one("SELECT message FROM events WHERE level='error' ORDER BY id DESC")["message"]
