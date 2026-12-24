"""Says lines of a finished voiceover again, in the very same voice.

AI voices stumble over Arabic: they read ﷺ out as its code ("letter FDFA") and turn Hijrah into "Hera". A voice maker
gives the same sound for the same words, so there is a sure way to put that right: have the voices of your Voiceover
Tool say a line exactly as it was, and compare that with the recording. Only when both are the same sound is the voice
known, and only then is the line said once more, properly, and put in the old one's place. A recording of a person, or of
a voice the tool doesn't have, is never touched: there only the code words are cut out, without leaving a hole."""
from __future__ import annotations

import difflib
import io
import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import terms, voiceover

RATE = 24000
SAME = .88  # two sounds this much alike are the same voice saying the same thing (other voices and speeds stay below .4)
HOP = 480  # 20 ms, for lining two sayings of a line up
SPEEDS = [round(.7 + .05 * i, 2) for i in range(17)]


# ======================================================================= sounds
def load(path: str) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return np.frombuffer(r.stdout, np.float32).copy()


def _wav(raw: bytes) -> np.ndarray:
    """What the Voiceover Tool sends: 24 kHz, one channel, 16 bit."""
    with wave.open(io.BytesIO(raw)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


def alike(x: np.ndarray, rec: np.ndarray, t0: float, t1: float) -> tuple[int, float, float]:
    """Where x sits in the recording around t0..t1, how much alike the two are (1 = the same), and how loud it is there."""
    lo = max(0, int((t0 - 1.2) * RATE))
    seg = rec[lo:int((t1 + 1.2) * RATE)]
    if len(seg) < RATE // 4 or len(x) < RATE // 4:
        return 0, 0.0, 1.0
    n = 1 << int(np.ceil(np.log2(len(seg) + len(x))))
    c = np.fft.irfft(np.fft.rfft(seg, n) * np.conj(np.fft.rfft(x, n)), n)
    p = int(np.argmax(np.r_[c[-RATE // 2:], c[:len(seg)]])) - RATE // 2  # (it may begin a little before the piece of recording)
    a, b = max(0, p), min(len(seg), p + len(x))
    s, y = seg[a:b], x[a - p:b - p]
    e = float((y * y).sum())
    if e < 1e-6 or b - a < len(x) * .6:
        return 0, 0.0, 1.0
    return lo + p, float((s * y).sum() / np.sqrt((s * s).sum() * e + 1e-12)), float((s * y).sum() / e)


def _edges(x: np.ndarray) -> tuple[int, int]:
    """Where the talking in a piece begins and ends."""
    i = np.nonzero(np.abs(x) > .012 * max(.2, float(np.abs(x).max())) * 2)[0]
    return (int(i[0]), int(i[-1]) + 1) if len(i) else (0, len(x))


def _bands(x: np.ndarray) -> np.ndarray:
    """20 ms steps x 32 bands of loudness."""
    n = max(1, (len(x) - 1024) // HOP + 1)
    x = np.pad(x, (0, max(0, 1024 - len(x))))
    f = np.stack([x[i * HOP:i * HOP + 1024] for i in range(n)]) * np.hanning(1024)
    p = np.abs(np.fft.rfft(f, axis=1)) ** 2
    cut = np.unique(np.round(700 * (10 ** (np.linspace(0, 2595 * np.log10(1 + 9000 / 700), 34) / 2595) - 1) / (RATE / 1024)).astype(int))
    return np.log(np.stack([p[:, a:max(b, a + 1)].mean(1) for a, b in zip(cut, cut[1:])], 1) + 1e-6)


def _colour(x: np.ndarray) -> np.ndarray:
    b = _bands(x)
    loud = b.mean(1)
    v = b[loud > np.percentile(loud, 45)].mean(0)
    return v - v.mean()


def follow(old: np.ndarray, new: np.ndarray) -> np.ndarray:
    """For every 20 ms step of the old saying, the step of the new one in which the same is said."""
    a, b = _bands(old), _bands(new)
    a, b = a - a.mean(0), b - b.mean(0)
    a /= np.linalg.norm(a, axis=1, keepdims=True) + 1e-6
    b /= np.linalg.norm(b, axis=1, keepdims=True) + 1e-6
    d = 1 - a @ b.T
    n, m = d.shape
    far = max(60, abs(n - m) + 50)
    D = np.full((n + 1, m + 1), 1e9)
    D[0, 0] = 0
    for i in range(1, n + 1):
        k = i * m // n
        for j in range(max(1, k - far), min(m, k + far) + 1):
            D[i, j] = d[i - 1, j - 1] + min(D[i - 1, j - 1], D[i - 1, j] + .12, D[i, j - 1] + .12)
    out, i, j = np.zeros(n), n, m
    while i > 0 and j > 0:
        out[i - 1] = j - 1
        q = int(np.argmin((D[i - 1, j - 1], D[i - 1, j], D[i, j - 1])))
        i, j = i - (q != 2), j - (q != 1)
    return np.maximum.accumulate(out)


# ======================================================================= the recording, sentence by sentence
END = re.compile(r"[.?!…]['\"”)]*$")


def _key(w: str) -> str:
    return re.sub(r"[^\w\ufdfa\ufdfb\ufd40-\ufd4f]", "", w.lower())


def sentences(heard: list[dict], script: list[str] | None = None) -> list[dict]:
    """{texts, text, start, end, a, b}: every sentence, when it is said, which words (a..b) belong to it, and how it was
    written for the voice. One comma or hyphen changes how a voice speaks, so where the letters are the same as in your
    script, it is your script to the dot; else what was heard, with your commas where the words agree."""
    own = [w["word"].strip() for w in heard]
    raw = " ".join(script or [])
    at = [i for i, ch in enumerate(raw) if _key(ch)]
    letters, seen = "".join(_key(raw[i]) for i in at), 0
    yours, stops = list(own), set()
    for m in difflib.SequenceMatcher(None, [_key(w) for w in script or []], [_key(w) for w in own], autojunk=False).get_matching_blocks():
        for q in range(m.size):
            w, h = script[m.a + q], own[m.b + q]
            if END.search(w) and not END.search(h) and m.b + q + 1 < len(own) and heard[m.b + q + 1]["start"] - heard[m.b + q]["end"] > .25:
                stops.add(m.b + q)  # "Saifullah. The Sword of Allah.", heard as one sentence: your script ends one there, and it is quiet
            elif bool(END.search(w)) != bool(END.search(h)):  # where a sentence ends is heard
                w = re.sub(r"[^\w\ufdfa]+$", "", w) + re.search(r"[^\w\ufdfa]*$", h).group(0)
            yours[m.b + q] = h[0] + w[1:] if w[:1].lower() == h[:1].lower() else w
    out, a = [], 0
    for i, w in enumerate(own):
        if i == len(own) - 1 or END.search(w) or i in stops:
            texts, k = [" ".join(yours[a:i + 1]), " ".join(own[a:i + 1])], "".join(_key(x) for x in own[a:i + 1])
            j = letters.find(k, seen) if len(k) > 8 else -1
            if j >= 0 and (len(k) > 24 or j - seen < 300):
                seen = j + len(k)
                end = re.match(r"[^\w\ufdfa]*", raw[at[seen - 1] + 1:]).group(0)
                t = raw[at[j]:at[seen - 1] + 1] + end.split(" ")[0]
                texts = [own[a][0] + t[1:] if own[a][:1].lower() == t[:1].lower() else t]
            texts = list(dict.fromkeys(t[:1].upper() + t[1:] if a - 1 in stops else t for t in texts))
            out.append({"texts": texts, "text": texts[0], "a": a, "b": i + 1, "start": heard[a]["start"], "end": heard[i]["end"]})
            a = i + 1
    return out


def _pauses(rec: np.ndarray, ss: list[dict]) -> list[float]:
    """How long it is quiet before every sentence, and after the last one."""
    n = RATE // 100
    e = np.sqrt((rec[:len(rec) // n * n].reshape(-1, n) ** 2).mean(1))
    still = e < max(.0015, .03 * float(np.percentile(e, 95)))
    out = []
    for t in [(a["end"] + b["start"]) / 2 for a, b in zip(ss, ss[1:])]:
        i = min(len(still) - 1, int(t * 100))
        near = [j for j in range(max(0, i - 45), min(len(still), i + 45)) if still[j]]
        if not near:
            out.append(0.0)
            continue
        a = b = min(near, key=lambda j: abs(j - i))
        while a > 0 and still[a - 1]:
            a -= 1
        while b + 1 < len(still) and still[b + 1]:
            b += 1
        out.append((b - a + 1) / 100)
    return [9.0] + out + [9.0]


def _pieces(ss: list[dict], gaps: list[float], i: int) -> list[tuple[int, int]]:
    """The ways sentence i may have been given to the voice (alone, or in one go with its neighbours), likeliest first:
    between two sayings there is more quiet than inside one."""
    opts = [(a, b) for a in range(max(0, i - 3), i + 1) for b in range(i, min(len(ss), a + 5)) if ss[b]["end"] - ss[a]["start"] < 40]
    usual = float(np.percentile(gaps[1:-1], 90)) if len(gaps) > 2 else 1.0
    opts.sort(key=lambda o: -(3 * min(gaps[o[0]], gaps[o[1] + 1], usual) - max([gaps[k] for k in range(o[0] + 1, o[1] + 1)], default=0) - .02 * (o[1] - o[0])))
    return list(dict.fromkeys(opts[:4] + [(i, i)]))


INTRO = re.compile(r"(^|[.?!] )(Then|Now|So|Well|Yes|No|Eventually|Finally|Suddenly|However|Later|Meanwhile|Instead|In fact|At first|(?:At|In|After|Before|Around|Near) (?:the )?[A-Z][\w'’-]+)(?= (?:he|she|it|they|we|you|I|the|this|that|his|her|their|there|another|[A-Z]\w+)\b)")


ASK = re.compile(r"(^|[.?!] )((?:(?:So|And|But|Then),? )?(?:what|why|how|who|whose|where|did|does|do|was|were|is|are|can|could|would|will)\b[^.?!]*)\.", re.I)
LIST = re.compile(r"(?<=[a-z]{4}), (?=[A-Z][^,.:]*, [A-Z][^,.:]*,? and [A-Z])")  # "three commanders, Zayd, Ja'far, and Abdullah"


def _written(part: list[dict], more: bool) -> list[str]:
    """How a piece may have been written for the voice. A recogniser leaves out commas and joins words with hyphens, so for the
    likeliest piece the usual ways are tried: each is compared with the recording, so a wrong one does no harm."""
    first = " ".join(s["text"] for s in part)
    out = [first, " ".join(s["texts"][-1] for s in part)]
    out += [ASK.sub(r"\1\2?", t) for t in out] + [LIST.sub(": ", t, count=1) for t in out]
    soft = part[0]["text"]
    for s in part[1:]:  # hardly a pause: a comma, not the end of a sentence
        soft = re.sub(r"[.,]$", ", ", soft) + s["text"][:1].lower() + s["text"][1:] if s.get("gap", 9) < .45 else soft + " " + s["text"]
    out.append(soft)
    if more:
        plain = INTRO.sub(r"\1\2,", first)  # "At Uhud, he had", "Now, he was"
        plain = re.sub(r",? \ufdfa,?(?= [a-z])", " \ufdfa", re.sub(r"(?<=[a-z])-(?=[a-z])", " ", plain))
        out += [plain, re.sub(r"^(\w+), (\w)", lambda m: f"{m.group(1)}. {m.group(2).upper()}", plain)]
        for m in list(re.finditer(r"(?<=[a-z]) (?=(and|but|so|because|which|where|when|while|who|then|or)\b)", plain))[:4]:
            out.append(plain[:m.start()] + "," + plain[m.start():])
    return list(dict.fromkeys(out))


def _halves(ss: list[dict], lost: list[int], words: list[dict], rec: np.ndarray) -> list[dict]:
    """The sentences, with the lost ones cut in two at a comma where nobody speaks for a while: "Saifullah, | the Sword of
    Allah." may have been given to the voice as two."""
    out = []
    for i, s in enumerate(ss):
        at = [(_pauses(rec, [words[k], words[k + 1]])[1], k + 1) for k in range(s["a"], s["b"] - 1) if words[k]["word"].strip()[-1:] in ",;:–—"] if i in lost else []
        if not at or max(at)[0] < .28:
            out.append(s)
            continue
        k = max(at)[1]
        own = s["text"].split()
        own = own if len(own) == s["b"] - s["a"] else [w["word"].strip() for w in words[s["a"]:s["b"]]]
        for a, b, t in ((s["a"], k, re.sub(r"\W+$", ".", " ".join(own[:k - s["a"]]))), (k, s["b"], " ".join(own[k - s["a"]:]))):
            t = t[:1].upper() + t[1:]
            out.append({"texts": [t], "text": t, "a": a, "b": b, "start": words[a]["start"], "end": words[b - 1]["end"]})
    return out


# ======================================================================= whose voice is it?
def who(rec: np.ndarray, ss: list[dict], gaps: list[float], say, voices: list[str], log=print, guess: tuple | None = None) -> tuple[str, float] | None:
    """(voice, speed) of the tool's voice that made this recording, or None. Sure of it only when several sentences, said
    again, are the same sound (one short sentence can come out the same at two speeds). guess = whose voice it was last time."""
    n = RATE // 100
    if float(np.percentile(np.sqrt((rec[:len(rec) // n * n].reshape(-1, n) ** 2).mean(1)), 3)) > .0015:
        return None  # a room can be heard in the pauses: a person with a microphone
    plain = [i for i, s in enumerate(ss) if 5 <= len(s["text"].split()) <= 15 and re.fullmatch(r"[\x20-\x7e’‘“”—–]+", s["text"]) and not re.search(r"\d", s["text"])]
    plain = sorted(plain, key=lambda i: -(min(gaps[i], gaps[i + 1], 1.2) - .01 * len(ss[i]["text"].split())))[:6]
    if not plain:
        return None

    def fits(v, sp, which):
        return [alike(say(ss[i]["texts"][-1], v, sp), rec, ss[i]["start"], ss[i]["end"])[1] for i in which]
    if guess and sorted(fits(*guess, plain[:4]))[-2:][0] >= SAME:
        return tuple(guess)
    s, parts = ss[plain[0]], [rec[max(0, int((ss[i]["start"] - .05) * RATE)):int((ss[i]["end"] + .1) * RATE)] for i in plain]
    mine = _colour(parts[0])
    first = {v: say(s["texts"][-1], v, 1.0) for v in voices}
    far = {v: float(np.linalg.norm(_colour(x[slice(*_edges(x))]) - mine)) for v, x in first.items()}
    for v in sorted(far, key=far.get)[:2]:
        if far[v] > 3.4:  # (the right voice is about 1.5 away, every other one 4.8 and more)
            break
        about = float(np.median([np.subtract(*_edges(say(ss[i]["texts"][-1], v, 1.0))[::-1]) / max(1, np.subtract(*_edges(x)[::-1])) for i, x in zip(plain[:5], parts)]))
        near = sorted(SPEEDS, key=lambda q: abs(q - about))[:5]
        for k in range(0, len(plain), 2):  # two sentences at every likely speed; two others, if these are heard differently from how they were written
            got = {sp: fits(v, sp, plain[k:k + 2]) for sp in near}
            if any(max(g) >= SAME for g in got.values()):
                break
        got = {sp: g + fits(v, sp, (plain[:k] + plain[k + 2:])[-4:]) for sp, g in got.items() if max(g) >= SAME} or got  # and the rest where one of them was right
        sp = max(got, key=lambda q: (sum(x >= SAME for x in got[q]), sum(got[q])))
        if sum(x >= SAME for x in got[sp]) >= min(2, len(plain)):
            log(f"this voiceover was made with your Voiceover Tool's voice {v.split('_', 1)[1].title()} at speed {sp:g}")
            return v, sp
    return None


# ======================================================================= putting it right
def _retime(words: list[dict], a: int, b: int, new_text: str, old: np.ndarray, new: np.ndarray, t_old: float, t_new: float) -> list[dict]:
    """The words of a line that was said again, with their new times."""
    path = follow(old, new)

    def at(t):  # a moment of the old saying -> the same moment of the new one
        return t_new + float(np.interp((t - t_old) * RATE / HOP, np.arange(len(path)), path)) * HOP / RATE
    had, now = words[a:b], new_text.split()
    out = [dict(start=None, end=None, word=w) for w in now]
    for m in difflib.SequenceMatcher(None, [_key(w["word"]) for w in had], [_key(w) for w in now], autojunk=False).get_matching_blocks():
        for q in range(m.size):
            h = had[m.a + q]
            same = h["word"].strip()[-1:] == now[m.b + q][-1:] and h["word"].strip()[:1] == now[m.b + q][:1]
            out[m.b + q].update(start=at(h["start"]), end=at(h["end"]), word=h["word"] if same else now[m.b + q])
    lead, tail = (np.array(_edges(new)) / RATE + t_new).tolist()
    i = 0
    while i < len(out):  # the words that are new share the time between the ones around them, by their length
        if out[i]["start"] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j]["start"] is None:
            j += 1
        t0, t1 = out[i - 1]["end"] if i else lead, out[j]["start"] if j < len(out) else tail
        parts = np.cumsum([0] + [len(_key(w["word"])) + 1.6 + (2 if w["word"][-1] in ",.;:" else 0) for w in out[i:j]])
        parts = parts / parts[-1] * max(.05 * (j - i), t1 - t0) + t0
        for k in range(i, j):
            quiet = .75 if out[k]["word"][-1] in ",.;:" else .96
            out[k].update(start=float(parts[k - i]), end=float(parts[k - i] + (parts[k - i + 1] - parts[k - i]) * quiet))
        i = j
    return [dict(w, start=round(w["start"], 3), end=round(max(w["end"], w["start"] + .04), 3)) for w in out]


def mend(cfg: dict, audio: str, heard: list[dict], script: list[str] | None, out: Path, log=print, say=None, voices: list[str] | None = None, progress=None) -> tuple[str, list[dict], int]:
    """Say again what this voiceover says wrongly: ﷺ and the like, and the Arabic words AI voices can't pronounce.
    script = the words of your script, if there is one. Returns (the voiceover to use, its words, how many sentences were
    said again). Without a sure match nothing is changed but the code words, which are cut out."""
    code = [i for i, w in enumerate(heard) if w.get("code")]
    words = heard
    if script:
        from .story import fix_names, respell
        words = fix_names(respell(heard, script), script)
    ss = sentences(words, script)
    todo = [i for i, s in enumerate(ss) if terms.said(s["text"], marks=True) != s["text"]]
    give_up = lambda: (*_cut(audio, heard, code, out), 0) if code else (audio, heard, 0)  # noqa: E731
    if not todo:
        return give_up()
    if say is None:
        def say(text, voice, speed):
            return _wav(voiceover.synth(cfg, text, voice, speed, log=log))
    memo: dict = {}

    def speak(text, v, sp):
        if (text, v, sp) not in memo:
            memo[text, v, sp] = say(text, v, sp)
        return memo[text, v, sp]
    rec, me, known = load(audio), None, [out.with_suffix(".json"), out.parent.parent / "voice.json"]  # (this video's voice, and the project's last one)
    try:
        if voices is None:
            voices = [v for g, vs in voiceover.ensure_running(cfg, log)["groups"].items() for v in vs if g != "Urdu"]
        gaps = _pauses(rec, ss)
        guess = next((json.loads(k.read_text()) for k in known if k.exists()), None)
        me = who(rec, ss, gaps, speak, voices, log, guess)
    except Exception as e:  # noqa: BLE001  (no tool on this computer, or it didn't start)
        log(f"couldn't ask your Voiceover Tool to say lines again ({str(e)[:160]})")
    if not me:
        if code:
            log("this isn't one of your Voiceover Tool's voices, so the spots where it read a symbol out as its code were cut out")
        return give_up()
    for k in known:
        k.write_text(json.dumps(me))

    def seek():
        """The pieces of the recording in which something has to be said again: [(a, b, text, the old saying, where, how loud)]."""
        got, lost = [], []
        for s, g in zip(ss, gaps):
            s["gap"] = g
        for q, i in enumerate(todo):
            if progress:
                progress(q / len(todo), "Saying the Arabic words properly, in the same voice")
            free = got[-1][1] + 1 if got else 0
            if i < free:
                continue
            opts = [o for o in _pieces(ss, gaps, i) if o[0] >= free]
            tries = ((a, b, text) for a, b in opts for text in _written(ss[a:b + 1], (a, b) == opts[0]))
            for a, b, text in tries:
                old = speak(text, *me)
                p, like, loud = alike(old, rec, ss[a]["start"], ss[b]["end"])
                if like >= SAME:
                    got.append((a, b, text, old, p, loud))
                    break
            else:
                lost.append(i)
        return got, lost
    got, lost = seek()
    more = _halves(ss, lost, words, rec)
    if len(more) > len(ss):
        ss, gaps = more, _pauses(rec, more)
        todo = [i for i, s in enumerate(ss) if terms.said(s["text"], marks=True) != s["text"]]
        got, lost = seek()

    done, now_words, put, shift, last = 0, [], [], 0.0, 0
    for a, b, text, old, p, loud in got:
        new = speak(terms.said(text, marks=True), *me) * loud
        (o0, o1), (n0, n1) = _edges(old), _edges(new)
        end = p + len(old)
        nxt = end + (_edges(rec[end:end + RATE])[0] if len(rec) - end > RATE // 5 else max(0, len(rec) - end))
        grow, quiet = (n1 - n0) - (o1 - o0), nxt - (p + o1)  # how much longer it is now, and how long nobody speaks after it
        move = max(0, grow - max(0, quiet - int(.3 * RATE))) + min(0, grow + int(.3 * RATE))  # the pause takes it; only what doesn't fit moves the rest
        put.append((new, n0, n1, p + o0, p + o1, max(p + o1, nxt - int(.04 * RATE)), move))
        wa, wb, t0 = ss[a]["a"], ss[b]["b"], (p + o0 - n0) / RATE + shift
        now_words += [dict(w, start=w["start"] + shift, end=w["end"] + shift) for w in words[last:wa]]
        now_words += _retime(words, wa, wb, terms.said(text), old, new, p / RATE, t0)
        shift, last = shift + move / RATE, wb
        done += len([k for k in todo if a <= k <= b])
    if lost:
        log(f"{len(lost)} sentence{'s' * (len(lost) > 1)} with Arabic words couldn't be matched and stayed as they were: " + "; ".join(f"“{ss[i]['text'][:44]}…”" for i in lost[:3]))
    if not done:
        return give_up()
    now_words += [dict(w, start=w["start"] + shift, end=w["end"] + shift) for w in words[last:]]
    for x, y in zip(now_words, now_words[1:]):  # in order, and no word runs into the next one
        y["start"] = max(y["start"], x["start"] + .02)
        x["end"] = min(max(x["end"], x["start"] + .02), y["start"] + .02)
    _lay(audio, put, out)
    log(f"said {done} sentence{'s' * (done > 1)} again in the same voice: “peace be upon him” where a sign stood, and Arabic words the way they are spoken")
    left = [k for k, w in enumerate(now_words) if w.get("code")]
    return (*_cut(str(out), now_words, left, out), done) if left else (str(out), now_words, done)


def _lay(audio: str, put: list[tuple], out: Path):
    """Put the new sayings in the place of the old ones; everything else stays as it was, sample for sample."""
    with wave.open(str(audio)) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16)
    k, bits, at = rate / RATE, [], 0
    for new, n0, n1, a, b, nxt, move in put:  # samples n0..n1 of the new saying for a..b of the recording, in which the next one begins at nxt
        soft = int(.14 * RATE)
        lead = max(0, min(n0, int(.02 * RATE), a - int(np.ceil(at / k))))  # a word's soft beginning and its fading away belong to it
        tail = max(0, min(len(new) - n1, soft, nxt - a + move - (n1 - n0)))
        y = new[n0 - lead:n1 + tail].copy()
        f = min(len(y) // 2, int(.004 * RATE))
        y[:f] *= np.linspace(0, 1, f)
        y[len(y) - f:] *= np.linspace(1, 0, f)
        y = np.round(np.clip(_rate(y, k), -1, 1) * 32767).astype(np.int16)
        a, q, nxt = max(at, int((a - lead) * k)), int((b + soft) * k), min(len(x), int(nxt * k))
        still = x[q:nxt] if nxt - q > rate // 100 else np.zeros(1, np.int16)  # the quiet after it, as quiet as it was
        bits += [x[at:a], y, np.resize(np.r_[still, still[::-1]], max(0, nxt - a + int(move * k) - len(y)))]
        at = nxt
    bits.append(x[at:])
    _save(np.concatenate(bits), rate, out)


def _save(x: np.ndarray, rate: int, out: Path):
    tmp = out.with_suffix(".part.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(x.astype(np.int16).tobytes())
    tmp.replace(out)


def _rate(y: np.ndarray, k: float) -> np.ndarray:
    """The same sound with k times as many samples a second."""
    if abs(k - 1) < 1e-6:
        return y
    y = np.pad(y, (0, len(y) % 2 + 480))
    n, m = len(y), int(round(len(y) * k))
    f, g = np.fft.rfft(y), np.zeros(m // 2 + 1, complex)
    q = min(len(f), len(g))
    g[:q] = f[:q]
    return np.fft.irfft(g, m)[:int((n - 480) * k)] * (m / n)


def _cut(audio: str, heard: list[dict], code: list[int], out: Path) -> tuple[str, list[dict]]:
    """Take code words ("letter FDFA") out of a recording and close the hole; the words after it come sooner."""
    with wave.open(str(audio)) as w:
        rate, x = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16).copy()
    words, bits, at, gone = [], [], 0, 0.0
    for i, w in enumerate(heard):
        if i in code:
            before, after = heard[i - 1]["end"] if i else 0.0, heard[i + 1]["start"] if i + 1 < len(heard) else w["end"]
            a, b = min(before + .07, w["start"]), max(after - .07, w["end"])
            bits.append(x[at:int(a * rate)])
            f = min(len(bits[-1]), int(.012 * rate), len(x) - int(b * rate))
            if f > 0:  # one flows into the other
                r = np.linspace(0, 1, f)
                x[int(b * rate):int(b * rate) + f] = (bits[-1][-f:] * (1 - r) + x[int(b * rate):int(b * rate) + f] * r).astype(np.int16)
                bits[-1] = bits[-1][:-f]
            at = int(b * rate)
            if words:  # the sign stands beside the name, for as long as the name is said
                words[-1] = dict(words[-1], word=words[-1]["word"].rstrip(",.") + " " + w["word"])
            gone += (at - int(a * rate) + max(0, f)) / rate
            continue
        words.append(dict(w, start=w["start"] - gone, end=w["end"] - gone))
    bits.append(x[at:])
    _save(np.concatenate(bits), rate, out)
    return str(out), words
