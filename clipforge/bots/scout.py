"""Bot 1 - Downloader. Gets the source video (1080p) and the chat replay from a link.

Works with YouTube videos, YouTube lives (records from the start), Twitch VODs and
Twitch lives (records until the stream ends), upcoming lives (waits for them to start),
or a local file path.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

NAME = "Downloader"
VIDEO_EXT = (".mp4", ".mkv", ".webm", ".mov")


def cookie_opts(cfg: dict, url: str = "") -> dict:
    """Login cookies for yt-dlp, for when YouTube/Instagram start asking 'are you a bot?'."""
    ck = cfg.get("cookies") or {}
    if "instagram" in url and cfg.get("instagram_cookies") and Path(cfg["instagram_cookies"]).exists():
        return {"cookiefile": cfg["instagram_cookies"]}
    if ck.get("file") and Path(ck["file"]).exists():
        return {"cookiefile": ck["file"]}
    if ck.get("from_browser"):
        return {"cookiesfrombrowser": (ck["from_browser"],)}
    return {}


def friendly_error(e: Exception) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "").strip()
    if "confirm you" in msg and "bot" in msg:
        return ("YouTube is asking for a sign-in (too many downloads for now). Wait a few hours, choose Firefox under "
                "Settings, Browser for YouTube downloads, or add the video file yourself.")
    return (msg.splitlines() or [type(e).__name__])[0][:300]


def clean_url(url: str) -> str:
    return url.strip().strip('"').strip("'").strip()


def is_local(url: str) -> bool:
    return os.path.exists(clean_url(url))


def download(url: str, out_dir: str, cfg: dict, log=print) -> dict:
    """Return {path, title, uploader, duration, is_live, chat_path, url}."""
    url = clean_url(url)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if is_local(url):
        log(f"using local file {url}")
        return {"path": str(Path(url).resolve()), "title": Path(url).stem, "uploader": "",
                "duration": None, "is_live": False, "chat_path": None, "url": url}

    done = out / "source.json"
    if done.exists():
        info = json.loads(done.read_text(encoding="utf-8"))
        if Path(info["path"]).exists():
            log("source already downloaded")
            return info

    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "wait_for_video": (15, 300),
                           **cookie_opts(cfg, url)}) as y:
        meta = y.extract_info(url, download=False)
    is_live = bool(meta.get("is_live"))
    is_yt = "youtube" in (meta.get("extractor") or "").lower()
    log(f"'{meta.get('title')}' by {meta.get('uploader')} "
        f"({'LIVE - recording until it ends' if is_live else 'VOD'})")

    chat_thread, chat_box = None, {}
    if cfg["download"]["chat"] and is_yt:
        # live chat must run in its own downloader, or it blocks the video until the stream ends
        chat_thread = threading.Thread(target=_yt_chat_worker, args=(url, out, chat_box), daemon=True)
        chat_thread.start()

    last = {"t": 0.0}

    def hook(d):
        if d.get("status") == "downloading" and time.time() - last["t"] > 60:
            last["t"] = time.time()
            log(f"downloading {d.get('_percent_str', '').strip() or d.get('_downloaded_bytes_str', '')}")

    h = cfg["download"]["max_height"]
    opts = {
        "format": f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]",
        "merge_output_format": "mp4",
        "outtmpl": str(out / "source.%(ext)s"),
        "quiet": True, "noprogress": True,
        "progress_hooks": [hook],
        "retries": 10, "fragment_retries": 50,
        "concurrent_fragment_downloads": 4,
        "wait_for_video": (15, 300),
        **cookie_opts(cfg, url),
    }
    if is_live:
        opts["live_from_start"] = bool(cfg["download"]["live_from_start"])

    with yt_dlp.YoutubeDL(opts) as y:
        res = y.extract_info(url, download=True)
    path = None
    for d in (res or {}).get("requested_downloads") or []:
        if d.get("filepath") and Path(d["filepath"]).exists():
            path = d["filepath"]
    if not path:
        vids = [f for f in out.glob("source.*") if f.suffix.lower() in VIDEO_EXT]
        if not vids:
            raise RuntimeError("download finished but no video file was found")
        path = str(vids[0])

    if chat_thread:
        chat_thread.join(timeout=120)
    chat = _get_chat(url, meta, out, cfg, chat_box, log)
    info = {"path": str(path), "title": meta.get("title"), "uploader": meta.get("uploader"),
            "duration": meta.get("duration"), "is_live": is_live, "chat_path": chat, "url": url}
    done.write_text(json.dumps(info), encoding="utf-8")
    return info


def download_sample(url: str, dest_dir: str, cfg: dict) -> tuple[str, str]:
    """Download one sample Short / Reel / TikTok into the project's Samples folder."""
    import yt_dlp

    url = clean_url(url)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": "bv*+ba/b", "format_sort": ["res:1080", "vcodec:h264"],  # 1080p at most, in the format everything can open
        "merge_output_format": "mp4",
        "outtmpl": str(dest / "%(extractor_key)s_%(id)s.%(ext)s"),
        "quiet": True, "noprogress": True, "noplaylist": True,
        "retries": 5,
    }
    opts.update(cookie_opts(cfg, url))
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(url, download=True)
    path = None
    for d in info.get("requested_downloads") or []:
        if d.get("filepath") and Path(d["filepath"]).exists():
            path = d["filepath"]
    if not path:
        hits = [f for f in dest.glob(f"*_{info.get('id')}.*") if f.suffix.lower() in VIDEO_EXT]
        if not hits:
            raise RuntimeError("downloaded, but the video file was not found")
        path = str(hits[0])
    return path, (info.get("title") or info.get("id") or "sample")[:80]


def _yt_chat_worker(url: str, out: Path, box: dict):
    try:
        import yt_dlp
        box["started"] = time.time()
        with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True, "writesubtitles": True,
                               "subtitleslangs": ["live_chat"], "outtmpl": str(out / "chat_raw.%(ext)s"),
                               "wait_for_video": (15, 300)}) as y:
            y.download([url])
    except Exception as e:
        box["error"] = str(e)


def _get_chat(url: str, meta: dict, out: Path, cfg: dict, box: dict, log) -> str | None:
    """Normalise chat into [[seconds_into_video, text], ...] saved as chat.json."""
    if not cfg["download"]["chat"]:
        return None
    dest = out / "chat.json"
    msgs: list[list] = []
    yt_chat = next(iter(out.glob("*.live_chat.json")), None)
    if yt_chat:
        start_ts = meta.get("release_timestamp") or meta.get("timestamp")
        with open(yt_chat, encoding="utf-8") as f:
            for line in f:
                try:
                    msgs.extend(parse_yt_chat_line(json.loads(line), start_ts,
                                                   prefer_offset=not meta.get("is_live")))
                except Exception:
                    continue
    elif "twitch" in (meta.get("extractor") or "").lower():
        try:
            from chat_downloader import ChatDownloader
            for m in ChatDownloader().get_chat(url):
                t = m.get("time_in_seconds")
                if t is not None:
                    msgs.append([float(t), m.get("message", "")])
        except Exception as e:
            log(f"no Twitch chat ({type(e).__name__}) - continuing without it")
    if box.get("error") and not msgs:
        log(f"no YouTube chat ({box['error'][:120]})")
    msgs = [m for m in msgs if m[0] >= 0]
    if not msgs:
        return None
    dest.write_text(json.dumps(msgs, ensure_ascii=False), encoding="utf-8")
    log(f"chat replay: {len(msgs)} messages")
    return str(dest)


def parse_yt_chat_line(obj: dict, stream_start_ts: float | None = None,
                       prefer_offset: bool = True) -> list[list]:
    """Handles both replay (VOD) lines and live-recorded lines from yt-dlp."""
    res = []
    replay = obj.get("replayChatItemAction", {})
    offset = obj.get("videoOffsetTimeMsec", replay.get("videoOffsetTimeMsec"))
    actions = replay.get("actions") or obj.get("actions") or []
    if not actions and "addChatItemAction" in obj:
        actions = [obj]
    for act in actions:
        item = act.get("addChatItemAction", {}).get("item", {})
        r = item.get("liveChatTextMessageRenderer") or item.get("liveChatPaidMessageRenderer")
        if not r:
            continue
        t = None
        usec = r.get("timestampUsec")
        if offset is not None and prefer_offset:
            t = int(offset) / 1000.0                       # replay: exact video offset
        elif usec and stream_start_ts:
            t = int(usec) / 1e6 - float(stream_start_ts)   # exact, also for live recordings
        elif offset is not None:
            t = int(offset) / 1000.0
        if t is None:
            continue
        text = "".join(x.get("text", "") for x in r.get("message", {}).get("runs", []))
        res.append([t, text])
    return res


def load_chat(path: str | None) -> list[list]:
    if not path or not os.path.exists(path):
        return []
    return json.loads(Path(path).read_text(encoding="utf-8"))


def safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9 _.-]+", "", s).strip()[:60] or "clip"
