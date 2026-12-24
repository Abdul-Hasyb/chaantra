"""The scheduler: plans approved videos into learned slots, uploads them ahead of time,
marks them posted, collects views and lets the Learner learn.

Life of a video:  approved -> scheduled (has a planned time, shown in the calendar)
                  -> uploaded (on YouTube, set to go public at that time)
                  -> posted ✅ (YouTube confirms it's public)
If an upload is impossible before its time (laptop off), it's re-planned.
If YouTube keeps it private after its time (unverified Google project), it's flagged.
Work that was cut off (a crash, the PC was turned off) is noticed and freed, so it can go on.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import locks
from .bots import learner, publisher
from .db import DB

UPLOADING = "Uploading to YouTube"   # the progress note of a video while it is sent
WAITING = "Waiting to start"         # ... of a script that was asked for and whose turn hasn't come
LIVE_EARLY = 60    # "upload at post time" starts this many seconds before the slot
LATE = 30 * 60     # ... and still goes out this long after it (the PC was just waking up)
QUIET_HOURS = 0.75  # an upload without a sign of life for this long is over, also when its program can't be checked
CUT_OFF = "It was stopped before it was finished, for example because the PC was turned off."


def uploading(cfg: dict, clip: dict) -> bool:
    """An uploader is sending this video right now (a mark left by one that was cut off doesn't count)."""
    return clip["status"] == "scheduled" and clip.get("progress_note") == UPLOADING and locks.held(cfg, f"upload_{clip['id']}", QUIET_HOURS)


def plan_round(db: DB, cfg: dict, log=print) -> int:
    """Give every approved video a publish time. Needs no internet - the calendar fills at once."""
    lcfg = cfg["learner"]
    now = time.time()
    # videos whose time passed without being uploaded go back in the queue
    for c in db.q("SELECT c.*, p.upload_mode FROM clips c JOIN projects p ON p.id=c.project_id "
                  "WHERE c.status='scheduled' AND c.video_id IS NULL AND c.publish_at < ?", (now + 60,)):
        if uploading(cfg, c) or ((c["upload_mode"] or "ahead") == "live" and c["publish_at"] > now - LATE):
            continue  # on its way, or going out right now
        db.update("clips", c["id"], status="approved", publish_at=None, slot_arm=None,
                  note="missed its slot (not uploaded in time) - re-planned")
    # videos of projects with no channel yet stay approved until a channel is set
    waiting = db.q("SELECT * FROM clips WHERE status='approved' AND channel_key != '' ORDER BY score DESC, id")
    by_channel: dict[str, list] = {}
    for c in waiting:
        by_channel.setdefault(c["channel_key"], []).append(c)
    n = 0
    for ch, clips in by_channel.items():
        taken = [r["publish_at"] for r in db.q(
            "SELECT publish_at FROM clips WHERE channel_key=? AND publish_at IS NOT NULL AND publish_at > ?",
            (ch, now - 86400))]
        lc = dict(lcfg, horizon_days=max(lcfg["horizon_days"], 30))
        # projects with their own weekly timetable use it; the rest use learned times
        manual, learned = {}, []
        for c in clips:
            tt = db.project(c["project_id"]).get("timetable")
            if tt and tt.get("enabled"):
                manual.setdefault(c["project_id"], (tt, []))[1].append(c)
            else:
                learned.append(c)
        pairs = []
        for tt, group in manual.values():
            slots = learner.plan_timetable(tt, len(group), lc, taken=taken)
            pairs += list(zip(group, slots))
        if learned:
            pairs += list(zip(learned, learner.plan(db, ch, len(learned), lc, taken=taken)))
        for clip, (ts, arm) in pairs:
            db.update("clips", clip["id"], status="scheduled", publish_at=ts, slot_arm=arm, note=None)
            n += 1
    if n:
        log(f"planned {n} video{'s' * (n != 1)} into the schedule")
    return n


def upload_round(db: DB, cfg: dict, log=print, svc_factory=publisher.service, uploader=publisher.upload, only: int | None = None):
    """Send what is due. only: just this video, now ("Upload now"). Several of these can run at once: each video is
    claimed first and looked at again, so nothing goes up twice and nothing goes up that you took back meanwhile."""
    lcfg, ycfg = cfg["learner"], cfg["youtube"]
    tz = ZoneInfo(lcfg["timezone"])
    today = datetime.now(tz).strftime("%Y-%m-%d")
    due = db.q("SELECT id FROM clips WHERE status='scheduled' AND video_id IS NULL AND publish_at <= ? "
               "AND channel_key != '' ORDER BY publish_at", (time.time() + cfg["schedule"]["upload_ahead_hours"] * 3600,))
    services: dict = {}
    for cid in [r["id"] for r in due if only in (None, r["id"])]:
        try:
            with locks.lock(cfg, f"upload_{cid}", stale_hours=QUIET_HOURS):
                clip = db.one("SELECT * FROM clips WHERE id=? AND status='scheduled' AND video_id IS NULL", (cid,))
                if clip and _upload_one(db, cfg, clip, services, today, tz, log, svc_factory, uploader, now=only is not None) == "stop":
                    return
        except locks.Busy:
            continue  # another uploader is sending this one


def _upload_one(db, cfg, clip, services, today, tz, log, svc_factory, uploader, now) -> str | None:
    ycfg, ch, cid = cfg["youtube"], clip["channel_key"], clip["id"]
    project = db.project(clip["project_id"])
    live = (project.get("upload_mode") or "ahead") == "live"
    if live and not now and clip["publish_at"] > time.time() + LIVE_EARLY:
        return None  # "upload at post time": wait until the slot
    if db.uploads_today(today) >= ycfg["uploads_per_day"]:
        log("daily upload limit reached - waiting for tomorrow")
        return "stop"
    if ch not in services:
        try:
            services[ch] = svc_factory(cfg, ch)
        except (publisher.NotConnected, publisher.Offline) as e:
            services[ch] = e
            log(str(e))
    yt = services[ch]
    if isinstance(yt, Exception):
        db.update("clips", cid, note=f"upload failed: {yt}")  # shown on the video, not only in the log
        return None
    extra = json.loads(clip["script_json"]).get("tags", []) if clip.get("script_json") else []
    tags = list(dict.fromkeys(ycfg["default_tags"] + extra + [project["name"]]))
    if clip.get("tags_json"):
        tags = list(dict.fromkeys(json.loads(clip["tags_json"]) + tags))

    def told(msg):  # the uploader says how far it is: keep that with the video, so the app can show it
        m = re.match(r"uploading (\d+)%", msg)
        if m:
            db.update("clips", cid, progress=int(m.group(1)) / 100)
        for name in (f"upload_{cid}", "scheduler"):
            locks.sign_of_life(cfg, name)
        log(msg)
    try:
        db.update("clips", cid, progress=0.0, progress_note=UPLOADING)
        vid = uploader(yt, clip["path"], clip["title"], clip["description"] or "", tags,
                       None if live else clip["publish_at"], cfg, synthetic=project.get("kind") == "story", log=told,
                       visibility=clip.get("visibility") or "public")
    except Exception as e:  # noqa: BLE001
        log(f"upload of clip {cid} failed: {e}")
        if isinstance(e, FileNotFoundError):
            db.update("clips", cid, status="failed", publish_at=None, note="The video file isn't on this computer any more, so it can't be uploaded.", progress=None, progress_note=None)
            return None
        db.update("clips", cid, note=f"upload failed: {str(getattr(e, 'reason', None) or e)[:200]}", progress=None, progress_note=None)
        return "stop" if "quota" in str(e).lower() else None
    if live:  # public right away, like uploading it yourself
        db.update("clips", cid, video_id=vid, status="posted", note=None, publish_at=time.time(), progress=None, progress_note=None)
        log(f"clip {cid} posted on {ch} (public now)")
    else:
        db.update("clips", cid, video_id=vid, status="uploaded", note=None, progress=None, progress_note=None)
        log(f"clip {cid} uploaded to {ch}, goes public "
            f"{datetime.fromtimestamp(clip['publish_at'], tz):%a %d %b %H:%M}")
    db.add_upload(today)
    return None


def stats_round(db: DB, cfg: dict, log=print, svc_factory=publisher.service, fetch=publisher.fetch_stats):
    cps = cfg["learner"]["checkpoints_hours"]
    now = time.time()
    rows = db.q("SELECT id, video_id, channel_key, publish_at, status FROM clips "
                "WHERE video_id IS NOT NULL AND publish_at <= ?", (now,))
    due: dict[str, list] = {}
    for r in rows:
        age = (now - r["publish_at"]) / 3600
        passed = [c for c in cps if age >= c]
        need_status = r["status"] == "uploaded"
        need_stats = False
        if passed:
            target = max(passed)  # only the latest checkpoint matters; missed older ones can't be redone
            have = [s["hours"] for s in db.q("SELECT hours FROM stats WHERE clip_id=?", (r["id"],))]
            need_stats = not any(h >= target - max(0.5, target * 0.25) for h in have)
        if not need_stats and r["status"] == "posted":
            # keep the views shown in the app fresh: one snapshot a day for older videos
            last = db.one("SELECT MAX(taken_at) t FROM stats WHERE clip_id=?", (r["id"],))
            need_stats = not last or not last["t"] or now - last["t"] > 86400
        if need_status or need_stats:
            due.setdefault(r["channel_key"], []).append((r, age, need_stats))
    for ch, items in due.items():
        try:
            yt = svc_factory(cfg, ch)
            st = fetch(yt, [r["video_id"] for r, _, _ in items])
        except Exception as e:
            log(f"stats for {ch} failed: {e}")
            continue
        for r, age, need_stats in items:
            s = st.get(r["video_id"])
            if not s:
                continue
            privacy = s.get("privacy", "public")
            if r["status"] == "uploaded":
                if privacy == "public":
                    db.update("clips", r["id"], status="posted", note=None)
                elif age > 0.5:
                    db.update("clips", r["id"], status="stuck_private",
                              note="YouTube kept it private: Google API project not audited yet (README step 3)")
            if need_stats:
                db.insert("stats", {"clip_id": r["id"], "video_id": r["video_id"], "taken_at": now,
                                    "hours": age, "views": s["views"], "likes": s["likes"],
                                    "comments": s["comments"]})
        log(f"{ch}: checked {len(items)} video{'s' * (len(items) != 1)}")


_nobody: dict[str, float] = {}  # work that looks abandoned, and since when


def recover(db: DB, cfg: dict, log=print, after: float = 120) -> int:
    """Free the work whose program is gone: at once when it left its claim behind, else when nobody has been on it for
    two minutes (a bot needs a moment to start). What was finished is kept, so it goes on from there."""
    now, seen, dead, n = time.time(), set(), set(), 0

    def gone(*names) -> bool:
        if any(locks.held(cfg, x) for x in names):
            return False
        dead.update(x for x in names if locks.clear(cfg, x))
        if dead & set(names):
            return True
        seen.add(names[0])
        return now - _nobody.setdefault(names[0], now) >= after

    def set_(table, row, **fields):  # only if it is still as we found it
        cols = ",".join(f"{k}=?" for k in fields)
        db.x(f"UPDATE {table} SET {cols} WHERE id=? AND status=?", (*fields.values(), row["id"], row["status"]))
    for c in db.q("SELECT id, job_id, project_id, title, status, path FROM clips WHERE status IN ('producing','candidate') "
                  "OR (status='script_ok' AND progress_note=?)", (WAITING,)):
        if not gone(f"clip_{c['id']}", f"job_{c['job_id']}" if c["job_id"] else f"finished_{c['project_id']}"):
            continue
        n += 1
        if c["status"] != "candidate":
            set_("clips", c, status="script_ok", progress=None, progress_note=None, note=f"{CUT_OFF} Press Make it to go on; what was done is kept.")
        elif c["path"]:
            set_("clips", c, status="failed", progress=None, progress_note=None, note=f"{CUT_OFF} Cut it again in the editor.")
        else:  # a clip that never got its picture
            db.x("DELETE FROM clips WHERE id=? AND status='candidate' AND path IS NULL", (c["id"],))
            continue
        db.log("Scheduler", f"“{c['title'] or c['id']}” was cut off before it was finished. It can go on", level="error")  # shown under the bell
    running = {}
    for j in db.q("SELECT id, project_id, status FROM jobs WHERE status IN ('queued','running')"):
        running.setdefault(j["project_id"], []).append(f"job_{j['id']}")
        if gone(f"job_{j['id']}"):
            n += 1
            set_("jobs", j, status="failed", error=f"{CUT_OFF} Press Try again: what was already done is kept.", updated=now)
            db.log("Scheduler", "The search for clips in a stream was cut off before it was finished. It can go on under Cut clips", level="error")
    for x in db.q("SELECT id, project_id, status FROM samples WHERE status='downloading'"):
        if gone(f"samples_{x['project_id']}", *running.get(x["project_id"], [])):
            n += 1
            set_("samples", x, status="failed", error=f"{CUT_OFF} Press Look for new files to try again.")
    for c in db.q("SELECT id, status, progress_note FROM clips WHERE status='scheduled' AND progress IS NOT NULL"):
        if not uploading(cfg, c):
            set_("clips", c, progress=None, progress_note=None)
    for k in [k for k in _nobody if k not in seen]:
        del _nobody[k]
    return n


HEARTBEAT = "scheduler_heartbeat.txt"
LOCK_STALE_HOURS = 1.5  # a scheduler that stopped touching its lock this long ago has crashed


def _alive(cfg: dict) -> None:
    Path(cfg["paths"]["workspace"], HEARTBEAT).write_text(str(time.time()))
    locks.sign_of_life(cfg, "scheduler")  # keeps the "one scheduler at a time" lock fresh


def loop(db: DB, cfg: dict, once: bool = False, log=print, fresh=None):
    """fresh: reads the settings again before every round, so a change in the app counts without a restart."""
    while True:
        if fresh:
            try:
                cfg = fresh()
            except Exception as e:  # noqa: BLE001  a half-written file: go on with what we have
                log(f"couldn't read the settings: {e}")
        _alive(cfg)
        for step in (recover, stats_round, plan_round, upload_round):
            try:
                step(db, cfg, log=log)
            except Exception as e:
                log(f"scheduler error in {step.__name__}: {e}")
        if cfg["drive"]["enabled"]:
            try:
                from . import drive
                drive.sync_all(db, cfg, log=log)
            except Exception as e:
                log(f"Google Drive sync error: {e}")
        if once:
            return
        rest(db, cfg, log=log)


def pressing(db: DB, cfg: dict, until: float) -> set[tuple]:
    """Videos that can't wait for the next round: their time comes before it, or has come."""
    now = time.time()
    return {(c["id"], c["publish_at"]) for c in db.q(
        "SELECT c.id, c.publish_at, p.upload_mode FROM clips c JOIN projects p ON p.id=c.project_id "
        "WHERE c.status='scheduled' AND c.video_id IS NULL AND c.channel_key != ''")
        if c["publish_at"] <= (now + LIVE_EARLY if (c["upload_mode"] or "ahead") == "live" else until + 300)}


def rest(db: DB, cfg: dict, log=print, nap=time.sleep) -> None:
    """The pause between two rounds. It looks up every 20 seconds, so a video you just moved to soon, or one that is
    uploaded at its post time, isn't late, and work that was cut off is freed."""
    end = time.time() + cfg["daemon"]["interval_minutes"] * 60
    tried = pressing(db, cfg, end)  # the round did what it could for these; they wait for the next one
    while (left := end - time.time()) > 0:
        nap(min(20.0, max(1.0, left)))
        try:
            _alive(cfg)
            recover(db, cfg, log=log)
            if pressing(db, cfg, end) - tried:
                return
        except Exception as e:  # noqa: BLE001
            log(f"scheduler error while waiting: {e}")
