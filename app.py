"""ClipForge - local app.  Start with run_app.bat (or: streamlit run app.py)."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from clipforge import config, daemon, drive, pipeline
from clipforge.bots import learner, publisher
from clipforge.db import DB

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="ClipForge", page_icon="🎬", layout="wide")
cfg = config.load()
db = DB(cfg["paths"]["database"])
TZ = ZoneInfo(cfg["learner"]["timezone"])

VOICES = {
    "English - Andrew (male, warm)": "en-US-AndrewMultilingualNeural",
    "English - Brian (male, documentary)": "en-US-BrianMultilingualNeural",
    "English - Christopher (male, deep)": "en-US-ChristopherNeural",
    "English - Ava (female)": "en-US-AvaMultilingualNeural",
    "English UK - Ryan (male)": "en-GB-RyanNeural",
    "Urdu - Asad (male)": "ur-PK-AsadNeural",
    "Urdu - Uzma (female)": "ur-PK-UzmaNeural",
    "Hindi - Madhur (male)": "hi-IN-MadhurNeural",
}
LAYOUTS = ["auto", "blur_fill", "face_crop", "split", "center_crop"]
STATUS = {  # how each video state is shown everywhere in the app
    "script": ("📝", "Script to approve"), "script_ok": ("🟦", "Script approved"),
    "producing": ("⚙️", "Being made"), "candidate": ("⚙️", "Being edited"),
    "verified": ("🟡", "Ready to review"), "failed": ("❌", "Failed checks"),
    "approved": ("🟢", "Approved - waiting for a slot"), "rejected": ("🗑️", "Rejected"),
    "scheduled": ("📅", "Scheduled"), "uploaded": ("⬆️", "Uploaded - goes public at its time"),
    "posted": ("✅", "Posted"), "stuck_private": ("⚠️", "Stuck private on YouTube"),
}
JOB_STAGES = ["queued", "download", "style", "transcribe", "match", "hunt", "edit", "done"]
SAMPLE_ICON = {"queued": "⏳", "downloading": "⬇️", "ready": "✅", "failed": "❌"}


# ======================================================================= helpers
def bg(*args: str) -> None:
    """Run a bot in the background so the app stays responsive. Progress goes to the log."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen([sys.executable, "-m", "clipforge", *args], cwd=str(ROOT), creationflags=flags)


def fmt(ts, f="%a %d %b, %H:%M") -> str:
    return datetime.fromtimestamp(ts, TZ).strftime(f) if ts else "-"


def badge(status: str) -> str:
    e, label = STATUS.get(status, ("•", status))
    return f"{e} {label}"


def channel_options() -> list[str]:
    known = set(publisher.channels(cfg)) | {r["channel_key"] for r in db.q("SELECT DISTINCT channel_key FROM projects")}
    return sorted(k for k in known if k)


def latest_views() -> dict:
    return {r["clip_id"]: r["views"] for r in db.q(
        "SELECT clip_id, views FROM stats WHERE id IN (SELECT MAX(id) FROM stats GROUP BY clip_id)")}


def show_thumb(path: str | None, width: int | None = None):
    if path and Path(path).exists():
        if width:
            st.image(path, width=width)
        else:
            st.image(path)
    else:
        st.markdown("<div style='height:90px;border-radius:8px;background:#2b2f36;display:flex;"
                    "align-items:center;justify-content:center;color:#888'>no preview</div>",
                    unsafe_allow_html=True)


def open_folder_button(path: Path, key: str):
    if st.button("📂 Open folder", key=key, help=str(path)):
        try:
            drive.open_folder(str(path))
        except Exception as e:
            st.warning(f"Couldn't open it ({e}). Path: {path}")


def log_panel(n: int = 25):
    rows = db.q("SELECT at, bot, level, message FROM events ORDER BY id DESC LIMIT ?", (n,))
    if rows:
        df = pd.DataFrame(rows)
        df["at"] = df["at"].map(lambda t: datetime.fromtimestamp(t, TZ).strftime("%H:%M:%S"))
        st.dataframe(df, hide_index=True, width="stretch")
    else:
        st.caption("Nothing logged yet.")


def checks_view(verify_json: str | None):
    if not verify_json:
        return
    for c in json.loads(verify_json).get("checks", []):
        icon = "✅" if c["ok"] else ("❌" if c.get("hard") else "⚠️")
        st.caption(f"{icon} **{c['name']}** - {c['detail']}")


# ======================================================================= calendar
def calendar(where: str, args: tuple, key: str):
    """Week calendar of scheduled / uploaded / posted videos, with ✅ once YouTube confirms."""
    off = st.session_state.get(f"wk_{key}", 0)
    c1, c2, c3, _ = st.columns([1, 1, 1, 5])
    if c1.button("◀ Prev week", key=f"p_{key}"):
        st.session_state[f"wk_{key}"] = off - 1
        st.rerun()
    if c2.button("This week", key=f"t_{key}"):
        st.session_state[f"wk_{key}"] = 0
        st.rerun()
    if c3.button("Next week ▶", key=f"n_{key}"):
        st.session_state[f"wk_{key}"] = off + 1
        st.rerun()
    today = datetime.now(TZ).date()
    start = today - timedelta(days=today.weekday()) + timedelta(weeks=off)
    a = datetime.combine(start, datetime.min.time(), TZ).timestamp()
    b = a + 7 * 86400
    rows = db.q(f"SELECT c.*, p.name project FROM clips c JOIN projects p ON p.id=c.project_id "
                f"WHERE c.publish_at >= ? AND c.publish_at < ? AND c.status IN "
                f"('scheduled','uploaded','posted','stuck_private') {where} ORDER BY c.publish_at", (a, b, *args))
    views = latest_views()
    st.caption(f"Week of {start:%d %b %Y} · {len(rows)} videos · "
               "📅 planned · ⬆️ uploaded, goes public at its time · ✅ posted · ⚠️ stuck private")
    cols = st.columns(7)
    for i, col in enumerate(cols):
        day = start + timedelta(days=i)
        items = [r for r in rows if datetime.fromtimestamp(r["publish_at"], TZ).date() == day]
        with col:
            head = f"**{day:%a}**  \n{day:%d %b}"
            st.markdown(f"🔵 {head}" if day == today else head)
            for r in items:
                with st.container(border=True):
                    show_thumb(r.get("thumb"))
                    e = STATUS.get(r["status"], ("•", ""))[0]
                    st.markdown(f"{e} **{fmt(r['publish_at'], '%H:%M')}**")
                    st.caption((r["title"] or "")[:60])
                    extra = []
                    if r["status"] == "posted" and views.get(r["id"]) is not None:
                        extra.append(f"👁 {views[r['id']]:,}")
                    if r.get("video_id"):
                        extra.append(f"[open](https://youtube.com/shorts/{r['video_id']})")
                    if extra:
                        st.caption(" · ".join(extra))
            if not items:
                st.caption("—")


# ======================================================================= sidebar
projects = db.q("SELECT id, name, kind FROM projects ORDER BY id")
labels = ["🏠 Home"] + [f"{'📚' if p['kind'] == 'story' else '🎮'} {p['name']}" for p in projects] + \
         ["⚙️ Channels & Settings"]
goto = st.session_state.pop("goto", None)
if goto in labels:
    st.session_state["nav"] = goto          # jump to a page (e.g. a project you just created)
if st.session_state.get("nav") not in labels:
    st.session_state["nav"] = labels[0]
page = st.sidebar.radio("ClipForge", labels, key="nav")
st.sidebar.caption(f"Projects folder:  \n`{cfg['paths']['projects']}`")
if st.sidebar.button("🔄 Refresh"):
    st.rerun()


# ======================================================================= home
def page_home():
    st.title("🎬 ClipForge")
    with st.expander("➕ New project", expanded=not projects):
        kind = st.radio("Type", ["🎮 Clip streams (cut Shorts from long videos / lives)",
                                 "📚 Story Studio (write + make narrated Shorts)"], horizontal=False)
        is_story = kind.startswith("📚")
        name = st.text_input("Project name", placeholder="e.g. Ducky clips  /  Geography Stories")
        opts = channel_options() + ["➕ new channel key"]
        ch = st.selectbox("Posts to YouTube channel", opts)
        if ch == "➕ new channel key":
            ch = st.text_input("Channel key (short name; connect it in Channels & Settings)", placeholder="main")
        story = {}
        perm = ""
        if is_story:
            c1, c2 = st.columns(2)
            story["language"] = c1.selectbox("Narration language", ["English", "Urdu", "Hindi", "Roman Urdu"])
            story["voice"] = VOICES[c2.selectbox("Voice", list(VOICES))]
            story["style_notes"] = st.text_area("Style notes (optional)", placeholder="tone, pacing, what to avoid")
        else:
            perm = st.text_input("Permission note (how/when the streamer said yes)")
        ch_url = st.text_input("Channel link (optional) - e.g. https://www.youtube.com/@yourchannel",
                               help="If this channel already has Shorts, ClipForge imports them: views, post "
                                    "times, and uses them as style samples.")
        do_import = st.checkbox("Import the Shorts already on this channel", value=True)
        if st.button("Create project", type="primary"):
            if not name.strip() or not ch:
                st.error("Give it a name and a channel.")
            elif db.one("SELECT id FROM projects WHERE name=?", (name.strip(),)):
                st.error("A project with that name already exists.")
            else:
                pid = db.insert("projects", {"name": name.strip(), "kind": "story" if is_story else "clips",
                                             "channel_key": ch.strip(), "permission_note": perm,
                                             "story_json": json.dumps(story) if is_story else None,
                                             "channel_url": ch_url.strip() or None,
                                             "created": time.time()})
                d = pipeline.project_dir(cfg, db.project(pid))
                if do_import and (ch_url.strip() or ch.strip() in publisher.channels(cfg)):
                    bg("import-channel", str(pid))
                st.session_state["goto"] = f"{'📚' if is_story else '🎮'} {name.strip()}"
                st.success(f"Created. Folder: {d}")
                st.rerun()

    if projects:
        st.subheader("Projects")
        views = latest_views()
        cols = st.columns(3)
        for i, p in enumerate(projects):
            cnt = {r["status"]: r["n"] for r in db.q(
                "SELECT status, COUNT(*) n FROM clips WHERE project_id=? GROUP BY status", (p["id"],))}
            nxt = db.one("SELECT publish_at FROM clips WHERE project_id=? AND publish_at>? AND status IN "
                         "('scheduled','uploaded') ORDER BY publish_at LIMIT 1", (p["id"], time.time()))
            last = db.one("SELECT thumb FROM clips WHERE project_id=? AND thumb IS NOT NULL ORDER BY id DESC LIMIT 1",
                          (p["id"],))
            tot = sum(views.get(r["id"], 0) for r in db.q("SELECT id FROM clips WHERE project_id=?", (p["id"],)))
            with cols[i % 3].container(border=True):
                show_thumb(last["thumb"] if last else None)
                full = db.project(p["id"])
                st.markdown(f"### {'📚' if p['kind'] == 'story' else '🎮'} {p['name']}")
                st.caption(f"→ `{full['channel_key']}`")
                m1, m2 = st.columns(2)
                m1.metric("To review", cnt.get("verified", 0) + cnt.get("script", 0))
                m2.metric("Scheduled", cnt.get("scheduled", 0) + cnt.get("uploaded", 0))
                m3, m4 = st.columns(2)
                m3.metric("Posted", cnt.get("posted", 0))
                m4.metric("Views", f"{tot:,}")
                st.caption(f"Next post: {fmt(nxt['publish_at']) if nxt else '-'}")
                if st.button("Open", key=f"open{p['id']}"):
                    st.session_state["goto"] = f"{'📚' if p['kind'] == 'story' else '🎮'} {p['name']}"
                    st.rerun()
        st.subheader("📅 Everything scheduled")
        calendar("", (), "home")
    st.subheader("What the bots are doing")
    log_panel(30)


# ======================================================================= project page
def samples_tab(p: dict):
    sdir = pipeline.folder(cfg, p, "samples")
    st.markdown("Give it **sample Shorts** in the style you want: YouTube Shorts, Instagram Reels, TikToks. "
                "It learns *which moments* and *how they're edited* from these.")
    c1, c2 = st.columns([3, 2])
    with c1:
        links = st.text_area("Sample links (one per line)", key=f"sl{p['id']}", height=120,
                             placeholder="https://youtube.com/shorts/...\nhttps://www.instagram.com/reel/...")
        if st.button("⬇️ Add & download samples", key=f"sd{p['id']}", type="primary"):
            n = pipeline.add_sample_links(db, cfg, p["id"], links)
            bg("samples", str(p["id"]))
            st.success(f"{n} new links added - downloading in the background. Refresh in a minute.")
    with c2:
        ups = st.file_uploader("…or upload video files", type=["mp4", "mov", "webm", "mkv"],
                               accept_multiple_files=True, key=f"up{p['id']}")
        if ups and st.button("Save uploaded files", key=f"su{p['id']}"):
            for u in ups:
                (sdir / u.name).write_bytes(u.getbuffer())
            pipeline.register_local_samples(db, cfg, p["id"])
            st.rerun()
        st.caption(f"Or drop files straight into the folder: `{sdir}`")
        b1, b2 = st.columns(2)
        with b1:
            open_folder_button(sdir, f"of{p['id']}")
        if b2.button("🔍 Scan folder", key=f"sc{p['id']}"):
            n = pipeline.register_local_samples(db, cfg, p["id"])
            st.toast(f"{n} new files found")
            st.rerun()

    samples = db.q("SELECT * FROM samples WHERE project_id=? ORDER BY id", (p["id"],))
    ready = sum(s["status"] == "ready" for s in samples)
    st.markdown(f"**{len(samples)} samples** · {ready} ready" +
                ("  ·  5-20 is ideal" if ready < 5 else ""))
    cols = st.columns(6)
    for i, s in enumerate(samples):
        with cols[i % 6].container(border=True):
            show_thumb(s.get("thumb"))
            st.caption(f"{SAMPLE_ICON.get(s['status'], '')} {(s.get('title') or s.get('url') or '')[:40]}")
            if s["status"] == "failed":
                st.caption(f"⚠️ {s.get('error', '')[:150]}")
            if st.button("Remove", key=f"rm{s['id']}"):
                db.x("DELETE FROM samples WHERE id=?", (s["id"],))
                if s.get("path") and Path(s["path"]).exists():
                    Path(s["path"]).unlink()
                st.rerun()

    st.divider()
    sty = p.get("style")
    h1, h2 = st.columns([4, 1])
    h1.subheader("🎨 Learned style")
    if h2.button("Re-learn style", key=f"rl{p['id']}", disabled=ready == 0):
        bg("samples", str(p["id"]))
        st.toast("Studying the samples…")
    if sty and sty.get("n_refs"):
        m = st.columns(6)
        m[0].metric("Samples studied", sty.get("n_refs", 0))
        m[1].metric("Layout", sty.get("layout", "-"))
        m[2].metric("Typical length", f"{sty.get('duration_median', 0):.0f}s")
        m[3].metric("Peak at", f"{sty.get('peak_position', 0)*100:.0f}% in")
        m[4].metric("Cuts / min", f"{sty.get('cuts_per_min', 0):.0f}")
        m[5].metric("Captions", "yes" if sty.get("has_captions") else "no")
        if sty.get("keywords"):
            st.caption("Words that show up in your samples: " + ", ".join(sty["keywords"][:20]))
    else:
        st.caption("Not learned yet - add samples, then it studies them automatically.")


def sources_tab(p: dict):
    st.markdown("Paste the **long videos or lives** to cut clips from (YouTube, Twitch, or a file path).")
    src = st.text_area("Source links (one per line)", key=f"src{p['id']}", height=100,
                       placeholder="https://www.youtube.com/watch?v=...\nhttps://www.twitch.tv/videos/...")
    has_posted = db.one("SELECT COUNT(*) n FROM clips WHERE project_id=? AND video_id IS NOT NULL",
                        (p["id"],))["n"]
    modes = ["Whole video", "After a time I choose"]
    if has_posted:
        modes.insert(0, "Continue after my last uploaded Short (auto-find it)")
    mode = st.radio("Where to start", modes, key=f"md{p['id']}", horizontal=True)
    start_opt = None
    if mode.startswith("Continue"):
        start_opt = "after_last"
        st.caption("It finds every Short you already posted inside the video (by what's said), never re-cuts "
                   "those moments, and continues right after the newest one.")
    elif mode.startswith("After a time"):
        hms = st.text_input("Start at (hh:mm:ss)", "00:00:00", key=f"hms{p['id']}")
        try:
            hh, mm, ss = (int(x) for x in hms.split(":"))
            start_opt = hh * 3600 + mm * 60 + ss
        except ValueError:
            st.error("Use hh:mm:ss, e.g. 05:30:00")
    if st.button("▶ Find & edit clips", key=f"go{p['id']}", type="primary"):
        ids = [db.insert("jobs", {"project_id": p["id"], "url": u.strip(), "status": "queued",
                                  "stage": "queued", "created": time.time(),
                                  "options_json": json.dumps({"start": start_opt}) if start_opt else None})
               for u in src.splitlines() if u.strip()]
        if ids:
            bg("run-jobs", *map(str, ids))
            st.success(f"{len(ids)} sources queued. They run one after another (GPU). Refresh to watch.")
    jobs = db.q("SELECT * FROM jobs WHERE project_id=? ORDER BY id DESC", (p["id"],))
    for j in jobs:
        with st.container(border=True):
            info = json.loads(j["info_json"]) if j.get("info_json") else {}
            stage = (j.get("stage") or "queued").split(" ")[0]
            frac = 1.0 if j["status"] == "done" else (JOB_STAGES.index(stage) / (len(JOB_STAGES) - 1)
                                                      if stage in JOB_STAGES else 0.5)
            icon = {"done": "✅", "failed": "❌", "running": "⚙️"}.get(j["status"], "⏳")
            st.markdown(f"{icon} **{info.get('title') or j['url']}**")
            st.progress(frac, text=f"{j['status']} · {j.get('stage') or ''}")
            n = db.one("SELECT COUNT(*) n FROM clips WHERE job_id=?", (j["id"],))["n"]
            st.caption(f"{j['url']} · {n} clips · {fmt(j['created'])}")
            if j["status"] == "failed" and j.get("error"):
                with st.expander("Error"):
                    st.code(j["error"][-2000:])


def scripts_tab(p: dict):
    st.markdown("Give a topic and how many. The Writer drafts **original** scripts in your samples' style; "
                "you approve each one, then it makes the videos.")
    c1, c2, c3 = st.columns([3, 1, 1])
    topic = c1.text_input("Topic / theme", key=f"tp{p['id']}", placeholder="e.g. countries with strange borders")
    n = c2.number_input("How many?", 1, 50, int(cfg["story"]["batch_size"]), step=5, key=f"n{p['id']}")
    c3.write("")
    if c3.button("✍️ Write", key=f"w{p['id']}", type="primary") and topic:
        bg("write-scripts", "--project", p["name"], "--topic", topic, "--count", str(int(n)))
        st.success(f"Writing {n} scripts… refresh in a minute. Approve them, then write the next batch.")
    drafts = db.q("SELECT * FROM clips WHERE project_id=? AND status='script' ORDER BY id", (p["id"],))
    st.markdown(f"**{len(drafts)} scripts waiting**")
    for c in drafts:
        s = json.loads(c["script_json"])
        with st.container(border=True):
            title = st.text_input("Title", c["title"], key=f"t{c['id']}")
            body = st.text_area("Lines  (narration | footage keywords)",
                                "\n".join(f"{l['text']} | {l.get('visual', '')}" for l in s["lines"]),
                                height=150, key=f"b{c['id']}")
            if s.get("fact_check"):
                st.warning("Double-check: " + " · ".join(s["fact_check"]))
            a, r, _ = st.columns([1, 1, 4])
            if a.button("✅ Approve", key=f"a{c['id']}"):
                lines = []
                for row in body.splitlines():
                    if row.strip():
                        txt, _, vis = row.partition("|")
                        lines.append({"text": txt.strip(), "visual": vis.strip()})
                s.update(title=title, lines=lines)
                db.update("clips", c["id"], title=title, script_json=json.dumps(s, ensure_ascii=False),
                          transcript=" ".join(l["text"] for l in lines), status="script_ok")
                st.rerun()
            if r.button("🗑️ Reject", key=f"r{c['id']}"):
                db.update("clips", c["id"], status="rejected")
                st.rerun()
    ok = db.q("SELECT id FROM clips WHERE project_id=? AND status='script_ok'", (p["id"],))
    if ok:
        st.info(f"{len(ok)} approved scripts ready to become videos.")
        if st.button("🎬 Make the videos", key=f"mk{p['id']}", type="primary"):
            bg("produce", *[str(r["id"]) for r in ok])
            st.success("Making them… they appear in the Videos tab.")


def videos_tab(p: dict):
    vdir = pipeline.folder(cfg, p, "videos")
    groups = {
        "🟡 Ready to review": ("verified",),
        "🟢 Approved / 📅 Scheduled / ⬆️ Uploaded": ("approved", "scheduled", "uploaded"),
        "✅ Posted": ("posted", "stuck_private"),
        "❌ Failed": ("failed",),
        "🗑️ Rejected": ("rejected",),
    }
    counts = {g: db.one(f"SELECT COUNT(*) n FROM clips WHERE project_id=? AND status IN "
                        f"({','.join('?'*len(s))})", (p["id"], *s))["n"] for g, s in groups.items()}
    g = st.radio("Show", list(groups), horizontal=True, key=f"g{p['id']}",
                 format_func=lambda x: f"{x} ({counts[x]})")
    sts = groups[g]
    clips = db.q(f"SELECT * FROM clips WHERE project_id=? AND status IN ({','.join('?'*len(sts))}) "
                 f"ORDER BY COALESCE(publish_at, 0), score DESC, id DESC LIMIT 60", (p["id"], *sts))
    with st.expander("📂 Add videos you already edited (they get scheduled + uploaded like the rest)"):
        st.caption("Point it at a folder of finished Shorts. If the folder has a titles .txt "
                   "(=== h06c === / TITLE: / DESCRIPTION:), titles and descriptions come from it; otherwise "
                   "from the file names. Ones already on the channel are skipped. Upload order follows the file names.")
        fp = st.text_input("Folder", key=f"ff{p['id']}", placeholder=r"C:\Users\you\Downloads\speed_stream\shorts")
        sf = st.text_input("Start from file (optional) - e.g. h06c: files before it are skipped",
                           key=f"fs{p['id']}")
        inc = st.checkbox("Also add ones that are already on the channel", value=False, key=f"fi{p['id']}")
        if st.button("➕ Add finished videos", key=f"fa{p['id']}") and fp.strip():
            bg("add-finished", str(p["id"]), fp.strip().strip('"'), *(["--include-posted"] if inc else []),
               *(["--start-from", sf.strip()] if sf.strip() else []))
            st.success("Adding… they appear under 🟡 Ready to review in a minute.")
    t1, t2, _ = st.columns([2, 1, 3])
    with t2:
        open_folder_button(vdir, f"ov{p['id']}")
    if sts == ("verified",) and clips and t1.button(f"✅ Approve all {len(clips)} + schedule", key=f"aa{p['id']}"):
        for c in clips:
            db.update("clips", c["id"], status="approved")
        daemon.plan_round(db, cfg, log=lambda m: db.log("Scheduler", m))
        st.rerun()
    views = latest_views()
    cols = st.columns(3)
    for i, c in enumerate(clips):
        with cols[i % 3].container(border=True):
            if c["path"] and Path(c["path"]).exists():
                st.video(c["path"])
            elif c.get("video_id"):
                st.video(f"https://www.youtube.com/watch?v={c['video_id']}")
            st.markdown(f"**{badge(c['status'])}**" +
                        (f" · {fmt(c['publish_at'])}" if c.get("publish_at") else "") +
                        (f" · 👁 {views[c['id']]:,}" if c["id"] in views else ""))
            st.caption(f"#{c['id']} · {c.get('moment_type') or ''} · score {c.get('score') or 0:.2f} · "
                       f"{(c['end'] or 0) - (c['start'] or 0):.0f}s")
            if c.get("note"):
                st.caption(f"ℹ️ {c['note']}")
            if c["status"] in ("verified", "approved", "scheduled"):
                title = st.text_input("Title", c["title"] or "", key=f"vt{c['id']}")
                desc = st.text_area("Description", c["description"] or "", key=f"vd{c['id']}", height=70)
            with st.expander("Checks"):
                checks_view(c["verify_json"])
            a, r = st.columns(2)
            if c["status"] == "verified" and a.button("✅ Approve", key=f"va{c['id']}"):
                db.update("clips", c["id"], title=title, description=desc, status="approved")
                daemon.plan_round(db, cfg, log=lambda m: db.log("Scheduler", m))
                st.rerun()
            if c["status"] in ("approved", "scheduled") and a.button("💾 Save text", key=f"vs{c['id']}"):
                db.update("clips", c["id"], title=title, description=desc)
                st.toast("Saved")
            if c["status"] in ("verified", "approved", "scheduled", "failed") and \
                    r.button("🗑️ Reject", key=f"vr{c['id']}"):
                db.update("clips", c["id"], status="rejected", publish_at=None)
                st.rerun()
            if c.get("video_id"):
                st.markdown(f"[Open on YouTube](https://youtube.com/shorts/{c['video_id']})")
    if not clips:
        st.caption("Nothing here yet.")


def schedule_tab(p: dict):
    b1, b2, _ = st.columns([2, 2, 3])
    if b1.button("📅 Plan approved videos now", key=f"pl{p['id']}"):
        n = daemon.plan_round(db, cfg, log=lambda m: db.log("Scheduler", m))
        st.toast(f"{n} videos planned")
        st.rerun()
    if b2.button("⬆️ Run scheduler once (upload + check)", key=f"rs{p['id']}"):
        bg("scheduler", "--once")
        st.toast("Running… refresh in a minute")
    only = st.toggle("Only this project", value=True, key=f"oc{p['id']}",
                     help="Off = everything going to this channel")
    if only:
        calendar("AND c.project_id=?", (p["id"],), f"p{p['id']}")
    else:
        calendar("AND c.channel_key=?", (p["channel_key"],), f"c{p['id']}")
    st.caption("Keep **run_scheduler.bat** open: it uploads each video up to "
               f"{cfg['schedule']['upload_ahead_hours']}h before its time with a YouTube publish time, "
               "so it goes public on time even if your laptop is off then. It ticks ✅ once YouTube confirms.")


def learning_tab(p: dict):
    ch = p["channel_key"]
    s = learner.summary(db, ch, cfg["learner"])
    st.markdown(f"What channel `{ch}` has learned from **{s['videos_scored']}** videos with 24h stats.")
    if s["videos_scored"] < 5:
        st.info("Still exploring - patterns mean something after ~10-20 posts on this channel.")
    sl = pd.DataFrame([{"slot": a, "expected boost": v["mean"], "posts": v["n"]}
                       for a, v in s["slots"].items()]).sort_values("slot")
    st.caption("Best posting times")
    st.bar_chart(sl, x="slot", y="expected boost")
    c1, c2, c3 = st.columns(3)
    for col, (label, key) in zip((c1, c2, c3), (("Posts per day", "posts_per_day"),
                                                ("Moment types / topics", "moment_types"),
                                                ("Lengths", "lengths"))):
        rows = [{"what": a, "boost": round(v["mean"], 3), "posts": v["n"]} for a, v in s[key].items()]
        col.caption(label)
        if rows:
            col.dataframe(pd.DataFrame(rows).sort_values("boost", ascending=False), hide_index=True)


def editing_tab(p: dict):
    e = p["edit"]
    sty = p.get("style") or {}
    lay = st.selectbox("Layout", LAYOUTS, index=LAYOUTS.index(e.get("layout", "auto")), key=f"lay{p['id']}",
                       help="auto = learned from your samples")
    cap = st.toggle("Captions", value=e.get("captions", sty.get("has_captions", True)), key=f"cap{p['id']}")
    cy = st.slider("Caption height (0 top - 1 bottom)", 0.3, 0.9,
                   float(e.get("caption_y") or sty.get("caption_y") or 0.7), key=f"cy{p['id']}")
    fr = st.text_input("Facecam box for split layout: x, y, w, h (0-1), blank = auto",
                       value=",".join(map(str, e.get("facecam_rect") or [])), key=f"fr{p['id']}")
    tt = st.text_input("Title template", p["title_template"], key=f"tt{p['id']}")
    chs = channel_options()
    ch = st.selectbox("YouTube channel", chs, index=chs.index(p["channel_key"]) if p["channel_key"] in chs else 0,
                      key=f"ch{p['id']}")
    if st.button("💾 Save", key=f"sv{p['id']}"):
        rect = [float(x) for x in fr.split(",")] if fr.strip() else None
        db.update("projects", p["id"], title_template=tt, channel_key=ch, edit_json=json.dumps(
            {"layout": lay, "captions": cap, "caption_y": cy, "facecam_rect": rect}))
        st.success("Saved")


def page_project(p: dict):
    is_story = p.get("kind") == "story"
    d = pipeline.project_dir(cfg, p)
    h1, h2, h3 = st.columns([5, 1, 1])
    h1.title(f"{'📚' if is_story else '🎮'} {p['name']}")
    h1.caption(f"Posts to `{p['channel_key']}` · folder `{d}`" +
               (f" · permission: {p['permission_note']}" if p.get("permission_note") else ""))
    with h2:
        open_folder_button(d, f"opf{p['id']}")
    if cfg["drive"]["enabled"] and h3.button("☁️ Sync Drive", key=f"dr{p['id']}"):
        bg("sync-drive")
        st.toast("Syncing to Google Drive…")
    with st.expander("📥 Import Shorts already on this channel"):
        st.caption("Brings in what's already posted: shown as ✅ with views and post times, the Learner trains on "
                   "them, and they can be used as style samples. If the channel is connected it uses the YouTube "
                   "API (exact); otherwise it reads the public channel page.")
        cu = st.text_input("Channel link", p.get("channel_url") or "", key=f"cu{p['id']}",
                           placeholder="https://www.youtube.com/@yourchannel")
        smp = st.checkbox("Also use them as style samples", value=True, key=f"ims{p['id']}")
        if st.button("📥 Import now", key=f"imp{p['id']}"):
            if cu.strip() and cu.strip() != (p.get("channel_url") or ""):
                db.update("projects", p["id"], channel_url=cu.strip())
            args = ["import-channel", str(p["id"])] + (["--url", cu.strip()] if cu.strip() else []) + \
                   ([] if smp else ["--no-samples"])
            bg(*args)
            st.success("Importing… refresh in a minute (Clips → ✅ Posted, and the Schedule calendar).")
    names = (["1 · Samples", "2 · Scripts", "3 · Videos", "4 · Schedule", "5 · Learning"] if is_story else
             ["1 · Samples", "2 · Sources", "3 · Clips", "4 · Schedule", "5 · Learning", "⚙️ Editing"])
    tabs = st.tabs(names)
    with tabs[0]:
        samples_tab(p)
    with tabs[1]:
        if is_story:
            scripts_tab(p)
        else:
            sources_tab(p)
    with tabs[2]:
        videos_tab(p)
    with tabs[3]:
        schedule_tab(p)
    with tabs[4]:
        learning_tab(p)
    if not is_story:
        with tabs[5]:
            editing_tab(p)


# ======================================================================= settings
def page_settings():
    st.title("⚙️ Channels & Settings")
    st.subheader("YouTube channels")
    for k, v in publisher.channels(cfg).items():
        st.write(f"✅ `{k}` → **{v['title']}**")
    for k in channel_options():
        if k not in publisher.channels(cfg):
            st.write(f"⚪ `{k}` - not connected yet")
    key = st.text_input("Channel key to connect", placeholder="main")
    if st.button("🔐 Connect a YouTube channel (opens Google sign-in)") and key:
        bg("connect", key.strip())
        st.info("Your browser opens. Pick the Gmail + channel, allow it, then refresh here. "
                "The Gmail must be a test user in Google Cloud.")
    if not (Path(cfg["paths"]["secrets"]) / "client_secret.json").exists():
        st.warning("secrets/client_secret.json is missing (README step 3).")

    st.subheader("☁️ Google Drive")
    if drive.connected(cfg):
        st.write("✅ Drive connected")
    if st.button("Connect Google Drive"):
        bg("connect-drive")
        st.info("Your browser opens - pick the Gmail whose Drive should hold the copies.")
    on = st.toggle("Copy project folders (samples + finished videos) to Drive automatically",
                   value=bool(cfg["drive"]["enabled"]))
    if on != bool(cfg["drive"]["enabled"]):
        config.save_ui_setting("drive", "enabled", on)
        st.rerun()
    st.caption(f"Drive folder: My Drive / {cfg['drive']['root_folder']} / Clips|Stories / <project>. "
               "ClipForge can only see the files it creates, nothing else in your Drive.")
    if drive.connected(cfg) and st.button("Sync now"):
        bg("sync-drive")
        st.toast("Syncing…")

    st.subheader("Folders")
    st.write(f"Projects: `{cfg['paths']['projects']}`")
    newp = st.text_input("Move new projects to another folder (e.g. E:/ClipForge Projects)")
    if st.button("Save folder") and newp.strip():
        config.save_ui_setting("paths", "projects", newp.strip())
        st.success("Saved - restart the app (close and reopen run_app.bat).")
    st.subheader("Log")
    log_panel(40)


# ======================================================================= router
if page == "🏠 Home":
    page_home()
elif page == "⚙️ Channels & Settings":
    page_settings()
else:
    idx = labels.index(page) - 1
    page_project(db.project(projects[idx]["id"]))
