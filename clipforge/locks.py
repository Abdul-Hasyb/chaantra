"""Who is working on what. Bots run as separate programs, so each piece of work is claimed with a small file that
holds the number of the program doing it. When that program is gone (a crash, the PC was turned off), the claim
counts as free: nothing stays "being made" for ever and nobody waits for a bot that no longer exists."""
from __future__ import annotations

import os
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path


BEAT, SILENT = 60, 600  # a program that works renews its claims every minute; ten minutes of silence is suspicious
_mine: set[Path] = set()
_beating = threading.Lock()


class Busy(RuntimeError):
    pass


def _renew() -> None:
    for f in list(_mine):
        try:
            os.utime(f)
        except OSError:
            pass


def _keep_renewing() -> None:
    while True:
        time.sleep(BEAT)
        _renew()


def _file(cfg: dict, name: str) -> Path:
    return Path(cfg["paths"]["workspace"]) / "locks" / f"{name}.lock"


def _began(pid: int) -> float | None:
    """When the program with this number started (unix time). None: there is no such program. Raises when unsure."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.argtypes, k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
        k.GetExitCodeProcess.argtypes, k.GetExitCodeProcess.restype = [w.HANDLE, ctypes.POINTER(w.DWORD)], w.BOOL
        k.GetProcessTimes.argtypes, k.GetProcessTimes.restype = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4, w.BOOL
        k.CloseHandle.argtypes, k.CloseHandle.restype = [w.HANDLE], w.BOOL
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: no program has this number
                return None
            raise OSError("this program can't be looked at")
        try:
            code, born, a, b, c = w.DWORD(), w.FILETIME(), w.FILETIME(), w.FILETIME(), w.FILETIME()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)):
                raise OSError("no exit code")
            if code.value != 259:  # STILL_ACTIVE
                return None
            if not k.GetProcessTimes(h, ctypes.byref(born), ctypes.byref(a), ctypes.byref(b), ctypes.byref(c)):
                raise OSError("no times")
            return ((born.dwHighDateTime << 32) + born.dwLowDateTime) / 1e7 - 11644473600  # since 1601 -> since 1970
        finally:
            k.CloseHandle(h)
    proc = Path(f"/proc/{pid}/stat")
    if not Path("/proc/self/stat").exists():  # a Mac: it exists or it doesn't
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        return 0.0
    try:
        ticks = int(proc.read_text().rsplit(")", 1)[1].split()[19])
    except FileNotFoundError:
        return None
    boot = next(float(x.split()[1]) for x in Path("/proc/stat").read_text().splitlines() if x.startswith("btime"))
    return boot + ticks / os.sysconf("SC_CLK_TCK")


def _left_behind(f: Path, stale_hours: float) -> bool:
    """Nobody holds this claim any more: its program is gone, or it hasn't given a sign of life for far too long."""
    at = f.stat().st_mtime
    if time.time() - at > stale_hours * 3600:
        return True
    try:
        pid = int(f.read_text().strip() or 0)
        if not pid:  # just made, the number comes right after
            return False
        began = _began(pid)
        return began is None or began > at + 60  # started after the claim: another program got the same number
    except FileNotFoundError:
        raise
    except Exception:  # noqa: BLE001  can't be looked up here: believe the claim while it is being renewed
        return time.time() - at > SILENT


def held(cfg: dict, name: str, stale_hours: float = 48) -> bool:
    """Someone is really working on this right now."""
    f = _file(cfg, name)
    try:
        return not _left_behind(f, stale_hours)
    except FileNotFoundError:
        return False


def _drop(f: Path) -> None:
    """Remove a claim. Windows refuses while somebody is just looking at the file, so try a few times."""
    for _ in range(40):
        try:
            f.unlink(missing_ok=True)
            return
        except PermissionError:
            time.sleep(0.05)


def clear(cfg: dict, name: str, stale_hours: float = 48) -> bool:
    """Throw away a claim whose program is gone. True if there was one: that work was cut off for certain."""
    f = _file(cfg, name)
    try:
        if _left_behind(f, stale_hours):
            _drop(f)
            return True
    except OSError:
        pass
    return False


def sign_of_life(cfg: dict, name: str) -> None:
    try:
        os.utime(_file(cfg, name))
    except OSError:
        pass


@contextmanager
def lock(cfg: dict, name: str, wait: bool = False, stale_hours: float = 12):
    """Stops two background bots doing the same work at once (e.g. a double click).
    wait=False: raise Busy if someone holds it. wait=True: queue up behind them."""
    f, me, refused = _file(cfg, name), str(os.getpid()), 0
    f.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            try:
                fd = os.open(str(f), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, me.encode())
                os.close(fd)
                break
            except FileExistsError:
                was = f.read_text()
                if _left_behind(f, stale_hours):
                    if f.read_text() == was:  # still the same claim: nobody else took it over in between
                        _drop(f)
                    continue
        except FileNotFoundError:  # given back this very moment
            continue
        except PermissionError:  # Windows, while the file is being removed or read by someone else
            refused += 1
            if refused > 50:
                raise
            time.sleep(0.2)
            continue
        if not wait:
            raise Busy(name)
        time.sleep(10)
    _mine.add(f)
    if _beating.acquire(blocking=False):  # one for the whole program, for as long as it runs
        threading.Thread(target=_keep_renewing, daemon=True, name="claims").start()
    try:
        yield
    finally:
        _mine.discard(f)
        try:
            if f.read_text().strip() == me:
                _drop(f)
        except OSError:
            pass


@contextmanager
def claims(cfg: dict, names: list[str]):
    """Takes everything on the list that nobody works on yet, and gives back which ones those are."""
    with ExitStack() as all_of_them:
        mine = []
        for n in dict.fromkeys(names):
            try:
                all_of_them.enter_context(lock(cfg, n, stale_hours=48))
                mine.append(n)
            except Busy:
                pass
        yield mine
