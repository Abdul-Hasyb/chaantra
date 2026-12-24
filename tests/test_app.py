"""Opening the app: one Chaantra at a time, always the one on the disk, and never a blank window."""
import copy
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import chaantra_app as a
from clipforge import config, locks

NETSTAT = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1124
  TCP    127.0.0.1:50512        127.0.0.1:8765         ESTABLISHED     9876
  TCP    127.0.0.1:8765         127.0.0.1:50512        ESTABLISHED     2908
  TCP    127.0.0.1:87650        0.0.0.0:0              LISTENING       77
  TCP    127.0.0.1:8765         0.0.0.0:0              LISTENING       2908
"""
# a small program that answers like some version of Chaantra (or like something else)
FAKE = """
import http.server, json, sys, time
page = json.loads(sys.argv[1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        got = page.get(self.path)
        self.send_response(200 if got is not None else 404); self.end_headers()
        self.wfile.write((got if isinstance(got, str) else json.dumps(got)).encode())
    def log_message(self, *x): pass
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
s.serve_forever()
"""


@pytest.fixture
def fake(monkeypatch):
    import json
    going = []

    def start(page):
        p = subprocess.Popen([sys.executable, "-c", FAKE, json.dumps(page)], stdout=subprocess.PIPE, text=True)
        going.append(p)
        port = int(p.stdout.readline())
        monkeypatch.setattr(a, "PORT", port)
        monkeypatch.setattr(a, "URL", f"http://127.0.0.1:{port}")
        monkeypatch.setattr(a, "sending", lambda pid: False)
        if sys.platform != "win32":  # there the real look-up is tested
            monkeypatch.setattr(a, "holder", lambda: p.pid)
        return p
    monkeypatch.setattr(sys, "argv", ["chaantra_app.py"])
    yield start
    for p in going:
        p.kill()
        p.wait()


def test_the_program_behind_the_address_is_found():
    assert a.listener(NETSTAT, 8765) == 2908 and a.listener(NETSTAT, 135) == 1124 and a.listener(NETSTAT, 9999) is None
    assert a.listener(NETSTAT.replace("LISTENING", "ABHÖREN"), 8765) == 2908  # Windows in another language


def test_it_knows_who_is_running(fake, monkeypatch):
    p = fake({"/api/version": {"old": False}})
    assert a.running() == "this"
    monkeypatch.setattr(sys, "argv", ["chaantra_app.py", "--again"])  # "Restart now"
    assert a.running() == "old"
    monkeypatch.setattr(sys, "argv", ["chaantra_app.py"])
    p.kill()
    p.wait()
    time.sleep(.2)
    assert a.running() is None
    fake({"/api/version": {"old": True}})
    assert a.running() == "old"
    fake({"/api/overview": {"timezone": "Asia/Karachi"}})  # a version from before it could be asked
    assert a.running() == "old"
    fake({"/": "Anki", "/api/version": "hello"})
    assert a.running() == "else"
    fake({"/": "something"})
    assert a.running() == "else"


def test_the_old_one_makes_room(fake):
    p = fake({"/api/overview": {"timezone": "Asia/Karachi"}})
    assert a.running() == "old" and a.port_in_use()
    assert a.take_over() and not a.port_in_use()
    p.wait(5)


def test_an_upload_is_not_interrupted(tmp_path, monkeypatch):
    cfg = copy.deepcopy(config.load(tmp_path / "none.yaml"))
    cfg["paths"]["workspace"] = str(tmp_path)
    monkeypatch.setattr(config, "load", lambda *x: cfg)
    assert not a.sending(os.getpid())
    with locks.lock(cfg, "upload_5"):
        assert a.sending(os.getpid()) and not a.sending(os.getpid() + 1)
    monkeypatch.setattr(a, "holder", lambda: 4242)
    monkeypatch.setattr(a, "sending", lambda pid: pid == 4242)
    monkeypatch.setattr(a, "ask", lambda *x, **k: pytest.fail("it was asked to quit"))
    assert not a.take_over()


def test_a_problem_at_the_start_is_shown(monkeypatch):
    monkeypatch.setitem(sys.modules, "server", None)  # it can't be loaded
    said = a.start_server()
    assert "server" in said and "Traceback" in said
    page = a.SORRY % a.html.escape(said)
    assert "Chaantra couldn't start" in page and Path(a.__file__).name in page
