"""Settings. Defaults live here; config.yaml (next to app.py) overrides any of them."""
from __future__ import annotations

import copy
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent

# Folder layout inside every project (what you see in File Explorer / Google Drive)
FOLDERS = {
    "clips": {"samples": "1 Samples", "sources": "2 Sources", "videos": "3 Clips", "style": ".style"},
    "story": {"samples": "1 Samples", "music": "2 Music", "broll": "3 My footage",
              "videos": "4 Videos", "style": ".style", "work": ".work"},
}

DEFAULTS: dict = {
    "paths": {
        "workspace": "workspace",          # app data (database, stock-footage cache)
        "projects": "workspace/Projects",  # one folder per project - can be any folder, e.g. E:/ClipForge Projects
        "database": "workspace/clipforge.db",
        "secrets": "secrets",              # client_secret.json + per-channel tokens
        "fonts": "assets/fonts",
        "face_model": "assets/models/face_detection_yunet_2023mar.onnx",
    },
    # "max" = slowest, most precise. "balanced" = faster.
    "precision": "max",
    "download": {
        "max_height": 1080,
        "live_from_start": True,           # YouTube live: grab the stream from its start
        "chat": True,                      # download chat replay when available
    },
    "transcribe": {
        "model_max": "medium",             # fits a 4 GB GTX 1650 with int8
        "model_balanced": "small",
        "device": "auto",                  # auto | cuda | cpu
        "compute_types": ["int8_float16", "int8", "float32"],
        "language": None,                  # None = auto-detect (Urdu/English/Hindi streams)
    },
    "visual": {
        "clip_model": "ViT-B-32",
        "clip_pretrained": "laion2b_s34b_b79k",
        "fps_max": 1.0,                    # frames per second sampled from the source
        "fps_balanced": 0.5,
    },
    "detect": {
        "top_k": 12,                       # clips per job
        "min_len": 12,
        "max_len": 58,
        "chat_delay": 6.0,                 # chat reacts a few seconds after the moment
        "weights": {                       # how much each signal counts
            "loudness": 1.0,
            "loud_jump": 0.6,
            "speech_hype": 0.8,
            "chat": 1.2,
            "visual_match": 1.0,
            "motion": 0.4,
            "keyword_match": 0.7,
        },
        "snap_window": 3.0,                # seconds to search for a clean sentence edge
        "relative_floor": 0.5,             # drop moments scoring < 50% of the best one
    },
    "edit": {
        "layout": "auto",                  # auto | blur_fill | face_crop | split | center_crop
        "fps": 30,
        "crf": 18,
        "preset": "medium",
        "target_lufs": -14,
        "captions": True,
        "caption_font": "Arial Black",
        "caption_size": 78,
        "caption_color": "&H00FFFFFF",     # ASS colours are &HAABBGGRR
        "caption_highlight": "&H0000E5FF", # yellow
        "caption_outline": 6,
        "caption_y": 0.70,                 # 0 = top, 1 = bottom
        "words_per_caption": 3,
        "uppercase": True,
        "punch_zoom": "auto",              # auto | on | off  (zoom in on the peak)
        "split_top_ratio": 0.40,           # facecam share of the frame in split layout
        "facecam_rect": None,              # [x, y, w, h] as 0..1 of the source frame
    },
    "verify": {
        "min_sharpness": 40.0,
        "max_silence_ratio": 0.45,
        "max_black_ratio": 0.10,
        "lufs_range": [-18.0, -10.0],
        "max_overlap": 0.5,
    },
    "youtube": {
        "category_id": "20",               # Gaming
        "default_tags": ["shorts", "clips", "stream highlights"],
        "uploads_per_day": 6,
        "made_for_kids": False,
    },
    "learner": {
        "timezone": "Asia/Karachi",        # the time zone slots are planned in
        "block_hours": 2,                  # one "arm" = 2-hour block x weekday/weekend
        "min_gap_hours": 3,
        "max_per_day": 4,                  # safety ceiling; the learner picks 1..this per day
        "prior_posts_per_day": 2,          # starting guess before it has data
        "horizon_days": 3,
        "prior_strength": 2.0,             # how many fake posts the prior is worth
        "noise_sigma": 1.0,
        "checkpoints_hours": [1, 6, 24, 72, 168],
        "reward_hours": 24,
        # Before any data: mild guess that evenings/nights (local) do better.
        "prior_peak_hours": [18, 19, 20, 21, 22, 23],
        "prior_peak_bonus": 0.25,
        "moment_type_influence": 0.3,      # how much learned moment types re-rank new clips
    },
    "story": {
        "llm": "anthropic",                # anthropic (best) | ollama (free, local)
        "anthropic_model": "claude-sonnet-5-6",
        "anthropic_api_key": None,         # or set the ANTHROPIC_API_KEY environment variable
        "ollama_url": "http://localhost:11434",
        "ollama_model": "qwen2.5:7b",
        "pexels_api_key": None,            # free at pexels.com/api (or PEXELS_API_KEY env var)
        "default_voice": "en-US-AndrewMultilingualNeural",
        "batch_size": 10,
    },
    "voiceover": {                         # your own Voiceover Tool (Kokoro, emotion, Urdu)
        "dir": None,                       # default: the "voiceover-tool" folder next to this one
        "url": "http://127.0.0.1:8000",
        "python": None,                    # default: the "voiceover" conda environment
        "start_timeout": 300,              # seconds to wait while it loads its voice model
    },
    "schedule": {
        "upload_ahead_hours": 48,          # upload this long before the planned publish time
    },
    "drive": {
        "enabled": False,                  # mirror project folders to Google Drive
        "root_folder": "ClipForge",
        "sync": ["samples", "videos"],     # which project folders to copy up
    },
    "instagram_cookies": None,             # path to a cookies.txt for Instagram sample links
    "cookies": {                           # if YouTube says "Sign in to confirm you're not a bot"
        "file": None,                      # a cookies.txt exported from a logged-in browser
        "from_browser": None,              # or "firefox" (Chrome's cookies can't be read on Windows)
    },
    "daemon": {"interval_minutes": 15},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(path: str | os.PathLike | None = None) -> dict:
    path = Path(path) if path else ROOT / "config.yaml"
    user = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            user = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULTS, user)
    ui = ROOT / "ui_settings.yaml"          # settings changed from inside the app
    if path == ROOT / "config.yaml" and ui.exists():
        cfg = _merge(cfg, yaml.safe_load(ui.read_text(encoding="utf-8")) or {})
    for key, rel in cfg["paths"].items():
        p = Path(rel)
        cfg["paths"][key] = str(p if p.is_absolute() else ROOT / p)
    Path(cfg["paths"]["workspace"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["paths"]["projects"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["paths"]["secrets"]).mkdir(parents=True, exist_ok=True)
    return cfg


def pick(cfg: dict, section: str, name: str):
    """Return the precision-dependent value, e.g. pick(cfg,'transcribe','model')."""
    mode = "max" if cfg.get("precision", "max") == "max" else "balanced"
    return cfg[section][f"{name}_{mode}"]


def save_ui_setting(section: str, key: str, value) -> None:
    """Persist a setting changed in the app (kept apart from your hand-edited config.yaml)."""
    ui = ROOT / "ui_settings.yaml"
    data = (yaml.safe_load(ui.read_text(encoding="utf-8")) or {}) if ui.exists() else {}
    data.setdefault(section, {})[key] = value
    ui.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
