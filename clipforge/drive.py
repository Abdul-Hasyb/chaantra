"""Google Drive mirror: copies each project's Samples and finished videos to
Drive / ClipForge / <Clips|Stories> / <project> / <folder>.

Uses the 'drive.file' permission: ClipForge can only see files it created itself,
never the rest of your Drive. Connect once in the app (Settings -> Google Drive).
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from .config import FOLDERS

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
TOKEN_NAME = "_google_drive.json"
FOLDER_MIME = "application/vnd.google-apps.folder"


def _token(cfg) -> Path:
    p = Path(cfg["paths"]["secrets"]) / "tokens"
    p.mkdir(parents=True, exist_ok=True)
    return p / TOKEN_NAME


def connect(cfg: dict, log=print) -> str:
    from google_auth_oauthlib.flow import InstalledAppFlow
    secret = Path(cfg["paths"]["secrets"]) / "client_secret.json"
    flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
    creds = flow.run_local_server(port=0, prompt="select_account consent", authorization_prompt_message="")
    _token(cfg).write_text(creds.to_json(), encoding="utf-8")
    email = service(cfg).about().get(fields="user(emailAddress)").execute()["user"]["emailAddress"]
    log(f"Google Drive connected: {email}")
    return email


def connected(cfg: dict) -> bool:
    return _token(cfg).exists()


def service(cfg: dict):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    tok = _token(cfg)
    if not tok.exists():
        raise RuntimeError("Google Drive is not connected")
    creds = Credentials.from_authorized_user_file(str(tok), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        tok.write_text(creds.to_json(), encoding="utf-8")
    return build("drive", "v3", credentials=creds, cache_discovery=False)


class Mirror:
    def __init__(self, svc, db, root_name: str):
        self.svc, self.db = svc, db
        self._ids: dict[tuple, str] = {}
        self.root = self.folder_id(root_name, None)

    def folder_id(self, name: str, parent: str | None) -> str:
        key = (name, parent)
        if key in self._ids:
            return self._ids[key]
        safe = name.replace("'", "\\'")
        q = f"name='{safe}' and mimeType='{FOLDER_MIME}' and trashed=false"
        q += f" and '{parent}' in parents" if parent else " and 'root' in parents"
        hit = self.svc.files().list(q=q, fields="files(id)", pageSize=1).execute().get("files", [])
        if hit:
            fid = hit[0]["id"]
        else:
            body = {"name": name, "mimeType": FOLDER_MIME, "parents": [parent] if parent else ["root"]}
            fid = self.svc.files().create(body=body, fields="id").execute()["id"]
        self._ids[key] = fid
        return fid

    def path_id(self, parts: list[str]) -> str:
        fid = self.root
        for p in parts:
            fid = self.folder_id(p, fid)
        return fid

    def push(self, local: Path, parent: str) -> bool:
        """Upload new or changed files only. Returns True if something was sent."""
        from googleapiclient.http import MediaFileUpload
        st = local.stat()
        row = self.db.one("SELECT * FROM drive_files WHERE local_path=?", (str(local),))
        if row and abs(row["mtime"] - st.st_mtime) < 1:
            return False
        media = MediaFileUpload(str(local), resumable=st.st_size > 5 * 1024 * 1024, chunksize=8 * 1024 * 1024)
        if row and row["drive_id"]:
            try:
                self.svc.files().update(fileId=row["drive_id"], media_body=media).execute()
            except Exception:
                row = None
        if not row or not row["drive_id"]:
            fid = self.svc.files().create(body={"name": local.name, "parents": [parent]},
                                          media_body=media, fields="id").execute()["id"]
        else:
            fid = row["drive_id"]
        self.db.x("INSERT INTO drive_files(local_path,drive_id,mtime,synced) VALUES(?,?,?,?) "
                  "ON CONFLICT(local_path) DO UPDATE SET drive_id=excluded.drive_id, mtime=excluded.mtime, "
                  "synced=excluded.synced", (str(local), fid, st.st_mtime, time.time()))
        return True


def sync_project(mirror: Mirror, db, cfg: dict, project: dict, log=print) -> int:
    from .pipeline import folder
    kind = project.get("kind") or "clips"
    top = "Stories" if kind == "story" else "Clips"
    sent = 0
    for key in cfg["drive"]["sync"]:
        if key not in FOLDERS[kind]:
            continue
        local = folder(cfg, project, key)
        parent = mirror.path_id([top, project["name"], FOLDERS[kind][key]])
        for f in sorted(local.iterdir()):
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() not in (".part", ".ytdl", ".ass"):
                sent += mirror.push(f, parent)
    if sent:
        log(f"Drive: {project['name']} - {sent} file{'s' * (sent != 1)} uploaded")
    return sent


def sync_all(db, cfg: dict, log=print) -> int:
    if not connected(cfg):
        log("Google Drive sync is on but Drive isn't connected (Settings -> Connect Google Drive)")
        return 0
    m = Mirror(service(cfg), db, cfg["drive"]["root_folder"])
    total = 0
    for p in db.q("SELECT id FROM projects"):
        total += sync_project(m, db, cfg, db.project(p["id"]), log)
    return total


def open_folder(path: str):
    """Open a folder in Windows File Explorer (no-op elsewhere)."""
    if hasattr(os, "startfile"):
        os.startfile(path)  # noqa: S606
