"""SQLite store shared by every bot."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,          -- streamer name (clips) or style name (story)
    kind TEXT DEFAULT 'clips',          -- clips = clip streams | story = Story Studio style
    channel_key TEXT NOT NULL,          -- which of YOUR YouTube channels gets the videos
    story_json TEXT,                    -- Story Studio settings: voice, language, topic, music
    channel_url TEXT,                   -- public link of the YouTube channel (for importing history)
    description TEXT, project_type TEXT, color TEXT,
    timetable_json TEXT,                -- your own weekly posting timetable (overrides learned times)
    workflow_json TEXT,                 -- saved layout of the workflow canvas
    reference_dir TEXT,                 -- folder with example clips
    permission_note TEXT,               -- how/when the streamer gave permission
    style_json TEXT,                    -- learned style profile (StyleAnalyst)
    edit_json TEXT,                     -- manual overrides for the editor
    title_template TEXT DEFAULT '{hook} | {streamer}',
    description_template TEXT DEFAULT 'Clip from {streamer}''s stream: {source_url}\n#shorts',
    created REAL
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    url TEXT NOT NULL,
    status TEXT DEFAULT 'queued',       -- queued|running|done|failed
    stage TEXT,
    source_path TEXT,
    info_json TEXT,
    options_json TEXT,                  -- e.g. {"start": "after_last"} or {"start": 3600}
    error TEXT,
    created REAL, updated REAL
);
CREATE TABLE IF NOT EXISTS clips (
    id INTEGER PRIMARY KEY,
    job_id INTEGER REFERENCES jobs(id),
    project_id INTEGER REFERENCES projects(id),
    channel_key TEXT,
    source_url TEXT,
    start REAL, end REAL, peak REAL,
    score REAL,
    moment_type TEXT,                   -- loudness|chat|visual_match|speech_hype|...
    signals_json TEXT,
    transcript TEXT,
    title TEXT, description TEXT,
    path TEXT,
    status TEXT DEFAULT 'candidate',    -- script|script_ok|producing|verified|failed|approved|rejected|scheduled|uploaded|posted|stuck_private
    script_json TEXT,                   -- Story Studio: the script (lines + footage keywords)
    verify_json TEXT,
    video_id TEXT,
    publish_at REAL,                    -- unix time YouTube makes it public
    slot_arm TEXT,
    length_bucket TEXT,
    thumb TEXT,                         -- small preview image for galleries and the calendar
    note TEXT,
    visibility TEXT DEFAULT 'public',   -- public (at its scheduled time) | unlisted | private
    tags_json TEXT,
    created REAL
);
CREATE TABLE IF NOT EXISTS stats (
    id INTEGER PRIMARY KEY,
    clip_id INTEGER REFERENCES clips(id),
    video_id TEXT,
    taken_at REAL,
    hours REAL,                         -- hours since it went public
    views INTEGER, likes INTEGER, comments INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, at REAL, bot TEXT, level TEXT, message TEXT, job_id INTEGER
);
CREATE TABLE IF NOT EXISTS samples (
    id INTEGER PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id),
    url TEXT,                           -- link (YouTube Short, Reel, TikTok...) or NULL for a dropped file
    path TEXT,                          -- local file in the project's samples folder
    status TEXT DEFAULT 'queued',       -- queued|downloading|ready|failed
    error TEXT, title TEXT, thumb TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS drive_files (
    local_path TEXT PRIMARY KEY, drive_id TEXT, mtime REAL, synced REAL
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY, project_id INTEGER, clip_id INTEGER, at REAL,
    role TEXT, text TEXT, steps_json TEXT       -- the side chat's messages
);
CREATE TABLE IF NOT EXISTS quota (
    day TEXT PRIMARY KEY, uploads INTEGER DEFAULT 0
);
"""


class DB:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.conn() as c:
            c.executescript(SCHEMA)
            self._migrate(c)

    # columns added after the first release: add them to existing databases
    MIGRATIONS = {
        "clips": {"thumb": "TEXT", "note": "TEXT", "script_json": "TEXT",
                  "visibility": "TEXT DEFAULT 'public'", "tags_json": "TEXT",
                  "progress": "REAL", "progress_note": "TEXT"},
        "projects": {"kind": "TEXT DEFAULT 'clips'", "story_json": "TEXT", "channel_url": "TEXT",
                     "description": "TEXT", "project_type": "TEXT", "color": "TEXT",
                     "timetable_json": "TEXT", "workflow_json": "TEXT",
                     "upload_mode": "TEXT DEFAULT 'ahead'"},
        "jobs": {"options_json": "TEXT"},
    }

    def _migrate(self, c):
        for table, cols in self.MIGRATIONS.items():
            have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")

    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        try:
            yield c
            c.commit()
        finally:
            c.close()

    # ---- generic helpers -------------------------------------------------
    def q(self, sql: str, args=()) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, args).fetchall()]

    def one(self, sql: str, args=()) -> dict | None:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    def x(self, sql: str, args=()) -> int:
        with self.conn() as c:
            cur = c.execute(sql, args)
            return cur.lastrowid

    def insert(self, table: str, row: dict) -> int:
        cols = ",".join(row)
        marks = ",".join("?" for _ in row)
        return self.x(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(row.values()))

    def update(self, table: str, row_id: int, **fields):
        if not fields:
            return
        sets = ",".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE {table} SET {sets} WHERE id=?", (*fields.values(), row_id))

    def log(self, bot: str, message: str, level: str = "info", job_id: int | None = None):
        self.insert("events", {"at": time.time(), "bot": bot, "level": level,
                               "message": message, "job_id": job_id})
        print(f"[{bot}] {message}", flush=True)

    # ---- domain helpers --------------------------------------------------
    def project(self, pid: int) -> dict:
        p = self.one("SELECT * FROM projects WHERE id=?", (pid,))
        if not p:
            raise KeyError(f"project {pid} not found")
        p["style"] = json.loads(p["style_json"]) if p.get("style_json") else None
        p["edit"] = json.loads(p["edit_json"]) if p.get("edit_json") else {}
        p["story"] = json.loads(p["story_json"]) if p.get("story_json") else {}
        p["timetable"] = json.loads(p["timetable_json"]) if p.get("timetable_json") else None
        return p

    def uploads_today(self, day: str) -> int:
        r = self.one("SELECT uploads FROM quota WHERE day=?", (day,))
        return r["uploads"] if r else 0

    def add_upload(self, day: str):
        self.x("INSERT INTO quota(day,uploads) VALUES(?,1) "
               "ON CONFLICT(day) DO UPDATE SET uploads=uploads+1", (day,))
