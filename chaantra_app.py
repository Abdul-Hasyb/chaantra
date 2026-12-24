"""Chaantra desktop app: the interface in its own window, with the scheduler running inside it.

Double-click the Chaantra icon (made by install_app.bat) or run:  pythonw chaantra_app.py
Closing the window keeps Chaantra in the system tray so scheduled uploads still go out;
choose Quit in the tray menu to stop everything.
After an update the old program may still be running in the tray: opening Chaantra puts the new one in its place.
"""
from __future__ import annotations

import html
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
PORT = 8765
URL = f"http://127.0.0.1:{PORT}"
ICON = ROOT / "assets" / "chaantra.ico"
SORRY = """<body style="margin:0;height:100vh;background:#17151e;color:#f0ede4;font:15px/1.6 'Segoe UI',sans-serif;display:grid;place-content:center">
<div style="max-width:720px;padding:24px"><h1 style="font-size:28px;margin:0 0 8px">Chaantra couldn't start</h1>
<p>Close this window and open Chaantra again. If it stays like this, the lines below say why.</p>
<pre style="white-space:pre-wrap;color:#aba4b8;font-size:12px;max-height:50vh;overflow:auto">%s</pre></div></body>"""


def port_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1)  # Windows needs two seconds to say that nobody is there
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def ask(path: str, method: str = "GET", timeout: float = 5) -> dict:
    """A question to the Chaantra that is running, straight to it (never through a proxy)."""
    req = urllib.request.Request(URL + path, method=method, data=b"" if method == "POST" else None)
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        return json.loads(r.read())


# ---------------------------------------------------------------- an old one is still running
def running() -> str | None:
    """Who answers on Chaantra's address: nobody, "this" program, an "old" one (an update came while it ran, or it
    hangs), or something "else" that isn't Chaantra."""
    if not port_in_use():
        return None
    for _ in range(3):
        try:
            return "old" if ask("/api/version", timeout=3)["old"] or "--again" in sys.argv else "this"
        except urllib.error.HTTPError:  # from before it could be asked
            try:
                return "old" if "timezone" in ask("/api/overview") else "else"
            except Exception:  # noqa: BLE001
                return "else"
        except (ValueError, KeyError, TypeError):
            return "else"
        except Exception:  # noqa: BLE001  no answer; it may just be busy
            time.sleep(1)
    return "old"


def listener(table: str, port: int) -> int | None:
    """The number of the program that waits for connections there, read from what netstat prints."""
    for line in table.splitlines():
        x = line.split()
        if len(x) >= 5 and x[0].upper() == "TCP" and x[1] in (f"127.0.0.1:{port}", f"0.0.0.0:{port}") and x[2] == "0.0.0.0:0" and x[-1].isdigit():
            return int(x[-1])
    return None


def holder() -> int | None:
    """The Python program behind Chaantra's address (Windows). Never another kind of program."""
    def said(*cmd):
        return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    try:
        pid = listener(said("netstat", "-ano", "-p", "TCP"), PORT)
        if pid and pid != os.getpid() and said("tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH").strip().lower().startswith('"python'):
            return pid
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def sending(pid: int) -> bool:
    """That program is uploading a video right now. It isn't interrupted."""
    from clipforge import config, locks
    cfg = config.load()
    for f in (Path(cfg["paths"]["workspace"]) / "locks").glob("upload_*.lock"):
        try:
            if f.read_text().strip() == str(pid) and locks.held(cfg, f.stem, .75):
                return True
        except OSError:
            pass
    return False


def take_over() -> bool:
    """Ends the old one, so its place is free."""
    def gone(seconds: float) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if not port_in_use():
                time.sleep(1)  # its window needs a moment to close as well
                return True
            time.sleep(.2)
        return False
    pid = holder()
    if pid and sending(pid):
        return False
    try:
        ask("/api/app/quit", "POST", 3)  # it closes its window and its tray icon by itself
        if gone(8):
            return True
    except Exception:  # noqa: BLE001  too old to be asked
        pass
    if not pid:
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    return gone(10)


def restart() -> None:
    """Starts the program on the disk; it asks this one to make room."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([sys.executable, str(ROOT / "chaantra_app.py"), "--again"], cwd=str(ROOT), creationflags=flags, close_fds=True)


# ---------------------------------------------------------------- the server and the scheduler
def start_server() -> str | None:
    """None once it answers, else what went wrong."""
    try:
        import uvicorn
        import server
    except Exception:  # noqa: BLE001
        return traceback.format_exc()
    cfg = uvicorn.Config(server.app, host="127.0.0.1", port=PORT, log_level="warning", log_config=None)
    srv = uvicorn.Server(cfg)
    thread = threading.Thread(target=srv.run, daemon=True, name="server")
    thread.start()
    end = time.time() + 60
    while not srv.started and thread.is_alive() and time.time() < end:
        time.sleep(.05)
    return None if srv.started else f"The program behind the window couldn't start at {URL}. Another program may be using that place."


def start_scheduler() -> None:
    """Plans, uploads and learns every 15 minutes - unless another scheduler already runs."""
    from clipforge import config, daemon, pipeline
    from clipforge.db import DB

    def run():
        cfg = config.load()
        db = DB(cfg["paths"]["database"])
        said = ""
        while True:  # never without one: if it can't start or stops, it tries again
            try:
                with pipeline.lock(cfg, "scheduler", stale_hours=daemon.LOCK_STALE_HOURS):
                    db.log("Scheduler", "started inside the Chaantra app")
                    said = ""
                    daemon.loop(db, cfg, log=lambda m: db.log("Scheduler", m), fresh=config.load)
            except pipeline.Busy:
                if said != "busy":
                    db.log("Scheduler", "another scheduler is running; this one takes over when it stops")
                said = "busy"
            except Exception as e:  # noqa: BLE001
                if said != str(e):
                    db.log("Scheduler", f"stopped: {e}; trying again in a minute", level="error")
                said = str(e)
            time.sleep(60)

    def release():  # the thread dies with the app, so free its lock on the way out
        import os
        f = Path(config.load()["paths"]["workspace"]) / "locks" / "scheduler.lock"
        try:
            if f.read_text().strip() == str(os.getpid()):
                f.unlink()
        except OSError:
            pass

    import atexit
    atexit.register(release)
    threading.Thread(target=run, daemon=True, name="scheduler").start()


def tray(window, quit_all) -> None:
    """Tray icon: Open / Quit. Without pystray, closing the window quits."""
    try:
        import pystray
        from PIL import Image
    except Exception:  # not installed, or no tray on this system
        return None
    image = Image.open(ICON) if ICON.exists() else Image.new("RGB", (64, 64), "#F0A53A")

    def show(icon, item):
        window.show()
        window.restore()

    def quit_(icon, item):
        icon.stop()
        quit_all()

    icon = pystray.Icon("Chaantra", image, "Chaantra - scheduler running",
                        menu=pystray.Menu(pystray.MenuItem("Open Chaantra", show, default=True),
                                          pystray.MenuItem("Quit", quit_)))
    threading.Thread(target=icon.run, daemon=True, name="tray").start()
    return icon


def main() -> None:
    import webview
    if sys.platform == "win32":
        try:  # own taskbar group instead of Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Chaantra.App")
        except Exception:
            pass

    who = running()
    if who == "old" and take_over():
        who = None
    problem = f"Another program is using Chaantra's place on this computer ({URL}). Close it first." if who == "else" else None if who else start_server()
    if not who and not problem:
        start_scheduler()

    what = {"html": SORRY % html.escape(problem[-3000:])} if problem else {"url": URL}
    window = webview.create_window("Chaantra", **what, width=1440, height=900, min_size=(1024, 680),
                                   background_color="#17151E", text_select=True)
    alone = bool(who or problem)
    state = {"quitting": alone}  # a second window just closes; the first one owns the tray

    def quit_all():
        state["quitting"] = True
        window.destroy()

    icon = None if alone else tray(window, quit_all)

    def make_room():  # a newer Chaantra asks for the place
        if icon is not None:
            icon.stop()
        quit_all()

    if not alone:
        import server
        server.app.state.quit, server.app.state.restart = make_room, restart

    def on_closing():
        if state["quitting"] or icon is None:
            return True
        window.hide()  # keep running in the tray
        return False

    def on_shown():
        if sys.platform != "win32" or not ICON.exists():
            return
        try:  # give the window and its taskbar button the Chaantra icon
            import clr  # noqa: F401  (pythonnet, installed with pywebview)
            from System import Action
            from System.Drawing import Icon
            form = window.native
            form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ICON)))))
        except Exception:
            pass

    window.events.closing += on_closing
    window.events.shown += on_shown
    webview.start(gui="edgechromium" if sys.platform == "win32" else None, private_mode=False,
                  storage_path=str(ROOT / "workspace" / "webview"))


if __name__ == "__main__":
    main()
