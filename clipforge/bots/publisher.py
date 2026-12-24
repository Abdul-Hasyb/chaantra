"""Bot 6 - Uploader. Connects any number of YouTube channels (any Gmail / brand account)
and uploads approved videos with a scheduled publish time, so YouTube itself publishes
them at the exact minute even if your laptop is off.

One-time setup: secrets/client_secret.json from Google Cloud (see README).
Each channel you connect gets its own token: secrets/tokens/<channel_key>.json
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

NAME = "Uploader"
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


class Offline(RuntimeError):
    """Google couldn't be reached (no internet, VPN, firewall). Not a login problem."""


class NotConnected(RuntimeError):
    pass


def _paths(cfg: dict) -> tuple[Path, Path, Path]:
    s = Path(cfg["paths"]["secrets"])
    (s / "tokens").mkdir(parents=True, exist_ok=True)
    return s / "client_secret.json", s / "tokens", s / "channels.json"


def channels(cfg: dict) -> dict:
    _, _, reg = _paths(cfg)
    return json.loads(reg.read_text(encoding="utf-8")) if reg.exists() else {}


def connect(cfg: dict, channel_key: str, log=print) -> dict:
    """Opens Google's sign-in in your browser. Pick the Gmail and the channel you want."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    secret, tokens, reg = _paths(cfg)
    if not secret.exists():
        raise FileNotFoundError(f"put your OAuth client file at {secret} (see README)")
    flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
    creds = flow.run_local_server(port=0, prompt="select_account consent",
                                  authorization_prompt_message="", open_browser=True)
    (tokens / f"{channel_key}.json").write_text(creds.to_json(), encoding="utf-8")
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    if not yt.channels().list(part="id", mine=True).execute().get("items"):
        raise RuntimeError("that Google account has no YouTube channel")
    ch = {**channel_info(yt), "connected": time.time()}  # with picture and subscriber count
    data = channels(cfg)
    data[channel_key] = ch
    reg.write_text(json.dumps(data, indent=2), encoding="utf-8")
    log(f"connected '{ch['title']}' as {channel_key}")
    return ch


def service(cfg: dict, channel_key: str):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    _, tokens, _ = _paths(cfg)
    tok = tokens / f"{channel_key}.json"
    if not tok.exists():
        raise NotConnected(f"channel '{channel_key}' is not connected yet")
    creds = Credentials.from_authorized_user_file(str(tok), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:
                from google.auth.exceptions import RefreshError
                if isinstance(e, RefreshError) and "invalid_grant" in str(e):
                    raise NotConnected(f"login for '{channel_key}' expired - reconnect it under Channels")
                raise Offline(f"couldn't reach Google right now (internet?) - will try again: {str(e)[:120]}")
            tok.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise NotConnected(f"login for '{channel_key}' is invalid - reconnect it under Channels")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def _clean(s: str) -> str:
    """YouTube rejects titles/descriptions containing < or >."""
    return (s or "").replace("<", "").replace(">", "").strip()


def rfc3339(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def upload(yt, path: str, title: str, description: str, tags: list[str], publish_at: float | None,
           cfg: dict, synthetic: bool = False, log=print, visibility: str = "public") -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    y = cfg["youtube"]
    status = {"selfDeclaredMadeForKids": bool(y["made_for_kids"]),
              "containsSyntheticMedia": bool(synthetic)}
    if visibility in ("unlisted", "private"):
        status["privacyStatus"] = visibility
    elif publish_at and publish_at > time.time() + 60:
        status.update(privacyStatus="private", publishAt=rfc3339(publish_at))
    else:
        status["privacyStatus"] = "public"
    body = {
        "snippet": {"title": _clean(title)[:100] or "Clip", "description": _clean(description)[:4900],
                    "tags": tags[:30], "categoryId": y["category_id"]},
        "status": status,
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, tries = None, 0
    while resp is None:
        try:
            st, resp = req.next_chunk()
            if st:
                log(f"uploading {int(st.progress() * 100)}%")
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and tries < 8:
                tries += 1
                log(f"YouTube is busy, trying again ({tries})")
                time.sleep(min(60, 2 ** tries))
                continue
            raise
        except (ConnectionError, TimeoutError, OSError):
            if tries < 8:
                tries += 1
                log(f"the connection dropped, trying again ({tries})")
                time.sleep(min(60, 2 ** tries))
                continue
            raise
    vid = resp["id"]
    log(f"uploaded https://youtube.com/shorts/{vid}"
        + (f" - goes public {status['publishAt']}" if "publishAt" in status else ""))
    return vid


def fetch_stats(yt, video_ids: list[str]) -> dict:
    out = {}
    for i in range(0, len(video_ids), 50):
        r = yt.videos().list(part="statistics,status", id=",".join(video_ids[i:i + 50])).execute()
        for it in r.get("items", []):
            s = it.get("statistics", {})
            out[it["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                             "comments": int(s.get("commentCount", 0)),
                             "privacy": it.get("status", {}).get("privacyStatus")}
    return out


def _iso_duration(d: str) -> float:
    import re
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", d or "")
    if not m:
        return 0.0
    dd, h, mi, se = (float(x) if x else 0.0 for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + se


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def list_channel_videos(yt, max_items: int = 500, shorts_only: bool = True) -> list[dict]:
    """Every upload on the connected channel (Shorts = up to 3 min) with views and publish time."""
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while len(ids) < max_items:
        r = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50,
                                    pageToken=token).execute()
        ids += [it["contentDetails"]["videoId"] for it in r.get("items", [])]
        token = r.get("nextPageToken")
        if not token:
            break
    out = []
    for i in range(0, len(ids), 50):
        r = yt.videos().list(part="snippet,contentDetails,statistics,status", id=",".join(ids[i:i + 50])).execute()
        for v in r.get("items", []):
            dur = _iso_duration(v["contentDetails"].get("duration"))
            if shorts_only and dur > 180:
                continue
            st, sn = v.get("statistics", {}), v["snippet"]
            pub = v["status"].get("publishAt") or sn.get("publishedAt")
            out.append({"id": v["id"], "title": sn.get("title", ""), "description": sn.get("description", ""),
                        "published": _ts(pub), "duration": dur,
                        "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
                        "comments": int(st.get("commentCount", 0)),
                        "privacy": v["status"].get("privacyStatus"),
                        "thumb_url": (sn.get("thumbnails", {}).get("high") or sn.get("thumbnails", {}).get("default") or {}).get("url")})
    return out


def list_channel_videos_public(channel_url: str, max_items: int = 200, log=print) -> list[dict]:
    """No-login fallback: read a channel's public Shorts with yt-dlp (slower, same fields)."""
    import yt_dlp
    url = channel_url.rstrip("/")
    if not url.endswith("/shorts"):
        url += "/shorts"
    with yt_dlp.YoutubeDL({"quiet": True, "extract_flat": True, "playlistend": max_items}) as y:
        flat = y.extract_info(url, download=False)
    out = []
    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as y:
        for e in flat.get("entries") or []:
            try:
                v = y.extract_info(f"https://www.youtube.com/shorts/{e['id']}", download=False)
            except Exception as ex:
                log(f"skipped {e.get('id')}: {ex}")
                continue
            out.append({"id": v["id"], "title": v.get("title", ""), "description": v.get("description", ""),
                        "published": float(v.get("timestamp") or v.get("release_timestamp") or 0),
                        "duration": float(v.get("duration") or 0), "views": int(v.get("view_count") or 0),
                        "likes": int(v.get("like_count") or 0), "comments": int(v.get("comment_count") or 0),
                        "privacy": "public", "thumb_url": v.get("thumbnail")})
    return out


def reschedule(yt, video_id: str, publish_at: float, cfg: dict) -> None:
    """Move an uploaded (not yet public) video to a new publish time on YouTube."""
    v = yt.videos().list(part="status", id=video_id).execute()["items"][0]
    st = v["status"]
    body = {"id": video_id, "status": {"privacyStatus": "private", "publishAt": rfc3339(publish_at),
                                       "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False)}}
    yt.videos().update(part="status", body=body).execute()


def update_metadata(yt, video_id: str, title: str, description: str, tags: list[str], category: str) -> None:
    body = {"id": video_id, "snippet": {"title": _clean(title)[:100] or "Clip", "description": _clean(description)[:4900],
                                        "tags": tags[:30], "categoryId": category}}
    yt.videos().update(part="snippet", body=body).execute()


def channel_info(yt) -> dict:
    it = yt.channels().list(part="snippet,statistics", mine=True).execute()["items"][0]
    sn, st = it["snippet"], it.get("statistics", {})
    return {"id": it["id"], "title": sn.get("title"), "handle": sn.get("customUrl"),
            "thumbnail": (sn.get("thumbnails", {}).get("default") or {}).get("url"),
            "subscribers": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
            "videos": int(st.get("videoCount", 0)), "views": int(st.get("viewCount", 0))}


def disconnect(cfg: dict, channel_key: str) -> None:
    secret, tokens, reg = _paths(cfg)
    (tokens / f"{channel_key}.json").unlink(missing_ok=True)
    data = channels(cfg)
    data.pop(channel_key, None)
    reg.write_text(json.dumps(data, indent=2), encoding="utf-8")


def save_channel_info(cfg: dict, channel_key: str, info: dict) -> None:
    _, _, reg = _paths(cfg)
    data = channels(cfg)
    data.setdefault(channel_key, {}).update(info, refreshed=time.time())
    reg.write_text(json.dumps(data, indent=2), encoding="utf-8")
