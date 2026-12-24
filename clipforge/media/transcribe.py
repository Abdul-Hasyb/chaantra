"""Speech-to-text with word timestamps (faster-whisper). Results are cached as JSON."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _add_cuda_dlls():
    """On Windows, CTranslate2 needs cuBLAS/cuDNN DLLs. PyTorch's CUDA wheel ships them."""
    if sys.platform != "win32":
        return
    try:
        import torch  # noqa: F401
        lib = Path(torch.__file__).parent / "lib"
        if lib.exists():
            os.add_dll_directory(str(lib))
            os.environ["PATH"] = str(lib) + os.pathsep + os.environ.get("PATH", "")
    except Exception:
        pass
    for sub in ("cublas", "cudnn"):
        try:
            mod = __import__(f"nvidia.{sub}", fromlist=["x"])
            for d in mod.__path__:
                b = Path(d) / "bin"
                if b.exists():
                    os.add_dll_directory(str(b))
        except Exception:
            pass


def _cuda_available() -> bool:
    try:
        import ctranslate2
        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def load_model(model_name: str, device: str, compute_types: list[str], log=print):
    _add_cuda_dlls()
    from faster_whisper import WhisperModel

    devices = ["cuda", "cpu"] if device == "auto" else [device]
    if "cuda" in devices and not _cuda_available():
        devices = ["cpu"]
    last = None
    for dev in devices:
        for ct in (compute_types if dev == "cuda" else ["int8", "float32"]):
            try:
                m = WhisperModel(model_name, device=dev, compute_type=ct)
                log(f"whisper {model_name} on {dev} ({ct})")
                return m
            except Exception as e:  # unsupported compute type / missing DLL / OOM
                last = e
    raise RuntimeError(f"could not load whisper: {last}")


CHUNK_SEC = 20 * 60  # transcribe 20-minute pieces: constant memory, resumable


def _read_wav(path: str):
    """16 kHz mono WAV -> float32 array. Handing Whisper the samples directly avoids its
    PyAV audio decoder (newer PyAV versions break it: 'unexpected keyword metadata_errors')."""
    import wave
    import numpy as np
    with wave.open(path, "rb") as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def _run_model(model, wav: str, language, precise: bool) -> tuple[list[dict], str]:
    segments, info = model.transcribe(
        _read_wav(wav), language=language, word_timestamps=True, vad_filter=True,
        beam_size=5 if precise else 1,
        condition_on_previous_text=False,   # avoids repetition loops on long streams
    )
    out = [{"start": s.start, "end": s.end, "text": s.text.strip(),
            "words": [{"start": w.start, "end": w.end, "word": w.word.strip(), "prob": w.probability}
                      for w in (s.words or [])]} for s in segments]
    return out, info.language


def transcribe(audio_path: str, cache_path: str, model_name: str, device: str = "auto",
               compute_types: list[str] | None = None, language: str | None = None,
               precise: bool = True, log=print) -> list[dict]:
    """Return [{start,end,text,words:[{start,end,word,prob}]}], cached at cache_path.

    Long files are cut into 20-minute WAV chunks (each cached), so a 24h stream needs
    no more RAM than a short one and an interrupted job continues where it stopped.
    If the GPU fails mid-way (missing DLL, out of memory) it switches to the CPU.
    """
    from . import ffmpeg as ff

    cache = Path(cache_path)
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        log("faster-whisper not installed: skipping speech signals")
        return []
    total = ff.probe(audio_path)["duration"]
    parts_dir = cache.parent / (cache.stem + "_parts")
    parts_dir.mkdir(parents=True, exist_ok=True)
    model, on_cpu = None, device == "cpu"
    lang = language
    out: list[dict] = []
    n = max(1, int(total // CHUNK_SEC) + (1 if total % CHUNK_SEC > 1 else 0))
    for i in range(n):
        t0 = i * CHUNK_SEC
        part = parts_dir / f"part_{i:03d}.json"
        if part.exists():
            segs = json.loads(part.read_text(encoding="utf-8"))
        else:
            wav = parts_dir / f"part_{i:03d}.wav"
            ff.run(["-ss", str(t0), "-t", str(CHUNK_SEC + 2), "-i", audio_path, "-vn",
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
            segs = None
            for attempt in range(2):
                if model is None:
                    model = load_model(model_name, "cpu" if on_cpu else device,
                                       compute_types or ["int8"], log)
                try:
                    segs, detected = _run_model(model, str(wav), lang, precise)
                    lang = lang or detected  # keep one language for the whole stream
                    break
                except Exception as e:
                    if on_cpu or isinstance(e, (TypeError, AttributeError, AssertionError)):
                        raise  # a code/library problem, not a GPU problem: CPU won't help
                    log(f"GPU transcription failed ({type(e).__name__}: {str(e)[:80]}) - switching to CPU")
                    model, on_cpu = None, True
            wav.unlink(missing_ok=True)
            # shift to stream time; drop the 2s overlap already covered by the next chunk
            segs = [dict(s, start=s["start"] + t0, end=s["end"] + t0,
                         words=[dict(w, start=w["start"] + t0, end=w["end"] + t0) for w in s["words"]])
                    for s in segs if s["start"] < CHUNK_SEC or i == n - 1]
            part.write_text(json.dumps(segs, ensure_ascii=False), encoding="utf-8")
        out += segs
        log(f"transcribed {min(total, t0 + CHUNK_SEC)/60:.0f}/{total/60:.0f} min"
            + (f" (language: {lang})" if lang else ""))
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def words_between(segments: list[dict], a: float, b: float) -> list[dict]:
    return [w for s in segments if s["end"] >= a and s["start"] <= b
            for w in s["words"] if w["end"] > a and w["start"] < b]


def text_between(segments: list[dict], a: float, b: float) -> str:
    return " ".join(w["word"] for w in words_between(segments, a, b)).strip()
