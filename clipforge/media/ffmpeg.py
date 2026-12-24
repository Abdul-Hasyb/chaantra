"""Thin wrappers around ffmpeg/ffprobe. Everything streams, so 10-hour VODs are fine."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
_NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console popups on Windows


class FFmpegError(RuntimeError):
    pass


def run(args: list[str], cwd: str | None = None, quiet: bool = True) -> str:
    cmd = [FFMPEG, "-hide_banner", "-y", *args]
    if quiet:
        cmd[1:1] = ["-loglevel", "error"]
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=_NOWIN)
    if p.returncode != 0:
        raise FFmpegError(f"ffmpeg failed ({p.returncode}): {' '.join(cmd)}\n{p.stderr[-3000:]}")
    return p.stderr


def analyse(args: list[str]) -> str:
    """Run ffmpeg with info-level logging into the null muxer, return stderr (for detect filters)."""
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-loglevel", "info", *args, "-f", "null", "-"]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", creationflags=_NOWIN)
    if p.returncode != 0:
        raise FFmpegError(p.stderr[-3000:])
    return p.stderr


def probe(path: str) -> dict:
    p = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", path], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=_NOWIN)
    if p.returncode != 0:
        raise FFmpegError(f"ffprobe failed on {path}: {p.stderr}")
    data = json.loads(p.stdout)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    fps = 0.0
    if v and v.get("avg_frame_rate", "0/0") != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = float(n) / float(d) if float(d) else 0.0
    return {
        "duration": float(data["format"].get("duration") or (v or {}).get("duration") or 0),
        "width": int(v["width"]) if v else 0,
        "height": int(v["height"]) if v else 0,
        "fps": fps,
        "has_audio": a is not None,
        "has_video": v is not None,
    }


def audio_db_series(path: str, hop: float = 0.5, sr: int = 16000) -> np.ndarray:
    """RMS level in dBFS every `hop` seconds, decoded in a stream (constant memory)."""
    hop_n = int(sr * hop)
    proc = subprocess.Popen([FFMPEG, "-loglevel", "error", "-i", path, "-vn", "-ac", "1",
                             "-ar", str(sr), "-f", "s16le", "-"],
                            stdout=subprocess.PIPE, creationflags=_NOWIN)
    out, buf = [], b""
    chunk_bytes = hop_n * 2 * 400
    while True:
        data = proc.stdout.read(chunk_bytes)
        if not data:
            break
        buf += data
        usable = (len(buf) // (hop_n * 2)) * hop_n * 2
        if usable:
            x = np.frombuffer(buf[:usable], dtype=np.int16).astype(np.float32) / 32768.0
            x = x.reshape(-1, hop_n)
            rms = np.sqrt(np.mean(x * x, axis=1) + 1e-12)
            out.append(20 * np.log10(rms + 1e-9))
            buf = buf[usable:]
    proc.wait()
    return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


def iter_frames(path: str, fps: float, width: int = 256, start: float | None = None,
                duration: float | None = None, gray: bool = False):
    """Yield (time_sec, frame) sampled at `fps`, resized to `width` (keeps aspect)."""
    info = probe(path)
    h = int(round(info["height"] * width / max(info["width"], 1) / 2) * 2)
    ch = 1 if gray else 3
    pix = "gray" if gray else "rgb24"
    args = [FFMPEG, "-loglevel", "error"]
    if start is not None:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", path]
    if duration is not None:
        args += ["-t", f"{duration:.3f}"]
    args += ["-vf", f"fps={fps},scale={width}:{h}", "-f", "rawvideo", "-pix_fmt", pix, "-"]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, creationflags=_NOWIN)
    size = width * h * ch
    i = 0
    base = start or 0.0
    try:
        while True:
            raw = proc.stdout.read(size)
            if len(raw) < size:
                break
            frame = np.frombuffer(raw, np.uint8).reshape(h, width, ch) if ch == 3 else \
                np.frombuffer(raw, np.uint8).reshape(h, width)
            yield base + i / fps, frame
            i += 1
    finally:
        proc.stdout.close()
        proc.wait()


def grab_frame(path: str, t: float, width: int | None = None) -> np.ndarray:
    info = probe(path)
    w = width or info["width"]
    h = int(round(info["height"] * w / max(info["width"], 1) / 2) * 2)
    p = subprocess.run([FFMPEG, "-loglevel", "error", "-ss", f"{t:.3f}", "-i", path,
                        "-frames:v", "1", "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, creationflags=_NOWIN)
    if len(p.stdout) < w * h * 3:
        raise FFmpegError(f"could not grab frame at {t}s from {path}")
    return np.frombuffer(p.stdout[: w * h * 3], np.uint8).reshape(h, w, 3)


def scene_cuts(path: str, threshold: float = 0.3) -> list[float]:
    log = analyse(["-i", path, "-an", "-vf",
                   f"scale=320:-2,select='gt(scene,{threshold})',showinfo"])
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", log)]


def loudness_lufs(path: str) -> float | None:
    log = analyse(["-i", path, "-vn", "-af", "ebur128=framelog=quiet"])
    m = re.findall(r"I:\s+(-?[0-9.]+) LUFS", log)
    return float(m[-1]) if m else None


def silence_ratio(path: str, noise_db: int = -40, min_d: float = 0.6) -> float:
    dur = probe(path)["duration"] or 1.0
    log = analyse(["-i", path, "-vn", "-af", f"silencedetect=n={noise_db}dB:d={min_d}"])
    total = sum(float(x) for x in re.findall(r"silence_duration: ([0-9.]+)", log))
    return min(1.0, total / dur)


def black_ratio(path: str) -> float:
    dur = probe(path)["duration"] or 1.0
    log = analyse(["-i", path, "-an", "-vf", "scale=320:-2,blackdetect=d=0.2:pix_th=0.10"])
    total = sum(float(x) for x in re.findall(r"black_duration:([0-9.]+)", log))
    return min(1.0, total / dur)


def filter_path(p: str | Path) -> str:
    """Path made safe for an ffmpeg filter argument (Windows drive colons, backslashes)."""
    s = str(p).replace("\\", "/")
    return s.replace(":", r"\:").replace("'", r"\'")
