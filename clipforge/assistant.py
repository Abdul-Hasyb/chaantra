"""Chaantra's assistant: turns what you type into the app's own operations.

It never does anything itself. It answers with steps, and every step is one of the app's existing API
calls (or a page to open). The interface runs them one by one and shows what really came back, so the
assistant can't claim something worked when it didn't. Steps that publish, change a schedule, change a setting
or touch several videos are marked `confirm` and wait for you.

With an AI writer set up, the AI picks the operations; without one, built-in rules do. Either way only the
operations listed in OPS exist: the AI can't invent a call."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import knobs

WORDS = knobs.WORDS
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
PAGES = [  # (words, page inside a project or None, page, name)
    (("calendar",), "calendar", "/calendar", "Calendar"),
    (("schedule", "timetable", "posting time"), "schedule", "/schedule", "Posting times"),
    (("review", "ready"), "videos?group=review", "/videos?group=review", "Videos to review"),
    (("character", "stickman", "drawing style", "the look"), "references", None, "Characters and look"),
    (("style", "reference", "sample"), "references", "/references", "Style"),
    (("analytics", "views", "performance", "stats", "results"), "analytics", "/analytics", "Analytics"),
    (("learned", "learning"), None, "/performance", "What it learned"),
    (("channel", "youtube account"), None, "/channels", "Channels"),
    (("upload", "publishing"), None, "/uploads", "Uploads"),
    (("activity", "log", "history"), None, "/activity", "Activity"),
    (("integration", "connect"), None, "/integrations", "Integrations"),
    (("template", "preset"), None, "/presets", "Templates"),
    (("workflow", "how this project works"), "workflow", None, "Workflow"),
    (("editor",), "editor", None, "Editor"),
    (("video", "clips list"), "videos", "/videos", "Videos"),
    (("setting",), "settings", "/settings", "Settings"),
    (("project",), None, "/projects", "Projects"),
    (("home", "overview"), None, "/", "Home"),
]
OPS = f"""- {{"do":"create_project","name":str,"type":"clips"|"short"|"long","drawn":bool,"per_day":int|null,"captions":bool|null,"wants":[]}}   wants: which of "samples","captions","channels" they said they will set up in it
- {{"do":"set_per_day","per_day":int}}             how many videos a project posts each day
- {{"do":"add_sources","links":[url]}}             streams or videos to cut clips from
- {{"do":"add_style","links":[url]}}               example videos to learn the editing style from
- {{"do":"approve_ready"}}                         approve every video waiting for review (they get scheduled)
- {{"do":"remake_failed"}}                         make failed videos again
- {{"do":"plan_schedule"}}                         give approved videos their posting times
- {{"do":"run_uploader"}}                          run the uploader once now
- {{"do":"sync_drive"}}
- {{"do":"relearn_style"}}                         learn the project's style again from its samples
- {{"do":"set","what":str,"value":any}}            change a setting to a value they gave. what is one of {", ".join(knobs.SETTABLE)} (timetable: true = their own weekly times, false = learned times)
- {{"do":"find","what":str}}                       show where a setting is and what it is now. what is one of {", ".join([*knobs.APP, *knobs.PROJECT])}
- {{"do":"week","days":1|7}}                       what goes out today, or in the next seven days
- {{"do":"status"}} | {{"do":"problems"}} | {{"do":"results"}}   answer from real data
- {{"do":"open","page":str}}                       one of: {", ".join(p[3] for p in PAGES)}, New project, Make
Any operation can also have "project": the exact name of the project it is for, when they name one."""


def _num(s):
    return int(s) if s.isdigit() else WORDS.get(s, 0)


# words that end a project's name when it is read out of a sentence
_STOP = r"(?:with|and|that|which|who|where|posting|post|using|so|to|from|every|daily|on|in|for|about|please|then|i|it|make|create|schedule|upload|\d+)"
_KIND = r"(?:live ?streams?|streams?|vods?|videos?|shorts?|clips?|channels?|gameplay|content|projects?|stuff|things|moments)"


def project_name(text: str) -> str:
    """The name someone gives in a sentence: 'called Speed Clips', 'for clipping IShowSpeed livestreams', 'about islamic history'."""
    m = re.search(rf"\b(?:called|named|name it|call it)\s+(?:[\"“']([^\"”']{{2,50}})[\"”']|([^\"“'.,\n]{{2,50}}?)(?=\s+(?:with|posting|that|which|and|for|about|using)\b|[.,\n]|$))", text, re.I)
    if m:
        return (m.group(1) or m.group(2)).strip()
    for lead in (r"clipping|clips? (?:of|from|for)|cutting|cut", r"about|on|of|for"):
        for m in re.finditer(rf"\b(?:{lead})\s+(?:the |my |a |an |some |new )*((?:(?!{_STOP}\b)[\w'&-]+\s*){{1,5}})", text, re.I):
            name = m.group(1).strip()
            while re.search(rf"(?:^|\s){_KIND}$", name, re.I):
                name = re.sub(rf"\s*{_KIND}$", "", name, flags=re.I).strip()
            name = re.sub(r"['’]s$", "", name)
            if len(name) > 1 and not re.fullmatch(r"(?:clipping|youtube|tiktok|me|my|new|long|short)(?:\s+\w+)?", name, re.I):
                return name if re.search(r"[A-Z]", name) else name.title()
    return ""


def mentioned(text: str, projects: list[dict]) -> dict | None:
    """The project someone names in the sentence, if any."""
    low = " " + re.sub(r"[^\w]+", " ", text.lower()) + " "
    for p in sorted(projects, key=lambda p: -len(p["name"])):
        name = " ".join(re.sub(r"[^\w]+", " ", p["name"].lower()).split())
        if len(name) > 2 and f" {name} " in low:
            return p
    return None


def rules(text: str) -> list[dict]:
    """Understand a request without AI."""
    low = " " + re.sub(r"\s+", " ", text.lower()) + " "
    links = re.findall(r"https?://\S+", text)
    out: list[dict] = []
    m = re.search(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?:\s+\w+){0,3}?\s*(?:a day|per day|daily|every day|each day)", low)
    per_day = _num(m.group(1)) if m else None
    sets = knobs.changes(text)
    creating = re.search(r"\b(create|make|start|set ?up|build|new|add)\b[^.]{0,40}\bprojects?\b", low) and not re.search(r"\bprojects? (page|list|folder)\b", low)
    if creating:
        drawn = bool(re.search(r"\b(drawn?|drawings?|stickm[ae]n|doodles?|hand-?drawn|animat\w*|cartoons?)\b", low))
        kind = "clips" if re.search(r"\bclip|stream", low) and not drawn else "long" if re.search(r"\blong|documentar|\b\d+ ?-? ?min", low) else "short" if re.search(r"\bshorts?\b|vertical|reels?\b", low) or not drawn else "long"
        name = project_name(text)
        if name and kind == "clips" and "clip" not in name.lower():
            name += " Clips"
        cap = next((x["value"] for x in sets if x["what"] == "captions"), None)
        wants = [k for k, r in (("samples", r"\b(reference|samples?|example|style) ?(videos?|shorts?|clips?)?\b"), ("captions", r"\bcaptions?|subtitles?"), ("channels", r"\bchannels?\b")) if re.search(r, low) and not (k == "captions" and cap is not None)]
        out.append({"do": "create_project", "name": name, "type": kind, "drawn": drawn, "per_day": per_day, "captions": cap, "wants": wants})
        if links:
            out.append({"do": "add_style" if re.search(r"\b(style|reference|sample|like this|inspir|learn)\b", low) else "add_sources", "links": links})
        return out
    if per_day and not any(x["what"] in ("learner.max_per_day", "youtube.uploads_per_day") for x in sets):
        out.append({"do": "set_per_day", "per_day": per_day})
    if links:
        out.append({"do": "add_style" if re.search(r"\b(style|reference|sample|like this|inspir|learn)\b", low) else "add_sources", "links": links})
    if re.search(r"\bapprove\b", low):
        out.append({"do": "approve_ready"})
    if re.search(r"\b(retry|remake|again|fix)\b.*\bfail|\bfailed\b.*\b(retry|remake|again)\b", low):
        out.append({"do": "remake_failed"})
    if re.search(r"\b(plan|fill|book)\b.*\b(schedule|times|slots|calendar)\b", low):
        out.append({"do": "plan_schedule"})
    if re.search(r"\b(run|start)\b.*\bupload", low):
        out.append({"do": "run_uploader"})
    if re.search(r"\b(sync|back ?up)\b.*\bdrive\b|\bdrive\b.*\bsync\b", low):
        out.append({"do": "sync_drive"})
    if re.search(r"\b(re-?learn|learn)\b.*\bstyle\b", low) and not links:
        out.append({"do": "relearn_style"})
    if not re.search(r"^\s*(how|where|what|which|is|are|can|does|do you)\b", low) or re.search(r"^\s*can you\b", low):
        out += sets
    if out:
        return out
    if re.search(r"^\s*(help|what can (you|i)|how (do|does) (this|it|you) work)\b|\bwhat can you do\b", low):
        return [{"do": "help"}]
    if re.search(r"\b(delete|remove)\b.*\bproject\b", low):
        return [{"do": "tell", "text": "A project can't be deleted yet. Its videos and its folder stay safe on your computer."}]
    if re.search(r"\brename\b.*\bproject\b", low):
        return [{"do": "tell", "text": "A project can't be renamed yet, because its folder would have to move. You can change its colour and description in its settings."}]
    if re.search(r"\b(delete|remove)\b.*\b(videos?|clips?)\b", low):
        return [{"do": "tell", "text": "Tick the videos you don't want and press Delete. Videos that are already on YouTube have to be removed there."}, {"do": "open", "page": "Videos"}]
    if re.search(r"\b(what|which|show|when|anything|list)\b.*\b(scheduled?|planned|going out|goes out|go out|upcoming|coming up|posting|posted next)\b", low) and not re.search(r"\b(where|change|set|edit)\b", low):
        return [{"do": "week", "days": 1 if re.search(r"\btoday\b", low) else 7}]
    if re.search(r"\b(why|error|problem|wrong|broken|not working|fail|failed|stuck|troubleshoot)\b", low):
        return [{"do": "problems"}]
    if re.search(r"\b(how|best|top|most)\b.*\b(doing|perform|views|video|channel|project)\b|\bviews\b.*\?", low) and not re.search(r"\bhow (do|can|to|long)\b", low):
        return [{"do": "results"}]
    knob = knobs.asked_for(text)
    if knob:
        return [{"do": "find", "what": knob}]
    if re.search(r"\b(status|progress|happening|going on|what'?s next|next|making|busy|today)\b", low):
        return [{"do": "status"}]
    if re.search(r"\bnew project\b", low):
        return [{"do": "open", "page": "New project"}]
    if re.search(r"\b(make|create|generate)\b.*\b(video|clip|short|script)", low):
        return [{"do": "open", "page": "Make"}]
    for keys, _, _, name in PAGES:
        if any(k in low for k in keys):
            return [{"do": "open", "page": name}]
    return []


def ai_intents(text: str, llm, cfg: dict, project: dict | None, projects: list[dict]) -> tuple[list[dict], str]:
    raw = llm(f"""You operate Chaantra, a desktop app that makes, schedules and uploads videos. Turn the user's request into the
app's operations. Use only these:
{OPS}
- {{"do":"none"}} when nothing fits.

Projects: {json.dumps([{"id": p["id"], "name": p["name"], "kind": p["kind"]} for p in projects])}
The user is {"inside project " + project["name"] if project else "on the home page"}.
Cover every part of the request. Answer with only JSON: {{"reply": "one short plain sentence, no claims that anything is already done", "ops": [..]}}

Request: {text}""", cfg, 900)
    m = re.search(r"\{.*\}", raw, re.S)
    got = json.loads(m.group(0)) if m else {}
    return [o for o in got.get("ops", []) if isinstance(o, dict) and o.get("do") and o["do"] != "none"], str(got.get("reply") or "")[:300]


def slots_for(n: int) -> dict:
    """n posting times a day, spread between 10:00 and 22:00, all week."""
    n = max(1, min(24, n))
    mins = [600 + round(k * 720 / max(n - 1, 1)) for k in range(n)] if n > 1 else [1080]
    return {"enabled": True, "slots": {d: [f"{min(x, 1439) // 60:02d}:{min(x, 1439) % 60 // 5 * 5:02d}" for x in mins] for d in DAYS}}


def and_(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


class Plan:
    """What to say, the steps to run, and things to press when the request needs one more word from you."""

    def __init__(self, d, project: dict | None, cfg: dict | None, text: str):
        from . import config
        self.d, self.cfg, self.text = d, cfg or config.load(), text
        self.all = d.q("SELECT * FROM projects ORDER BY id")
        named = mentioned(text, self.all)
        self.here = next((p for p in self.all if p["id"] == (named or project or {}).get("id")), None)
        self.say, self.steps, self.ideas, self.made = [], [], [], False

    def call(self, label, method, url, body=None, confirm=None, done=None):
        self.steps.append({"label": label, "call": {"method": method, "url": url, "body": body or {}}, "confirm": confirm, "done": done})

    def open(self, label, to):
        if not any(s.get("open") == to for s in self.steps):
            self.steps.append({"label": label, "open": to})

    def target(self, op: dict, kind: str = "") -> dict | None:
        """The project an operation is for. With one that fits, it is that one; with several, you choose."""
        p = mentioned(str(op.get("project") or ""), self.all) or self.here
        fits = [x for x in self.all if not kind or (x["kind"] or "clips") == kind]
        if p and kind and (p["kind"] or "clips") != kind:
            return None
        if p:
            return p
        if len(fits) == 1:
            return fits[0]
        if fits:
            if not any(x.startswith("Which project") for x in self.say):
                self.say.append("Which project is that for?")
            self.ideas += [f"{self.text.strip().rstrip('?.! ')} in {x['name']}" for x in fits[:8]]
        else:
            self.say.append("Create a project first, then I can do that.")
            self.open("New project", "/projects/new")
        return None

    def ids(self, status, extra=""):
        pid = self.here["id"] if self.here else None
        q = "SELECT id FROM clips WHERE status=?" + (" AND project_id=?" if pid else "") + extra
        return [r["id"] for r in self.d.q(q, (status, pid) if pid else (status,))]


def create(b: Plan, it: dict) -> None:
    name = re.sub(r'[<>:"/\\|?*]', "", str(it.get("name") or "")).strip()[:60]
    if not name:
        b.say.append("What should the project be called? For example: create a project called Speed Clips.")
        return
    if b.d.one("SELECT id FROM projects WHERE name=?", (name,)):
        b.say.append(f"You already have a project called {name}, so I left it alone.")
        return
    kind = it.get("type") if it.get("type") in ("clips", "short", "long") else "clips"
    body = {"name": name, "project_type": kind}
    n, cap, wants, clips = it.get("per_day"), it.get("captions"), [w for w in it.get("wants") or [] if isinstance(w, str)], kind == "clips"
    has = []
    if n:
        body["timetable"] = slots_for(int(n))
        has.append(f"{n} post{'s' if int(n) != 1 else ''} a day")
    if clips:
        body["edit"] = {"layout": "auto", "captions": cap is not False}
        has.append("word-by-word captions" if cap is not False else "no captions")
    elif it.get("drawn"):
        body["story"] = {"genre": "stickman"}
        has.append("drawn scenes with your stickman")
    b.call(f"Create “{name}”" + (f" with {and_(has)}" if has else ""), "POST", "/api/projects", body, done="project")
    b.made = True
    b.say.append("Nothing is made or posted until you say so." if not wants else "This is the part I can set up. The buttons under it take you to the parts only you can do.")
    if clips:
        b.say.append("Once you paste a stream link, it finds the interesting moments by itself.")
    if "samples" in wants:
        b.open("Add your reference videos", "/p/{project}/references")
    if "captions" in wants and clips:
        b.open("Set the captions", "/p/{project}/settings?at=Captions")
    if "channels" in wants:
        b.open("Connect your channels", "/channels")
    b.open("Paste a stream" if clips else "Bring your script", "/p/{project}/" + ("generate" if clips else "studio"))
    if re.search(r"\b(two|three|four|five|both|several|multiple|[2-9])\b[^.]{0,20}\bchannels\b", b.text.lower()):
        b.say.append("A project posts to one channel, so for more channels make one project for each.")
        b.ideas.append(f"Create a project called {name} 2" + (f", posting {n} a day" if n else ""))


def change(b: Plan, it: dict) -> None:
    key = str(it.get("what") or "")
    if key not in knobs.SETTABLE:
        return find(b, it)
    try:
        v = knobs.valid(key, it.get("value"))
    except (ValueError, TypeError) as e:
        b.say.append(str(e) if str(e).startswith("I can't") else f"I can't set that to “{it.get('value')}”.")
        return find(b, it)
    if key in knobs.APP:
        name, _, _, _ = knobs.APP[key]
        now = knobs.value_now(key, b.cfg, None)
        new = knobs.say_value(key, v, b.cfg)
        if now == new:
            b.say.append(f"{name} is already {new}.")
            return
        warn = {"youtube.made_for_kids": " Videos made for kids lose comments, recommendations and most ads. Use it only for videos that really are for children." if v is True else "", "edit.caption_font": " The font has to be on this computer, or as a .ttf file in assets/fonts."}.get(key, "")
        b.call(f"Set {name[0].lower() + name[1:]} to {new}", "PATCH", "/api/settings", {key: v}, confirm=f"Right now it is {now}. This counts for every project.{warn}", done="setting")
        return
    kind = "clips" if key in ("captions", "words_per_caption", "layout", "punch_zoom") else "story" if key == "effects" else ""
    are = "are" if key in knobs.MANY else "is"
    p = b.target(it, kind)
    if not p:
        if b.here and kind and (b.here["kind"] or "clips") != kind:
            b.say.append("Videos made from a script always have captions for now; that can't be turned off." if key == "captions" else "Clips keep the sound of the stream; no effects are added to them." if key == "effects" else
                         "That is for projects that cut clips from streams. This one makes videos from a script.")
        return
    if key == "timetable":
        tt = json.loads(p.get("timetable_json") or "null") or {"enabled": False, "slots": {x: [] for x in DAYS}}
        if v and not any(tt.get("slots", {}).values()):
            b.say.append(f"{p['name']} has no weekly times yet. Say how many videos to post a day, or set the times yourself.")
            b.open("Set the times", f"/p/{p['id']}/schedule")
            return
        if bool(tt.get("enabled")) == v:
            b.say.append(f"{p['name']} already {'uses your own weekly times' if v else 'posts at the best times it has learned'}.")
            return
        b.call(("Use your own weekly times" if v else "Let Chaantra learn the best times") + f" in {p['name']}", "PATCH", f"/api/projects/{p['id']}", {"timetable": {**tt, "enabled": v}}, done="setting",
               confirm="Videos that already have a time keep it. New ones follow this.")
        return
    name = knobs.PROJECT[key][0]
    story = json.loads(p.get("story_json") or "{}")
    if key == "effects" and story.get("genre") != "stickman":
        b.say.append(f"Only drawn videos have sound effects, and {p['name']} uses real footage.")
        return
    now, new = knobs.value_now(key, b.cfg, p), knobs.say_value(key, v, b.cfg)
    if now == new:
        b.say.append(f"{name} {are} already {new} in {p['name']}.")
        return
    if key == "upload_mode":
        body = {"upload_mode": v}
    elif key == "effects":
        body = {"story": {**story, key: v}}
    else:
        body = {"edit": {**json.loads(p.get("edit_json") or "{}"), key: v}}
    label = f"Turn {name.lower()} {new} in {p['name']}" if new in ("on", "off") else f"Set {name.lower()} to {new} in {p['name']}"
    b.call(label, "PATCH", f"/api/projects/{p['id']}", body, done="setting", confirm=f"Right now {'they' if are == 'are' else 'it'} {are} {now}. " +
           {"upload_mode": "Videos already on YouTube keep their time.", "effects": "A finished video changes when it is put together again."}.get(key, "Clips that are already made stay as they are."))


def find(b: Plan, it: dict) -> None:
    """Where a setting is and what it is set to, with a button that goes right to it."""
    key = str(it.get("what") or "")
    if key in knobs.APP:
        name, page, section, _ = knobs.APP[key]
        now = knobs.value_now(key, b.cfg, None)
        where = "Integrations" if page == "/integrations" else "Settings"
        b.say.append((f"“{name}” is set to {now}. It's" if now else f"{name} is") + f" in {where}" + (f", under {section}." if section else "."))
        b.open(f"Go to {name[0].lower() + name[1:] if name not in ('AI', 'Pexels', 'Google Drive', 'My Voiceover Tool') else name}", f"{page}?at={name}")
        if key == "learner.timezone" and not re.search(r"^\s*(what|which|is)\b", b.text.lower()):
            b.say.append("You can also just tell me, like “set the time zone to Dubai”.")
        return
    if key not in knobs.PROJECT:
        return
    name, page, section, _, kind = knobs.PROJECT[key]
    if b.here and kind and (b.here["kind"] or "clips") != kind:
        b.say.append(f"{name} is a setting of projects that {'cut clips from streams' if kind == 'clips' else 'make videos from a script'}." + (" Videos made from a script always have captions." if key == "captions" else ""))
        others = [p for p in b.all if (p["kind"] or "clips") == kind]
        for p in others[:3]:
            b.open(f"See it in {p['name']}", f"/p/{p['id']}/settings?at={name}")
        return
    if not b.here and not mentioned(str(it.get("project") or ""), b.all):
        fits = [p for p in b.all if not kind or (p["kind"] or "clips") == kind]
        if len(fits) > 1:
            b.say.append(f"Each project has its own. {name} {'are' if key in knobs.MANY else 'is'} in the project's settings, under {section}.")
            for p in fits[:5]:
                b.open(p["name"], f"/p/{p['id']}/settings?at={name}")
            return
    p = b.target(it, kind)
    if p:
        now = knobs.value_now(key, b.cfg, p)
        verb = "are" if key in knobs.MANY else "is"
        b.say.append((f"{name} {verb} {now}" if now in ("on", "off") else f"“{name}” is set to {now}") + f" in {p['name']}. It's in the project's settings, under {section}." if now else f"{name} {verb} in {p['name']}'s settings, under {section}.")
        b.open(f"Go to {name[0].lower() + name[1:]}", f"/p/{p['id']}/settings?at={name}")


def build(intents: list[dict], d, project: dict | None, cfg: dict | None = None, text: str = "") -> tuple[list[str], list[dict], list[str]]:
    """Operations -> what to say, the exact app calls to run, and things to press when you have to choose."""
    b = Plan(d, project, cfg, text)
    for it in intents[:8]:
        do = it.get("do")
        pid = b.here["id"] if b.here else None
        if do == "create_project":
            create(b, it)
        elif do == "set":
            change(b, it)
        elif do == "find":
            find(b, it)
        elif do == "tell":
            b.say.append(str(it.get("text") or ""))
        elif do == "help":
            b.say.append("Tell me what you want in your own words. I can create projects, find clips in a stream you link, learn a style from videos you like, approve what's ready, set how many videos to post a day, change settings such as captions or the time zone, and tell you what is scheduled, what failed and how your videos do.")
            b.ideas += ["What is scheduled this week?", "Why did videos fail?", "How are my videos doing?"]
        elif do in ("add_sources", "add_style", "set_per_day", "relearn_style"):
            links = [u for u in it.get("links") or [] if re.match(r"https?://", str(u))][:20]
            if do in ("add_sources", "add_style") and not links:
                continue
            p = {"id": "{project}", "name": "the new project"} if b.made else b.target(it, "clips" if do == "add_sources" else "")
            if not p:
                if do == "add_sources" and b.here:
                    b.say.append("Clips are cut in clipping projects. This one makes videos from a script.")
                continue
            ref, more = p["id"], "s" if len(links) > 1 else ""
            if do == "add_sources":
                b.call(f"Find clips in {len(links)} link{more}", "POST", f"/api/projects/{ref}/jobs", {"urls": "\n".join(links[:10])}, done="jobs", confirm="Only use streams whose owner gave you permission to clip them.")
            elif do == "add_style":
                b.call(f"Learn the style of {len(links)} video{more}", "POST", f"/api/projects/{ref}/samples", {"links": "\n".join(links)}, done="samples")
            elif do == "set_per_day":
                n = max(1, min(24, int(it.get("per_day") or 1)))
                tt = slots_for(n)
                b.call(f"Post {n} a day in {p['name']}", "PATCH", f"/api/projects/{ref}", {"timetable": tt}, done="timetable",
                       confirm=f"This replaces the project's weekly times with {', '.join(tt['slots']['mon'])} every day.")
            elif b.made or not b.d.one("SELECT id FROM samples WHERE project_id=? AND status='ready' LIMIT 1", (ref,)):
                b.say.append(f"{'It' if b.made else p['name']} has no sample videos yet. Send me links to videos whose style you like, or add files on its Style page.")
                b.open("Add sample videos", f"/p/{ref}/references")
            else:
                known = b.d.one("SELECT style_json IS NOT NULL k FROM projects WHERE id=?", (ref,))["k"]
                b.call(f"Learn {p['name']}'s style{' again' if known else ''}", "POST", f"/api/projects/{ref}/relearn", done="started")
        elif do == "approve_ready":
            v = b.ids("verified")
            if v:
                b.call(f"Approve {len(v)} video{'s' if len(v) > 1 else ''}", "POST", "/api/videos/bulk", {"action": "approve", "ids": v}, done="bulk",
                       confirm="Approved videos are scheduled and will be uploaded to YouTube at their times.")
            else:
                b.say.append("Nothing is waiting for review right now.")
        elif do == "remake_failed":
            v = b.ids("failed", " AND script_json IS NOT NULL")
            other = len(b.ids("failed")) - len(v)
            if v:
                b.call(f"Make {len(v)} failed video{'s' if len(v) > 1 else ''} again", "POST", "/api/videos/bulk", {"action": "remake", "ids": v}, done="bulk",
                       confirm="This makes them again from their scripts and replaces the failed versions.")
            if other:
                b.say.append(f"{other} failed clip{'s need' if other > 1 else ' needs'} a new cut in the editor.")
                b.open("See the failed clips", (f"/p/{pid}" if pid else "") + "/videos?group=failed")
            if not v and not other:
                b.say.append("No videos have failed.")
        elif do == "plan_schedule":
            b.call("Give approved videos their posting times", "POST", "/api/schedule/plan", done="planned", confirm="Approved videos get a time and will be uploaded then.")
        elif do == "run_uploader":
            b.call("Run the uploader once", "POST", "/api/schedule/run", done="started", confirm="Any video that is due will be uploaded to YouTube now.")
        elif do == "sync_drive":
            b.call("Copy new videos to Google Drive", "POST", "/api/drive/sync", done="started")
        elif do == "week":
            b.say.append(week_text(d, pid, b.cfg, 1 if it.get("days") == 1 else 7))
            waiting = len(b.ids("approved"))
            if waiting:
                b.say.append(f"{waiting} approved video{'s have' if waiting > 1 else ' has'} no time yet.")
            b.open("Open the calendar", f"/p/{pid}/calendar" if pid else "/calendar")
        elif do == "status":
            b.say.append(status_text(d, pid))
            b.open("Open the calendar", f"/p/{pid}/calendar" if pid else "/calendar")
        elif do == "problems":
            t, to = problems_text(d, pid)
            b.say.append(t)
            b.steps += to
        elif do == "results":
            b.say.append(results_text(d, pid))
            b.open("Open analytics", f"/p/{pid}/analytics" if pid else "/analytics")
        elif do == "open":
            page = str(it.get("page") or "")
            if page == "New project":
                b.open("Open New project", "/projects/new")
            elif page == "Make":
                p = b.target(it)
                if p:
                    b.open(f"Go to {p['name']}", f"/p/{p['id']}/{'studio' if p['kind'] == 'story' else 'generate'}")
            for _, inside, outside, name in PAGES:
                if name == page:
                    if inside and pid:
                        b.open(f"Open {name}", f"/p/{pid}/{inside}")
                    elif outside and (not inside or name not in ("Style",) or len(b.all) != 1):
                        b.open(f"Open {name}", outside)
                    elif b.all:
                        b.say.append(f"{name} is a part of each project.")
                        for p in b.all[:5]:
                            b.open(p["name"], f"/p/{p['id']}/{inside}")
                    else:
                        b.say.append(f"{name} belongs to a project. Create one first.")
                        b.open("New project", "/projects/new")
    return b.say, b.steps, list(dict.fromkeys(b.ideas))


def _where(pid):
    return (" AND project_id=?", (pid,)) if pid else ("", ())


def status_text(d, pid) -> str:
    w, a = _where(pid)
    n = {r["status"]: r["n"] for r in d.q(f"SELECT status, COUNT(*) n FROM clips WHERE 1=1{w} GROUP BY status", a)}
    out = []
    for r in d.q(f"SELECT title, progress, progress_note FROM clips WHERE status='producing'{w} LIMIT 3", a):
        out.append(f"Making “{clean(r['title'])}”: {round((r['progress'] or 0) * 100)}%, {(r['progress_note'] or 'working').lower()}.")
    jobs = d.one(f"SELECT COUNT(*) n FROM jobs WHERE status NOT IN ('done','failed','error','cancelled'){w}", a)["n"]
    if jobs:
        out.append(f"{jobs} source video{'s are' if jobs > 1 else ' is'} being searched for clips.")
    if n.get("verified"):
        out.append(f"{n['verified']} ready for your review.")
    if n.get("scheduled") or n.get("uploaded"):
        nx = d.one(f"SELECT title, publish_at FROM clips WHERE status IN ('scheduled','uploaded') AND publish_at>?{w} ORDER BY publish_at LIMIT 1", (time.time(), *a))
        out.append(f"{n.get('scheduled', 0) + n.get('uploaded', 0)} scheduled" + (f"; next is “{clean(nx['title'])}”." if nx else "."))
    return " ".join(out) or "Nothing is being made, waiting or scheduled right now."


def problems_text(d, pid) -> tuple[str, list[dict]]:
    w, a = _where(pid)
    out, steps = [], []
    base = f"/p/{pid}" if pid else ""
    for c in d.q(f"SELECT title, note, verify_json FROM clips WHERE status='failed'{w} ORDER BY id DESC LIMIT 3", a):
        bad = [x for x in (json.loads(c["verify_json"]).get("checks", []) if c["verify_json"] else []) if not x["ok"] and x["hard"]]
        why = "; ".join(f"{x['name']}: {x['detail']}" for x in bad[:2]) or c["note"] or "no reason was saved"
        out.append(f"“{clean(c['title'])}” failed: {why[:160].rstrip('. ')}.")
        steps = [{"label": "See failed videos", "open": f"{base}/videos?group=failed"}]
    stuck = d.one(f"SELECT COUNT(*) n FROM clips WHERE status='stuck_private'{w}", a)["n"]
    if stuck:
        out.append(f"{stuck} uploaded but stayed private on YouTube.")
        steps.append({"label": "Open Uploads", "open": "/uploads"})
    for e in d.q("SELECT bot, message FROM events WHERE level='error' AND at>? ORDER BY id DESC LIMIT 2", (time.time() - 3 * 86400,)):
        out.append(f"{e['bot']} reported: {e['message'][:160]}")
    if out:
        steps.append({"label": "Open the activity log", "open": "/activity"})
    return " ".join(out) or "I looked at failed videos, stuck uploads and the last three days of errors, and found none.", steps


def results_text(d, pid) -> str:
    w, a = _where(pid)
    v = d.q(f"SELECT title, (SELECT MAX(views) FROM stats s WHERE s.clip_id=clips.id) views FROM clips WHERE video_id IS NOT NULL{w}", a)
    v = sorted((x for x in v if x["views"]), key=lambda x: -x["views"])
    if not v:
        return "There are no view counts yet. They appear after videos have been public for a while."
    tot = sum(x["views"] for x in v)
    mid = v[len(v) // 2]["views"]
    return f"{tot:,} views across {len(v)} video{'s' * (len(v) != 1)}; a typical one gets {mid:,}. Your best is “{clean(v[0]['title'])}” with {v[0]['views']:,}."


def week_text(d, pid, cfg: dict, days: int = 7) -> str:
    """What really goes out, day by day."""
    w, a = _where(pid)
    zone = ZoneInfo(cfg["learner"]["timezone"])
    now = datetime.now(zone)
    end = (now + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = d.q(f"SELECT title, publish_at, channel_key FROM clips WHERE status IN ('scheduled','uploaded') AND publish_at>? AND publish_at<?{w} ORDER BY publish_at", (time.time(), end.timestamp(), *a))
    span = "today" if days == 1 else "in the next seven days"
    if not rows:
        nx = d.one(f"SELECT title, publish_at FROM clips WHERE status IN ('scheduled','uploaded') AND publish_at>?{w} ORDER BY publish_at LIMIT 1", (time.time(), *a))
        return f"Nothing goes out {span}." + (f" The next one is “{clean(nx['title'])}”, {when(nx['publish_at'], zone, now)}." if nx else "")
    by: dict[str, int] = {}
    for r in rows:
        t = datetime.fromtimestamp(r["publish_at"], zone)
        k = (t.date() - now.date()).days
        by["today" if k == 0 else "tomorrow" if k == 1 else f"on {t:%A}"] = by.get("today" if k == 0 else "tomorrow" if k == 1 else f"on {t:%A}", 0) + 1
    n, first = len(rows), rows[0]
    return (f"{n} video{'s go' if n > 1 else ' goes'} out {span}" + (f": {and_([f'{c} {day}' for day, c in by.items()])}" if len(by) > 1 else "") +
            f". Next is “{clean(first['title'])}”, {when(first['publish_at'], zone, now)}{' on ' + first['channel_key'] if first['channel_key'] else ''}.")


def when(ts: float, zone: ZoneInfo, now: datetime) -> str:
    t = datetime.fromtimestamp(ts, zone)
    k = (t.date() - now.date()).days
    return f"{'today' if k == 0 else 'tomorrow' if k == 1 else t.strftime('%A') if k < 7 else t.strftime('%d %B').lstrip('0')} at {t:%H:%M}"


def clean(title: str | None) -> str:
    return " ".join(w for w in (title or "Untitled").split() if not w.startswith("#"))[:60]


def ask(text: str, d, cfg: dict, project: dict | None, projects: list[dict], llm=None) -> dict:
    text = text.strip()[:2000]
    intents, reply, note = [], "", None
    if llm is not None:
        try:
            intents, reply = ai_intents(text, llm, cfg, project, projects)
        except Exception as e:  # noqa: BLE001
            note = f"The AI writer didn't answer ({str(e)[:100]}), so I used the built-in commands."
    if not intents and not reply:
        intents = rules(text)
    say, steps, ideas = build(intents, d, project, cfg, text)
    if not say and not steps:
        hit = d.one("SELECT id, title, project_id FROM clips WHERE title LIKE ? ORDER BY id DESC LIMIT 1", (f"%{text[:60]}%",)) if len(text) > 3 else None
        named = mentioned(text, projects)
        if hit:
            steps.append({"label": f"Open “{hit['title'][:50]}”", "open": f"/p/{hit['project_id']}/editor/{hit['id']}"})
        elif named:
            steps.append({"label": f"Open {named['name']}", "open": f"/p/{named['id']}"})
        else:
            say.append(reply or "I didn't understand that one. I can create a project, find clips in a link, change a setting, set how many videos to post a day, "
                                "approve what's ready, tell you what is scheduled, find problems, or open any page.")
            ideas = ["What can you do?", "What is scheduled this week?"]
    elif reply and not say:
        say.append(reply)
    return {"reply": " ".join(say), "steps": steps, "ideas": ideas, "note": note, "ai": llm is not None}
