"""Checks that Chaantra works on this computer. It uploads nothing and changes nothing: it reads a copy of the database.
Run it with check_this_pc.bat; the result is in check_this_pc.txt."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
bad: list[str] = []


def check(name):
    def run(f):
        t = time.time()
        try:
            said, ok = f(), True
        except Exception as e:  # noqa: BLE001
            said, ok = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}", False
            bad.append(name)
        print(f"{'ok  ' if ok else 'BAD '} {name} ({time.time() - t:.1f} s): {said}", flush=True)
    return run


print(f"Chaantra on {platform.platform()}, Python {platform.python_version()}, {time.strftime('%d %b %Y %H:%M')}", flush=True)


@check("notices when a program is gone")
def _():
    from clipforge import locks
    me = locks._began(os.getpid())
    assert me is not None and abs(time.time() - me) < 600, f"this program began at {me}"
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    time.sleep(1)
    alive = locks._began(p.pid)
    p.kill()
    p.wait()
    assert alive and abs(alive - time.time()) < 60, alive
    pid = p.pid
    del p
    time.sleep(.5)
    assert locks._began(pid) is None, "a finished program still counts as running"
    return "yes"


@check("the leftover claims in your folder")
def _():
    from clipforge import config, locks
    cfg = config.load()
    d = Path(cfg["paths"]["workspace"]) / "locks"
    return ", ".join(f"{f.name}: {'in use' if locks.held(cfg, f.stem) else 'free'}" for f in d.glob("*.lock")) or "none"


@check("the bots start")
def _():
    r = subprocess.run([sys.executable, "-m", "clipforge", "--help"], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and "upload" in r.stdout, r.stderr[-600:]
    return "yes"


@check("the window and the tray icon")
def _():
    import pystray  # noqa: F401
    import webview  # noqa: F401
    import chaantra_app  # noqa: F401
    return "ready"


@check("every page's data, with a copy of your database")
def _():
    from fastapi.testclient import TestClient
    import server
    cfg = server.config.load()
    tmp = Path(tempfile.mkdtemp(prefix="chaantra_check_"))
    shutil.copy2(cfg["paths"]["database"], tmp / "copy.db")
    real = server.config.load

    def load(path=None):
        c = real(path) if path else real()
        c["paths"]["database"] = str(tmp / "copy.db")
        return c
    server.config.load = load
    server.bg = lambda *a: None
    c = TestClient(server.app)
    took: list = []

    def get(url):
        t = time.time()
        r = c.get(url)
        took.append((time.time() - t, url))
        assert r.status_code == 200, f"{url}: {r.status_code} {r.text[:300]}"
        return r
    now = int(time.time())
    for u in ("/", "/api/overview", "/api/notifications", "/api/videos", f"/api/calendar?start={now - 7 * 86400}&end={now + 7 * 86400}", "/api/analytics?days=30", "/api/analytics?days=180",
              "/api/activity?limit=100", "/api/settings", "/api/integrations", "/api/integrations", "/api/integrations/ollama", "/api/voiceover/status", "/api/tts/voices", "/api/samples", "/api/chat", "/api/search?q=speed"):
        get(u)
    for x in get("/api/channels").json():
        get(f"/api/learning/{x['key']}")
    out = []
    for p in get("/api/projects").json():
        at = f"/api/projects/{p['id']}"
        for u in ("", "/samples", "/jobs", *(("/stickman", "/stickman/files", "/look") if p["kind"] == "story" else ())):
            get(at + u)
        for u in (f"/api/schedule/preview?project={p['id']}", f"/api/analytics?days=30&project={p['id']}", f"/api/chat?project={p['id']}"):
            get(u)
        v = get(f"/api/videos?project={p['id']}").json()
        for x in v[:3]:
            get(f"/api/videos/{x['id']}")
            if p["kind"] == "story":
                get(f"/api/videos/{x['id']}/scenes")
        out.append(f"{p['name']}: {len(v)} videos, {sum(x['has_file'] for x in v)} files and {sum(x['has_thumb'] for x in v)} pictures here")
    shutil.rmtree(tmp, ignore_errors=True)
    slowest = "; ".join(f"{u} {s:.2f} s" for s, u in sorted(took, reverse=True)[:6])
    return f"{len(took)} requests answered. {'; '.join(out)}. The slowest: {slowest}"


@check("the sound effects")
def _():
    from clipforge.bots.sound import Library
    lib = Library(ROOT / "assets" / "sounds")
    short = [n for n in lib.sounds if len(lib.get(n)) < 4000]
    assert len(lib.sounds) >= 30 and not short, f"{len(lib.sounds)} found, not readable: {short}"
    return f"all {len(lib.sounds)} can be played"


@check("the interface files")
def _():
    dist = ROOT / "web" / "dist"
    html = (dist / "index.html").read_text(encoding="utf-8")
    seen, todo = set(), re.findall(r"assets/[\w.\-]+", html)
    while todo:
        a = todo.pop()
        if a in seen:
            continue
        seen.add(a)
        f = dist / a
        assert f.exists(), f"{a} is missing"
        if f.suffix in (".js", ".css"):
            todo += [x if x.startswith("assets/") else f"assets/{x}" for x in re.findall(r"(?:assets/|\./)([\w\-]+-[\w\-]{8}\.(?:js|css|woff2?))", f.read_text(encoding="utf-8", errors="ignore"))]
    return f"all {len(seen)} are there"


@check("the tests of the start, the uploader, the bots' claims and the pages")
def _():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_app.py", "tests/test_work.py", "tests/test_words.py", "tests/test_api.py"], capture_output=True, text=True, timeout=900, encoding="utf-8", errors="replace")
    tail = "\n".join(r.stdout.splitlines()[-60:])
    assert r.returncode == 0, tail + r.stderr[-800:]
    return r.stdout.strip().splitlines()[-1]


print("\nEVERYTHING WORKS" if not bad else f"\nNOT RIGHT: {', '.join(bad)}", flush=True)
