"""Runs the clip bots in order for one job, and keeps every step resumable (cached)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from . import config as config_mod
from .bots import analyst, checker, editor, hunter, learner, scout
from .db import DB
from .locks import Busy, claims, held, lock  # noqa: F401
from .media import transcribe as tr
from .media.embed import Embedder


FOLDERS = config_mod.FOLDERS


def project_dir(cfg: dict, project: dict) -> Path:
    """Each project gets its own folder on the PC, created on first use."""
    kind = project.get("kind") or "clips"
    root = Path(cfg["paths"]["projects"]) / ("Stories" if kind == "story" else "Clips")
    d = root / scout.safe_name(project["name"])
    for sub in FOLDERS[kind].values():
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def folder(cfg: dict, project: dict, key: str) -> Path:
    kind = project.get("kind") or "clips"
    return project_dir(cfg, project) / FOLDERS[kind].get(key, key)


def _refs_signature(folder: str) -> str:
    files = analyst.reference_files(folder)
    h = hashlib.sha1()
    for f in files:
        st = f.stat()
        h.update(f"{f.name}|{st.st_size}|{int(st.st_mtime)}".encode())
    return h.hexdigest()


def transcriber_for(cfg: dict, log):
    model = config_mod.pick(cfg, "transcribe", "model")
    t = cfg["transcribe"]

    def run(path: str, cache: str | None = None) -> list[dict]:
        cache = cache or str(Path(path).with_suffix(".transcript.json"))
        return tr.transcribe(path, cache, model, t["device"], t["compute_types"], t["language"],
                             precise=cfg.get("precision") == "max", log=log)
    return run


def ensure_style(db: DB, cfg: dict, project: dict, log) -> dict:
    ref_dir = str(folder(cfg, project, "samples"))
    sig = _refs_signature(ref_dir)
    style = project.get("style")
    if style and style.get("signature") == sig:
        return style
    plain = {"layout": "blur_fill", "duration_median": 30, "duration_p25": 22,
             "duration_p75": 40, "peak_position": 0.6, "keywords": [], "has_captions": True}
    if not analyst.reference_files(ref_dir):
        log(f"no reference clips in {ref_dir} - using default style", )
        return style or plain
    t = transcriber_for(cfg, log)
    try:
        style = analyst.build_profile(ref_dir, str(folder(cfg, project, "style")), cfg,
                                      transcriber=lambda p: t(p, str(Path(p).with_suffix(".transcript.json"))),
                                      log=log)
    except Exception as e:  # noqa: BLE001  clips and videos can still be made, only not in this style yet
        db.log(analyst.NAME, f"couldn't learn the style of {project['name']}: {str(e)[:300]}. The standard look is used until it works", level="error")
        return style or plain
    style["signature"] = sig
    style["sample_transcripts"] = []
    for f in analyst.reference_files(ref_dir)[:6]:
        c = Path(f).with_suffix(".transcript.json")
        if c.exists():
            segs = json.loads(c.read_text(encoding="utf-8"))
            style["sample_transcripts"].append(" ".join(s["text"] for s in segs)[:1500])
    db.update("projects", project["id"], style_json=json.dumps(style))
    return style


def render_title(tpl: str, **kw) -> str:
    try:
        return tpl.format(**kw)
    except (KeyError, IndexError, ValueError):
        return kw.get("hook", "")


def run_clip_job(db: DB, cfg: dict, job_id: int, log=None):
    job = db.one("SELECT * FROM jobs WHERE id=?", (job_id,))
    project = db.project(job["project_id"])

    def say(bot):
        return lambda m: (db.log(bot, m, job_id=job_id))
    log = log or say("Pipeline")
    db.x("DELETE FROM clips WHERE job_id=? AND status='candidate' AND path IS NULL", (job_id,))  # left from a run that was cut off
    db.update("jobs", job_id, error=None)
    stage = lambda s: db.update("jobs", job_id, stage=s, status="running", updated=time.time())
    try:
        pdir = project_dir(cfg, project)
        jdir = folder(cfg, project, "sources") / f"job_{job_id}"
        stage("download")
        info = scout.download(job["url"], str(jdir), cfg, log=say(scout.NAME))
        db.update("jobs", job_id, source_path=info["path"], info_json=json.dumps(info))

        stage("style")
        style = ensure_style(db, cfg, project, say(analyst.NAME))
        project = db.project(project["id"])

        stage("transcribe")
        segs = transcriber_for(cfg, say("Transcriber"))(info["path"], str(jdir / "transcript.json"))
        chat = scout.load_chat(info.get("chat_path"))

        opts = json.loads(job["options_json"]) if job.get("options_json") else {}
        stage("match")
        download_samples(db, cfg, project["id"])  # posted Shorts must be on disk to be matched
        start_after = align_posted(db, cfg, project, job, segs, say("Matcher"))
        if opts.get("start") == "after_last":
            min_time = start_after or 0.0
            if not start_after:
                say("Matcher")("couldn't find your last uploaded Short in this video - searching the whole video")
        else:
            min_time = float(opts.get("start") or 0.0)

        stage("hunt")
        refs = None
        emb = None
        vp = style.get("vectors_path")
        if vp and Path(vp).exists():
            refs = np.load(vp)
            emb = Embedder(cfg["visual"]["clip_model"], cfg["visual"]["clip_pretrained"], log=say(hunter.NAME))
            if style.get("embedder") and style["embedder"].rsplit("-", 1)[0] != emb.kind.rsplit("-", 1)[0]:
                say(hunter.NAME)("embedder changed since style was built - skipping visual match")
                refs = None
        bias = learner.moment_bias(db, project["channel_key"], cfg["learner"])
        moments, parts = hunter.hunt(info["path"], segs, chat, style, cfg, embedder=emb,
                                     ref_vectors=refs, bias=bias, log=say(hunter.NAME),
                                     min_time=min_time, return_parts=True)
        # label the Shorts you already posted with their moment type, so the Learner learns from them
        for c in db.q("SELECT id, start, end FROM clips WHERE project_id=? AND source_url=? AND "
                      "moment_type IS NULL AND video_id IS NOT NULL", (project["id"], job["url"])):
            mt = hunter.moment_type_at(parts, c["start"], c["end"])
            if mt:
                db.update("clips", c["id"], moment_type=mt)

        streamer = info.get("uploader") or project["name"]
        others = db.q("SELECT id,start,end,source_url FROM clips WHERE source_url=? AND status IN "
                      "('approved','scheduled','uploaded','posted','stuck_private','verified')", (job["url"],))
        had = db.q("SELECT start, end FROM clips WHERE job_id=?", (job_id,))  # cut before this search was stopped
        for i, m in enumerate(moments, 1):
            stage(f"edit {i}/{len(moments)}")
            if any(min(m["end"], h["end"]) - max(m["start"], h["start"]) > 0.6 * (m["end"] - m["start"]) for h in had):
                continue
            row = {
                "job_id": job_id, "project_id": project["id"], "channel_key": project["channel_key"],
                "source_url": job["url"], "start": m["start"], "end": m["end"], "peak": m["peak"],
                "score": m["score"], "moment_type": m["moment_type"],
                "signals_json": json.dumps(m["signals"]),
                "transcript": tr.text_between(segs, m["start"], m["end"]),
                "title": render_title(project["title_template"], hook=m["hook"], streamer=streamer)[:100],
                "description": render_title(project["description_template"], hook=m["hook"],
                                            streamer=streamer, source_url=job["url"]),
                "length_bucket": learner.length_bucket(m["end"] - m["start"]),
                "status": "candidate", "created": time.time(),
            }
            cid = db.insert("clips", row)
            row["id"] = cid
            try:
                path = editor.render(row, info["path"], segs, project, cfg, str(folder(cfg, project, "videos")),
                                     log=say(editor.NAME))
                thumb = make_thumb(path, (m["peak"] - m["start"]))
                rep = checker.check(path, row, segs, others, cfg)
                db.update("clips", cid, path=path, thumb=thumb, verify_json=json.dumps(rep),
                          status="verified" if rep["passed"] else "failed", progress=1.0, progress_note="Done")
                say(checker.NAME)(f"clip {cid}: {'PASSED' if rep['passed'] else 'FAILED'}"
                                  + (f" (warnings: {', '.join(rep['warnings'])})" if rep.get("warnings") else ""))
                if rep["passed"]:
                    others.append(row)
            except Exception as e:
                db.update("clips", cid, status="failed", verify_json=json.dumps(
                    {"passed": False, "checks": [{"name": "render", "ok": False, "detail": str(e)[:500], "hard": True}]}))
                say(editor.NAME)(f"clip {cid} failed: {e}")
        db.update("jobs", job_id, status="done", stage="done", updated=time.time())
        log("job finished - review the clips in the app")
    except Exception as e:
        db.update("jobs", job_id, status="failed", error=f"{scout.friendly_error(e)}\n\n{traceback.format_exc()[-4000:]}", updated=time.time())
        db.log("Pipeline", f"job {job_id} failed: {e}", level="error", job_id=job_id)
        raise


# ============================================================ Story Studio
def write_story_batch(db: DB, cfg: dict, project_id: int, topic: str, n: int, llm=None) -> list[int]:
    """Writer drafts n original scripts; they wait for your approval as status 'script'."""
    from .bots import story as st
    project = db.project(project_id)
    say = lambda m: db.log(st.WRITER, m)
    style = ensure_style(db, cfg, project, lambda m: db.log(analyst.NAME, m))
    avoid = [r["title"] for r in db.q("SELECT title FROM clips WHERE project_id=?", (project_id,))]
    scripts = st.write_scripts(style, project["story"], topic, n, avoid, cfg,
                               llm=llm or st.call_llm, log=say)
    ids = []
    for s in scripts:
        ids.append(db.insert("clips", {
            "project_id": project_id, "channel_key": project["channel_key"], "status": "script",
            "title": s["title"][:100], "description": s["description"],
            "transcript": " ".join(l["text"] for l in s["lines"]),
            "script_json": json.dumps(s, ensure_ascii=False), "moment_type": topic[:60],
            "start": 0.0, "end": 0.0, "score": 0.0, "created": time.time()}))
    say(f"{len(ids)} new scripts on '{topic}' are waiting for your approval")
    return ids


def writer_llm(cfg: dict):
    """The AI writer's call when one is set up (Anthropic key or Ollama), else None."""
    from .bots import story as st
    s = cfg["story"]
    if s["llm"] == "ollama" or os.environ.get("ANTHROPIC_API_KEY") or s.get("anthropic_api_key"):
        return st.call_llm
    return None


def director_llm(cfg: dict):
    """The AI that stages scenes: Claude only. A small local model does it worse than the built-in director."""
    return writer_llm(cfg) if cfg["story"]["llm"] == "anthropic" else None


def writer_eyes(cfg: dict):
    """The AI that can look at pictures, when the Claude API is set up."""
    from .bots import story as st
    s = cfg["story"]
    return st.see if s["llm"] == "anthropic" and (os.environ.get("ANTHROPIC_API_KEY") or s.get("anthropic_api_key")) else None


def add_own_script(db: DB, cfg: dict, project_id: int, title: str, text: str,
                   description: str = "", llm=None, voiceover: str | None = None) -> int:
    """A script you wrote yourself: split into lines, footage words added, ready to produce.
    With `voiceover` (a file you made): that recording is used instead of a generated voice;
    the script is then optional (captions come from what is heard) but makes captions exact."""
    from .bots import story as st
    project = db.project(project_id)
    script = st.script_from_text(title, text or "", st.is_long(project["story"]), description)
    if not script["lines"] and not voiceover:
        raise ValueError("The script is empty.")
    if voiceover:
        src = Path(voiceover)
        if not src.exists():
            raise ValueError("Voiceover file not found.")
        keep = project_dir(cfg, project) / ".work" / "voiceovers"
        keep.mkdir(parents=True, exist_ok=True)
        dest = keep / f"{int(time.time())}_{re.sub(r'[^\w.-]+', '_', src.name)}"
        shutil.copy2(src, dest)
        script["voiceover"] = str(dest)
        if not title.strip():
            script["title"] = src.stem[:100]
    if st.is_stickman(project["story"]):
        for l in script["lines"]:  # what you wrote after a "|" is a wish for the director; the rest is staged when it's made
            if not l.get("visual_set"):
                l["visual"] = ""
    elif llm or writer_llm(cfg):
        script = st.suggest_visuals(script, cfg, llm=llm, log=lambda m: db.log(st.WRITER, m))
    cid = db.insert("clips", {
        "project_id": project_id, "channel_key": project["channel_key"], "status": "script_ok",
        "title": script["title"][:100], "description": description,
        "transcript": " ".join(l["text"] for l in script["lines"]),
        "script_json": json.dumps(script, ensure_ascii=False), "moment_type": "own script",
        "start": 0.0, "end": 0.0, "score": 0.0, "created": time.time()})
    db.log(st.WRITER, f"added your script '{script['title']}' ({len(script['lines'])} lines"
                      + (", your voiceover" if voiceover else "") + ")")
    return cid


def produce_story(db: DB, cfg: dict, clip_id: int, tts=None):
    """Narrator -> Footage Finder -> Assembler -> Checker for one approved script."""
    from .bots import story as st
    clip = db.one("SELECT * FROM clips WHERE id=?", (clip_id,))
    project = db.project(clip["project_id"])
    pdir = project_dir(cfg, project)
    style = ensure_style(db, cfg, project, lambda m: db.log(analyst.NAME, m))
    script = json.loads(clip["script_json"])
    work = folder(cfg, project, "work") / f"story_{clip_id}"
    story_cfg = dict(project["story"])
    story_cfg.setdefault("voice", cfg["story"]["default_voice"])
    def prog(a: float, b: float, note: str):
        """Progress bar: this step runs from a to b (0-1)."""
        return lambda f, n=None: db.update("clips", clip_id, progress=round(a + (b - a) * max(0.0, min(1.0, f)), 3),
                                           progress_note=n or note)
    try:
        db.update("clips", clip_id, status="producing", progress=0.02, progress_note="Getting ready", note=None)
        say = lambda m: db.log(st.NARRATOR, m)  # noqa: E731
        prog(0.03, 0.12, "Listening to your voiceover")(0)
        kept = work / "nar.json"
        nar = old = None
        if script.get("scenes") and kept.exists():  # only scenes changed: the voice has been heard already
            nar = old = json.loads(kept.read_text(encoding="utf-8"))
            nar = nar if Path(nar["audio"]).exists() and not (nar.get("mute") and "said" not in nar) else None  # (older videos went silent where ﷺ stood)
        if nar is not None:
            pass
        elif script.get("voiceover"):  # your own recording
            from .bots import respeak
            if script.get("lines") and "written" not in script and old is None and not kept.exists():
                script["written"] = [l["text"] for l in script["lines"]]  # your script as you wrote it: the lines below become what is really said
            nar = st.narrate_from_file(script, script["voiceover"], work, transcriber_for(cfg, say), log=say, long_form=st.is_long(story_cfg),
                                       mend=lambda *a: respeak.mend(cfg, *a, log=say, progress=prog(0.06, 0.12, "Saying the Arabic words properly")))
            if not script.get("lines") or nar.get("from_voice") or len(script["lines"]) != len(nar["lines"]):
                stick = st.is_stickman(story_cfg)
                script["lines"] = [{"text": l["text"],
                                    "visual": "" if stick else (l["visual"] or st.visual_for(l["text"]))}
                                   for l in nar["lines"]]
                if not stick and writer_llm(cfg):
                    script = st.suggest_visuals(script, cfg, log=lambda m: db.log(st.WRITER, m))
                for l, sl in zip(nar["lines"], script["lines"]):
                    l["visual"] = sl["visual"]
                db.update("clips", clip_id, script_json=json.dumps(script, ensure_ascii=False),
                          transcript=" ".join(l["text"] for l in script["lines"]))
        else:
            if tts is None:
                from .bots import voiceover
                tts = (voiceover.make_tts(cfg, story_cfg, log=say)
                       if story_cfg.get("tts") == "voiceover" else st.edge_tts_line)
            nar = st.narrate(script, style, story_cfg, work, tts=tts, log=say)
        out = str(folder(cfg, project, "videos") / f"story_{clip_id}.mp4")
        prog(0.12, 0.15, "Planning the scenes")(0)
        if st.is_stickman(story_cfg):
            from .bots import critic
            from .bots import look as looks
            from .bots import stickman as sm
            from .bots import studio
            draws = lambda m: db.log(studio.NAME, m)  # noqa: E731
            cast = sm.load_cast(pdir)
            W, H = st.frame(story_cfg)
            story_cfg["look"] = looks.named(folder(cfg, project, "style"))
            if script.get("scenes") and old is not None and old is not nar:  # the same film, but some of it is spoken differently now
                script["scenes"] = studio.retime(script["scenes"], old["words"], nar["words"], nar["duration"])
            had, seen = bool(script.get("scenes")), None
            for look_again in range(3):  # draw it, watch it, and draw again what wasn't right
                a = 0.12 if not look_again else 0.8
                shots, _ = studio.film(script, nar, cast, story_cfg, (W, H), cfg, work, director_llm(cfg), writer_eyes(cfg),
                                       log=draws, progress=prog(a, 0.74 if not look_again else 0.86, "Planning the scenes"))
                (work / "nar.json").write_text(json.dumps(nar, ensure_ascii=False), encoding="utf-8")
                script.pop("undo", None)
                db.update("clips", clip_id, script_json=json.dumps(script, ensure_ascii=False))
                if had and not look_again:
                    draws("kept your scenes; only what changed was drawn again")
                st.assemble(script, nar, None, style, story_cfg, cfg, pdir, out,
                            log=lambda m: db.log(st.ASSEMBLER, m), shots=shots, keep=work / "parts",
                            progress=prog(0.74 if not look_again else 0.86, 0.93, "Putting the video together"))
                seen = critic.watch(out, script["scenes"], progress=prog(0.93, 0.97, "Watching the finished video"))
                done = critic.mend(script["scenes"], seen["bad"], nar["words"], studio.pictures(cfg)) if look_again < 2 else []
                if not done:
                    break
                script["review"] = (script.get("review") or []) + done
                db.log(critic.NAME, f"watched the finished video and found {len(done)} thing{'s' * (len(done) > 1)} to put right: "
                       + "; ".join(f"scene {d['scene']}, {d['problem'].split(' in the finished')[0]} ({d['fixed']})" for d in done[:4]))
        else:
            finder = st.FootageFinder(cfg, pdir, log=lambda m: db.log(st.FINDER, m),
                                      landscape=st.is_long(story_cfg))
            st.assemble(script, nar, finder, style, story_cfg, cfg, pdir, out,
                        log=lambda m: db.log(st.ASSEMBLER, m), progress=prog(0.15, 0.97, "Putting the video together"))
        segs = [{"start": l["start"], "end": l["end"], "text": l["text"],
                 "words": [w for w in nar["words"] if l["start"] <= w["start"] < l["end"] + 0.05]}
                for l in nar["lines"]]
        row = dict(clip, start=0.0, end=round(ff_duration(out), 2), source_url=None)
        prog(0.97, 1.0, "Checking the finished video")(0)
        rep = checker.check(out, row, segs, [], cfg, fmt=story_cfg.get("format") or "vertical")
        if st.is_stickman(story_cfg):
            rep["checks"] += critic.watched(seen, script["scenes"]) + critic.sound_check(out) + (critic.quiet_check(nar["sfx"], nar["audio"]) if nar.get("sfx") else []) + critic.as_checks(script.get("review") or [], len(script["scenes"]))
            if nar.get("said"):
                rep["checks"].append({"name": "Arabic in the voice", "ok": True, "hard": False, "detail": f"said {nar['said']} sentences again in the same voice, so “peace be upon him” and the Arabic words are heard properly"})
            if script.get("cards"):
                rep["checks"].append({"name": "Arabic words explained", "ok": True, "hard": False, "detail": f"{script['cards']} shown big, with the meaning in brackets"})
            if nar.get("mute"):
                rep["checks"].append({"name": "voice glitches", "ok": True, "hard": False, "detail": f"muted {len(nar['mute'])} spot(s) where the voice read a symbol out loud"})
            rep["passed"] = all(c["ok"] for c in rep["checks"] if c.get("hard"))
        db.update("clips", clip_id, path=out, end=row["end"], verify_json=json.dumps(rep),
                  thumb=make_thumb(out, 1.0),
                  length_bucket=learner.length_bucket(row["end"]),
                  status="verified" if rep["passed"] else "failed")
        db.log(checker.NAME, f"story {clip_id}: {'PASSED' if rep['passed'] else 'FAILED'}")
    except Exception as e:
        db.update("clips", clip_id, status="failed", verify_json=json.dumps(
            {"passed": False, "checks": [{"name": "produce", "ok": False, "detail": str(e)[:800], "hard": True}]}))
        db.log(st.ASSEMBLER, f"story {clip_id} failed: {e}", level="error")
        raise


def ff_duration(path: str) -> float:
    from .media import ffmpeg as ff
    return ff.probe(path)["duration"]


def make_thumb(video: str, t: float, width: int = 360) -> str | None:
    """Small JPG preview next to the video (for the gallery and calendar)."""
    from .media import ffmpeg as ff
    out = str(Path(video).with_suffix(".jpg"))
    try:
        ff.run(["-ss", f"{max(0.0, t):.2f}", "-i", video, "-frames:v", "1",
                "-vf", f"scale={width}:-2", "-q:v", "4", out])
        return out
    except Exception:
        return None


# ============================================================ Samples (links or files)
def add_sample_links(db: DB, cfg: dict, project_id: int, text: str) -> int:
    n = 0
    have = {r["url"] for r in db.q("SELECT url FROM samples WHERE project_id=?", (project_id,))}
    for line in text.replace(",", "\n").splitlines():
        url = scout.clean_url(line)
        if url.startswith("http") and url not in have:
            db.insert("samples", {"project_id": project_id, "url": url, "status": "queued", "created": time.time()})
            have.add(url)
            n += 1
    return n


def learn_look(db: DB, cfg: dict, project_id: int, source: str):
    """Copy the drawing style of a video (a link or a file) and use it for this project."""
    from .bots import look as looks
    project = db.project(project_id)
    shelf = folder(cfg, project, "style")
    say = lambda m: db.log(looks.NAME, m)  # noqa: E731
    looks.keep(shelf, job={"source": source, "state": "working", "at": time.time()})
    try:
        path, title = source, Path(source).stem
        if source.startswith("http"):
            say("downloading the video whose style you want")
            path, title = scout.download_sample(source, str(folder(cfg, project, "samples")), cfg)
        lk = looks.learn(path, title[:48], log=say)
        eyes = writer_eyes(cfg)
        if eyes:
            lk = looks.with_ai(lk, path, eyes, cfg, log=say)
        d = looks.shelf(shelf)
        key = f"copy{int(time.time())}"
        looks.keep(shelf, looks={**d["looks"], key: dict(lk.data(), source=source)}, current=key, job=None)
        say(f"this project now draws in the style of {title[:60]}")
    except Exception as e:
        msg = scout.friendly_error(e)
        looks.keep(shelf, job={"source": source, "state": "failed", "error": msg[:300], "at": time.time()})
        say(f"couldn't copy that style: {msg[:200]}")
        raise


def register_local_samples(db: DB, cfg: dict, project_id: int) -> int:
    """Files you drop into the Samples folder show up in the app too."""
    project = db.project(project_id)
    known = {r["path"] for r in db.q("SELECT path FROM samples WHERE project_id=? AND path IS NOT NULL", (project_id,))}
    n = 0
    for f in analyst.reference_files(str(folder(cfg, project, "samples"))):
        if str(f) not in known:
            db.insert("samples", {"project_id": project_id, "path": str(f), "status": "ready",
                                  "title": f.stem, "thumb": make_thumb(str(f), 1.0, 240), "created": time.time()})
            n += 1
    return n


def download_samples(db: DB, cfg: dict, project_id: int):
    project = db.project(project_id)
    dest = folder(cfg, project, "samples")
    for s in db.q("SELECT * FROM samples WHERE project_id=? AND status IN ('queued','failed') "
                  "AND url IS NOT NULL", (project_id,)):
        with db.conn() as c:  # claim it, so a second bot can't download the same file at once
            got = c.execute("UPDATE samples SET status='downloading', error=NULL WHERE id=? AND "
                            "status IN ('queued','failed')", (s["id"],)).rowcount
        if not got:
            continue
        vid = s["url"].rstrip("/").split("/")[-1].split("?")[0].split("=")[-1]
        for left in dest.glob(f"*{vid}*"):   # half-finished files from an interrupted download
            if any(x in left.name for x in (".part", ".temp.", ".ytdl")) or __import__("re").search(r"\.f\d+\.", left.name):
                left.unlink(missing_ok=True)
        try:
            path, title = scout.download_sample(s["url"], str(dest), cfg)
            db.update("samples", s["id"], status="ready", path=path, title=title,
                      thumb=make_thumb(path, 1.0, 240))
            db.log(scout.NAME, f"sample ready: {title}")
        except Exception as e:
            msg = scout.friendly_error(e)
            if "instagram" in s["url"] and ("login" in msg.lower() or "cookie" in msg.lower()):
                msg += " | Instagram needs a login: see README 'Instagram samples'."
            db.update("samples", s["id"], status="failed", error=msg)
            db.log(scout.NAME, f"sample failed: {s['url']} - {msg}", level="error")


# ============================================================ Import a channel's existing Shorts
def import_channel(db: DB, cfg: dict, project_id: int, channel_url: str | None = None,
                   as_samples: bool = True, log=print) -> int:
    """Bring Shorts already on the channel into the project: shown as ✅ posted with their
    views and post times, used by the Learner right away, and (optionally) as style samples."""
    import urllib.request
    from .bots import publisher
    project = db.project(project_id)
    ch = project["channel_key"]
    try:
        vids = publisher.list_channel_videos(publisher.service(cfg, ch))
        log(f"read {len(vids)} Shorts from channel '{ch}' through the YouTube API")
    except publisher.NotConnected:
        url = channel_url or project.get("channel_url")
        if not url:
            raise RuntimeError("connect the channel first, or give its link (e.g. https://www.youtube.com/@name)")
        log(f"channel '{ch}' not connected - reading the public Shorts of {url} (slower)")
        vids = publisher.list_channel_videos_public(url, log=log)
    tz = ZoneInfo(cfg["learner"]["timezone"])
    thumbs = folder(cfg, project, "style") / "youtube_thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    now = time.time()
    n = 0
    for v in sorted(vids, key=lambda x: x["published"]):
        row = db.one("SELECT id FROM clips WHERE video_id=?", (v["id"],))
        thumb = thumbs / f"{v['id']}.jpg"
        if not thumb.exists() and v.get("thumb_url"):
            try:
                req = urllib.request.Request(v["thumb_url"], headers={"User-Agent": "clipforge"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    thumb.write_bytes(r.read())
            except Exception:
                pass
        future = v["published"] > now
        status = "uploaded" if future else ("posted" if v.get("privacy") == "public" else "stuck_private")
        if row:
            cid = row["id"]
        else:
            cid = db.insert("clips", {
                "project_id": project_id, "channel_key": ch, "video_id": v["id"], "status": status,
                "title": v["title"][:100], "description": v.get("description", ""),
                "publish_at": v["published"], "start": 0.0, "end": v["duration"], "score": 0.0,
                "slot_arm": learner.arm_of(datetime.fromtimestamp(v["published"], tz), cfg["learner"]["block_hours"]),
                "length_bucket": learner.length_bucket(v["duration"]),
                "thumb": str(thumb) if thumb.exists() else None,
                "note": "imported from the channel", "created": now})
            n += 1
        if not future:
            db.insert("stats", {"clip_id": cid, "video_id": v["id"], "taken_at": now,
                                "hours": (now - v["published"]) / 3600, "views": v["views"],
                                "likes": v["likes"], "comments": v["comments"]})
        if as_samples:
            add_sample_links(db, cfg, project_id, f"https://www.youtube.com/shorts/{v['id']}")
    log(f"imported {n} new Shorts ({len(vids)} on the channel) - the Learner uses them now")
    return n


def align_posted(db: DB, cfg: dict, project: dict, job: dict, segs: list[dict], log=print) -> float | None:
    """Place the project's already-posted Shorts on this stream's timeline.
    Returns the end time of the most recently published one that was found (to continue after it)."""
    from .media import align
    if not segs:
        return None
    posted = db.q("SELECT * FROM clips WHERE project_id=? AND video_id IS NOT NULL ORDER BY publish_at",
                  (project["id"],))
    if not posted:
        return None
    words = align.flat_words(segs)
    index = align.build_index(words)
    t = transcriber_for(cfg, log)
    found = 0
    for c in posted:
        if c.get("source_url") == job["url"]:
            found += 1
            continue
        s = db.one("SELECT path FROM samples WHERE project_id=? AND url LIKE ? AND status='ready'",
                   (project["id"], f"%{c['video_id']}%"))
        if not s or not s.get("path"):
            continue
        short_segs = t(s["path"], str(Path(s["path"]).with_suffix(".transcript.json")))
        hit = align.locate(short_segs, words, index)
        if hit:
            a, b, conf = hit
            db.update("clips", c["id"], source_url=job["url"], start=round(a, 2), end=round(b, 2))
            found += 1
            log(f"found '{c['title'][:40]}' at {a/3600:.2f}h ({conf*100:.0f}% match)")
    log(f"{found}/{len(posted)} posted Shorts located in this video")
    last = db.one("SELECT title, end FROM clips WHERE project_id=? AND source_url=? AND video_id IS NOT NULL "
                  "ORDER BY publish_at DESC LIMIT 1", (project["id"], job["url"]))
    if not last:
        return None
    newest = posted[-1]
    if newest["title"] != last["title"]:
        log(f"your newest Short '{newest['title'][:40]}' wasn't found in this video; "
            f"continuing after '{last['title'][:40]}' instead")
    log(f"continuing after {last['end']/3600:.2f}h ('{last['title'][:40]}')")
    return float(last["end"])


# ============================================================ Videos you already edited yourself
def parse_titles_file(path: str) -> dict:
    """Reads blocks like:
        === h06c ===
        TITLE: Speed told the GPS lady to shut up 😤 #shorts
        DESCRIPTION:
        line 1
        line 2
    -> {"h06c": {"title": ..., "description": ...}}"""
    import re
    out, key, mode, desc = {}, None, None, []
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^===\s*(.+?)\s*===\s*$", line)
        if m:
            if key:
                out[key]["description"] = "\n".join(desc).strip()
            key, mode, desc = m.group(1).strip(), None, []
            out[key] = {"title": "", "description": ""}
        elif key and line.upper().startswith("TITLE:"):
            out[key]["title"] = line.split(":", 1)[1].strip()
        elif key and line.upper().startswith("DESCRIPTION:"):
            mode = "desc"
            rest = line.split(":", 1)[1].strip()
            if rest:
                desc.append(rest)
        elif key and mode == "desc":
            desc.append(line)
    if key:
        out[key]["description"] = "\n".join(desc).strip()
    return out


def _norm_title(s: str) -> str:
    import re
    return " ".join(re.sub(r"[^a-z0-9 ]", "", re.sub(r"#\w+", "", (s or "").lower())).split())


def add_finished_videos(db: DB, cfg: dict, project_id: int, src_folder: str, skip_posted: bool = True,
                        log=print, start_from: str | None = None) -> dict:
    """Bring in Shorts you edited yourself: titles/descriptions from a titles .txt in the folder
    (or the file name), checked, copied into the project's Clips folder, ready to approve.
    Upload order follows the file names (h06c before h07a ...)."""
    import re
    import shutil
    from .media import ffmpeg as ff
    project = db.project(project_id)
    src = Path(src_folder.strip().strip('"'))
    if not src.is_dir():
        raise FileNotFoundError(f"folder not found: {src}")
    meta = {}
    for t in sorted(src.glob("*.txt")):
        if "===" in t.read_text(encoding="utf-8", errors="replace")[:2000]:
            meta.update(parse_titles_file(str(t)))
    posted = {_norm_title(r["title"]) for r in db.q(
        "SELECT title FROM clips WHERE project_id=? AND (video_id IS NOT NULL OR status IN "
        "('approved','scheduled','verified'))", (project_id,))}
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"))
    if start_from:  # e.g. "h06c": everything before it was already uploaded
        files = [f for f in files if f.name.lower() >= start_from.strip().lower()]
    dest = folder(cfg, project, "videos")
    added, skipped, failed = [], [], []
    # newer stream parts first in the queue; files skipped earlier (before the newest posted one) go last
    keys = [re.match(r"^([A-Za-z]*\d+[a-z]?)_", f.name) for f in files]
    newest_posted_idx = -1
    for i, f in enumerate(files):
        k = keys[i].group(1) if keys[i] else f.stem
        if _norm_title((meta.get(k) or {}).get("title", "")) in posted:
            newest_posted_idx = i
    order = [i for i in range(len(files)) if i > newest_posted_idx] + \
            [i for i in range(len(files)) if i <= newest_posted_idx]
    for rank, i in enumerate(order):
        f = files[i]
        k = keys[i].group(1) if keys[i] else f.stem
        m = meta.get(k, {})
        title = m.get("title") or re.sub(r"^[A-Za-z]*\d+[a-z]?_", "", f.stem).replace("_", " ").strip().capitalize()
        if skip_posted and _norm_title(title) in posted:
            skipped.append(title)
            continue
        if db.one("SELECT id FROM clips WHERE project_id=? AND note LIKE ?", (project_id, f"%{f.name}%")):
            skipped.append(title)
            continue
        target = dest / f.name
        if not target.exists():
            shutil.copy2(f, target)
        dur = ff.probe(str(target))["duration"]
        row = {"project_id": project_id, "channel_key": project["channel_key"], "status": "candidate",
               "title": title[:100], "description": m.get("description", ""), "path": str(target),
               "start": 0.0, "end": round(dur, 2), "score": float(len(files) - rank),
               "length_bucket": learner.length_bucket(dur), "note": f"added from {f.name}",
               "created": time.time()}
        cid = db.insert("clips", row)
        rep = checker.check(str(target), dict(row, id=cid), [], [], cfg)
        db.update("clips", cid, thumb=make_thumb(str(target), min(1.0, dur / 3)),
                  verify_json=json.dumps(rep), status="verified" if rep["passed"] else "failed")
        (added if rep["passed"] else failed).append(title)
        log(f"{'ready' if rep['passed'] else 'FAILED checks'}: {title}")
    log(f"added {len(added)} video{'s' * (len(added) != 1)} ready to approve, {len(skipped)} skipped (already on the channel), "
        f"{len(failed)} failed checks")
    return {"added": added, "skipped": skipped, "failed": failed}


def rerender_clip(db: DB, cfg: dict, clip_id: int, overrides: dict, log=print):
    """Video Editor: cut the clip again from its source with new in/out points and look."""
    clip = db.one("SELECT * FROM clips WHERE id=?", (clip_id,))
    job = db.one("SELECT * FROM jobs WHERE id=?", (clip["job_id"],))
    project = db.project(clip["project_id"])
    src = job["source_path"]
    if not src or not Path(src).exists():
        db.update("clips", clip_id, status="failed", note="source video is no longer on this computer")
        raise FileNotFoundError(src)
    tr = Path(src).parent / "transcript.json"
    segs = json.loads(tr.read_text(encoding="utf-8")) if tr.exists() else []
    start = float(overrides.get("start", clip["start"]))
    end = float(overrides.get("end", clip["end"]))
    peak = clip.get("peak") if clip.get("peak") is not None and start <= clip["peak"] <= end else (start + end) / 2
    edit = dict(project.get("edit") or {})
    for k in ("layout", "captions", "caption_y", "words_per_caption", "caption_font", "caption_size",
              "uppercase", "punch_zoom", "facecam_rect"):
        if k in overrides and overrides[k] is not None:
            edit[k] = overrides[k]
    proj = dict(project, edit=edit)
    row = dict(clip, start=start, end=end, peak=peak)
    try:
        path = editor.render(row, src, segs, proj, cfg, str(folder(cfg, project, "videos")), log=log)
        others = db.q("SELECT id,start,end,source_url FROM clips WHERE source_url=? AND id<>? AND status IN "
                      "('approved','scheduled','uploaded','posted','stuck_private','verified')",
                      (clip["source_url"], clip_id))
        rep = checker.check(path, row, segs, others, cfg)
        db.update("clips", clip_id, path=path, start=start, end=end, peak=peak,
                  thumb=make_thumb(path, max(0.0, peak - start)),
                  transcript=tr_text(segs, start, end), verify_json=json.dumps(rep),
                  length_bucket=learner.length_bucket(end - start),
                  status="verified" if rep["passed"] else "failed", note="edited in the Video Editor")
        log(f"clip {clip_id} re-rendered ({end - start:.1f}s): {'passed' if rep['passed'] else 'failed checks'}")
    except Exception as e:
        db.update("clips", clip_id, status="failed", note=f"render failed: {str(e)[:200]}")
        raise


def tr_text(segs, a, b):
    from .media.transcribe import text_between
    return text_between(segs, a, b)
