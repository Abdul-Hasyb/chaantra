"""Bot 4 - Editor. Turns a moment into a finished 1080x1920 Short in your reference style.

Layouts:
  blur_fill   - the stream in the middle, blurred copy behind it (classic clip look)
  face_crop   - 9:16 crop that follows the streamer's face (YuNet face tracking)
  split       - facecam on top, gameplay below
  center_crop - plain centre crop
Plus word-by-word captions (current word highlighted, pop-in), optional punch zoom on
the peak, loudness normalised to -14 LUFS, high-quality x264.
"""
from __future__ import annotations

import re
import os
from pathlib import Path

import cv2
import numpy as np

from ..media import ffmpeg as ff
from ..media.transcribe import words_between

NAME = "Editor"
OW, OH = 1080, 1920


# ------------------------------------------------------------------ face tracking
class FaceTracker:
    def __init__(self, model_path: str):
        self.ok = os.path.exists(model_path)
        self.model_path = model_path
        self._det = None

    def _detector(self, w: int, h: int):
        if self._det is None:
            self._det = cv2.FaceDetectorYN.create(self.model_path, "", (w, h), 0.7, 0.3, 50)
        self._det.setInputSize((w, h))
        return self._det

    def track(self, path: str, start: float, dur: float, fps: float = 2.0) -> list[tuple]:
        """[(t_rel, cx, cy, size)] of the biggest face, in 0..1 source coordinates."""
        if not self.ok:
            return []
        out = []
        for t, f in ff.iter_frames(path, fps=fps, width=640, start=start, duration=dur):
            h, w = f.shape[:2]
            _, faces = self._detector(w, h).detect(cv2.cvtColor(f, cv2.COLOR_RGB2BGR))
            if faces is None or len(faces) == 0:
                continue
            x, y, fw, fh = max(faces, key=lambda r: r[2] * r[3])[:4]
            out.append((t - start, (x + fw / 2) / w, (y + fh / 2) / h, fw / w,
                        (x / w, y / h, fw / w, fh / h)))
        return out


def _crop_x_expr(track: list[tuple], src_w: int, crop_w: int, dur: float) -> str:
    """Piecewise-linear, smoothed x position for ffmpeg's crop filter."""
    max_x = src_w - crop_w
    if not track:
        return str(max_x // 2)
    ts = np.array([p[0] for p in track])
    xs = np.array([p[1] for p in track]) * src_w - crop_w / 2
    keys = np.arange(0, dur + 1.5, 1.5)
    vals = np.interp(keys, ts, xs)
    k = np.ones(3) / 3
    vals = np.convolve(np.pad(vals, 1, mode="edge"), k, mode="valid")
    # dead-zone: ignore small jitters, so the camera doesn't wobble
    for i in range(1, len(vals)):
        if abs(vals[i] - vals[i - 1]) < crop_w * 0.06:
            vals[i] = vals[i - 1]
    vals = np.clip(vals, 0, max_x).round().astype(int)
    expr = str(vals[-1])
    for i in range(len(keys) - 2, -1, -1):
        a, b, t0, t1 = vals[i], vals[i + 1], keys[i], keys[i + 1]
        seg = f"{a}+({b - a})*(t-{t0:.2f})/{t1 - t0:.2f}"
        expr = f"if(lt(t,{t1:.2f}),{seg},{expr})"
    return expr


def _even(x: float) -> int:
    return int(round(x / 2)) * 2


# ------------------------------------------------------------------ layouts
def layout_graph(layout: str, src: dict, edit: dict, style: dict, track: list[tuple],
                 dur: float) -> str:
    """Filter graph from [0:v] to [lay]."""
    W, H = src["width"], src["height"]
    if layout in ("face_crop", "center_crop"):
        cw = min(W, _even(H * 9 / 16))
        x = _crop_x_expr(track if layout == "face_crop" else [], W, cw, dur)
        return (f"[0:v]crop={cw}:{H}:'{x}':0,scale={OW}:{OH}:flags=lanczos,setsar=1[lay]")
    if layout == "split":
        rect = edit.get("facecam_rect") or _guess_facecam(track)
        if rect:
            top_h = _even(OH * float(style.get("split_top_ratio") or edit.get("split_top_ratio", 0.4)))
            bot_h = OH - top_h
            fx, fy, fw, fh = rect
            cx, cy = _even(fx * W), _even(fy * H)
            cwp, chp = _even(fw * W), _even(fh * H)
            return (f"[0:v]split[s1][s2];"
                    f"[s1]crop={cwp}:{chp}:{cx}:{cy},scale={OW}:{top_h}:force_original_aspect_ratio=increase,"
                    f"crop={OW}:{top_h}[top];"
                    f"[s2]scale=-2:{bot_h}:flags=lanczos,crop={OW}:{bot_h}[bot];"
                    f"[top][bot]vstack,setsar=1[lay]")
        layout = "blur_fill"
    # blur_fill (default)
    band = style.get("content_band") or [0.28, 0.72]
    fg_h = _even(max(0.3, min(0.75, band[1] - band[0])) * OH)
    fg_y = _even(((band[0] + band[1]) / 2) * OH - fg_h / 2)
    fg_y = max(0, min(OH - fg_h, fg_y))
    return (f"[0:v]split[s1][s2];"
            f"[s1]scale={OW // 4}:{OH // 4}:force_original_aspect_ratio=increase,crop={OW // 4}:{OH // 4},"
            f"boxblur=10:2,eq=brightness=-0.06:saturation=1.1,scale={OW}:{OH}[bg];"
            f"[s2]scale=-2:{fg_h}:flags=lanczos,crop='min(iw,{OW})':ih[fg];"
            f"[bg][fg]overlay=(W-w)/2:{fg_y},setsar=1[lay]")


def _guess_facecam(track: list[tuple]) -> list[float] | None:
    """If the face sits in a corner and stays small, assume a facecam box around it."""
    if len(track) < 3:
        return None
    boxes = np.array([p[4] for p in track])
    x, y, w, h = np.median(boxes, axis=0)
    if w > 0.25:  # big face = full-cam stream, not an overlay
        return None
    bw, bh = min(1.0, w * 3.2), min(1.0, h * 3.2 * 0.9)
    bx = float(np.clip(x + w / 2 - bw / 2, 0, 1 - bw))
    by = float(np.clip(y + h / 2 - bh / 2, 0, 1 - bh))
    return [bx, by, bw, bh]


# ------------------------------------------------------------------ captions
def _ass_time(t: float) -> str:
    t = max(0.0, t)
    h, m = int(t // 3600), int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _clean(word: str, upper: bool) -> str:
    w = word.replace("{", "(").replace("}", ")").replace("\\", "/").strip()
    return w.upper() if upper else w


ARABIC = re.compile(r"([\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]+)")
ARABIC_FONT = "Amiri Arabic"


def _arabic(text: str, font: str) -> str:
    """Arabic letters and signs like ﷺ in a font that has them (handwriting fonts don't)."""
    return ARABIC.sub(lambda m: f"{{\\fn{ARABIC_FONT}\\fscx130\\fscy130}}{m.group(1)}{{\\fn{font}\\fscx100\\fscy100}}", text)


def build_ass(words: list[dict], start: float, dur: float, e: dict, frame: tuple[int, int] = (OW, OH)) -> str:
    W, H = frame
    y = int(H * float(e["caption_y"]))
    size = int(e["caption_size"])
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{e['caption_font']},{size},{e['caption_color']},&H000000FF,{e.get('caption_outline_color', '&H00000000')},&H96000000,-1,0,0,0,100,100,0,0,1,{e['caption_outline']},{e.get('caption_shadow', 3)},5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    n = max(1, int(e["words_per_caption"]))
    ws = [dict(w, s=w["start"] - start, e=w["end"] - start) for w in words]
    ws = [w for w in ws if w["e"] > 0 and w["s"] < dur and w["word"].strip()]
    lines = []
    # n words at a time, but a new caption starts after a sentence ends or a pause
    groups, cur = [], []
    for w in ws:
        if cur and (len(cur) >= n or cur[-1]["word"].strip()[-1:] in ".!?" or w["s"] - cur[-1]["e"] > 0.6):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    for gi, g in enumerate(groups):
        nxt = groups[gi + 1][0]["s"] if gi + 1 < len(groups) else dur
        text_len = sum(len(w["word"]) + 1 for w in g)
        limit = int(16 * W / 1080) if W <= H else 34
        fs = size if text_len <= limit else int(size * limit / text_len)
        for wi, w in enumerate(g):
            a = max(0.0, w["s"])
            b = g[wi + 1]["s"] if wi + 1 < len(g) else min(nxt, w["e"] + 0.5)
            b = min(max(b, a + 0.08), dur)
            parts = []
            for j, x in enumerate(g):
                t = _arabic(_clean(x["word"], e["uppercase"]), e["caption_font"])
                parts.append(f"{{\\c{e['caption_highlight']}\\fscx110\\fscy110}}{t}"
                                 f"{{\\c{e['caption_color']}\\fscx100\\fscy100}}" if j == wi else t)
            pop = r"\fscx75\fscy75\t(0,90,\fscx100\fscy100)" if wi == 0 else ""
            lines.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},Cap,,0,0,0,,"
                         f"{{\\an5\\pos({W // 2},{y})\\fs{fs}{pop}}}" + " ".join(parts))
    return header + "\n".join(lines) + "\n"


# ------------------------------------------------------------------ render
def edit_settings(cfg: dict, project: dict) -> dict:
    """Config defaults <- learned style <- your manual overrides."""
    e = dict(cfg["edit"])
    style = project.get("style") or {}
    over = {k: v for k, v in (project.get("edit") or {}).items() if v not in (None, "", "auto")}
    if "layout" in over:
        e["layout"] = over["layout"]
    if e["layout"] == "auto":
        e["layout"] = style.get("layout", "blur_fill")
    if style.get("caption_y"):
        e["caption_y"] = style["caption_y"]
    if style.get("has_captions") is False:
        e["captions"] = False
    if e["punch_zoom"] == "auto":
        e["punch_zoom"] = bool(style.get("punch_zoom"))
    else:
        e["punch_zoom"] = e["punch_zoom"] in (True, "on")
    for k, v in over.items():
        e[k] = v
    if e["layout"] == "auto":
        e["layout"] = "blur_fill"
    return e


def render(clip: dict, source: str, segments: list[dict], project: dict, cfg: dict,
           out_dir: str, log=print) -> str:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    e = edit_settings(cfg, project)
    style = project.get("style") or {}
    src = ff.probe(source)
    a, b = float(clip["start"]), float(clip["end"])
    dur = b - a
    track = []
    if e["layout"] in ("face_crop", "split"):
        track = FaceTracker(cfg["paths"]["face_model"]).track(source, a, dur)
        if e["layout"] == "face_crop" and not track:
            log("no face found - using blurred-background layout for this clip")
            e["layout"] = "blur_fill"
    graph = layout_graph(e["layout"], src, e, style, track, dur)
    last = "lay"
    if e["punch_zoom"] and clip.get("peak") is not None:
        p = float(clip["peak"]) - a
        z = f"1+0.12*clip((it-{p - 0.35:.2f})/0.15,0,1)*clip(({p + 1.4:.2f}-it)/0.35,0,1)"
        graph += (f";[lay]fps={e['fps']},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                  f":d=1:s={OW}x{OH}:fps={e['fps']}[zm]")
        last = "zm"
    stem = f"clip_{clip.get('id', 'x')}"
    ass_file = out / f"{stem}.ass"
    if e["captions"] and segments:
        words = words_between(segments, a, b)
        if words:
            ass_file.write_text(build_ass(words, a, dur, e), encoding="utf-8")
            fonts = Path(cfg["paths"]["fonts"])
            try:
                fdir = os.path.relpath(fonts, out).replace("\\", "/")
            except ValueError:  # different drive on Windows
                fdir = ff.filter_path(fonts)
            graph += f";[{last}]ass={ass_file.name}:fontsdir='{fdir}'[cap]"
            last = "cap"
    graph += f";[{last}]fps={e['fps']},format=yuv420p[v]"
    dest = out / f"{stem}.mp4"
    args = ["-ss", f"{a:.3f}", "-i", source, "-t", f"{dur:.3f}",
            "-filter_complex", graph, "-map", "[v]"]
    if src["has_audio"]:
        fade_out = max(0.0, dur - 0.25)
        args += ["-map", "0:a:0", "-af",
                 f"loudnorm=I={e['target_lufs']}:TP=-1.5:LRA=11,afade=t=in:d=0.05,"
                 f"afade=t=out:st={fade_out:.2f}:d=0.25",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    args += ["-c:v", "libx264", "-preset", e["preset"], "-crf", str(e["crf"]),
             "-profile:v", "high", "-movflags", "+faststart", dest.name]
    ff.run(args, cwd=str(out))
    log(f"rendered {dest.name} ({e['layout']}{', punch zoom' if e['punch_zoom'] else ''}"
        f"{', captions' if last == 'cap' or 'cap' in graph else ''})")
    return str(dest)
