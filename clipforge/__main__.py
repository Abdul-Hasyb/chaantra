"""Command line:  python -m clipforge <command>

  run-job JOB_ID                 run the clip bots for a queued job
  clip URL --project NAME        queue + run a clip job in one go
  write-scripts --project NAME --topic "..." --count 10
  produce CLIP_ID [CLIP_ID ...]  make videos from approved scripts
  connect CHANNEL_KEY            sign in to a YouTube channel (any Gmail)
  scheduler [--once]             plan + upload approved videos, mark posted, learn
  upload CLIP_ID                 upload this one video now
  samples PROJECT_ID             download the project's sample links
  import-channel PROJECT_ID      bring in the Shorts already on the project's channel
  connect-drive / sync-drive     Google Drive mirror of project folders
"""
from __future__ import annotations

import argparse
import time
from contextlib import contextmanager

from . import config, daemon, pipeline
from .bots import publisher
from .db import DB


def main():
    ap = argparse.ArgumentParser(prog="clipforge")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("run-job"); s.add_argument("job_id", type=int)
    s = sub.add_parser("run-jobs"); s.add_argument("job_ids", type=int, nargs="+")
    s = sub.add_parser("clip"); s.add_argument("url"); s.add_argument("--project", required=True)
    s = sub.add_parser("write-scripts"); s.add_argument("--project", required=True)
    s.add_argument("--topic", required=True); s.add_argument("--count", type=int, default=10)
    s = sub.add_parser("produce"); s.add_argument("clip_ids", type=int, nargs="+")
    s = sub.add_parser("connect"); s.add_argument("channel_key")
    s = sub.add_parser("scheduler"); s.add_argument("--once", action="store_true")
    s = sub.add_parser("upload"); s.add_argument("clip_id", type=int)
    s = sub.add_parser("samples"); s.add_argument("project_id", type=int)
    s = sub.add_parser("rerender"); s.add_argument("clip_id", type=int); s.add_argument("overrides")
    s = sub.add_parser("add-finished"); s.add_argument("project_id", type=int); s.add_argument("folder")
    s.add_argument("--include-posted", action="store_true"); s.add_argument("--start-from", default=None)
    s = sub.add_parser("import-channel"); s.add_argument("project_id", type=int)
    s.add_argument("--url", default=None); s.add_argument("--no-samples", action="store_true")
    lk = sub.add_parser("learn-look")
    lk.add_argument("project_id", type=int)
    lk.add_argument("source")
    sub.add_parser("connect-drive")
    sub.add_parser("sync-drive")
    a = ap.parse_args()

    cfg = config.load()
    db = DB(cfg["paths"]["database"])

    def project_id(name):
        p = db.one("SELECT id FROM projects WHERE name=?", (name,))
        if not p:
            raise SystemExit(f"no project called '{name}' - create it in the app first")
        return p["id"]

    @contextmanager
    def turn(*names):
        """Claims what nobody works on yet (a second click finds nothing left to do), then waits for the graphics
        card: a 4 GB one can't do two of these at once. Gives back the numbers of what is ours."""
        with pipeline.claims(cfg, list(names)) as mine:
            if not mine:
                yield []
            else:
                with pipeline.lock(cfg, "gpu", wait=True, stale_hours=48):
                    yield [int(x.rsplit("_", 1)[1]) for x in mine]

    if a.cmd == "run-job":
        with pipeline.claims(cfg, [f"job_{a.job_id}"]) as mine:
            if mine:
                pipeline.run_clip_job(db, cfg, a.job_id)
    elif a.cmd == "run-jobs":
        with turn(*(f"job_{i}" for i in a.job_ids)) as mine:
            for jid in mine:
                try:
                    pipeline.run_clip_job(db, cfg, jid)
                except Exception as e:
                    print(f"job {jid} failed: {e}")
    elif a.cmd == "clip":
        jid = db.insert("jobs", {"project_id": project_id(a.project), "url": a.url,
                                 "status": "queued", "created": time.time()})
        with pipeline.claims(cfg, [f"job_{jid}"]):
            pipeline.run_clip_job(db, cfg, jid)
    elif a.cmd == "write-scripts":
        pipeline.write_story_batch(db, cfg, project_id(a.project), a.topic, a.count)
    elif a.cmd == "produce":
        with turn(*(f"clip_{i}" for i in a.clip_ids)) as mine:
            for cid in mine:
                now = db.one("SELECT status FROM clips WHERE id=?", (cid,))
                if not now or now["status"] != "script_ok":  # deleted or taken back while it waited for its turn
                    continue
                try:
                    pipeline.produce_story(db, cfg, cid)
                except Exception as e:
                    print(f"story {cid} failed: {e}")
    elif a.cmd == "connect":
        publisher.connect(cfg, a.channel_key)
    elif a.cmd == "samples":
        try:
            with pipeline.lock(cfg, f"samples_{a.project_id}"):
                pipeline.download_samples(db, cfg, a.project_id)
                pipeline.register_local_samples(db, cfg, a.project_id)
            with pipeline.lock(cfg, f"style_{a.project_id}", stale_hours=48), pipeline.lock(cfg, "gpu", wait=True, stale_hours=48):
                pipeline.ensure_style(db, cfg, db.project(a.project_id), lambda m: db.log("Style Analyst", m))
        except pipeline.Busy:
            db.log("Downloader", "samples are already being processed - this click was skipped")
    elif a.cmd == "rerender":
        import json as _json
        with turn(f"clip_{a.clip_id}") as mine:
            if mine:
                pipeline.rerender_clip(db, cfg, a.clip_id, _json.loads(a.overrides), log=lambda m: db.log("Editor", m))
    elif a.cmd == "add-finished":
        with pipeline.lock(cfg, f"finished_{a.project_id}"):
            pipeline.add_finished_videos(db, cfg, a.project_id, a.folder, skip_posted=not a.include_posted,
                                         log=lambda m: db.log("Importer", m), start_from=a.start_from)
    elif a.cmd == "import-channel":
        say = lambda m: db.log("Importer", m)
        try:
            with pipeline.lock(cfg, f"import_{a.project_id}"):
                pipeline.import_channel(db, cfg, a.project_id, a.url, as_samples=not a.no_samples, log=say)
            if not a.no_samples:
                with pipeline.lock(cfg, f"samples_{a.project_id}"):
                    pipeline.download_samples(db, cfg, a.project_id)
                with pipeline.lock(cfg, f"style_{a.project_id}", stale_hours=48), pipeline.lock(cfg, "gpu", wait=True, stale_hours=48):
                    pipeline.ensure_style(db, cfg, db.project(a.project_id), lambda m: db.log("Style Analyst", m))
        except pipeline.Busy as e:
            say(f"already running ({e}) - this click was skipped")
    elif a.cmd == "learn-look":
        with pipeline.lock(cfg, f"look_{a.project_id}", wait=True):
            pipeline.learn_look(db, cfg, a.project_id, a.source)
    elif a.cmd == "connect-drive":
        from . import drive
        drive.connect(cfg, log=lambda m: db.log("Drive", m))
    elif a.cmd == "sync-drive":
        from . import drive
        drive.sync_all(db, cfg, log=lambda m: db.log("Drive", m))
    elif a.cmd == "upload":
        daemon.upload_round(db, cfg, log=lambda m: db.log("Uploader", m), only=a.clip_id)
    elif a.cmd == "scheduler":
        say = lambda m: db.log("Scheduler", m)
        if a.once:
            daemon.loop(db, cfg, once=True, log=say)
        else:
            try:
                with pipeline.lock(cfg, "scheduler", stale_hours=daemon.LOCK_STALE_HOURS):
                    daemon.loop(db, cfg, log=say, fresh=config.load)
            except pipeline.Busy:
                print("The scheduler is already running (in the Chaantra app or another window).")


def run():
    """Background bots have no console window, so any crash is written to the app's log."""
    import sys
    import traceback
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        try:
            cfg = config.load()
            DB(cfg["paths"]["database"]).log(
                "Error", f"'{' '.join(sys.argv[1:])}' failed: {type(e).__name__}: {e} | "
                         + traceback.format_exc()[-1200:], level="error")
        finally:
            raise


if __name__ == "__main__":
    run()
