"""The chat beside your work. It knows where you are (the project, the open video, its scenes), remembers the
conversation, answers from real data, and proposes actions as steps, exactly like the command box: each step is
one of the app's own calls and the interface shows what really came back.

With an AI set up it talks freely. Without one it still understands scene changes, looks, and everything the
command box understands, and says plainly when it doesn't."""
from __future__ import annotations

import json
import re
import time

from . import assistant, knobs
from .bots import look as looks
from .bots.story import SPLIT

LOOKS = {"doodle": ("doodle", "original", "normal style", "paper"), "whiteboard": ("whiteboard", "white board"), "chalk": ("chalk", "blackboard"), "crayon": ("crayon", "kids", "children"),
         "flat": ("flat", "clean style", "vector", "modern"), "ink": ("ink", "sketch", "manga", "black and white")}
VIDEO_OPS = """- {"do":"change_scene","scene":int,"wish":str}      restage one scene of the open video; wish says exactly what they want, in full
- {"do":"undo"}                                     take back the last scene change
- {"do":"make_changes"}                             draw the changed scenes and put the video together again
- {"do":"remix"}                                    mix the sound of the open video again: after setting "effects", or to give an older video the sounds of now
- {"do":"replan"}                                   plan every scene of the open video again from nothing
- {"do":"remake"}                                   make the open video again with the drawing engine (for one that has no scenes yet)
- {"do":"set_look","look":"doodle"|"whiteboard"|"chalk"|"crayon"|"flat"|"ink"}
- {"do":"copy_look","link":url}                     copy the drawing style of a video and use it in this project"""


def clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d}"


def scene_line(i: int, s: dict) -> str:
    what = "the approved opening" if s.get("set") else ", ".join(f"{t['kind']}{' ' + t['side'] if t.get('side') else ''}{' ' + t['do'] if t.get('do') else ''}{' “' + t['text'] + '”' if t.get('text') else ''}" for t in s["things"][:5])
    return f"{i + 1} [{clock(s['start'])}] {s['place']}: {what} | {s['text'][:90]}"


def acted(steps_json: str | None) -> str:
    """What came of the steps in an earlier answer, for the AI's memory."""
    out = []
    for s in json.loads(steps_json or "[]"):
        if "call" in s:
            out.append(f"{s['label']}: " + ("not run" if "ok" not in s else f"done ({s.get('said') or 'ok'})" if s["ok"] else f"FAILED ({s.get('said')})"))
    return f"[steps: {'; '.join(out)}]" if out else ""


ASKS = re.compile(r"\bcheck(ed)?\b|\bmistakes?\b|\bproblems?\b|\berrors?\b|\bwrong\b|\bwhat (did|have|has) (you|it|the reviewer) (fix|change|check|do)|\bfixed\b|\b(is|are) (it|this|that|the video|everything|they) (all )?(ok(ay)?|fine|good|right|ready|clean)\b", re.I)


def checked(clip: dict) -> str:
    """What was checked in the open video and what was put right on the way."""
    checks = json.loads(clip.get("verify_json") or "{}").get("checks") or []
    if not checks:
        return "This video isn't finished yet. When it is, I watch it to the end and check picture, sound, length and every scene."
    bad = [c for c in checks if not c["ok"]]
    fixed = json.loads(clip.get("script_json") or "{}").get("review") or []
    out = f"All {len(checks)} checks passed." if not bad else "Not right yet: " + "; ".join(f"{c['name']} ({c['detail']})" for c in bad[:4]) + "."
    if fixed:
        out += f" I put {len(fixed)} thing{'s' * (len(fixed) > 1)} right on the way: " + "; ".join(f"scene {f['scene']}, {f['problem']} ({f['fixed']})" for f in fixed[:3]) + (", and more; the list is above the scenes." if len(fixed) > 3 else ".")
    return out


def small_talk(text: str, plan) -> str:
    """Greetings, thanks and "what can you do", answered without an AI."""
    t = re.sub(r"[^a-z' ]", "", text.lower()).strip()
    can = ("change a scene (“scene 12, put it at night”), copy a video's style from a link, switch the look, tell you what was checked and draw the changes" if plan else
           "copy a video's style from a link, switch the look, tell you how things are going, find problems, schedule and make videos")
    if re.match(r"(as+ala+m|salam|slm)", t):
        return f"Wa alaikum assalam! I can {can}."
    if re.match(r"(hi+|hey+|hello+|yo|sup|good (morning|evening|afternoon))\b", t) and len(t.split()) < 5:
        return f"Hi! I can {can}."
    if re.match(r"(thanks?|thank you|thx|shukria|jazak|nice|great|good job|perfect|cool|ok(ay)?|love it)\b", t) and len(t.split()) < 7:
        return "Glad to help. Anything else?"
    if re.search(r"\bwhat (can|do) you do\b|\bhelp\b|\bhow (do|does|can) (i|this|you)\b", t):
        return f"I can {can}. " + ("Scenes can be named by number, by time (“at 1:32”) or by words that are spoken in them." if plan else "Open a drawn video in the editor and I can change its scenes too.")
    return ""


def find_scene(text: str, plan: list[dict]) -> int | None:
    """Which scene is meant: "scene 12", "at 1:32", "the last scene", or words that are spoken in it."""
    t = text.lower()
    m = re.search(r"\bscene\s*(?:number|no\.?|#)?\s*(\d+)", t)
    if m:
        n = int(m.group(1)) - 1
        return n if 0 <= n < len(plan) else None
    m = re.search(r"\b(\d{1,2}):(\d{2})\b", t)
    at = int(m.group(1)) * 60 + int(m.group(2)) if m else None
    if at is None and (m := re.search(r"\b(?:at|second)\s+(\d+)\s*(?:s|sec|seconds)?\b", t)):
        at = int(m.group(1))
    if at is not None:
        return next((i for i, s in enumerate(plan) if s["start"] <= at < s["end"]), None)
    if re.search(r"\blast scene|\bthe end(ing)?\b", t):
        return len(plan) - 1
    if re.search(r"\bfirst scene\b", t):
        return 0
    m = re.search(r"[“\"']([^”\"']{4,})[”\"']", text)
    if m:
        return next((i for i, s in enumerate(plan) if m.group(1).lower() in s["text"].lower()), None)
    return None


def nearby(plan: list[dict], here: int | None, text: str) -> list[int]:
    """The scenes that matter for this message, for an AI that can't read all of them."""
    want = set()
    for i in (here, find_scene(text, plan)):
        if i is not None:
            want |= set(range(i - 4, i + 5))
    said = set(re.findall(r"[a-z]{5,}", text.lower()))
    want |= set([i for i, s in enumerate(plan) if said & set(re.findall(r"[a-z]{5,}", s["text"].lower()))][:12])
    return sorted(i for i in want or range(16) if 0 <= i < len(plan))


def rules(text: str, plan: list[dict] | None, here: int | None, old: bool = False) -> list[dict]:
    """old: a drawn video is open that was made before its scenes could be changed."""
    t = text.lower()
    if old and re.search(r"\bscenes?\b|\b(make|do|draw)\b.*\bagain\b|\bremake\b|\bredo\b|\bnew (style|engine|look|version)\b", t):
        return [{"do": "remake"}]
    links = re.findall(r"https?://\S+", text)
    styley = bool(re.search(r"\b(style|look|looks like|like this|animation|copy)\b", t))
    if links and styley and not re.search(r"\bclips?\b", t):
        return [{"do": "copy_look", "link": links[0]}]
    if not re.search(r"\bscene\s*\d", t):
        fx = knobs.effects_wish(" " + t + " ")
        if fx:
            return [{"do": "set", "what": "effects", "value": fx}] + ([{"do": "remix"}] if plan else [])
        if plan and re.search(r"\bsound ?effects?\b|\bsfx\b|\bmix\b.*\bsounds?\b", t) and re.search(r"\b(again|new|other|better|different|change|replace|update|bad|annoying|irritating|horrible|not good|don'?t like|hate)\b", t):
            return [{"do": "remix"}]
    if re.search(r"\b(style|look|draw|make it|switch|change|use)\b", t):
        for key, names in LOOKS.items():
            if any(re.search(rf"\b{n}\w*\b", t) for n in names) and not re.search(r"\bscene\s*\d", t):
                return [{"do": "set_look", "look": key}]
    if plan:
        if re.search(r"\b(restage|change|redo|new|different|replace)\b.*\b(opening|intro|hook)\b", t) and plan[0].get("set"):
            return [{"do": "replan", "opening": True}]
        if re.search(r"\bundo|take (it|that) back|go back\b", t):
            return [{"do": "undo"}]
        if re.search(r"\b(plan|stage|do|make)\b.*\b(all|every|whole|everything)\b.*\b(again|over|scratch|scenes?)\b", t):
            return [{"do": "replan"}]
        if re.search(r"\b(apply|make|render|draw|finish|put)\b.*\b(changes|changed|video again|it again|together)\b|^(ok(ay)? )?(render|apply)( it)?\W*$", t):
            return [{"do": "make_changes"}]
        i = find_scene(text, plan)
        m = re.search(r"\bscene\s*(\d+)", t)
        if i is None and m:
            return [{"do": "change_scene", "scene": int(m.group(1)), "wish": text}]
        i = here if i is None else i
        wants = re.search(r"\b(change|different|another|new|redo|bad|boring|don'?t like|bigger|smaller|closer|remove|without|add|put|write|night|sunset|camp|city|map|dark|slow|calm|flip|mirror|again|instead|make|show|text|question mark)\b", t)
        if i is not None and wants:
            return [{"do": "change_scene", "scene": i + 1, "wish": text}]
    return assistant.rules(text)


def ask_ai(text, d, cfg, llm, project, projects, clip, plan, here, history) -> tuple[list[dict], str]:
    pid = project["id"] if project else None
    facts = [assistant.status_text(d, pid), assistant.problems_text(d, pid)[0], assistant.results_text(d, pid)]
    small = cfg["story"]["llm"] != "anthropic"  # a local AI can only read so much at once
    video = ""
    if clip:
        video = f"\n\nTHE OPEN VIDEO: “{clip['title']}”, {clip['status']}. Its checks: {checked(clip)}"
        if plan:
            show = nearby(plan, here, text) if small else range(len(plan))
            video += (f"\nSOME OF ITS {len(plan)} SCENES" if small else "\nITS SCENES") + " (number [time] place: what is drawn | what is said):\n" + "\n".join(scene_line(i, plan[i]) for i in show)
    talk = "\n".join(f"{'THEM' if h['role'] == 'user' else 'YOU'}: {h['text'][:600]}" for h in history[-(6 if small else 12):])
    raw = llm(f"""You are the assistant inside Chaantra, a desktop app that clips streams and makes hand-drawn animated videos from a script and voiceover, then schedules and uploads them. You sit in a side chat next to the person's work: friendly, brief, practical, plain English, no jargon.
You can talk about anything to do with their videos, scripts and channel, and give your honest opinion when a scene or idea is weak. You act only through these operations; the app shows each one as a step the person confirms or watches, so never say something is done:
{assistant.OPS}
{VIDEO_OPS}
Use change_scene for anything about a scene, writing the wish so that someone who can't see this chat understands it. After scene changes, remind them once that make_changes redraws the video.
Drawing rules that can't be changed: nobody has a face; prophets and the best-known Companions are never drawn; other honoured people are only a calm dark silhouette.
Never ask for passwords or keys; keys go in Settings, Integrations.

PROJECTS: {json.dumps([{"id": p["id"], "name": p["name"], "kind": p["kind"]} for p in projects])}
THEY ARE {"inside the project " + project["name"] if project else "outside any project"}.{video}{SPLIT}RIGHT NOW: {' '.join(facts)}{f" They have scene {here + 1} selected." if plan and here is not None else ""}

THE CONVERSATION SO FAR
{talk or "(just starting)"}
THEM: {text}

Answer with only JSON: {{"reply": "what you say, 1-4 sentences", "ops": []}}""", cfg, 2500)
    if "{" not in raw:
        return [], raw.strip()[:1800]
    got = json.JSONDecoder().raw_decode(raw[raw.index("{"):])[0]
    return [o for o in got.get("ops") or [] if isinstance(o, dict) and o.get("do")], str(got.get("reply") or "").strip()[:1800]


def drawn(project: dict | None) -> bool:
    return bool(project and project.get("kind") == "story" and json.loads(project.get("story_json") or "{}").get("genre") == "stickman")


def build(ops: list[dict], d, project: dict | None, clip: dict | None, plan: list[dict] | None, changed: int, cfg: dict | None = None, text: str = "") -> tuple[list[str], list[dict], list[str]]:
    say, steps, rest, ideas = [], [], [], []
    vid, pid = clip["id"] if clip else None, project["id"] if project else None
    base = f"/api/videos/{vid}/scenes"

    def call(label, method, url, body=None, confirm=None, done=None):
        steps.append({"label": label, "call": {"method": method, "url": url, "body": body or {}}, "confirm": confirm, "done": done})
    fixed = bool(clip and clip.get("video_id"))
    for o in ops[:8]:
        do = o["do"]
        if clip and not plan and drawn(project) and do in ("remake", "change_scene", "undo", "make_changes", "remix", "replan"):
            if fixed:
                say.append("This video is already on YouTube, so it can't be changed any more.")
            elif clip["status"] == "producing":
                say.append("This video is being made right now. When it's done, tell me what to change.")
            elif clip["status"] in ("script", "script_ok"):
                say.append("This video isn't made yet. Make it first, then every scene can be changed here.")
            elif not steps:
                say.append("This video was made before scenes could be changed. I can make it again with the new drawing engine, and then you can change any scene here.")
                call("Make this video again", "POST", "/api/videos/bulk", {"ids": [vid], "action": "remake"}, confirm="It is planned and drawn from nothing with your script and voiceover, and the new version replaces the current one. A long video takes a while.", done="making")
        elif do in ("remake", "change_scene", "undo", "make_changes", "remix", "replan"):
            if not plan:
                say.append("Open a drawn video in the editor first, then tell me what to change in it." if not clip else "This video has no scenes I can change. Videos made with the new drawing engine do; press Make again to get them.")
            elif fixed:
                say.append("This video is already on YouTube, so it can't be changed any more.")
            elif do == "change_scene":
                n = int(o.get("scene") or 0)
                if not 1 <= n <= len(plan):
                    say.append(f"This video has scenes 1 to {len(plan)}. Which one do you mean?")
                else:
                    call(f"Change scene {n} ({clock(plan[n - 1]['start'])})", "POST", f"{base}/{n - 1}/change", {"wish": str(o.get("wish") or "")[:1200]}, done="scene")
            elif do == "undo":
                call("Take back the last change", "POST", f"{base}/undo", done="undo") if changed else say.append("There is no change to take back.")
            elif do == "remix":
                if not any(o2["do"] == "set" for o2 in ops):
                    say.append("I can mix this video again with the sounds Chaantra uses now. You can also say “sound effects softer”, “no sound on the big words” or “sound effects off”.")
                call("Mix the sound of this video again", "POST", f"{base}/apply", confirm="The scenes stay as they are" + (", except the ones you changed" if changed else "") + ". The new version replaces the current one.", done="making")
            elif do == "make_changes":
                call("Draw the changes and make the video again", "POST", f"{base}/apply", confirm="The new version replaces the current one. Only changed scenes are drawn again.", done="making")
            else:
                new = bool(o.get("opening"))
                call("Plan every scene again" + (", with a new opening" if new else ""), "POST", f"{base}/replan", {"new_opening": new},
                     confirm=f"All {len(plan)} scenes are planned and drawn from nothing, and your scene changes are lost.", done="making")
        elif do in ("set_look", "copy_look"):
            if not project:
                say.append("Open the project first; every project has its own look.")
            elif project["kind"] != "story":
                say.append("Looks are for drawn videos. This project cuts clips from streams.")
            elif do == "set_look" and o.get("look") in looks.PRESETS:
                call(f"Draw in the {looks.PRESETS[o['look']].name.lower()} look", "POST", f"/api/projects/{pid}/look", {"use": o["look"]}, done="look")
                if plan and not fixed:
                    call("Draw this video again in that look", "POST", f"{base}/apply", confirm="Every scene is drawn again, which takes a while. The new version replaces the current one.", done="making")
            elif do == "copy_look" and re.match(r"https?://", str(o.get("link") or "")):
                call("Copy the drawing style of that video", "POST", f"/api/projects/{pid}/look", {"copy": o["link"]}, done="copying")
        else:
            rest.append(o)
    if rest:
        s2, t2, ideas = assistant.build(rest, d, project, cfg, text)
        say += s2
        steps = t2 + steps if any(o["do"] == "remix" for o in ops) else steps + t2  # the setting first, then the mix that uses it
    return say, steps, ideas


def reply(text: str, d, cfg: dict, project, projects, clip, plan, here, changed: int, llm=None) -> dict:
    pid, cid = project["id"] if project else None, clip["id"] if clip else None
    history = [dict(h, text=" ".join(x for x in (h["text"], acted(h["steps_json"])) if x)) for h in
               reversed(d.q("SELECT role, text, steps_json FROM chat WHERE project_id IS ? ORDER BY id DESC LIMIT 14", (pid,)))]
    ops, words, note = [], "", None
    if llm is not None:
        try:
            ops, words = ask_ai(text, d, cfg, llm, project, projects, clip, plan, here, history)
        except Exception as e:  # noqa: BLE001
            note = f"The AI didn't answer ({str(e)[:120]}), so I used what I know on my own."
    if not ops and not words and clip and ASKS.search(text) and not re.search(r"\bscene\s*\d|\bupload|\bchannel|\bschedul|\bviews\b", text, re.I):
        words = checked(clip)
    if not ops and not words:
        ops = rules(text, plan, here, bool(clip and not plan and drawn(project)))
    if not ops and not words:
        words = small_talk(text, plan)
    say, steps, ideas = build(ops, d, project, clip, plan, changed, cfg, text)
    if words:
        say.insert(0, words)
    if not say and not steps:
        say.append("I didn't get that one. " + ("Tell me a scene and what to change, like “scene 12, put it at night”. " if plan else "") +
                   "I can also copy a video's style from a link, change the look, check progress or find problems." + ("" if llm else " To talk freely with me, connect an AI in Settings, Integrations."))
    out = {"reply": " ".join(say), "steps": steps, "ideas": ideas, "note": note, "ai": llm is not None}
    now = time.time()
    d.insert("chat", {"project_id": pid, "clip_id": cid, "at": now, "role": "user", "text": text})
    out["id"] = d.insert("chat", {"project_id": pid, "clip_id": cid, "at": now, "role": "assistant", "text": out["reply"], "steps_json": json.dumps(steps, ensure_ascii=False) if steps else None})
    return out
