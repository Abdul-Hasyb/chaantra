"""Story Studio bots: Writer, Narrator, Footage Finder, Assembler.

Flow: sample Shorts in a style folder -> style profile (pace, length, hook, captions)
      -> Writer drafts ORIGINAL scripts on your topic (you approve/edit each one)
      -> Narrator voices each line (edge-tts, English/Urdu/...; word timings for captions)
      -> Footage Finder gets a vertical stock clip per line (Pexels, or your own b-roll folder)
      -> Assembler cuts it to the voice, adds music (ducked under the voice) + captions
      -> Checker -> review -> scheduled upload (own channel + learned schedule per style)
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ..media import ffmpeg as ff
from . import editor, terms

WRITER, NARRATOR, FINDER, ASSEMBLER = "Writer", "Narrator", "Footage Finder", "Assembler"
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
PART_SHOTS = 30  # long videos render 30 shots at a time, then join


def is_stickman(story: dict) -> bool:
    return (story or {}).get("genre") == "stickman"


def is_long(story: dict) -> bool:
    return (story or {}).get("format") == "horizontal"


def frame(story: dict) -> tuple[int, int]:
    """Output size: 1080x1920 for Shorts, 1920x1080 for long-form."""
    return (1920, 1080) if is_long(story) else (1080, 1920)


# ======================================================================= Writer
def _style_brief(style: dict, story: dict) -> str:
    wps = style.get("words_per_sec") or 2.6
    if is_long(story):
        minutes = float(story.get("minutes") or 8)
        words = int(minutes * 60 * min(wps, 2.6))
        lines = [
            f"- Target length: about {minutes:.0f} minutes of narration = about {words} words.",
            "- Structure: a strong cold open (first 30 seconds), then clear sections that each build"
            " on the last, then a satisfying ending. Keep a question open so people keep watching.",
            "- One visual per line; lines of 1-2 sentences.",
        ]
    else:
        dur = style.get("duration_median") or 45
        words = int(wps * dur)
        lines = [
            f"- Target length: about {dur:.0f} seconds of narration = about {words} words.",
            f"- Narration pace in the samples: {wps:.1f} words per second.",
            f"- Cuts per minute in the samples: {style.get('cuts_per_min', 20):.0f} (one visual per line).",
            "- The first line is the hook and must make people stop scrolling.",
        ]
    if story.get("genre"):
        lines.append(f"- Kind of video: {story['genre']}.")
    if story.get("style_notes"):
        lines.append(f"- Creator's notes on the style: {story['style_notes']}")
    return "\n".join(lines)


def build_prompt(style: dict, story: dict, topic: str, n: int, avoid: list[str]) -> str:
    samples = "\n\n".join(f"SAMPLE {i+1}:\n{t}" for i, t in enumerate(style.get("sample_transcripts", [])[:4]))
    lang = story.get("language", "English")
    kind = "long-form 16:9 YouTube videos" if is_long(story) else "vertical YouTube Shorts"
    return f"""You write scripts for {kind}.

Study the SAMPLE narrations below ONLY for their style: tone, pacing, sentence length, how they
open, build tension and end. Never copy their sentences, facts or structure word for word.
Every script you write must be fully original.

{samples or '(no samples transcribed yet - use a gripping documentary storytelling tone)'}

STYLE RULES
{_style_brief(style, story)}

TASK
Write {n} different scripts about: {topic}
Narration language: {lang}.{' Leave "visual" empty: a director stages the drawings.' if is_stickman(story) else ' (Footage keywords must always be in English.)'}
Only use facts that are well established; if a claim is uncertain, avoid it or list it in fact_check.
Do not repeat these existing titles: {json.dumps(avoid[-60:], ensure_ascii=False)}

Return ONLY a JSON array, no other text. Each item:
{{"title": "<=70 chars, curiosity-driven, no clickbait lies",
  "lines": [{{"text": "one narration sentence", "visual": {'""' if is_stickman(story) else '"2-5 English words for stock footage search"'}}}],
  "description": "1-2 sentences + 3 hashtags",
  "tags": ["5-10 tags"],
  "fact_check": ["claims the creator should double-check"]}}"""


def _http_json(url: str, body: dict | None = None, headers: dict | None = None, timeout=180) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **(headers or {})})
    for wait in (2, 8, None):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 529) and wait is not None:  # busy: try again in a moment
                time.sleep(wait)
                continue
            raise RuntimeError(_said(e)) from None  # say what the service said, not just a number


def _said(e) -> str:
    try:
        d = json.loads(e.read().decode("utf-8"))
        m = d.get("error")
        m = m.get("message") if isinstance(m, dict) else m
    except Exception:  # noqa: BLE001
        m = None
    return f"{m or e.reason} ({e.code})"


def ai_ready(cfg: dict) -> tuple[bool, str]:
    """(ready, what is missing) for the AI chosen in Settings, checked rather than assumed."""
    s = cfg["story"]
    if s["llm"] == "anthropic":
        ok = bool(os.environ.get("ANTHROPIC_API_KEY") or s.get("anthropic_api_key"))
        return ok, "" if ok else "No API key yet"
    from .voiceover import listening
    try:
        if not listening(s["ollama_url"]):
            raise OSError("not running")
        with urllib.request.urlopen(f"{s['ollama_url'].rstrip('/')}/api/tags", timeout=1.5) as r:
            have = [m.get("name", "") for m in json.loads(r.read().decode("utf-8")).get("models", [])]
    except Exception:  # noqa: BLE001
        return False, "Ollama isn't running on this computer"
    want = s["ollama_model"]
    if not any(h == want or h.split(":")[0] == want for h in have):
        return False, f"Ollama is running, but the model {want} isn't downloaded (run: ollama pull {want})"
    return True, ""


CLAUDE = "https://api.anthropic.com/v1/messages"
SPLIT = "\n\n=== NOW ===\n\n"  # a prompt's fixed part comes before this mark: it is cached, so repeating it costs little


def _claude(content: list, cfg: dict, room: int) -> str:
    """One question to Claude. The answer is streamed, so a long one can't time out, and there is always extra
    room, because current models think before they write and their thinking counts toward the limit."""
    s = cfg["story"]
    key = os.environ.get("ANTHROPIC_API_KEY") or s.get("anthropic_api_key")
    if not key:
        raise RuntimeError("set ANTHROPIC_API_KEY (or story.anthropic_api_key in config.yaml)")
    body = {"model": s["anthropic_model"], "max_tokens": min(32000, room + 12000), "stream": True,
            "output_config": {"effort": "low" if room <= 3000 else "medium"},  # a short answer needs little thought
            "messages": [{"role": "user", "content": content}]}
    waits = [2, 8, 20]
    while True:
        try:
            return _streamed(body, key)
        except RuntimeError as e:
            if "output_config" in body and re.search(r"effort|output_config", str(e)) and "(400)" in str(e):
                del body["output_config"]  # an older model that doesn't know this setting
            elif waits and re.search(r"\((429|500|502|503|504|529)\)|overloaded|rate_limit|connection", str(e), re.I):
                time.sleep(waits.pop(0))
            else:
                raise


def _streamed(body: dict, key: str) -> str:
    req = urllib.request.Request(CLAUDE, data=json.dumps(body).encode(), headers={
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2026-10-21"})
    text, why = [], ""
    try:
        with urllib.request.urlopen(req, timeout=180) as r:  # silence this long means the connection is gone
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                d = json.loads(line[5:])
                if d.get("type") == "content_block_delta" and d["delta"].get("type") == "text_delta":
                    text.append(d["delta"]["text"])
                elif d.get("type") == "message_delta":
                    why = d["delta"].get("stop_reason") or why
                elif d.get("type") == "error":
                    raise RuntimeError(f"{d['error'].get('message')} ({d['error'].get('type')})")
    except urllib.error.HTTPError as e:
        raise RuntimeError(_said(e)) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
        raise RuntimeError(f"no connection to Claude: {getattr(e, 'reason', e)}") from None
    out = "".join(text)
    if why == "refusal":
        raise RuntimeError("Claude declined to answer this")
    if not out.strip():
        raise RuntimeError("the answer was empty" + (" (it ran out of room)" if why == "max_tokens" else ""))
    return out


def _blocks(prompt: str) -> list:
    """The prompt as message parts, its fixed first part marked for caching."""
    if SPLIT not in prompt:
        return [{"type": "text", "text": prompt}]
    first, rest = prompt.split(SPLIT, 1)
    return [{"type": "text", "text": first, "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": rest}]


def call_llm(prompt: str, cfg: dict, max_tokens: int = 8000) -> str:
    s = cfg["story"]
    if s["llm"] == "anthropic":
        return _claude(_blocks(prompt), cfg, max_tokens)
    if s["llm"] == "ollama":
        r = _http_json(f"{s['ollama_url'].rstrip('/')}/api/chat",
                       {"model": s["ollama_model"], "stream": False, "format": "json",
                        **({"options": {"num_ctx": 12288}} if len(prompt) > 6000 else {}),
                        "messages": [{"role": "user", "content": prompt.replace(SPLIT, "\n\n") +
                                      ('\nWrap the array as {"scripts": [...]}.' if "JSON array" in prompt else "")}]}, timeout=900)
        return r["message"]["content"]
    raise ValueError(f"unknown llm '{s['llm']}' (use anthropic or ollama)")


def see(prompt: str, pictures: list, cfg: dict, max_tokens: int = 8000) -> str:
    """Ask the AI about pictures (RGB arrays). Claude only: small local models can't judge drawings."""
    import base64
    import cv2
    if cfg["story"]["llm"] != "anthropic":
        raise RuntimeError("looking at pictures needs the Claude API")
    shown = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(
        cv2.imencode(".jpg", cv2.cvtColor(p, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tobytes()).decode()}} for p in pictures]
    words = _blocks(prompt)
    return _claude(words[:-1] + shown + words[-1:], cfg, max_tokens)


def parse_scripts(text: str) -> list[dict]:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("["), text.rfind("]")
        data = json.loads(text[a:b + 1]) if a >= 0 < b else []
    if isinstance(data, dict):
        data = data.get("scripts") or next((v for v in data.values() if isinstance(v, list)), [])
    out = []
    for s in data:
        lines = [l for l in s.get("lines", []) if isinstance(l, dict) and l.get("text", "").strip()]
        if s.get("title") and lines:
            out.append({"title": s["title"].strip(), "lines": lines,
                        "description": s.get("description", ""), "tags": s.get("tags", [])[:15],
                        "fact_check": s.get("fact_check", [])})
    return out


def write_scripts(style: dict, story: dict, topic: str, n: int, avoid: list[str], cfg: dict,
                  llm=call_llm, log=print) -> list[dict]:
    """Writes in batches (5 Shorts or 1 long video at a time - more reliable JSON), returns up to n."""
    out: list[dict] = []
    tries = 0
    batch = 1 if is_long(story) else 5
    while len(out) < n and tries < n // batch + 4:
        tries += 1
        k = min(batch, n - len(out))
        prompt = build_prompt(style, story, topic, k, avoid + [s["title"] for s in out])
        try:
            ask = (lambda p, c: call_llm(p, c, 16000)) if is_long(story) and llm is call_llm else llm
            got = parse_scripts(ask(prompt, cfg))
        except Exception as e:
            log(f"writer error: {e}")
            continue
        seen = {s["title"].lower() for s in out} | {a.lower() for a in avoid}
        got = [s for s in got if s["title"].lower() not in seen]
        out += got[:k]
        log(f"wrote {len(out)}/{n} scripts")
    return out


STOP = set("""a an the and or but if then so of to in on at by for with from as is are was were be been being
it its this that these those he she they we you i his her their our your my me him them us not no yes do does did
have has had will would can could should may might must just very really about into over after before when while
what which who whom whose why how there here than also only even still all any some more most such own same
nobody somebody someone anyone everyone everybody nothing something anything everything somewhere anywhere
everywhere nowhere came come went goes going got get make made said says thing things way""".split())


def visual_for(text: str) -> str:
    """2-4 stock-footage search words picked from a line you wrote yourself."""
    found = re.findall(r"[A-Za-z][A-Za-z'-]+", text)
    words = [(i, w) for i, w in enumerate(found)
             if w.lower() not in STOP and len(w) > 2 and not w.lower().endswith("ly")]
    # names first (capitalised, not the first word of the line), then longer words
    words.sort(key=lambda iw: (not (iw[1][0].isupper() and iw[0] > 0), -len(iw[1])))
    return " ".join(dict.fromkeys(w.lower() for _, w in words[:3]))


def suggest_visuals(script: dict, cfg: dict, llm=None, log=print) -> dict:
    """Ask the script writer for footage search words for a script you wrote yourself.
    Keeps the guessed words if no writer is set up or it fails."""
    llm = llm or call_llm
    todo = [i for i, l in enumerate(script["lines"]) if not l.get("visual_set")]
    if not todo:
        return script
    numbered = "\n".join(f"{i + 1}. {script['lines'][i]['text']}" for i in todo)
    prompt = ("For each numbered narration line, give 2-5 English words to search stock footage "
              "(concrete things a camera can film). Return ONLY a JSON object mapping the number to "
              f"the words, e.g. {{\"1\": \"desert sand dunes\"}}.\n\n{numbered}")
    try:
        text = llm(prompt, cfg)
        m = re.search(r"\{.*\}", text, re.S)
        got = json.loads(m.group(0)) if m else {}
        for i in todo:
            v = str(got.get(str(i + 1)) or "").strip()
            if v:
                script["lines"][i]["visual"] = v[:60]
    except Exception as e:
        log(f"footage words: kept the guessed ones ({str(e)[:120]})")
    return script


def script_from_text(title: str, text: str, long_form: bool = False, description: str = "") -> dict:
    """Turn your own script into lines. Blank lines separate paragraphs; '#' lines are notes.
    Long paragraphs are split into sentences so the footage changes with the narration.
    'line text | visual words' sets the footage search for that line yourself."""
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=\S)", text) if p.strip() and not p.strip().startswith("#")]
    max_words = 26 if long_form else 18
    lines = []
    for p in paras:
        p = " ".join(p.split())
        visual = None
        if "|" in p:
            p, visual = (x.strip() for x in p.split("|", 1))
        sents = re.split(r"(?<=[.!?۔؟])\s+", p) if len(p.split()) > max_words else [p]
        buf = ""
        for snt in sents:
            if buf and len((buf + " " + snt).split()) > max_words:
                lines.append(buf)
                buf = snt
            else:
                buf = f"{buf} {snt}".strip()
        if buf:
            lines.append(buf)
        if visual:
            lines[-1] = (lines[-1], visual)
    out = []
    for ln in lines:
        t, v = ln if isinstance(ln, tuple) else (ln, None)
        out.append({"text": t, "visual": v or visual_for(t) or title, **({"visual_set": True} if v else {})})
    return {"title": title.strip()[:100] or (out[0]["text"][:60] if out else "Untitled"), "lines": out,
            "description": description, "tags": [], "fact_check": [], "own": True}


VISUAL_RULE = '- One narration line per scene; each line gets "visual": 2-5 concrete words to search stock footage.'
VISUAL_RULE_STICKMAN = ('- One narration line per scene. Leave "visual" empty, or, when you have a strong picture in mind, say in one short '
                        'plain sentence what to draw (a director stages the rest).')


def rewrite_script(script: dict, instruction: str, story: dict, cfg: dict, llm=None) -> dict:
    """Change a script the way you ask ("add more humour", "stronger hook", "simpler words").
    Returns {title, lines, description, changes} for you to look at - nothing is saved here."""
    llm = llm or call_llm
    kind = "long-form 16:9 YouTube video" if is_long(story) else "vertical YouTube Short"
    lang = story.get("language") or "English"
    current = json.dumps({"title": script.get("title", ""),
                          "lines": [{"text": l["text"], "visual": l.get("visual", "")} for l in script.get("lines", [])]},
                         ensure_ascii=False, indent=1)
    words = sum(len(l["text"].split()) for l in script.get("lines", []))
    prompt = f"""You are editing the narration script of a {kind}, written in {lang}.

The creator asks: "{instruction}"

Do exactly that and keep everything else that works. Rules:
- Keep it original and factual: don't invent facts, quotes or numbers. Jokes and playful asides are fine when asked for.
- Keep about the same length (now {words} words) unless the creator asks for shorter or longer.
{VISUAL_RULE_STICKMAN if is_stickman(story) else VISUAL_RULE}
- Write lines to be spoken aloud: no emojis, no stage directions, no hashtags in the lines.
{f"- Style notes from the creator: {story['style_notes']}" if story.get("style_notes") else ""}

Current script (JSON):
{current}

Return ONLY JSON: {{"title": "...", "lines": [{{"text": "...", "visual": "..."}}], "changes": "one short sentence saying what you changed"}}"""
    ask = (lambda p, c: call_llm(p, c, 16000)) if llm is call_llm else llm
    text = ask(prompt, cfg).strip()
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m.group(0) if m else text)
    except (json.JSONDecodeError, AttributeError):
        raise ValueError("The writer's answer couldn't be read - try again.") from None
    fill = (lambda t: "") if is_stickman(story) else visual_for
    lines = [{"text": str(l.get("text", "")).strip(), "visual": str(l.get("visual", "")).strip() or fill(str(l.get("text", "")))}
             for l in data.get("lines", []) if isinstance(l, dict) and str(l.get("text", "")).strip()]
    if not lines:
        raise ValueError("The writer returned an empty script - try again or reword the request.")
    return {"title": str(data.get("title") or script.get("title", "")).strip()[:100], "lines": lines,
            "changes": str(data.get("changes", "")).strip()[:300]}


# ======================================================================= Narrator
async def _edge(text: str, voice: str, rate: str, mp3: str) -> list[dict]:
    import edge_tts
    words = []
    com = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                s = ch["offset"] / 1e7
                words.append({"start": s, "end": s + ch["duration"] / 1e7, "word": ch["text"]})
    return words


def edge_tts_line(text: str, voice: str, rate: str, out_mp3: str) -> list[dict]:
    return asyncio.run(_edge(text, voice, rate, out_mp3))


def speech_rate(style: dict, base_wps: float = 2.6) -> str:
    target = style.get("words_per_sec") or base_wps
    pct = int(max(-25, min(40, (target / base_wps - 1) * 100)))
    return f"{pct:+d}%"


def narrate(script: dict, style: dict, story: dict, work: Path, tts=edge_tts_line, log=print) -> dict:
    """Voice every line; return {'audio': wav, 'lines': [{start,end,text,visual}], 'words': [...]}"""
    work.mkdir(parents=True, exist_ok=True)
    voice = story.get("voice", "en-US-AndrewMultilingualNeural")
    rate = story.get("rate") or speech_rate(style)
    gap = 0.12
    parts, lines, words, t = [], [], [], 0.0
    for i, ln in enumerate(script["lines"]):
        ln = dict(ln, text=terms.said(ln["text"], language=story.get("language") or "English"))  # ﷺ is written out, for the voice and the captions
        raw = work / f"line_{i:02d}_raw{getattr(tts, 'suffix', '.mp3')}"   # .mp3 (Edge) or .wav (Voiceover Tool)
        wav = work / f"line_{i:02d}.wav"
        w = tts(ln["text"], voice, rate, str(raw))
        ff.run(["-i", str(raw), "-ac", "1", "-ar", "48000", str(wav)])
        d = ff.probe(str(wav))["duration"]
        lines.append({"start": t, "end": t + d, "text": ln["text"], "visual": ln.get("visual", "")})
        words += [dict(x, start=x["start"] + t, end=x["end"] + t) for x in w]
        parts.append(str(wav))
        t += d + gap
    voice_wav = work / "voice.wav"
    args, chain = [], ""
    for i, p in enumerate(parts):
        args += ["-i", p]
        length = lines[i]["end"] - lines[i]["start"] + gap
        chain += f"[{i}:a]apad=whole_dur={length:.3f}[p{i}];"
    chain += "".join(f"[p{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[a]"
    ff.run([*args, "-filter_complex", chain, "-map", "[a]", "-ac", "1", "-ar", "48000", str(voice_wav)])
    log(f"narrated {len(lines)} lines, {t:.1f}s ({voice}, {rate})")
    return {"audio": str(voice_wav), "lines": lines, "words": words, "duration": t}


# ======================================================================= Your own voiceover file
def _norm(w: str) -> str:
    return re.sub(r"[^\w']", "", w.lower())


def align_script(lines: list[dict], heard: list[dict], duration: float) -> list[dict] | None:
    """Give every word of your script the time it is spoken in your voiceover.

    `heard` is what speech recognition picked up (word + time). The script and what was
    heard are matched word by word (so captions use your spelling, not the recogniser's);
    words it missed get times spread between their neighbours. None if they barely match."""
    sw = [(li, w) for li, ln in enumerate(lines) for w in ln["text"].split()]
    if not sw:
        return None
    a, b = [_norm(w) for _, w in sw], [_norm(h["word"]) for h in heard]
    st: list[float | None] = [None] * len(a)
    en: list[float | None] = [None] * len(a)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            st[blk.a + k], en[blk.a + k] = heard[blk.b + k]["start"], heard[blk.b + k]["end"]
    if sum(x is not None for x in st) < max(3, 0.25 * len(a)):
        return None
    i = 0
    while i < len(a):  # fill each run of unmatched words between the known times around it
        if st[i] is not None:
            i += 1
            continue
        j = i
        while j < len(a) and st[j] is None:
            j += 1
        t0 = en[i - 1] if i > 0 else 0.0
        t1 = st[j] if j < len(a) else duration
        step = max(0.0, t1 - t0) / (j - i)
        for k in range(i, j):
            st[k], en[k] = t0 + step * (k - i), t0 + step * (k - i + 1) * 0.98
        i = j
    return [{"start": float(st[k]), "end": float(max(en[k], st[k] + 0.05)), "word": w, "line": li}
            for k, (li, w) in enumerate(sw)]


SYMBOL_WORD = re.compile(r"^(letter|symbol|u\+?)$", re.I)
HEX_WORD = re.compile(r"^[0-9a-f]{4,5}[,.!?]?$", re.I)
HONORIFICS = {"fdfa": "\ufdfa", "fdfb": "\ufdfb"}  # ﷺ, ﷻ


def misread_symbols(heard: list[dict]) -> tuple[list[dict], list[tuple[float, float]]]:
    """Voice makers sometimes read a symbol out as its code ('ﷺ' -> "letter FDFA"). Returns (words, the ranges in which that
    is heard); such a word is the symbol itself, marked with code=True."""
    out, mutes, i = [], [], 0
    while i < len(heard):
        w = heard[i]
        nxt = heard[i + 1] if i + 1 < len(heard) else None
        if nxt and SYMBOL_WORD.match(w["word"].strip()) and HEX_WORD.match(nxt["word"].strip()):
            code = re.sub(r"[^0-9a-f]", "", nxt["word"].lower())
            a, b = w["start"] - 0.03, nxt["end"] + 0.03
            mutes.append((a, b))
            sym = HONORIFICS.get(code) or chr(int(code, 16))
            tail = nxt["word"].strip()[-1] if nxt["word"].strip()[-1] in ",.!?" else ""
            out.append({"start": w["start"], "end": nxt["end"], "word": sym + tail, "code": True})
            i += 2
            continue
        out.append(w)
        i += 1
    return out, mutes


def _sounds(w: str) -> str:
    """A word's consonants by how they are heard: t/d, p/b, k/g/kh, s/z and doubled letters are easily mixed up."""
    w = re.sub(r"[^a-z]", "", w.lower())
    for x, y in (("th", "t"), ("dh", "t"), ("kh", "k"), ("gh", "k"), ("sh", "s"), ("ch", "s"), ("ph", "f")):
        w = w.replace(x, y)
    w = re.sub(r"[aeiouyw]", "", w).translate(str.maketrans("dbgqczv", "tpkkksf")).replace("x", "ks")
    return re.sub(r"(?<=.)h$", "", re.sub(r"(.)\1+", r"\1", w)) or w


def _sounds_like(a: str, b: str) -> float:
    """Rough 0-1 likeness of two words, by letters and by sounds ('hayrah' ~ 'hijrah', 'mudda' ~ "mu'tah")."""
    a, b = re.sub(r"[^a-z]", "", a.lower()), re.sub(r"[^a-z]", "", b.lower())
    if not a or not b:
        return 0.0
    return 0.5 * difflib.SequenceMatcher(None, a, b).ratio() + 0.5 * difflib.SequenceMatcher(None, _sounds(a) or a, _sounds(b) or b).ratio()


def _core(w: str) -> tuple[str, str, str]:
    """(before, the word itself, after): '“Uhud,' -> ('“', 'Uhud', ',')."""
    m = re.match(r"^([^\w']*)(.*?)([^\w']*)$", w, re.S)
    return m.group(1), m.group(2), m.group(3)


def _names(script_words: list[str]) -> dict[str, str]:
    """The names in your script: words with a capital inside a sentence ('Uhud', "Ja'far", 'al-Walid')."""
    out: dict[str, str] = {}
    for i, w in enumerate(script_words):
        core = _core(w)[1]
        starts = i == 0 or script_words[i - 1].rstrip()[-1:] in ".!?:"
        odd = ("'" in core and not re.search(r"'(s|t|re|ll|ve|d|m)$", core, re.I)) or re.search(r"-[A-Z]", core)
        if len(core) >= 3 and re.search(r"[A-Z]", core) and (odd or not starts):
            out.setdefault(_norm(core), core)
    return out


def _sure(h: dict) -> float:
    """How sure the recogniser was of a word (when it said so)."""
    return h["prob"] if h.get("prob") is not None else 0.7


def drop_ghosts(segs: list[dict]) -> list[dict]:
    """The recogniser's segments without its ghosts: a lone word or two it made up between sentences and hardly believed
    itself ('battlefield.' said once more, at 4%)."""
    ghost = lambda sg: 0 < len(sg.get("words") or []) <= 2 and all(w.get("prob") is not None and w["prob"] < .2 for w in sg["words"])  # noqa: E731
    return [sg for sg in segs if not ghost(sg)]


def respell(heard: list[dict], script_words: list[str]) -> list[dict]:
    """What was heard, with your script's spelling wherever it lines up: the same words ('mutah' -> "Mu'tah"), misheard words
    in the same spot of the same sentence ('towards Mudda, in' -> "towards Mu'tah, in"), and a word the recogniser swallowed
    where one piece of its listening ends and the next begins ('meaning the | of Allah' -> 'meaning the Sword of Allah')."""
    names = _names(script_words)
    a, b = [_norm(w) for w in script_words], [_norm(h["word"]) for h in heard]
    out: list[dict] = []

    def put(h, w):  # the script's word with the punctuation of what was said
        pre, _, post = _core(h["word"].strip())
        core = _core(w)[1]
        if _norm(core) not in names and core[:1].lower() == h["word"].strip().lstrip("“\"'(")[:1].lower():
            core = h["word"].strip().lstrip("“\"'(")[:1] + core[1:]  # its capital belongs to where the sentence starts
        out.append(dict(h, word=pre + core + post))
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    for q, (op, a1, a2, b1, b2) in enumerate(ops):
        around = min(ops[q - 1][2] - ops[q - 1][1] if q else 0, ops[q + 1][2] - ops[q + 1][1] if q + 1 < len(ops) else 0)
        if op == "equal":
            for k in range(a2 - a1):
                put(heard[b1 + k], script_words[a1 + k])
        elif op == "replace" and a2 - a1 == b2 - b1 <= 3:
            for k in range(a2 - a1):
                h, x, y = heard[b1 + k], a[a1 + k], b[b1 + k]
                like = min(len(x), len(y)) / max(len(x), len(y), 1) >= 0.6 and _sounds_like(x, y) >= 0.5
                if _sure(h) < .95 and (like or (x in names and around >= 2 and _sure(h) < .9 and _sounds(x)[:1] == _sounds(y)[:1])):
                    put(h, script_words[a1 + k])
                else:
                    out.append(dict(h))
        elif op == "delete" and a2 - a1 == 1 and around >= 2 and heard[b2].get("first") and _sure(heard[b1 - 1]) < .95:
            h, n = out[-1], heard[b2]
            t0, t1 = (h["start"] + h["end"]) / 2, min(n["end"], n["start"] + (n["end"] - n["start"]) / 2)
            out[-1] = dict(h, end=t0)
            out.append({"start": t0, "end": max(t0 + .05, t1), "word": _core(script_words[a1])[1], "prob": None})
        else:
            out += [dict(h) for h in heard[b1:b2]]
    for p, n in zip(out, out[1:]):  # a word that was put in took a little of its neighbour's time
        n["start"] = max(n["start"], min(p["end"], n["end"] - .03))
    return out


def join_split_words(heard: list[dict]) -> list[dict]:
    """'al' + '-Walid' (as the recogniser sometimes splits it) -> 'al-Walid'."""
    out: list[dict] = []
    for h in heard:
        w = h["word"].strip()
        if out and w.startswith("-") and len(w) > 1:
            out[-1] = dict(out[-1], word=out[-1]["word"] + w, end=h["end"], prob=min(_sure(out[-1]), _sure(h)))
        else:
            out.append(dict(h, word=w))
    return out


def fix_names(heard: list[dict], script_words: list[str]) -> list[dict]:
    """Names the recogniser misheard elsewhere ('Yuhud', 'Heira', 'Jaffar', 'mudda') -> your script's spelling ('Uhud',
    'Hijrah', "Ja'far", "Mu'tah"). Only words that never appear in your script, that the recogniser wasn't sure of, and
    that sound like one of the script's names."""
    known = {_norm(w) for w in script_words}
    names = _names(script_words)
    out = []
    for i, h in enumerate(heard):
        pre, core, post = _core(h["word"])
        n = _norm(core)
        starts = i == 0 or heard[i - 1]["word"].rstrip()[-1:] in ".!?:"
        capital = core[:1].isupper()
        if len(n) >= 3 and n not in known and _sure(h) < (.95 if capital and not starts else .9):
            best, score = None, 0.0
            for k, v in names.items():
                sc = _sounds_like(n, k) + 0.05 * min(len(os.path.commonprefix([n, k])), 3)
                if sc > score:
                    best, score = v, sc
            if best and score >= (0.62 if capital else 0.8):
                h = dict(h, word=pre + best + post)
        if i and starts and h["word"][:1].islower() and not re.search(r"-[A-Z]", h["word"]):
            h = dict(h, word=h["word"][:1].upper() + h["word"][1:])  # a sentence starts here
        out.append(dict(h))
    return out


def lines_from_heard(heard: list[dict], max_words: int = 26) -> list[dict]:
    """No script given: scenes from the voiceover itself - a new scene at each sentence end or
    pause in the speech, and at least every ~max_words words."""
    out, cur = [], []
    for h in heard:
        if cur and len(cur) >= 3 and h["start"] - cur[-1]["end"] > 0.7:
            out.append(cur)
            cur = []
        cur.append(h)
        if h["word"].strip()[-1:] in ".!?\u06d4\u061f" and len(cur) >= 4 or len(cur) >= max_words:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [{"text": " ".join(w["word"].strip() for w in g), "visual": ""} for g in out]


def narrate_from_file(script: dict, audio_path: str, work: Path, transcribe, log=print,
                      long_form: bool = True, mend=None) -> dict:
    """Use a voiceover you made yourself: scenes and captions are timed to your recording.
    mend (respeak.mend) says again what an AI voice said wrongly: ﷺ, and Arabic words."""
    work.mkdir(parents=True, exist_ok=True)
    voice_wav = work / "voice.wav"
    ff.run(["-i", audio_path, "-vn", "-ac", "1", "-ar", "48000", str(voice_wav)])
    duration = ff.probe(str(voice_wav))["duration"]
    log(f"listening to your voiceover ({duration / 60:.1f} min) to time the scenes and captions...")
    segs = transcribe(str(voice_wav), str(work / "voice.transcript.json"))
    heard = [{"start": w["start"], "end": w["end"], "word": w["word"].strip(), "prob": w.get("prob"), "first": k == 0}
             for sg in drop_ghosts(segs) for k, w in enumerate(sg.get("words", [])) if w.get("word", "").strip()]
    heard, mutes = misread_symbols(join_split_words(heard))
    lines = [dict(l) for l in script.get("lines") or []]
    said = 0
    if mend is not None and heard:
        path, heard, said = mend(str(voice_wav), heard, [w for t in script.get("written") or [ln["text"] for ln in lines] for w in t.split()] or None, work / "voice_said.wav")
        if path != str(voice_wav):
            voice_wav, mutes = Path(path), []
            duration = ff.probe(path)["duration"]
        if said:
            lines = [dict(l, text=terms.said(l["text"])) for l in lines]
    if mutes:
        log(f"the voiceover reads a symbol out loud {len(mutes)} time(s) (like 'letter FDFA' for \ufdfa) - "
            "those words are muted and the caption shows the symbol")
    words = None
    lines_given = bool(lines)
    if lines:
        sw = [w for ln in lines for w in ln["text"].split()]
        match = difflib.SequenceMatcher(None, [_norm(w) for w in sw], [_norm(h["word"]) for h in heard],
                                        autojunk=False).ratio() if heard else 0.0
        if match >= 0.93:
            words = align_script(lines, heard, duration)
        elif heard:
            # the recording says things the script doesn't (or the other way round): follow the
            # recording, so captions and scenes match what is actually said
            log(f"your voiceover says some parts differently from the script ({match:.0%} the same) - "
                "scenes and captions follow the voiceover, with your spelling where the words match")
            heard = fix_names(respell(heard, sw), sw)
            lines, lines_given = [], False
    if lines and words is None and not heard:
        log("nothing was recognised in the voiceover - the script is spread evenly over it")
    if words is None:
        if heard:
            lines = lines_from_heard(heard, 26 if long_form else 16)
            words, k = [], 0
            for li, ln in enumerate(lines):
                n = len(ln["text"].split())
                words += [dict(h, line=li) for h in heard[k:k + n]]
                k += n
        elif lines:  # nothing recognised at all: spread the script evenly
            from .voiceover import estimate_words
            words, li_of = estimate_words(" ".join(l["text"] for l in lines), duration), []
            for li, ln in enumerate(lines):
                li_of += [li] * len(ln["text"].split())
            words = [dict(w, line=li_of[i]) for i, w in enumerate(words)]
        else:
            raise RuntimeError("No speech found in the voiceover file - is it the right file?")
    first = {}
    last = {}
    for w in words:
        first.setdefault(w["line"], w)
        last[w["line"]] = w
    starts = []
    for li in range(len(lines)):
        if li == 0 or li not in first:
            starts.append(0.0 if li == 0 else starts[-1])
            continue
        prev_end = last[li - 1]["end"] if li - 1 in last else starts[-1]
        starts.append(max(starts[-1], prev_end, first[li]["start"] - 0.15))
    starts = [min(x, duration) for x in starts]
    keep = [li for li in range(len(lines)) if li == 0 or starts[li] < duration - 0.3]
    out_lines = []
    for n, li in enumerate(keep):  # scenes run back to back and fill the whole recording
        end = starts[keep[n + 1]] if n + 1 < len(keep) else duration
        out_lines.append({"start": starts[li], "end": end, "span": max(0.0, end - starts[li]),
                          "text": lines[li]["text"], "visual": lines[li].get("visual", "")})
    log(f"timed {len(out_lines)} scenes and {len(words)} caption words to your voiceover")
    return {"audio": str(voice_wav), "lines": out_lines,
            "words": [{"start": w["start"], "end": w["end"], "word": w["word"]} for w in words],
            "duration": duration, "mute": mutes, "said": said, "from_voice": not lines_given}


# ======================================================================= Footage Finder
class FootageFinder:
    def __init__(self, cfg: dict, project_dir: Path, log=print, landscape: bool = False):
        self.landscape = landscape
        self.key = os.environ.get("PEXELS_API_KEY") or cfg["story"].get("pexels_api_key")
        self.cache = Path(cfg["paths"]["workspace"]) / "stock"
        self.cache.mkdir(parents=True, exist_ok=True)
        from ..config import FOLDERS
        self.broll = [f for f in (project_dir / FOLDERS["story"]["broll"]).glob("*")
                      if f.suffix.lower() in VIDEO_EXT | IMAGE_EXT]
        self.used: set[str] = set()
        self.searches: dict[str, list] = {}
        self.log = log
        if not self.key and not self.broll:
            log("no Pexels key and no b-roll files - videos will be plain cards. "
                "Add pexels_api_key to config.yaml or files to the broll folder.")

    def _local(self, query: str) -> str | None:
        q = set(re.findall(r"\w+", query.lower()))
        scored = sorted(self.broll, key=lambda f: -len(q & set(re.findall(r"\w+", f.stem.lower()))))
        fresh = [f for f in scored if str(f) not in self.used]
        if fresh and q & set(re.findall(r"\w+", fresh[0].stem.lower())):
            return str(fresh[0])
        return None

    def _pexels(self, query: str, min_dur: float) -> str | None:
        if not self.key:
            return None
        videos = self._search(query)
        if videos is None:
            return None
        for v in videos:
            vid = f"pexels_{v['id']}"
            if vid in self.used or v.get("duration", 0) < min(min_dur, 4):
                continue
            files = [f for f in v.get("video_files", []) if f.get("height") and f.get("width")
                     and (f["width"] >= f["height"]) == self.landscape and f.get("file_type") == "video/mp4"]
            if not files:
                continue
            best = (min(files, key=lambda f: abs(f["width"] - 1920)) if self.landscape
                    else min(files, key=lambda f: abs(f["height"] - 1920)))
            dest = self.cache / f"{vid}_{best['height']}.mp4"
            if not dest.exists():
                req = urllib.request.Request(best["link"], headers={"User-Agent": "clipforge"})
                with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
                    f.write(r.read())
            self.used.add(vid)
            return str(dest)
        return None

    def _search(self, query: str) -> list | None:
        """One Pexels search per query, kept for a week on disk - long videos need many shots and
        Pexels allows 200 searches an hour."""
        orient = "landscape" if self.landscape else "portrait"
        key = hashlib.sha1(f"{orient}|{query.lower().strip()}".encode()).hexdigest()[:16]
        if key in self.searches:
            return self.searches[key]
        disk = self.cache / "searches" / f"{key}.json"
        if disk.exists() and time.time() - disk.stat().st_mtime < 7 * 86400:
            self.searches[key] = json.loads(disk.read_text(encoding="utf-8"))
            return self.searches[key]
        url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
            {"query": query, "orientation": orient, "size": "medium", "per_page": 40})
        try:
            data = _http_json(url, headers={"Authorization": self.key}, timeout=30)
        except Exception as e:
            self.log(f"pexels search failed for '{query}': {e}")
            return None
        videos = data.get("videos", [])
        disk.parent.mkdir(parents=True, exist_ok=True)
        disk.write_text(json.dumps(videos), encoding="utf-8")
        self.searches[key] = videos
        return videos

    def find(self, query: str, min_dur: float, fallback_queries: list[str]) -> str | None:
        for q in [query, *fallback_queries]:
            if not q:
                continue
            p = self._local(q) or self._pexels(q, min_dur)
            if p:
                self.used.add(p)
                return p
        if self.broll:
            p = random.choice(self.broll)
            return str(p)
        return None


# ======================================================================= Assembler
def _shot_input(sh: dict, j: int, W: int, H: int) -> tuple[list[str], str]:
    """ffmpeg inputs for one shot and its filter chain, scaled/cropped to WxH, ending in [s{j}]."""
    lbl = f"s{j}"
    if sh["src"] is None:
        return (["-f", "lavfi", "-t", f"{sh['dur']:.3f}", "-i", f"color=c=0x1d3557:s={W}x{H}:r=30"],
                f"[{j}:v]setsar=1,fps=30[{lbl}]")
    if Path(sh["src"]).suffix.lower() in IMAGE_EXT:
        frames = int(sh["dur"] * 30)
        bw, bh = int(W * 1.1) // 2 * 2, int(H * 1.1) // 2 * 2
        return (["-framerate", "30", "-loop", "1", "-t", f"{sh['dur']:.3f}", "-i", sh["src"]],
                f"[{j}:v]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
                f"zoompan=z='1+0.08*on/{max(frames, 1)}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d=1:s={W}x{H}:fps=30,setsar=1[{lbl}]")
    dur = ff.probe(sh["src"])["duration"]
    ss = max(0.0, min(1.0, dur - sh["dur"] - 0.1)) if dur > sh["dur"] + 0.2 else 0.0
    loop = ["-stream_loop", "-1"] if dur < sh["dur"] + ss else []
    return ([*loop, "-ss", f"{ss:.2f}", "-t", f"{sh['dur']:.3f}", "-i", sh["src"]],
            f"[{j}:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={W}:{H},fps=30,setsar=1,trim=duration={sh['dur']:.3f},setpts=PTS-STARTPTS[{lbl}]")


def steady_gain(ins: list[str], graph: str, first_in: int, target: float) -> float:
    """The single gain (dB) that brings a finished mix to the target loudness."""
    import subprocess
    pad: list[str] = []
    for _ in range(first_in):  # keep the input numbers the graph expects
        pad += ["-f", "lavfi", "-t", "0.1", "-i", "anullsrc"]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *pad, *ins, "-filter_complex",
                        graph + ",ebur128=framelog=quiet[m]", "-map", "[m]", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return max(-20.0, min(24.0, target - float(m[-1]))) if m and float(m[-1]) > -69 else 0.0


def assemble(script: dict, narration: dict, finder: FootageFinder | None, style: dict, story: dict,
             cfg: dict, project_dir: Path, out_path: str, log=print, shots: list[dict] | None = None,
             progress=None, keep: Path | None = None) -> str:
    """Cut the shots together with captions and sound. `shots` ([{src, dur}]) skips the footage
    search (stickman scenes are drawn beforehand). keep: a folder for the finished parts of a long
    video, so changing one scene later renders one part again and not all of them."""
    e = dict(cfg["edit"])
    W, H = frame(story)
    if is_long(story):  # sentence-style captions low on the frame, smaller than on Shorts
        e.update(caption_y=0.86, caption_size=int(e["caption_size"] * 0.8), words_per_caption=5, uppercase=False)
        cuts = style.get("cuts_per_min") if story.get("use_sample_pace") else None
        cut_every = 60.0 / max(cuts or 10, 4)
    else:
        if style.get("caption_y"):
            e["caption_y"] = style["caption_y"]
        cut_every = 60.0 / max(style.get("cuts_per_min") or 20, 6)   # seconds per shot
    if is_stickman(story):
        from . import stickman
        e.update(stickman.caption_style(e, W, H))
        e["crf"] = max(int(e["crf"]), 20)  # drawings stay sharp at this, and upload a fifth faster
    e.update({k: v for k, v in (story.get("captions") or {}).items() if v not in (None, "")})
    if story.get("language") in ("Urdu", "Hindi") and e["caption_font"] == "Arial Black":
        e["caption_font"] = "Arial"  # Arial Black has no Urdu/Hindi letters
    given = shots is not None
    shots = list(shots or [])
    topic_words = re.findall(r"\w+", script["title"])[:3]
    for i, ln in enumerate([] if given else narration["lines"]):
        d = ln["span"] if "span" in ln else ln["end"] - ln["start"] + (0.12 if i < len(narration["lines"]) - 1 else 0.6)
        n_sub = max(1, int(round(d / max(cut_every, 1.5)))) if d > 4 else 1
        for k in range(n_sub):
            sd = d / n_sub
            q = ln["visual"]  # later shots take the next result of the same search
            src = finder.find(q, sd, [ln["visual"].split()[0] if ln["visual"] else "", " ".join(topic_words)])
            shots.append({"src": src, "dur": sd})
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    total = sum(sh["dur"] for sh in shots)
    with_caps = bool(e.get("captions", True) and narration["words"])
    fonts = Path(cfg["paths"]["fonts"])
    try:
        fdir = os.path.relpath(fonts, out.parent).replace("\\", "/")
    except ValueError:
        fdir = ff.filter_path(fonts)
    venc = ["-c:v", "libx264", "-preset", e["preset"], "-crf", str(e["crf"]), "-r", "30", "-pix_fmt", "yuv420p"]

    def picture(part: list[dict], t0: float, name: str, extra_inputs: list[str] | None = None) -> tuple[list[str], str]:
        """Inputs and filter graph for a run of shots, with its captions; the picture ends in [v]."""
        inputs, chains = [], []
        for j, sh in enumerate(part):
            inputs_j, chain_j = _shot_input(sh, j, W, H)
            inputs += inputs_j
            chains.append(chain_j)
        n = len(part)
        graph = ";".join(chains) + ";" + "".join(f"[s{j}]" for j in range(n)) + f"concat=n={n}:v=1:a=0[vc]"
        last = "vc"
        if with_caps:
            ass = out.parent / f"{name}.ass"
            dur = sum(sh["dur"] for sh in part)
            ass.write_text(editor.build_ass(narration["words"], t0, dur, e, frame=(W, H)), encoding="utf-8")
            graph += f";[vc]ass={name}.ass:fontsdir='{fdir}'[vcap]"  # path relative to the output folder
            last = "vcap"
        return inputs, graph + f";[{last}]format=yuv420p[v]"

    from ..config import FOLDERS
    music = [f for f in (project_dir / FOLDERS["story"]["music"]).glob("*") if f.suffix.lower() in AUDIO_EXT]

    def sound(first_in: int) -> tuple[list[str], str]:
        """Narration (+ music ducked under it), loudness-matched; ends in [a]."""
        ins = ["-i", narration["audio"]]
        g = ""
        if music:
            ins += ["-stream_loop", "-1", "-i", str(random.choice(music))]
            g += (f"[{first_in + 1}:a]volume=0.35,atrim=duration={total:.3f}[mus];"
                  f"[{first_in}:a]asplit[vo][key];[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
                  f"[vo][duck]amix=inputs=2:duration=longest:normalize=0,")
        else:
            g += f"[{first_in}:a]"
        for a, b in narration.get("mute") or []:
            g += f"volume=enable='between(t,{a:.3f},{b:.3f})':volume=0,"
        if narration.get("sfx"):  # sound effects (pops, whooshes) under the voice
            ins += ["-i", narration["sfx"]]
            k = first_in + (2 if music else 1)
            g += f"apad,atrim=duration={total:.3f}[vo2m];[vo2m]aformat=channel_layouts=stereo[vo2];[{k}:a]aformat=channel_layouts=stereo,volume={narration.get('sfx_volume', 1.0)}[fx];[vo2][fx]amix=inputs=2:duration=first:normalize=0,"
        # One steady gain for the whole video, measured first, then a limiter for peaks. (A one-pass loudness
        # filter keeps riding the volume up and down, which made effects jump between scenes.)
        g += f"apad,atrim=duration={total:.3f}"
        gain = steady_gain(ins, g, first_in, e["target_lufs"])
        g += (f",volume={gain:.2f}dB,alimiter=limit=0.84:attack=3:release=80:level=0,"
              f"afade=t=out:st={max(0, total - 0.4):.2f}:d=0.4[a]")
        return ins, g

    aenc = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]
    per_part = PART_SHOTS
    if len(shots) <= per_part:
        vin, vgraph = picture(shots, 0.0, out.stem)
        ain, agraph = sound(len(shots))
        ff.run([*vin, *ain, "-filter_complex", vgraph + ";" + agraph, "-map", "[v]", "-map", "[a]",
                *venc, *aenc, "-t", f"{total:.3f}", out.name], cwd=str(out.parent))
    else:
        # Long video: render the picture in parts of 30 shots (keeps memory low on a 4 GB GPU /
        # 16-32 GB PC), join them without re-encoding, then add the sound in one pass.
        parts_dir = Path(keep) if keep else out.parent / f".{out.stem}_parts"
        parts_dir.mkdir(parents=True, exist_ok=True)
        names, t0, again = [], 0.0, 0
        groups = [shots[i:i + per_part] for i in range(0, len(shots), per_part)]
        for gi, part in enumerate(groups):
            vin, vgraph = picture(part, t0, f".{out.stem}_part")
            dur = sum(sh["dur"] for sh in part)
            ass = out.parent / f".{out.stem}_part.ass"
            files = [Path(x) for x in vin if isinstance(x, str) and os.path.isfile(x)]
            key = hashlib.sha1(json.dumps([vin, vgraph, venc, dur, ass.read_text(encoding="utf-8") if with_caps else "", [[f.stat().st_size, f.stat().st_mtime_ns] for f in files]]).encode()).hexdigest()[:20]
            done = parts_dir / f"{key}.mp4"
            if not done.exists():
                tmp = parts_dir / f"{key}.part.mp4"
                ff.run([*vin, "-filter_complex", vgraph, "-map", "[v]", *venc, "-an", "-t", f"{dur:.3f}", str(tmp)], cwd=str(out.parent))
                os.replace(tmp, done)
                again += 1
            ass.unlink(missing_ok=True)
            names.append(done.name)
            t0 += dur
            if progress:
                progress((gi + 1) / (len(groups) + 1), f"Putting the video together (part {gi + 1} of {len(groups)})")
        log(f"rendered {again} of {len(groups)} parts" + ("; the others hadn't changed" if again < len(groups) else ""))
        (parts_dir / "list.txt").write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
        ain, agraph = sound(1)
        ff.run(["-f", "concat", "-safe", "0", "-i", str(parts_dir / "list.txt"), *ain,
                "-filter_complex", agraph, "-map", "0:v", "-map", "[a]", "-c:v", "copy", *aenc,
                "-t", f"{total:.3f}", out.name], cwd=str(out.parent))
        if keep:
            for f in parts_dir.glob("*.mp4"):
                if f.name not in names:
                    f.unlink(missing_ok=True)
        else:
            import shutil
            shutil.rmtree(parts_dir, ignore_errors=True)
    last = "vcap" if with_caps else "vc"
    log(f"assembled {out.name}: {len(shots)} shots, {total:.1f}s"
        + (", music" if music else "") + (", captions" if last == "vcap" else ""))
    return str(out)
