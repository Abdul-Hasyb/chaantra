"""Chaantra API + web interface.

Runs the bots you already have behind a small local web API, and serves the interface
(web/dist). The desktop app (chaantra_app.py) opens this in its own window.
Only listens on this computer (127.0.0.1) unless you start it with --lan.
"""
from __future__ import annotations

import ipaddress
import json
import re
import mimetypes
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response

from clipforge import config, daemon, drive, pipeline
from clipforge.bots import learner, publisher, scout, voiceover
from clipforge.db import DB
from clipforge.media import ffmpeg as ff

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "web" / "dist"
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

app = FastAPI(title="Chaantra", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=2000)


def _own_name(host: str) -> bool:
    """This computer called by its number or as localhost, never by the name of some website."""
    name = host.rsplit(":", 1)[0].strip("[]") if not host.endswith("]") else host.strip("[]")
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name.lower() in ("localhost", socket.gethostname().lower())


class OnlyTheApp:
    """A website open in your browser can send requests to programs on your computer. It gets nothing here."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and (scope.get("client") or ("",))[0] != "testclient":
            told = {k: v.decode("latin-1") for k, v in scope["headers"] if k in (b"host", b"origin")}
            host, origin = told.get(b"host", ""), told.get(b"origin")
            if not _own_name(host) or (origin and origin.split("://", 1)[-1] != host):
                return await JSONResponse({"detail": "Only Chaantra itself can use this address."}, status_code=403)(scope, receive, send)
        await self.inner(scope, receive, send)


app.add_middleware(OnlyTheApp)


def _changed() -> float:
    """When the program's files were last changed: an update does that while the old program is still running."""
    newest = 0.0
    for f in (ROOT / "server.py", ROOT / "chaantra_app.py", *(ROOT / "clipforge").rglob("*.py")):
        try:
            newest = max(newest, f.stat().st_mtime)
        except OSError:
            pass
    return newest


STARTED_WITH = _changed()


@app.get("/api/version")
async def version():  # answers also when every worker is busy
    """Is the running program still the one on the disk, and which screens belong to it?"""
    index = DIST / "index.html"
    screen = re.search(r"assets/index-[\w-]+\.js", index.read_text(encoding="utf-8")) if index.exists() else None
    return {"app": "chaantra", "old": _changed() > STARTED_WITH + 1, "screen": screen.group(0) if screen else None,
            "can_restart": getattr(app.state, "restart", None) is not None}


@app.post("/api/app/restart")
def app_restart():
    """Puts the program on the disk in the place of this one."""
    if getattr(app.state, "restart", None) is None:
        raise HTTPException(400, "Close Chaantra and open it again.")
    d, c = db(), cfg()
    if any(daemon.uploading(c, x) for x in d.q("SELECT * FROM clips WHERE status='scheduled' AND progress IS NOT NULL")):
        raise HTTPException(409, "A video is being uploaded right now. Restart as soon as it's up; that takes a few minutes.")
    app.state.restart()
    return {"ok": True}


@app.post("/api/app/quit")
def app_quit():
    """A newer Chaantra asks this one to make room."""
    if getattr(app.state, "quit", None) is None:
        raise HTTPException(400, "This one has no window to close.")
    threading.Timer(.2, app.state.quit).start()
    return {"ok": True}


@app.post("/api/problem")
def screen_problem(body: dict = Body(...)):
    """A page that couldn't be shown is written down, so it can be found and fixed."""
    db().log("Interface", f"the page {str(body.get('where'))[:80]} couldn't be shown: {str(body.get('error'))[:300]} | {str(body.get('stack') or '')[:900]}", level="error")
    return {"ok": True}


def cfg() -> dict:
    return config.load()


def db() -> DB:
    return DB(cfg()["paths"]["database"])


def bg(*args: str) -> None:
    """Start a bot in the background (same commands as the CLI); progress goes to the activity log."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([sys.executable, "-m", "clipforge", *args], cwd=str(ROOT), creationflags=flags)


def tz() -> ZoneInfo:
    return ZoneInfo(cfg()["learner"]["timezone"])


STATUS_GROUP = {  # one vocabulary for the whole interface
    "script": "draft", "script_ok": "draft", "candidate": "processing", "producing": "processing",
    "verified": "review", "failed": "failed", "approved": "approved", "scheduled": "scheduled",
    "uploaded": "uploaded", "posted": "published", "stuck_private": "private", "rejected": "rejected",
}


def latest_stats() -> dict:
    return {r["clip_id"]: r for r in db().q(
        "SELECT clip_id, views, likes, comments, hours FROM stats WHERE id IN "
        "(SELECT MAX(id) FROM stats GROUP BY clip_id)")}


def _words_only(script: dict) -> dict:
    """The script without its drawn scenes: those are long and have their own address."""
    return {**{k: v for k, v in script.items() if k not in ("scenes", "review", "undo", "cards")}, "drawn": len(script.get("scenes") or [])}


def _wide(p: dict | None) -> bool:
    """Long videos lie down (16:9), Shorts stand up."""
    return bool(p and p.get("kind") == "story" and json.loads(p.get("story_json") or "{}").get("format") == "horizontal")


def _waiting(c: dict) -> bool:
    """Asked to be made, and its turn hasn't come yet."""
    return c["status"] == "script_ok" and c.get("progress_note") == daemon.WAITING


def _free(c: dict) -> None:
    """A video can't change while it is being sent: YouTube would get one thing and the app would say another."""
    if daemon.uploading(cfg(), c):
        raise HTTPException(409, "It's being uploaded right now. You can change it as soon as it's up; that takes a few minutes.")


NOTES = {"missed its slot": "It missed its time, so it got a new one.", "YouTube kept it private": "YouTube kept it private, because your Google project hasn't passed YouTube's check yet (README, step 3).",
         "edited in the Video Editor": "Changed by you in the editor.", "source video is no longer": "The stream it came from isn't on this computer any more.",
         "rendering": "Being cut again.", "time set by you": "You set this time.", "imported from the channel": "From your channel."}


def _note(note: str | None) -> str | None:
    """What a video's note says to you. The database keeps the short text the bots write."""
    if not note:
        return None
    for start, words in NOTES.items():
        if note.startswith(start):
            return words
    for start, words in (("upload failed: ", "The upload didn't work"), ("render failed: ", "It couldn't be cut again")):
        if note.startswith(start):
            return f"{words}: {_why(note[len(start):])}"
    return note[:1].upper() + note[1:]


def video_out(c: dict, stats: dict | None = None, projects: dict | None = None) -> dict:
    st = (stats or {}).get(c["id"]) or {}
    soon = _waiting(c)
    if c["status"] == "scheduled" and c.get("progress") is not None and not daemon.uploading(cfg(), c):
        c = dict(c, progress=None, progress_note=None)  # left from an upload that was cut off
    v = {
        "id": c["id"], "project_id": c["project_id"], "channel_key": c["channel_key"],
        "title": c.get("title") or "", "description": c.get("description") or "",
        "status": "waiting" if soon else c["status"], "group": "processing" if soon else STATUS_GROUP.get(c["status"], c["status"]),
        "start": c.get("start"), "end": c.get("end"), "peak": c.get("peak"),
        "duration": round((c.get("end") or 0) - (c.get("start") or 0), 2),
        "score": c.get("score"), "moment_type": c.get("moment_type"),
        "publish_at": c.get("publish_at"), "video_id": c.get("video_id"),
        "visibility": c.get("visibility") or "public",
        "tags": json.loads(c["tags_json"]) if c.get("tags_json") else [],
        "has_file": bool(c.get("path") and Path(c["path"]).exists()),
        "has_thumb": bool(c.get("thumb") and Path(c["thumb"]).exists()),
        "note": _note(c.get("note")), "upload_failed": (c.get("note") or "").startswith("upload failed"),
        "job_id": c.get("job_id"), "source_url": c.get("source_url"),
        "transcript": c.get("transcript"),
        "views": st.get("views"), "likes": st.get("likes"), "comments": st.get("comments"),
        "checks": json.loads(c["verify_json"]).get("checks", []) if c.get("verify_json") else [],
        "script": _words_only(json.loads(c["script_json"])) if c.get("script_json") else None,
        "created": c.get("created"),
        "progress": c.get("progress"), "progress_note": c.get("progress_note"),
        "wide": _wide((projects or {}).get(c["project_id"]) or db().project(c["project_id"])),
    }
    vo = (v["script"] or {}).get("voiceover") if isinstance(v["script"], dict) else None
    v["voiceover"] = re.sub(r"^\d+_", "", Path(vo).name) if vo else None
    if projects is not None:
        p = projects.get(c["project_id"])
        v["project_name"] = p["name"] if p else None
        v["project_color"] = (p or {}).get("color")
    return v


def project_out(p: dict, full: bool = False) -> dict:
    d = db()
    cnt = {r["status"]: r["n"] for r in d.q(
        "SELECT status, COUNT(*) n FROM clips WHERE project_id=? GROUP BY status", (p["id"],))}
    soon = d.one("SELECT COUNT(*) n FROM clips WHERE project_id=? AND status='script_ok' AND progress_note=?", (p["id"], daemon.WAITING))["n"]
    views = d.one("SELECT COALESCE(SUM(v),0) s FROM (SELECT MAX(s.views) v FROM stats s JOIN clips c "
                  "ON c.id=s.clip_id WHERE c.project_id=? GROUP BY s.clip_id)", (p["id"],))["s"]
    nxt = d.one("SELECT publish_at FROM clips WHERE project_id=? AND publish_at>? AND status IN "
                "('scheduled','uploaded') ORDER BY publish_at LIMIT 1", (p["id"], time.time()))
    cover = d.one("SELECT id FROM clips WHERE project_id=? AND thumb IS NOT NULL ORDER BY "
                  "COALESCE(publish_at, created) DESC LIMIT 1", (p["id"],))
    out = {
        "id": p["id"], "name": p["name"], "kind": p.get("kind") or "clips",
        "project_type": p.get("project_type") or ("story" if p.get("kind") == "story" else "shorts"),
        "description": p.get("description") or "", "color": p.get("color") or "#F0A53A",
        "channel_key": p["channel_key"], "channel_url": p.get("channel_url"),
        "permission_note": p.get("permission_note"), "upload_mode": p.get("upload_mode") or "ahead",
        "counts": {
            "review": cnt.get("verified", 0), "drafts": cnt.get("script", 0) + cnt.get("script_ok", 0) - soon,
            "approved": cnt.get("approved", 0), "scheduled": cnt.get("scheduled", 0) + cnt.get("uploaded", 0),
            "published": cnt.get("posted", 0), "failed": cnt.get("failed", 0),
            "private": cnt.get("stuck_private", 0), "total": sum(cnt.values()),
            "making": cnt.get("producing", 0) + soon, "sources": d.one(
                "SELECT COUNT(*) n FROM jobs WHERE project_id=? AND status IN ('queued','running')", (p["id"],))["n"],
        },
        "views": views, "next_post": nxt["publish_at"] if nxt else None,
        "cover_video": cover["id"] if cover else None,
        "folder": str(pipeline.project_dir(cfg(), p)),
        "has_style": bool(p.get("style_json")),
        "drawn": json.loads(p.get("story_json") or "{}").get("genre") == "stickman", "wide": _wide(p),
    }
    if full:
        out.update(style=p.get("style"), edit=p.get("edit"), story=p.get("story"),
                   timetable=p.get("timetable"), title_template=p.get("title_template"),
                   description_template=p.get("description_template"),
                   samples_ready=d.one("SELECT COUNT(*) n FROM samples WHERE project_id=? AND status='ready'", (p["id"],))["n"],
                   learning=pipeline.held(cfg(), f"style_{p['id']}") or pipeline.held(cfg(), f"samples_{p['id']}"),
                   workflow=json.loads(p["workflow_json"]) if p.get("workflow_json") else None)
    return out


# ============================================================ overview / search / activity
@app.get("/api/overview")
def overview():
    d, c = db(), cfg()
    projects = [project_out(d.project(p["id"])) for p in d.q("SELECT id FROM projects ORDER BY id")]
    now = time.time()
    upcoming = d.q("SELECT * FROM clips WHERE status IN ('scheduled','uploaded') AND publish_at>? "
                   "ORDER BY publish_at LIMIT 8", (now,))
    pmap = {p["id"]: p for p in d.q("SELECT id,name,color,kind,story_json FROM projects")}
    st = latest_stats()
    hb = Path(c["paths"]["workspace"], daemon.HEARTBEAT)
    return {
        "projects": projects,
        "totals": {
            "videos": sum(p["counts"]["total"] for p in projects),
            "published": sum(p["counts"]["published"] for p in projects),
            "review": sum(p["counts"]["review"] for p in projects),
            "scheduled": sum(p["counts"]["scheduled"] for p in projects),
            "views": sum(p["views"] for p in projects),
            "channels": len(publisher.channels(c)),
        },
        "upcoming": [video_out(v, st, pmap) for v in upcoming],
        "scheduler": {"last_seen": float(hb.read_text()) if hb.exists() else None},
        "timezone": c["learner"]["timezone"],
    }


@app.get("/api/search")
def search(q: str = Query(..., min_length=1)):
    d = db()
    like = f"%{q}%"
    projects = d.q("SELECT id, name, kind FROM projects WHERE name LIKE ? LIMIT 6", (like,))
    vids = d.q("SELECT id, title, project_id, status FROM clips WHERE title LIKE ? "
               "ORDER BY COALESCE(publish_at, created) DESC LIMIT 12", (like,))
    return {"projects": projects, "videos": [dict(v, group=STATUS_GROUP.get(v["status"])) for v in vids]}


@app.get("/api/activity")
def activity(limit: int = 100, level: str | None = None):
    d = db()
    if level:
        rows = d.q("SELECT * FROM events WHERE level=? ORDER BY id DESC LIMIT ?", (level, limit))
    else:
        rows = d.q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))
    return rows


WORK = {"import-channel": "Bringing in your channel's videos", "samples": "Studying the style videos", "run-jobs": "Finding clips", "run-job": "Finding clips",
        "produce": "Making a video", "rerender": "Cutting a clip again", "scheduler": "The uploader", "upload": "An upload", "learn-look": "Copying a drawing style",
        "write-scripts": "Writing scripts", "connect": "Connecting a channel", "add-finished": "Adding your finished videos", "sync-drive": "Copying to Google Drive", "connect-drive": "Connecting Google Drive"}


PLAIN = [(r"^(?:TypeError|KeyError|AttributeError|NameError|IndexError|AssertionError|UnboundLocalError|ImportError|ModuleNotFoundError):", "something went wrong inside the app. The details are under Activity"),
         (r"Input #0", "one of its files couldn't be read"),
         (r"WinError (?:2|32|183)\b|Unable to rename file|Error opening input files|Invalid data found", "its file was in use or not complete"),
         (r"could not grab frame at [\d.]+s from (\S+)", r"\1 has a damaged spot"), (r"access_denied", "Google didn't give access. Choose the account again and press Allow"),
         (r"exceeded your.*quota|quotaExceeded", "the daily limit of your Google project is used up. It goes on tomorrow"),
         (r"exceeded the number of videos|uploadLimitExceeded", "YouTube takes no more videos from this channel today. It goes on tomorrow"),
         (r"^login for '(.+)' (?:expired|is invalid)|needs you to sign in|invalid_grant", "the sign-in of this channel has run out. Press Connect again under Publishing, Channels"),
         (r"is not connected yet", "its channel isn't connected yet. Connect it under Publishing, Channels"),
         (r"couldn't reach Google", "Google couldn't be reached. It tries again by itself"),
         (r"No space left|WinError 112\b", "the disk is full"), (r"getaddrinfo|timed out|[Cc]onnection (?:reset|aborted|refused)|urlopen error|WinError 100\d\d", "the internet connection dropped")]


def _why(reason: str) -> str:
    for pattern, words in PLAIN:
        m = re.search(pattern, reason)
        if m:
            return m.expand(words)
    return _short(scout.friendly_error(Exception(re.sub(r"^[\w.]+(?:Error|Exception|Busy): ", "", reason))))


def _short(text: str, n: int = 190) -> str:
    """Never cut in the middle of a word."""
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def _problem(message: str) -> str:
    """A logged error in words a person can use. The full text stays under Activity."""
    m = re.sub(r"\x1b\[[0-9;]*m", "", message or "").split(" | Traceback")[0]
    m = re.sub(r"[A-Za-z]:\\\\?[^:*?\"<>|\n]*[\\\\/]([^\\\\/:*?\"<>|\n]+)", r"\1", m)  # a file by its name, not by the whole path to it
    head = re.match(r"'([\w-]+)[^']*' failed: (.*)", m, re.S)
    if head and head.group(1) in WORK:
        return f"{WORK[head.group(1)]} stopped: {_why(head.group(2))}"
    page = re.match(r"the page (\S+) couldn't be shown: (.*)", m, re.S)
    if page:
        return f"A page couldn't be shown ({page.group(1)}). The details are under Activity"
    one = re.match(r"(?:sample|job|story) (?:failed: \S+ -|(\d+) failed:) (.*)", m, re.S)
    if one:
        what = "A style video couldn't be downloaded" if m.startswith("sample") else "A search for clips stopped" if m.startswith("job") else "A video couldn't be made"
        return f"{what}: {_why(one.group(2))}"
    return _short(m.strip(), 220)


@app.get("/api/notifications")
def notifications():
    d = db()
    errors = d.q("SELECT * FROM events WHERE level='error' AND at>? ORDER BY id DESC LIMIT 100",
                 (time.time() - 3 * 86400,))
    review = d.one("SELECT COUNT(*) n FROM clips WHERE status='verified'")["n"]
    scripts = d.one("SELECT COUNT(*) n FROM clips WHERE status='script'")["n"]
    private = d.one("SELECT COUNT(*) n FROM clips WHERE status='stuck_private'")["n"]
    said: dict[str, dict] = {}
    solved = not d.one("SELECT id FROM samples WHERE status='failed' LIMIT 1")
    for e in errors:  # the same problem six times is one line; one that is over isn't told
        if solved and e["message"].startswith("sample failed"):
            continue
        t = _problem(e["message"])
        said.setdefault(t, dict(e, text=t, times=0))["times"] += 1
    return {"errors": list(said.values()), "review": review, "scripts": scripts, "private": private}


# ============================================================ projects
@app.get("/api/projects")
def projects_list():
    d = db()
    return [project_out(d.project(p["id"])) for p in d.q("SELECT id FROM projects ORDER BY id")]


@app.post("/api/projects")
def project_create(body: dict = Body(...)):
    d = db()
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, "Give the project a name.")
    if d.one("SELECT id FROM projects WHERE name=?", (name,)):
        raise HTTPException(409, "A project with that name already exists.")
    ptype = body.get("project_type") or "clips"
    kind = "clips" if ptype in ("clips", "shorts") else "story"
    story = dict(body.get("story") or {})
    if kind == "story":
        story["format"] = "horizontal" if ptype in ("long", "longform") else "vertical"
    channel = (body.get("channel_key") or "").strip()  # empty = no channel yet, add it later
    tt = body.get("timetable")
    pid = d.insert("projects", {
        "name": name, "kind": kind, "project_type": ptype, "channel_key": channel,
        "description": body.get("description"), "color": body.get("color") or "#F0A53A",
        "channel_url": (body.get("channel_url") or "").strip() or None,
        "permission_note": body.get("permission_note"),
        "story_json": json.dumps(story) if kind == "story" else None,
        "edit_json": json.dumps(body.get("edit") or {}),
        "timetable_json": json.dumps(tt) if tt else None,
        "created": time.time()})
    p = d.project(pid)
    pipeline.project_dir(cfg(), p)
    if body.get("import_channel") and (p.get("channel_url") or channel in publisher.channels(cfg())):
        bg("import-channel", str(pid))
    return project_out(d.project(pid), full=True)


@app.get("/api/projects/{pid}")
def project_get(pid: int):
    try:
        return project_out(db().project(pid), full=True)
    except KeyError:
        raise HTTPException(404, "Project not found.")


@app.patch("/api/projects/{pid}")
def project_update(pid: int, body: dict = Body(...)):
    d = db()
    p = d.project(pid)
    fields = {}
    for k in ("name", "description", "color", "channel_key", "channel_url", "permission_note",
              "title_template", "description_template", "project_type"):
        if k in body:
            fields[k] = body[k]
    if "upload_mode" in body:
        if body["upload_mode"] not in ("ahead", "live"):
            raise HTTPException(400, "upload_mode is 'ahead' or 'live'")
        fields["upload_mode"] = body["upload_mode"]
    for k, col in (("edit", "edit_json"), ("story", "story_json"), ("timetable", "timetable_json"),
                   ("workflow", "workflow_json")):
        if k in body:
            fields[col] = json.dumps(body[k]) if body[k] is not None else None
    if "name" in fields and fields["name"] != p["name"]:
        raise HTTPException(400, "Renaming would move the project folder - not supported yet.")
    moves = "channel_key" in fields and fields["channel_key"] != p["channel_key"]
    if moves:
        for clip in d.q("SELECT * FROM clips WHERE project_id=? AND status='scheduled' AND progress IS NOT NULL", (pid,)):
            _free(clip)
    d.update("projects", pid, **fields)
    if moves:
        # videos not on YouTube yet move to the new channel; scheduled ones are planned again for it
        d.q("UPDATE clips SET channel_key=? WHERE project_id=? AND video_id IS NULL", (fields["channel_key"], pid))
        d.q("UPDATE clips SET status='approved', publish_at=NULL, slot_arm=NULL WHERE project_id=? "
            "AND video_id IS NULL AND status='scheduled'", (pid,))
        if fields["channel_key"]:
            daemon.plan_round(d, cfg(), log=lambda m: d.log("Scheduler", m))
    return project_out(d.project(pid), full=True)


@app.post("/api/projects/{pid}/open-folder")
def project_open_folder(pid: int, sub: str | None = None):
    p = db().project(pid)
    if sub in ("characters", "main", "others", "backgrounds"):
        from clipforge.bots import stickman as sm
        f = sm.folders(pipeline.project_dir(cfg(), p))
        path = f["main"].parent if sub == "characters" else f[sub]
    else:
        path = pipeline.folder(cfg(), p, sub) if sub else pipeline.project_dir(cfg(), p)
        path.mkdir(parents=True, exist_ok=True)
    drive.open_folder(str(path))
    return {"ok": True, "path": str(path)}


@app.post("/api/projects/{pid}/import-channel")
def project_import(pid: int, body: dict = Body(default={})):
    d = db()
    url = (body.get("channel_url") or "").strip()
    if url:
        d.update("projects", pid, channel_url=url)
    bg("import-channel", str(pid), *(["--url", url] if url else []),
       *([] if body.get("as_samples", True) else ["--no-samples"]))
    return {"started": True}


@app.post("/api/projects/{pid}/add-finished")
def project_add_finished(pid: int, body: dict = Body(...)):
    folder = (body.get("folder") or "").strip().strip('"')
    if not Path(folder).is_dir():
        raise HTTPException(400, f"Folder not found: {folder}")
    bg("add-finished", str(pid), folder, *(["--include-posted"] if body.get("include_posted") else []),
       *(["--start-from", body["start_from"]] if body.get("start_from") else []))
    return {"started": True}


@app.post("/api/projects/{pid}/copy-style")
def project_copy_style(pid: int, body: dict = Body(...)):
    """Apply another project's learned style (a style preset) to this project."""
    d = db()
    src = d.project(int(body["from_project"]))
    if not src.get("style_json"):
        raise HTTPException(400, "That project has no learned style yet.")
    d.update("projects", pid, style_json=src["style_json"])
    return project_out(d.project(pid), full=True)


# ============================================================ samples (style references)
def _pictured(row: dict) -> dict:
    """has_thumb: its small picture is really there (the file may have been deleted)."""
    t = row.pop("thumb")
    return dict(row, has_thumb=bool(t and Path(t).exists()))


@app.get("/api/projects/{pid}/samples")
def samples_list(pid: int):
    rows = db().q("SELECT id, url, path, status, error, title, thumb, created FROM samples WHERE project_id=? ORDER BY id DESC", (pid,))
    return [_pictured(dict(x, error=x["error"] and _why(x["error"]))) for x in rows]


@app.get("/api/samples")
def samples_all():
    return [_pictured(x) for x in db().q("SELECT s.id, s.project_id, p.name project_name, s.url, s.status, s.error, s.title, s.thumb "
                                         "FROM samples s JOIN projects p ON p.id=s.project_id ORDER BY s.id DESC LIMIT 500")]


@app.post("/api/projects/{pid}/samples")
def samples_add(pid: int, body: dict = Body(...)):
    n = pipeline.add_sample_links(db(), cfg(), pid, body.get("links", ""))
    if n:
        bg("samples", str(pid))
    return {"added": n}


@app.post("/api/projects/{pid}/samples/upload")
async def samples_upload(pid: int, files: list[UploadFile] = File(...)):
    p = db().project(pid)
    dest = pipeline.folder(cfg(), p, "samples")
    for f in files:
        name = Path(f.filename or "sample.mp4").name
        with open(dest / name, "wb") as out:
            while chunk := await f.read(4 * 1024 * 1024):
                out.write(chunk)
    n = pipeline.register_local_samples(db(), cfg(), pid)
    bg("samples", str(pid))
    return {"added": n}


@app.post("/api/projects/{pid}/samples/scan")
def samples_scan(pid: int):
    return {"added": pipeline.register_local_samples(db(), cfg(), pid)}


@app.post("/api/projects/{pid}/relearn")
def samples_relearn(pid: int):
    """Study the samples (again). What it knows now stays in use until the new result is there."""
    d = db()
    style = d.project(pid).get("style")
    if style:
        d.update("projects", pid, style_json=json.dumps(dict(style, signature=None)))  # else "nothing changed" ends it at once
    bg("samples", str(pid))
    return {"started": True}


@app.delete("/api/samples/{sid}")
def samples_delete(sid: int):
    d = db()
    s = d.one("SELECT * FROM samples WHERE id=?", (sid,))
    if not s:
        raise HTTPException(404, "Sample not found.")
    d.x("DELETE FROM samples WHERE id=?", (sid,))
    if s.get("path") and Path(s["path"]).exists():
        Path(s["path"]).unlink()
    return {"ok": True}


@app.get("/api/samples/{sid}/thumb")
def sample_thumb(sid: int):
    s = db().one("SELECT thumb FROM samples WHERE id=?", (sid,))
    if not s or not s["thumb"] or not Path(s["thumb"]).exists():
        raise HTTPException(404)
    return FileResponse(s["thumb"], headers={"Cache-Control": "max-age=86400"})


@app.get("/api/samples/{sid}/file")
def sample_file(sid: int):
    s = db().one("SELECT path FROM samples WHERE id=?", (sid,))
    if not s or not s["path"] or not Path(s["path"]).exists():
        raise HTTPException(404)
    return FileResponse(s["path"])


# ============================================================ clip generator (jobs)
@app.get("/api/projects/{pid}/jobs")
def jobs_list(pid: int):
    rows = db().q("SELECT j.*, (SELECT COUNT(*) FROM clips c WHERE c.job_id=j.id) clips FROM jobs j "
                  "WHERE project_id=? ORDER BY id DESC", (pid,))
    for r in rows:
        r["info"] = json.loads(r.pop("info_json")) if r.get("info_json") else None
        r["options"] = json.loads(r.pop("options_json")) if r.get("options_json") else None
        lines = [x for x in (r.get("error") or "").splitlines() if x.strip()]
        why = _why(lines[-1] if lines[0].startswith("Traceback") else lines[0]) if lines else ""
        r["why"] = why[:1].upper() + why[1:] or None
    return rows


@app.post("/api/jobs/{jid}/retry")
def job_retry(jid: int):
    """Go on with a search that failed or was cut off. The download and everything already found are kept."""
    d = db()
    j = d.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if not j:
        raise HTTPException(404, "This stream isn't here any more.")
    if j["status"] != "failed":
        raise HTTPException(400, "It's still being worked on." if j["status"] != "done" else "This one is finished.")
    d.update("jobs", jid, status="queued", stage="queued", error=None)
    bg("run-jobs", str(jid))
    return {"started": True}


@app.post("/api/projects/{pid}/jobs")
def jobs_create(pid: int, body: dict = Body(...)):
    d = db()
    urls = [u.strip() for u in (body.get("urls") or "").splitlines() if u.strip()]
    if not urls:
        raise HTTPException(400, "Paste at least one link or file path.")
    start = body.get("start")  # None | "after_last" | seconds
    ids = [d.insert("jobs", {"project_id": pid, "url": u, "status": "queued", "stage": "queued",
                             "created": time.time(),
                             "options_json": json.dumps({"start": start}) if start else None}) for u in urls]
    bg("run-jobs", *map(str, ids))
    return {"jobs": ids}


@app.get("/api/jobs/{jid}/source")
def job_source(jid: int):
    j = db().one("SELECT source_path FROM jobs WHERE id=?", (jid,))
    if not j or not j["source_path"] or not Path(j["source_path"]).exists():
        raise HTTPException(404, "The source video isn't on this computer.")
    return FileResponse(j["source_path"])


# ============================================================ videos
@app.get("/api/videos")
def videos_list(project: int | None = None, group: str | None = None, q: str | None = None,
                channel: str | None = None, limit: int = 300):
    d = db()
    sql, args = "SELECT * FROM clips WHERE 1=1", []
    if project:
        sql += " AND project_id=?"
        args.append(project)
    if channel:
        sql += " AND channel_key=?"
        args.append(channel)
    if group:
        sts = [k for k, v in STATUS_GROUP.items() if v in group.split(",")]
        sql += f" AND status IN ({','.join('?' * len(sts))})"
        args += sts
    if q:
        sql += " AND title LIKE ?"
        args.append(f"%{q}%")
    sql += " ORDER BY CASE WHEN status IN ('scheduled','uploaded') THEN publish_at END, " \
           "COALESCE(publish_at, created) DESC, score DESC LIMIT ?"
    args.append(limit)
    pmap = {p["id"]: p for p in d.q("SELECT id,name,color,kind,story_json FROM projects")}
    st = latest_stats()
    return [video_out(c, st, pmap) for c in d.q(sql, args)]


@app.get("/api/videos/{vid}")
def video_get(vid: int):
    d = db()
    c = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not c:
        raise HTTPException(404, "Video not found.")
    out = video_out(c, latest_stats(), {p["id"]: p for p in d.q("SELECT id,name,color,kind,story_json FROM projects")})
    out["history"] = d.q("SELECT hours, views, likes, comments, taken_at FROM stats WHERE clip_id=? "
                         "ORDER BY taken_at", (vid,))
    if c.get("job_id"):
        j = d.one("SELECT id, url, source_path, info_json FROM jobs WHERE id=?", (c["job_id"],))
        if j:
            info = json.loads(j["info_json"]) if j.get("info_json") else {}
            dur = None
            if j.get("source_path") and Path(j["source_path"]).exists():
                try:
                    dur = ff.probe(j["source_path"])["duration"]
                except Exception:
                    dur = None
            out["source"] = {"job_id": j["id"], "url": j["url"], "title": info.get("title"),
                             "duration": dur, "available": dur is not None}
    return out


@app.patch("/api/videos/{vid}")
def video_update(vid: int, body: dict = Body(...)):
    """Edit text/visibility/tags, change status (approve, reject, back to review) or the publish time."""
    d, c = db(), cfg()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip:
        raise HTTPException(404, "Video not found.")
    _free(clip)
    fields = {k: body[k] for k in ("title", "description", "visibility") if k in body}
    if "tags" in body:
        fields["tags_json"] = json.dumps(body["tags"])
    if "publish_at" in body:
        ts = float(body["publish_at"])
        if ts < time.time() + 10 * 60:
            raise HTTPException(400, "Pick a time at least 10 minutes from now.")
        if clip["status"] not in ("approved", "scheduled", "uploaded"):
            raise HTTPException(400, "Only approved or scheduled videos can be moved.")
        if clip.get("video_id"):
            try:
                publisher.reschedule(publisher.service(c, clip["channel_key"]), clip["video_id"], ts, c)
            except Exception as e:
                raise HTTPException(502, f"YouTube didn't accept the new time: {e}")
        fields.update(publish_at=ts, status="uploaded" if clip.get("video_id") else "scheduled",
                      slot_arm=learner.arm_of(datetime.fromtimestamp(ts, tz()), c["learner"]["block_hours"]),
                      note="time set by you")
    action = body.get("action")
    if action == "approve":
        if clip["status"] != "verified":
            raise HTTPException(400, "Only videos that passed the checks can be approved.")
        fields["status"] = "approved"
    elif action == "reject":
        if clip.get("video_id"):
            raise HTTPException(400, "This one is already on YouTube - remove it in YouTube Studio.")
        fields.update(status="rejected", publish_at=None)
    elif action == "unschedule":
        if clip.get("video_id"):
            raise HTTPException(400, "Already uploaded - change its time instead.")
        fields.update(status="verified", publish_at=None, slot_arm=None)
    elif action == "approve_script":
        fields["status"] = "script_ok"
    if "script" in body:
        old = json.loads(clip["script_json"] or "{}")
        new = {k: v for k, v in body["script"].items() if k != "drawn"}
        if [l.get("text") for l in new.get("lines", [])] == [l.get("text") for l in old.get("lines", [])]:
            new.update({k: old[k] for k in ("scenes", "review", "undo", "cards") if k in old})  # same words: the drawn scenes still fit
        else:
            new.pop("written", None)
        fields["script_json"] = json.dumps(new, ensure_ascii=False)
        fields["transcript"] = " ".join(l.get("text", "") for l in body["script"].get("lines", []))
    if fields:
        d.update("clips", vid, **fields)
    if clip.get("video_id") and any(k in body for k in ("title", "description", "tags")):
        try:
            nc = d.one("SELECT * FROM clips WHERE id=?", (vid,))
            publisher.update_metadata(publisher.service(c, clip["channel_key"]), clip["video_id"], nc["title"],
                                      nc["description"] or "", json.loads(nc["tags_json"] or "[]"),
                                      c["youtube"]["category_id"])
        except Exception as e:
            raise HTTPException(502, f"Saved here, but YouTube didn't take the change: {e}")
    if action == "approve":
        daemon.plan_round(d, c, log=lambda m: d.log("Scheduler", m))
    return video_get(vid)


@app.delete("/api/videos/{vid}")
def video_delete(vid: int):
    """Remove a script or video you don't need (not one that is on YouTube or being made)."""
    d = db()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip:
        raise HTTPException(404, "Video not found.")
    _free(clip)
    if clip.get("video_id"):
        raise HTTPException(400, "This one is on YouTube - remove it in YouTube Studio first.")
    if clip["status"] == "producing":
        raise HTTPException(400, "It's being made right now - try again when it's done.")
    d.x("DELETE FROM stats WHERE clip_id=?", (vid,))
    d.x("DELETE FROM clips WHERE id=?", (vid,))
    d.log("Studio", f"deleted '{clip['title']}'")
    return {"ok": True}


# ============================================================ stickman characters
@app.get("/api/projects/{pid}/stickman")
def stickman_cast(pid: int):
    from clipforge.bots import stickman as sm
    p = db().project(pid)
    pdir = pipeline.project_dir(cfg(), p)
    cast = sm.load_cast(pdir)
    have = sorted(cast["main"])
    return {"main": have, "main_files": sum(len(v) for v in cast["main"].values()),
            "mouth": sm.has_talking_frames(cast, "main") if cast["main"] else False,
            "missing": [r for r in sm.REACTIONS if r not in cast["main"]] if have else [],
            "others": sorted(cast["others"]), "backgrounds": sorted(cast["backgrounds"]),
            "reactions": sm.REACTIONS, "bg_color": (p.get("style") or {}).get("bg_color")}


def _stick_dir(pid: int, who: str) -> Path:
    from clipforge.bots import stickman as sm
    f = sm.folders(pipeline.project_dir(cfg(), db().project(pid)))
    if who not in f:
        raise HTTPException(400, "Unknown folder.")
    return f[who]


def _pictures_in(folder: Path, exts: set[str]) -> list[dict]:
    from clipforge.bots import stickman as sm
    out = []
    for f in sorted(folder.rglob("*"), key=lambda p: str(p).lower()):
        if f.is_file() and f.suffix.lower() in exts:
            rel = f.relative_to(folder).as_posix()
            r = sm.picture_reaction(f.stem)
            out.append({"file": rel, "reaction": r, "known": r in sm.REACTIONS, "part": r == "part",
                        "left": sm.facing_left(rel), "owner": f.parent.name if f.parent != folder else f.stem})
    return out


@app.get("/api/projects/{pid}/stickman/files")
def stickman_files(pid: int):
    from clipforge.bots import stickman as sm
    return {"main": _pictures_in(_stick_dir(pid, "main"), sm.PIC_EXT),
            "others": _pictures_in(_stick_dir(pid, "others"), sm.PIC_EXT),
            "backgrounds": _pictures_in(_stick_dir(pid, "backgrounds"), sm.BG_EXT),
            "reactions": sm.REACTIONS}


@app.post("/api/projects/{pid}/stickman/upload")
async def stickman_upload(pid: int, who: str = "main", files: list[UploadFile] = File(...)):
    """Your stickman pictures: a zip, or PNG files. Saved into the project's character folders."""
    import io
    import zipfile
    from clipforge.bots import stickman as sm
    dest = _stick_dir(pid, who)
    exts = sm.BG_EXT if who == "backgrounds" else sm.PIC_EXT
    saved, skipped = [], []

    def put(name: str, data: bytes):
        parts = [p for p in Path(name.replace("\\", "/")).parts if p not in ("", ".", "..") and ":" not in p]
        if not parts or any(p.startswith(".") or p == "__MACOSX" for p in parts):
            return
        if Path(parts[-1]).suffix.lower() not in exts:
            skipped.append(parts[-1])
            return
        # side characters keep their folder (Others/Khalid/angry.png); everything else goes flat
        rel = Path(*parts[-2:]) if who == "others" and len(parts) > 1 else Path(parts[-1])
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        saved.append(rel.as_posix())

    for f in files:
        data = await f.read()
        if (f.filename or "").lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for info in z.infolist():
                        if not info.is_dir():
                            put(info.filename, z.read(info))
            except zipfile.BadZipFile:
                raise HTTPException(400, f"{f.filename} isn't a zip file that can be opened.")
        else:
            put(f.filename or "picture.png", data)
    if not saved:
        need = "JPG or PNG pictures" if who == "backgrounds" else "transparent PNG pictures"
        raise HTTPException(400, f"No {need} found in what you added.")
    db().log(sm.NAME, f"added {len(saved)} picture(s) to {who}")
    return {"saved": saved, "skipped": skipped}


@app.get("/api/projects/{pid}/stickman/picture")
def stickman_picture(pid: int, who: str, file: str):
    import io
    from PIL import Image
    folder = _stick_dir(pid, who)
    p = (folder / file).resolve()
    if folder.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404, "Picture not found.")
    im = Image.open(p)
    im.thumbnail((240, 240))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png")


@app.post("/api/projects/{pid}/stickman/rename")
def stickman_rename(pid: int, body: dict = Body(...)):
    """Say which reaction a picture is (renames it to e.g. shocked.png)."""
    from clipforge.bots import stickman as sm
    folder = _stick_dir(pid, "main")
    src = (folder / str(body.get("file", ""))).resolve()
    r = sm.reaction_of(str(body.get("reaction", "")))
    if folder.resolve() not in src.parents or not src.is_file() or r not in sm.REACTIONS:
        raise HTTPException(400, "Pick one of the reactions.")
    taken = {f.name.lower() for f in folder.iterdir() if f.resolve() != src}  # Windows ignores case
    n, target = 1, folder / f"{r}{src.suffix.lower()}"
    while target.name.lower() in taken:
        n += 1
        target = folder / f"{r}_{n}{src.suffix.lower()}"
    src.rename(target)
    return {"file": target.name}


@app.delete("/api/projects/{pid}/stickman/picture")
def stickman_picture_delete(pid: int, who: str, file: str):
    folder = _stick_dir(pid, who)
    p = (folder / file).resolve()
    if folder.resolve() not in p.parents or not p.is_file():
        raise HTTPException(404, "Picture not found.")
    p.unlink()
    return {"ok": True}


@app.get("/api/projects/{pid}/stickman/preview")
def stickman_preview(pid: int, direction: str = "", text: str = "", n: int = 0):
    """One scene for a line of a script, drawn the way videos are: the director's idea, with your note followed."""
    from clipforge.bots import critic, director, look as looks, scenes as sc, stickman as sm, story as st, studio
    c, p = cfg(), db().project(pid)
    story = dict(p.get("story") or {}, look=looks.named(pipeline.folder(c, p, "style")))
    kit = studio.setup(c, sm.load_cast(pipeline.project_dir(c, p)), story, st.frame(story))
    line = " ".join((text or "Imagine this.").split())[:300]
    words = [{"word": w, "start": i * .33, "end": i * .33 + .3} for i, w in enumerate(line.split())]
    pics, look = sc.Pics(kit["clips"]).names, looks.Look.of(kit["look"])
    cut = {"start": 0.0, "end": max(1.6, len(words) * .33), "text": line, "words": words}
    plan = [director.clean(director.by_rules([cut], pics)[0], words, pics, 5) if not n else director.another(cut, n, line, pics)]
    note = direction.strip()
    if note and not sm.is_automatic(note):
        try:
            plan[0], _ = studio.change(plan, 0, note, words, pics, look, c, pipeline.writer_llm(c))
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, str(e)[:300])
    small = studio._small(kit["size"])
    with _draw_lock:
        stage = _stage(kit, small)
        plan, _ = critic.review(plan, stage, words, pics, log=lambda m: None)
        im = studio.picture(stage, plan, 0, plan[0]["dur"] * .75)
    r = _jpg(im)
    r.headers["Cache-Control"] = "no-store"
    return r


@app.post("/api/videos/bulk")
def videos_bulk(body: dict = Body(...)):
    d, c = db(), cfg()
    ids = [int(i) for i in body.get("ids", [])]
    action = body.get("action")
    done, made = 0, []
    for i in ids:
        clip = d.one("SELECT id, status, video_id, progress_note FROM clips WHERE id=?", (i,))
        if not clip or daemon.uploading(c, clip):
            continue
        if action == "approve" and clip["status"] == "verified":
            d.update("clips", i, status="approved")
            done += 1
        elif action == "reject" and not clip["video_id"] and clip["status"] not in ("posted",):
            d.update("clips", i, status="rejected", publish_at=None)
            done += 1
        elif action == "produce" and clip["status"] == "script_ok" and not _waiting(clip):
            d.update("clips", i, progress=0, progress_note=daemon.WAITING, note=None)
            made.append(i)
            done += 1
        elif action == "remake" and not clip["video_id"] and clip["status"] not in ("producing", "posted") and not _waiting(clip):
            sc = d.one("SELECT script_json FROM clips WHERE id=?", (i,))["script_json"]
            sc = {k: v for k, v in json.loads(sc).items() if k not in ("scenes", "review", "undo", "cards")} if sc else None  # planned afresh
            d.update("clips", i, status="script_ok", publish_at=None, slot_arm=None, progress=0, progress_note=daemon.WAITING, note=None, **({"script_json": json.dumps(sc, ensure_ascii=False)} if sc else {}))
            made.append(i)
            done += 1
        elif action == "delete" and not clip["video_id"] and clip["status"] != "producing":
            d.x("DELETE FROM stats WHERE clip_id=?", (i,))
            d.x("DELETE FROM clips WHERE id=?", (i,))
            done += 1
    if action == "approve":
        daemon.plan_round(d, c, log=lambda m: d.log("Scheduler", m))
    if made:
        bg("produce", *map(str, made))
    if action == "delete" and done:
        d.log("Studio", f"deleted {done} video(s)")
    return {"done": done, "skipped": len(ids) - done}


@app.post("/api/videos/{vid}/publish-now")
def video_publish_now(vid: int):
    d, c = db(), cfg()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip or clip["status"] not in ("verified", "approved", "scheduled"):
        raise HTTPException(400, "Only approved or scheduled videos can be uploaded now.")
    if not clip["channel_key"]:
        raise HTTPException(400, "This project has no channel yet - choose one in the project's Settings.")
    if clip["channel_key"] not in publisher.channels(c):
        raise HTTPException(400, f"Channel '{clip['channel_key']}' isn't connected.")
    _free(clip)
    most = c["youtube"]["uploads_per_day"]
    if d.uploads_today(datetime.now(tz()).strftime("%Y-%m-%d")) >= most:
        raise HTTPException(400, f"Today's {most} uploads are used up. It can go up tomorrow, or raise “Uploads a day” in Settings.")
    live = (d.project(clip["project_id"]).get("upload_mode") or "ahead") == "live"
    seen = clip.get("visibility") or "public"
    when = f"It stays {seen}" if seen != "public" else "It's public as soon as it's up" if live else "It goes public in about 15 minutes"
    at = time.time() + 15 * 60
    d.update("clips", vid, status="scheduled", publish_at=at, note=f"Sent with Upload now. {when}.",
             slot_arm=learner.arm_of(datetime.fromtimestamp(at, tz()), c["learner"]["block_hours"]))  # its hour teaches too
    bg("upload", str(vid))
    return {**video_get(vid), "said": f"Uploading now. {when}"}


@app.post("/api/videos/{vid}/retry")
def video_retry(vid: int):
    d = db()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip:
        raise HTTPException(404)
    if clip["status"] == "failed" and clip.get("job_id"):
        raise HTTPException(400, "This one failed its checks - fix it in the editor and render again.")
    _free(clip)
    d.update("clips", vid, status="approved", publish_at=None, note=None)
    daemon.plan_round(d, cfg(), log=lambda m: d.log("Scheduler", m))
    return video_get(vid)


@app.post("/api/videos/{vid}/render")
def video_render(vid: int, body: dict = Body(...)):
    """Re-cut a generated clip from its source with new in/out points and look."""
    clip = db().one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip or not clip.get("job_id"):
        raise HTTPException(400, "Only clips cut by Chaantra from a source can be re-rendered.")
    s, e = float(body.get("start", clip["start"])), float(body.get("end", clip["end"]))
    if e - s < 3 or e - s > 180:
        raise HTTPException(400, "A Short must be between 3 seconds and 3 minutes.")
    _free(clip)
    if clip["status"] == "candidate":
        raise HTTPException(400, "It's being cut right now. Wait until it's done.")
    db().update("clips", vid, status="candidate", publish_at=None, slot_arm=None, note="rendering…")
    bg("rerender", str(vid), json.dumps(body))
    return {"started": True}


@app.get("/api/videos/{vid}/transcript")
def video_transcript(vid: int, pad: float = 20):
    d = db()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip or not clip.get("job_id"):
        return {"words": []}
    j = d.one("SELECT * FROM jobs WHERE id=?", (clip["job_id"],))
    tr = Path(j["source_path"] or "").parent / "transcript.json"
    if not tr.exists():
        return {"words": []}
    from clipforge.media.transcribe import words_between
    segs = json.loads(tr.read_text(encoding="utf-8"))
    return {"words": words_between(segs, max(0, clip["start"] - pad), clip["end"] + pad)}


@app.get("/api/videos/{vid}/file")
def video_file(vid: int, download: bool = False):
    c = db().one("SELECT path, title FROM clips WHERE id=?", (vid,))
    if not c or not c["path"] or not Path(c["path"]).exists():
        raise HTTPException(404, "The video file isn't on this computer.")
    name = None
    if download:
        name = "".join(ch for ch in (c["title"] or "clip") if ch.isalnum() or ch in " -_")[:60].strip() + ".mp4"
    return FileResponse(c["path"], filename=name)


@app.get("/api/videos/{vid}/thumb")
def video_thumb(vid: int):
    c = db().one("SELECT thumb FROM clips WHERE id=?", (vid,))
    if not c or not c["thumb"] or not Path(c["thumb"]).exists():
        raise HTTPException(404)
    return FileResponse(c["thumb"], headers={"Cache-Control": "max-age=3600"})


# ============================================================ story studio
@app.post("/api/projects/{pid}/scripts")
def scripts_write(pid: int, body: dict = Body(...)):
    p = db().project(pid)
    topic = (body.get("topic") or "").strip()
    if not topic:
        raise HTTPException(400, "Give a topic.")
    bg("write-scripts", "--project", p["name"], "--topic", topic, "--count", str(int(body.get("count", 10))))
    return {"started": True}


@app.post("/api/projects/{pid}/scripts/own")
def scripts_own(pid: int, body: dict = Body(...)):
    """Add a script you wrote yourself; it goes straight to 'approved script', ready to produce."""
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Paste or write the script first.")
    try:
        cid = pipeline.add_own_script(db(), cfg(), pid, body.get("title") or "", text, body.get("description") or "")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return video_out(db().one("SELECT * FROM clips WHERE id=?", (cid,)))


@app.post("/api/projects/{pid}/scripts/own-voiceover")
async def scripts_own_voiceover(pid: int, file: UploadFile = File(...), title: str = Form(""), text: str = Form(""),
                                description: str = Form("")):
    """Your voiceover file (+ optional script): scenes, footage and captions are timed to the recording."""
    import tempfile
    ext = Path(file.filename or "voice.mp3").suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus", ".webm", ".mp4"):
        raise HTTPException(400, "Use an audio file: mp3, wav, m4a, aac, ogg, flac or opus.")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / Path(file.filename or f"voice{ext}").name
        with open(tmp, "wb") as out:
            while chunk := await file.read(4 * 1024 * 1024):
                out.write(chunk)
        try:
            cid = pipeline.add_own_script(db(), cfg(), pid, title or "", text or "", description or "", voiceover=str(tmp))
        except ValueError as e:
            raise HTTPException(400, str(e))
    return video_out(db().one("SELECT * FROM clips WHERE id=?", (cid,)))


@app.post("/api/videos/{vid}/script/rewrite")
def script_rewrite(vid: int, body: dict = Body(...)):
    """Ask the writer to change a script ("add humour", "stronger hook"...). Returns a proposal; nothing is saved."""
    from clipforge.bots import story as st
    d, c = db(), cfg()
    clip = d.one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip or not clip.get("script_json"):
        raise HTTPException(404, "Script not found.")
    ask = (body.get("instruction") or "").strip()
    if not ask:
        raise HTTPException(400, "Say what to change.")
    script = json.loads(clip["script_json"])
    if body.get("lines"):  # the version on screen, including unsaved edits
        script = dict(script, lines=body["lines"], title=body.get("title") or script.get("title"))
    project = d.project(clip["project_id"])
    try:
        return st.rewrite_script(script, ask, project.get("story") or {}, c)
    except RuntimeError as e:
        if "ANTHROPIC_API_KEY" in str(e):
            raise HTTPException(503, "The AI writer isn't set up yet - add your Anthropic key, or choose Ollama, "
                                     "in Settings → Integrations.")
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(502, str(e))


# ============================================================ voices (text to speech)
EDGE_VOICES = {
    "English": {"en-US-AndrewMultilingualNeural": "Andrew (warm male)", "en-US-BrianMultilingualNeural": "Brian (documentary)",
                "en-US-AvaMultilingualNeural": "Ava (female)", "en-GB-RyanNeural": "Ryan (British)"},
    "Urdu": {"ur-PK-AsadNeural": "Asad (male)", "ur-PK-UzmaNeural": "Uzma (female)"},
    "Hindi": {"hi-IN-MadhurNeural": "Madhur (male)", "hi-IN-SwaraNeural": "Swara (female)"},
}


@app.get("/api/tts/voices")
def tts_voices():
    """Voices for both engines: your Voiceover Tool (if running, its full list) and Edge."""
    return {"voiceover": voiceover.voices(cfg()), "edge": EDGE_VOICES}


@app.get("/api/voiceover/status")
def voiceover_status():
    return voiceover.status(cfg())


@app.post("/api/voiceover/start")
def voiceover_start():
    import threading
    c = cfg()
    if voiceover.info(c):
        return {"running": True}
    threading.Thread(target=lambda: _safe(lambda: voiceover.ensure_running(c, log=lambda m: db().log("Narrator", m))),
                     daemon=True).start()
    return {"running": False, "starting": True}


def _safe(fn):
    try:
        fn()
    except Exception as e:
        db().log("Narrator", str(e), level="error")


@app.post("/api/tts/preview")
def tts_preview(body: dict = Body(...)):
    """Hear a voice before choosing it. Voiceover Tool lines come back as WAV, Edge as MP3."""
    text = (body.get("text") or "").strip()[:400] or "This is how your narration will sound."
    voice = body.get("voice") or ""
    try:
        if body.get("engine") == "edge":
            import tempfile
            from clipforge.bots import story as st
            with tempfile.TemporaryDirectory() as d:
                mp3 = Path(d) / "p.mp3"
                st.edge_tts_line(text, voice, body.get("rate") or "+0%", str(mp3))
                return Response(mp3.read_bytes(), media_type="audio/mpeg")
        wav = voiceover.synth(cfg(), text, voice, float(body.get("speed") or 1.0), body.get("emotion") or None,
                              log=lambda m: db().log("Narrator", m))
        return Response(wav, media_type="audio/wav")
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(502, f"Couldn't make the sample: {e}")


# ============================================================ calendar / timetable
@app.get("/api/calendar")
def calendar(start: float, end: float, project: int | None = None, channel: str | None = None):
    d = db()
    sql = ("SELECT * FROM clips WHERE publish_at>=? AND publish_at<? AND status IN "
           "('approved','scheduled','uploaded','posted','stuck_private')")
    args: list = [start, end]
    if project:
        sql += " AND project_id=?"
        args.append(project)
    if channel:
        sql += " AND channel_key=?"
        args.append(channel)
    pmap = {p["id"]: p for p in d.q("SELECT id,name,color,kind,story_json FROM projects")}
    st = latest_stats()
    return [video_out(c, st, pmap) for c in d.q(sql + " ORDER BY publish_at", args)]


@app.post("/api/schedule/plan")
def schedule_plan():
    d = db()
    n = daemon.plan_round(d, cfg(), log=lambda m: d.log("Scheduler", m))
    return {"planned": n}


@app.post("/api/schedule/run")
def schedule_run():
    bg("scheduler", "--once")
    return {"started": True}


@app.get("/api/schedule/preview")
def schedule_preview(project: int, n: int = 14):
    """What the next n slots would be, without booking anything."""
    d, c = db(), cfg()
    p = d.project(project)
    taken = [r["publish_at"] for r in d.q("SELECT publish_at FROM clips WHERE channel_key=? AND "
                                          "publish_at>?", (p["channel_key"], time.time()))]
    lc = dict(c["learner"], horizon_days=30)
    tt = p.get("timetable")
    slots = learner.plan_timetable(tt, n, lc, taken=taken) if tt and tt.get("enabled") else \
        learner.plan(d, p["channel_key"], n, lc, taken=taken)
    return [{"publish_at": ts, "slot": arm} for ts, arm in slots]


# ============================================================ channels
@app.get("/api/channels")
def channels_list():
    d, c = db(), cfg()
    reg = publisher.channels(c)
    keys = sorted(set(reg) | {r["channel_key"] for r in d.q("SELECT DISTINCT channel_key FROM projects") if r["channel_key"]})
    out = []
    for k in keys:
        info = reg.get(k, {})
        out.append({
            "key": k, "connected": k in reg, **{x: info.get(x) for x in
                                                ("id", "title", "handle", "thumbnail", "subscribers",
                                                 "videos", "views", "connected", "refreshed")},
            "token": (Path(c["paths"]["secrets"]) / "tokens" / f"{k}.json").exists(),
            "projects": d.q("SELECT id, name FROM projects WHERE channel_key=?", (k,)),
        })
    return out


@app.post("/api/channels/{key}/connect")
def channel_connect(key: str):
    if not (Path(cfg()["paths"]["secrets"]) / "client_secret.json").exists():
        raise HTTPException(400, "secrets/client_secret.json is missing (README step 3).")
    bg("connect", key)
    return {"started": True}


@app.post("/api/channels/{key}/refresh")
def channel_refresh(key: str):
    c = cfg()
    try:
        info = publisher.channel_info(publisher.service(c, key))
    except publisher.NotConnected as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"YouTube didn't answer: {e}")
    publisher.save_channel_info(c, key, info)
    return info


@app.delete("/api/channels/{key}")
def channel_disconnect(key: str):
    publisher.disconnect(cfg(), key)
    return {"ok": True}


# ============================================================ analytics
@app.get("/api/analytics")
def analytics(project: int | None = None, channel: str | None = None, days: int = 60):
    d = db()
    where, args = "c.video_id IS NOT NULL", []
    if project:
        where += " AND c.project_id=?"
        args.append(project)
    if channel:
        where += " AND c.channel_key=?"
        args.append(channel)
    vids = [_pictured(x) for x in d.q(
               f"SELECT c.id, c.title, c.publish_at, c.project_id, c.channel_key, c.slot_arm, "
               f"c.length_bucket, c.moment_type, c.thumb, (SELECT MAX(views) FROM stats s WHERE s.clip_id=c.id) views, "
               f"(SELECT MAX(likes) FROM stats s WHERE s.clip_id=c.id) likes FROM clips c WHERE {where} "
               f"ORDER BY c.publish_at", args)]
    zone = tz()
    since = time.time() - days * 86400
    per_day: dict = {}
    for v in vids:
        if not v["publish_at"] or v["publish_at"] < since:
            continue
        day = datetime.fromtimestamp(v["publish_at"], zone).strftime("%Y-%m-%d")
        e = per_day.setdefault(day, {"day": day, "uploads": 0, "views": 0})
        e["uploads"] += 1
        e["views"] += v["views"] or 0
    by_hour: dict = {}
    for v in vids:
        if v["publish_at"]:
            h = datetime.fromtimestamp(v["publish_at"], zone).hour
            e = by_hour.setdefault(h, {"hour": h, "videos": 0, "views": 0})
            e["videos"] += 1
            e["views"] += v["views"] or 0
    top = sorted(vids, key=lambda v: v["views"] or 0, reverse=True)[:10]
    days_with = len({datetime.fromtimestamp(v["publish_at"], zone).date() for v in vids
                     if v["publish_at"] and v["publish_at"] >= since})
    # this period next to the one before it, and views at the same age so older videos get no head start
    checks: dict = {}
    for r in d.q("SELECT clip_id, hours, views FROM stats"):
        checks.setdefault(r["clip_id"], []).append(r)
    lcfg = cfg()["learner"]
    for v in vids:
        v["day1"] = learner.same_age(checks.get(v["id"], []), lcfg)

    def mid(xs):
        xs = sorted(x for x in xs if x is not None)
        return round((xs[(len(xs) - 1) // 2] + xs[len(xs) // 2]) / 2) if xs else None

    def told(list_):
        return {"videos": len(list_), "views": sum(v["views"] or 0 for v in list_), "likes": sum(v["likes"] or 0 for v in list_),
                "typical": mid([v["views"] for v in list_]), "day1": mid([v["day1"] for v in list_]),
                "posting_days": len({datetime.fromtimestamp(v["publish_at"], zone).date() for v in list_})}
    dated = [v for v in vids if v["publish_at"]]
    period = [v for v in dated if v["publish_at"] >= since]
    before = [v for v in dated if since - days * 86400 <= v["publish_at"] < since]
    heat: dict = {}
    for v in dated:
        t = datetime.fromtimestamp(v["publish_at"], zone)
        e = heat.setdefault((t.weekday(), t.hour), {"day": t.weekday(), "hour": t.hour, "videos": 0, "views": 0})
        e["videos"] += 1
        e["views"] += v["views"] or 0
    pmap = {p["id"]: p for p in d.q("SELECT id, name, color, kind, story_json FROM projects")}
    return {
        "videos": len(vids), "views": sum(v["views"] or 0 for v in vids),
        "likes": sum(v["likes"] or 0 for v in vids),
        "per_day": [per_day[k] for k in sorted(per_day)],
        "by_hour": [by_hour.get(h, {"hour": h, "videos": 0, "views": 0}) for h in range(24)],
        "top": top, "consistency": round(days_with / max(1, days), 3),
        "median_views": sorted(v["views"] or 0 for v in vids)[len(vids) // 2] if vids else 0,
        "period": told(period), "before": told(before) if before else None, "same_age_hours": lcfg["reward_hours"],
        "line": [{"id": v["id"], "title": v["title"], "publish_at": v["publish_at"], "views": v["views"] or 0, "day1": v["day1"],
                  "project_id": v["project_id"], "has_thumb": bool(v["has_thumb"]), "wide": _wide(pmap.get(v["project_id"]))} for v in period],
        "heat": [heat[k] for k in sorted(heat)],
        "projects": [dict(id=i, name=p["name"], color=p["color"], kind=p["kind"], **told([v for v in period if v["project_id"] == i]))
                     for i, p in pmap.items() if any(v["project_id"] == i for v in period)],
    }


@app.get("/api/learning/{channel}")
def learning(channel: str):
    s = learner.summary(db(), channel, cfg()["learner"])
    return s


# ============================================================ settings / integrations
EDITABLE = {
    ("precision", None): str, ("learner", "timezone"): str, ("learner", "max_per_day"): int,
    ("learner", "min_gap_hours"): float, ("youtube", "uploads_per_day"): int,
    ("youtube", "category_id"): str, ("youtube", "made_for_kids"): bool, ("schedule", "upload_ahead_hours"): int,
    ("story", "llm"): str, ("story", "anthropic_model"): str, ("story", "ollama_model"): str,
    ("story", "anthropic_api_key"): str, ("story", "pexels_api_key"): str,
    ("drive", "enabled"): bool, ("cookies", "from_browser"): str, ("paths", "projects"): str,
    ("edit", "caption_font"): str, ("edit", "crf"): int, ("voiceover", "dir"): str,
}


@app.get("/api/settings")
def settings_get():
    c = cfg()
    out = {}
    for (sec, key), _ in EDITABLE.items():
        v = c.get(sec) if key is None else (c.get(sec) or {}).get(key)
        if key and "api_key" in key:
            v = bool(v or os.environ.get(key.upper()))
        out[sec if key is None else f"{sec}.{key}"] = v
    return out


@app.patch("/api/settings")
def settings_set(body: dict = Body(...)):
    for k, v in body.items():
        sec, _, key = k.partition(".")
        typ = EDITABLE.get((sec, key or None))
        if not typ:
            raise HTTPException(400, f"{k} can't be changed here")
        if key:
            config.save_ui_setting(sec, key, typ(v) if v is not None and v != "" else None)
        else:
            ui = ROOT / "ui_settings.yaml"
            import yaml
            data = (yaml.safe_load(ui.read_text(encoding="utf-8")) or {}) if ui.exists() else {}
            data[sec] = typ(v)
            ui.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return settings_get()


_card: list = []  # the name of the graphics card, looked up once


def graphics_card() -> str | None:
    """Its name from the driver. (Loading the AI library just to ask takes ten seconds and a lot of memory.)"""
    if not _card:
        name = None
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, timeout=6,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            name = (r.stdout.strip().splitlines() or [""])[0].strip() if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            pass
        _card.append(name or None)
    return _card[0]


@app.get("/api/integrations")
def integrations():
    c = cfg()
    secret = (Path(c["paths"]["secrets"]) / "client_secret.json").exists()
    import shutil
    from clipforge.bots import story as story_bot
    return {
        "youtube": {"client_secret": secret, "channels": len(publisher.channels(c))},
        "drive": {"connected": drive.connected(c), "enabled": bool(c["drive"]["enabled"])},
        "pexels": bool(c["story"].get("pexels_api_key") or os.environ.get("PEXELS_API_KEY")),
        "writer": dict(zip(("ready", "missing"), story_bot.ai_ready(c)), llm=c["story"]["llm"], eyes=pipeline.writer_eyes(c) is not None),
        "ffmpeg": bool(shutil.which("ffmpeg")), "gpu": graphics_card(), "voiceover": voiceover.status(c),
    }


@app.post("/api/integrations/test-ai")
def test_ai():
    """One tiny question to the AI you chose, so you know it really works."""
    from clipforge.bots import story as st
    c = cfg()
    ok, missing = st.ai_ready(c)
    if not ok:
        raise HTTPException(400, missing + ".")
    try:
        said = st.call_llm('Answer with only this JSON: {"ok": true}', c, 40)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"It didn't answer: {str(e)[:300]}")
    return {"ok": True, "said": said.strip()[:80]}


_pull: dict = {}  # the free AI's model being downloaded: {state, share, error}


@app.get("/api/integrations/ollama")
def ollama_state():
    """What the free local AI still needs, so it can be set up without typing commands."""
    from clipforge.bots import story as st
    c = cfg()
    c["story"]["llm"] = "ollama"
    ok, missing = st.ai_ready(c)
    return {"ready": ok, "needs": "" if ok else "app" if "isn't running" in missing else "model", "missing": missing, "model": c["story"]["ollama_model"], "download": dict(_pull)}


@app.post("/api/integrations/ollama/download")
def ollama_download():
    """Fetch the model through Ollama itself; the page follows along."""
    import threading
    import urllib.request
    if _pull.get("state") == "working":
        return dict(_pull)
    st = cfg()["story"]
    if ollama_state()["needs"] == "app":
        raise HTTPException(400, "Start Ollama first.")
    _pull.clear()
    _pull.update(state="working", share=0.0)

    def run():
        try:
            req = urllib.request.Request(f"{st['ollama_url'].rstrip('/')}/api/pull", data=json.dumps({"model": st["ollama_model"]}).encode(), headers={"content-type": "application/json"})
            with urllib.request.urlopen(req, timeout=600) as r:
                for line in r:
                    d = json.loads(line or b"{}")
                    if d.get("error"):
                        raise RuntimeError(d["error"])
                    if d.get("total", 0) > 10 ** 7:  # the big file; the rest are small notes
                        _pull["share"] = round((d.get("completed") or 0) / d["total"], 3)
            _pull.update(state="done", share=1.0)
        except Exception as e:  # noqa: BLE001
            _pull.update(state="failed", error=str(e)[:200])
    threading.Thread(target=run, daemon=True).start()
    return dict(_pull)


@app.post("/api/drive/connect")
def drive_connect():
    bg("connect-drive")
    return {"started": True}


@app.post("/api/drive/sync")
def drive_sync():
    bg("sync-drive")
    return {"started": True}


# ============================================================ scenes of a drawn video

_draw_lock = threading.Lock()  # one drawing at a time: the pen's look is shared
_stages: dict = {}


def _script(vid: int) -> tuple[dict, dict]:
    clip = db().one("SELECT * FROM clips WHERE id=?", (vid,))
    if not clip:
        raise HTTPException(404, "Video not found.")
    return clip, json.loads(clip["script_json"] or "{}")


def _drawn(clip: dict) -> tuple[dict, dict, Path]:
    """Project, drawing kit and work folder of a drawn video."""
    from clipforge.bots import look as looks, stickman as sm, story as st, studio
    c, d = cfg(), db()
    p = d.project(clip["project_id"])
    story = dict(p.get("story") or {}, look=looks.named(pipeline.folder(c, p, "style")))
    return p, studio.setup(c, sm.load_cast(pipeline.project_dir(c, p)), story, st.frame(story)), pipeline.folder(c, p, "work") / f"story_{clip['id']}"


def _stage(kit: dict, small: tuple):
    from clipforge.bots import studio
    k = json.dumps([kit, small], sort_keys=True)
    if k not in _stages:
        if len(_stages) > 5:
            _stages.clear()
        _stages[k] = studio.stage_for(kit, small)
    return _stages[k]


def _jpg(im) -> Response:
    import cv2
    return Response(cv2.imencode(".jpg", cv2.cvtColor(im, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 86])[1].tobytes(),
                    media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


def _spoken(work: Path) -> list[dict]:
    f = work / "nar.json"
    if not f.exists():
        raise HTTPException(400, "This video was made before scenes could be changed. Press Make again once, then they can.")
    return json.loads(f.read_text(encoding="utf-8"))["words"]


@app.get("/api/videos/{vid}/scenes")
def scenes_list(vid: int):
    import hashlib
    from clipforge.bots import look as looks
    clip, script = _script(vid)
    p = db().project(clip["project_id"])
    lk = json.dumps(looks.named(pipeline.folder(cfg(), p, "style")), sort_keys=True) if p.get("kind") == "story" else ""
    changed = {i for i, _ in script.get("undo") or []}
    found = {}
    for f in script.get("review") or []:
        found.setdefault(f["scene"] - 1, []).append(f"{f['problem']}: {f['fixed']}")
    return {"changed": len(changed), "fixed": len(script.get("review") or []), "scenes": [
        {"i": i, "start": s["start"], "end": s["end"], "text": s["text"], "set": s.get("set"), "changed": i in changed, "ai": s.get("by") == "ai", "fixed": found.get(i, []),
         "key": hashlib.sha1((json.dumps(s, sort_keys=True) + lk).encode()).hexdigest()[:12]} for i, s in enumerate(script.get("scenes") or [])]}


@app.get("/api/videos/{vid}/scenes/{i}/still")
def scene_still(vid: int, i: int):
    from clipforge.bots import studio
    clip, script = _script(vid)
    plan = script.get("scenes") or []
    if not 0 <= i < len(plan):
        raise HTTPException(404)
    _, kit, _ = _drawn(clip)
    s = plan[i]
    wide = kit["size"][0] >= kit["size"][1]
    with _draw_lock:
        if s.get("set"):
            stage = _stage(kit, tuple(kit["size"]))
            studio._K["stage"] = stage
            im = studio.picture(stage, plan, i, min(12.4, s["dur"] * .4))
        else:
            im = studio.picture(_stage(kit, (640, 360) if wide else (360, 640)), plan, i, s["start"] + s["dur"] * .75)
    import cv2
    return _jpg(cv2.resize(im, (480, 270) if wide else (270, 480), interpolation=cv2.INTER_AREA))


@app.post("/api/videos/{vid}/scenes/{i}/change")
def scene_change(vid: int, i: int, body: dict = Body(...)):
    """Restage one scene the way it was asked for. The video itself changes when you apply it."""
    from clipforge.bots import critic, look as looks, scenes as sc, studio
    clip, script = _script(vid)
    plan = script.get("scenes") or []
    wish = (body.get("wish") or "").strip()
    if not 0 <= i < len(plan):
        raise HTTPException(404, "There is no such scene.")
    if not wish:
        raise HTTPException(400, "Say what to change.")
    if clip.get("video_id"):
        raise HTTPException(400, "This video is already on YouTube, so it can't be changed.")
    if clip["status"] == "producing":
        raise HTTPException(400, "It's being made right now. Change scenes when it's done.")
    _, kit, work = _drawn(clip)
    words, c = _spoken(work), cfg()
    pics = sc.Pics(kit["clips"]).names
    try:
        new, did = studio.change(plan, i, wish, words, pics, looks.Look.of(kit["look"]), c, pipeline.writer_llm(c))
    except ValueError as e:
        raise HTTPException(400, str(e))
    with _draw_lock:  # the same checks every scene gets
        one, found = critic.review([new], _stage(kit, studio._small(kit["size"])), words, pics, log=lambda m: None)
    clip, script = _script(vid)  # it may have changed while the AI was thinking
    script["undo"] = ((script.get("undo") or []) + [[i, script["scenes"][i]]])[-30:]
    script["scenes"][i] = one[0]
    db().update("clips", vid, script_json=json.dumps(script, ensure_ascii=False))
    return {"did": did, "scene": i, "checked": [f["fixed"] for f in found]}


@app.post("/api/videos/{vid}/scenes/undo")
def scene_undo(vid: int):
    clip, script = _script(vid)
    if not script.get("undo"):
        raise HTTPException(400, "There is no change to take back.")
    i, old = script["undo"].pop()
    script["scenes"][i] = old
    db().update("clips", vid, script_json=json.dumps(script, ensure_ascii=False))
    return {"scene": i, "did": f"Scene {i + 1} is back to how it was."}


def _make_again(vid: int, keep: bool, new_opening: bool = False) -> dict:
    clip, script = _script(vid)
    if clip.get("video_id"):
        raise HTTPException(400, "This video is already on YouTube, so it can't be made again.")
    if clip["status"] == "producing" or _waiting(clip):
        raise HTTPException(400, "It's already being made.")
    _free(clip)
    if not keep:
        script = {k: v for k, v in script.items() if k not in ("scenes", "review", "undo", "cards")}
        if new_opening:
            script["own_opening"] = False
    db().update("clips", vid, status="script_ok", publish_at=None, slot_arm=None, progress=0, progress_note=daemon.WAITING, note=None, script_json=json.dumps(script, ensure_ascii=False))
    bg("produce", str(vid))
    return {"started": True}


@app.post("/api/videos/{vid}/scenes/apply")
def scenes_apply(vid: int):
    return _make_again(vid, True)


@app.post("/api/videos/{vid}/scenes/replan")
def scenes_replan(vid: int, body: dict = Body(default={})):
    return _make_again(vid, False, bool(body.get("new_opening")))


# ============================================================ looks (drawing styles)
DEMO = {"start": 0.0, "end": 3.0, "dur": 3.0, "text": "", "seed": 4, "place": "town", "cam": "push", "in": "cut", "things": [
    {"kind": "flag", "side": "quraysh", "x": .8, "size": 5, "do": "pop", "at": 0}, {"kind": "crowd", "side": "people", "n": 3, "x": .56, "size": 3.8, "do": "talk", "at": 0},
    {"kind": "narrator", "x": .22, "size": 7.4, "pose": "point_right", "at": 0}]}


@app.get("/api/projects/{pid}/look")
def look_get(pid: int):
    from clipforge.bots import look as looks
    s = looks.shelf(pipeline.folder(cfg(), db().project(pid), "style"))
    job = s["job"]
    if job and job.get("state") == "working" and time.time() - job.get("at", 0) > 1800:
        job = dict(job, state="failed", error="It stopped before it finished. Try again.")
    return {"current": s["current"], "job": job, "looks": [{"key": k, "name": v.name, "copied": False, "notes": []} for k, v in looks.PRESETS.items()]
            + [{"key": k, "name": v.get("name") or "Copied style", "copied": True, "notes": v.get("notes") or [], "source": v.get("source")} for k, v in s["looks"].items()]}


@app.post("/api/projects/{pid}/look")
def look_set(pid: int, body: dict = Body(...)):
    """{"use": key} picks a look; {"copy": link or file} learns one from a video; {"forget": key} removes a copied one."""
    from clipforge.bots import look as looks
    f = pipeline.folder(cfg(), db().project(pid), "style")
    s = looks.shelf(f)
    if body.get("copy"):
        src = str(body["copy"]).strip().strip('"')
        if not src.startswith(("http://", "https://")) and not Path(src).is_file():
            raise HTTPException(400, "Paste a link to a video, or the full path of a video file.")
        looks.keep(f, job={"source": src, "state": "working", "at": time.time()})
        bg("learn-look", str(pid), src)
        return {"started": True}
    if body.get("forget"):
        looks.keep(f, looks={k: v for k, v in s["looks"].items() if k != body["forget"]}, current="doodle" if s["current"] == body["forget"] else s["current"])
    elif body.get("use") in looks.PRESETS or body.get("use") in s["looks"]:
        looks.keep(f, current=body["use"], job=None if (s["job"] or {}).get("state") == "failed" else s["job"])
    else:
        raise HTTPException(400, "There is no look with that name.")
    return look_get(pid)


@app.post("/api/projects/{pid}/look/file")
async def look_file(pid: int, file: UploadFile = File(...)):
    """Copy the style of a video file from this computer. It is kept with the project's samples."""
    name = re.sub(r"[^\w .()-]+", "_", Path(file.filename or "").name).strip()
    if Path(name).suffix.lower() not in (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"):
        raise HTTPException(400, "Choose a video file (mp4, mov, mkv, webm).")
    dest = pipeline.folder(cfg(), db().project(pid), "samples") / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as f:
        while part := await file.read(1 << 20):
            f.write(part)
    return look_set(pid, {"copy": str(dest)})


@app.get("/api/projects/{pid}/look/{key}/picture")
def look_picture(pid: int, key: str):
    """The same small scene, with your stickman, drawn in this look."""
    from clipforge.bots import look as looks, stickman as sm, studio
    from clipforge.bots.doodle import finish
    c, p = cfg(), db().project(pid)
    kit = studio.setup(c, sm.load_cast(pipeline.project_dir(c, p)), {"look": looks.named(pipeline.folder(c, p, "style"), key)}, (640, 360))
    with _draw_lock:
        return _jpg(finish(_stage(kit, (640, 360)).draw(DEMO, 2.0)))


# ============================================================ the side chat
@app.get("/api/chat")
def chat_history(project: int | None = None):
    rows = db().q("SELECT * FROM chat WHERE project_id IS ? ORDER BY id DESC LIMIT 60", (project,))
    c = cfg()
    return {"ai": pipeline.writer_llm(c) is not None, "messages": [
        {"id": r["id"], "role": r["role"], "text": r["text"], "at": r["at"], "clip": r["clip_id"],
         "past": [{"label": s["label"], "ok": s.get("ok"), "said": s.get("said")} for s in json.loads(r["steps_json"] or "[]") if "call" in s]} for r in reversed(rows)]}


@app.post("/api/chat/{mid}/result")
def chat_result(mid: int, body: dict = Body(...)):
    """What the interface got back when it ran an answer's steps, so the chat remembers it."""
    d = db()
    row = d.one("SELECT steps_json FROM chat WHERE id=? AND role='assistant'", (mid,))
    if not row or not row["steps_json"]:
        raise HTTPException(404)
    steps = json.loads(row["steps_json"])
    for s, r in zip(steps, body.get("results") or []):
        if isinstance(r, dict) and r.get("state") in ("ok", "bad"):
            s.update(ok=r["state"] == "ok", said=str(r.get("text") or "")[:300])
    d.update("chat", mid, steps_json=json.dumps(steps, ensure_ascii=False))
    return {"ok": True}


@app.post("/api/chat")
def chat_say(body: dict = Body(...)):
    from clipforge import chat
    text = (body.get("text") or "").strip()[:4000]
    if not text:
        raise HTTPException(400, "Type a message.")
    d, c = db(), cfg()
    projects = [dict(p, kind=p["kind"] or "clips") for p in d.q("SELECT id, name, kind, story_json FROM projects ORDER BY id")]
    project = next((p for p in projects if p["id"] == body.get("project")), None)
    clip, plan, changed = None, None, 0
    if body.get("video"):
        clip, script = _script(int(body["video"]))
        plan, changed = script.get("scenes") or None, len(script.get("undo") or [])
    here = body.get("scene") if isinstance(body.get("scene"), int) and plan and 0 <= body["scene"] < len(plan) else None
    return chat.reply(text, d, c, project, projects, clip, plan, here, changed, llm=pipeline.writer_llm(c))


@app.delete("/api/chat")
def chat_clear(project: int | None = None):
    db().x("DELETE FROM chat WHERE project_id IS ?", (project,))
    return {"ok": True}


# ============================================================ assistant
@app.post("/api/assistant")
def assistant_ask(body: dict = Body(...)):
    """What you typed -> steps made of this app's own calls. Nothing is run here; the interface runs them."""
    from clipforge import assistant
    text = (body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "Type what you want to do.")
    d, c = db(), cfg()
    projects = d.q("SELECT id, name, kind FROM projects ORDER BY id")
    project = next((dict(p, kind=p["kind"] or "clips") for p in projects if p["id"] == body.get("project")), None)
    return assistant.ask(text, d, c, project, projects, llm=pipeline.writer_llm(c))


# ============================================================ interface
@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and DIST.resolve() in f.parents and f.is_file():  # nothing outside the interface's own folder
        return FileResponse(f, headers={"Cache-Control": "max-age=31536000" if "/assets/" in f"/{path}" else "no-cache"})
    index = DIST / "index.html"
    if not index.exists():
        return JSONResponse({"error": "interface not built - web/dist is missing"}, status_code=500)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


def main():
    import argparse
    import uvicorn
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--lan", action="store_true", help="also reachable from other devices on your Wi-Fi")
    a = ap.parse_args()
    uvicorn.run(app, host="0.0.0.0" if a.lan else "127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
