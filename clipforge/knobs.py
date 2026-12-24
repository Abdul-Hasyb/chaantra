"""Every setting a person can ask about: what it is called on the page, the words people use for it, where it is,
what it is set to now, and how to change it. The command box and the chat both use this, so "turn off captions"
and "where do I change the caption font" have a real answer."""
from __future__ import annotations

import json
import re
from zoneinfo import available_timezones

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
NUM = r"(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)"
LAYOUTS = {"auto": "auto, as learned from your samples", "blur_fill": "a blurred background", "face_crop": "following the face", "split": "the facecam on top", "center_crop": "a centre crop"}
EFFECTS = {"on": "on", "soft": "extra quiet", "scenes": "silent on the big words", "off": "off"}  # of drawn videos
MANY = ("captions", "effects")  # settings that "are", not "is"
CATEGORIES = {"20": "Gaming", "24": "Entertainment", "27": "Education", "22": "People and blogs", "23": "Comedy"}
PLACES = {"pakistan": "Asia/Karachi", "islamabad": "Asia/Karachi", "lahore": "Asia/Karachi", "india": "Asia/Kolkata", "delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata", "uae": "Asia/Dubai", "emirates": "Asia/Dubai",
          "saudi": "Asia/Riyadh", "saudi arabia": "Asia/Riyadh", "makkah": "Asia/Riyadh", "madinah": "Asia/Riyadh", "bangladesh": "Asia/Dhaka", "turkey": "Europe/Istanbul", "uk": "Europe/London", "england": "Europe/London",
          "germany": "Europe/Berlin", "france": "Europe/Paris", "canada": "America/Toronto", "usa": "America/New_York", "est": "America/New_York", "eastern": "America/New_York", "pst": "America/Los_Angeles", "pacific": "America/Los_Angeles",
          "california": "America/Los_Angeles", "texas": "America/Chicago", "gmt": "Europe/London", "utc": "UTC", "australia": "Australia/Sydney"}

# key: (name on the page, page, section on that page, words that mean it). {p} is the project's address.
APP = {
    "learner.timezone": ("Time zone", "/settings", "Time and posting", r"time ?-?zone"),
    "learner.max_per_day": ("Most posts a day on one channel", "/settings", "Time and posting", r"(most|max(imum)?|limit( of)?) (posts|videos|shorts)|posts? limit"),
    "learner.min_gap_hours": ("Hours between two posts", "/settings", "Time and posting", r"(hours?|time|gap|space) between"),
    "youtube.uploads_per_day": ("Uploads a day, all channels", "/settings", "Time and posting", r"upload (limit|cap)|uploads? (a|per) day"),
    "schedule.upload_ahead_hours": ("Hours to upload ahead", "/settings", "Time and posting", r"(hours?|how) (early|ahead)|upload ahead"),
    "youtube.category_id": ("Category", "/settings", "On YouTube", r"\bcategory\b"),
    "youtube.made_for_kids": ("Made for kids", "/settings", "On YouTube", r"for kids|kids setting"),
    "edit.caption_font": ("Caption font", "/settings", "How videos look", r"(captions?|subtitles?) font|\bfont\b"),
    "edit.crf": ("Picture quality", "/settings", "How videos look", r"(picture|video|render|export) quality|file size|\bcrf\b"),
    "precision": ("Precision", "/settings", "Working on your videos", r"\bprecision\b|\baccura"),
    "cookies.from_browser": ("Browser for YouTube downloads", "/settings", "Working on your videos", r"cookies|browser for|not a (ro)?bot"),
    "paths.projects": ("Projects folder", "/settings", "Working on your videos", r"projects? folder|where.*(saved|stored|kept)"),
    "ai": ("AI", "/integrations", "", r"\b(api key|claude|ollama|anthropic|ai (writer|key|setup))\b|connect (an |the )?ai\b"),
    "pexels": ("Pexels", "/integrations", "", r"\bpexels\b|stock footage"),
    "drive": ("Google Drive", "/integrations", "", r"\b(google )?drive\b"),
    "voicetool": ("My Voiceover Tool", "/integrations", "", r"voiceover tool"),
}
PROJECT = {
    "captions": ("Captions", "{p}/settings", "How clips look", r"\b(captions?|subtitles?)\b", "clips"),
    "words_per_caption": ("Words in one caption", "{p}/settings", "How clips look", r"words? (in|per|a) (one |each )?caption", "clips"),
    "layout": ("Layout", "{p}/settings", "How clips look", r"\blayout\b|blurred background|facecam on top|cent(re|er) crop", "clips"),
    "punch_zoom": ("Punch zoom on the best moment", "{p}/settings", "How clips look", r"punch ?zoom|\bzoom", "clips"),
    "facecam_rect": ("Facecam box", "{p}/settings", "How clips look", r"facecam", "clips"),
    "title_template": ("Title", "{p}/settings", "Titles and descriptions", r"title (template|format)|clip titles?", "clips"),
    "description_template": ("Description of each clip", "{p}/settings", "Titles and descriptions", r"description (template|format)|clip descriptions?", "clips"),
    "permission_note": ("Permission note", "{p}/settings", "Channel", r"permission", "clips"),
    "channel_key": ("Posts to", "{p}/settings", "Channel", r"(change|which|what|switch|move).*\bchannel\b|posts? to", ""),
    "upload_mode": ("When videos go up", "{p}/settings", "Channel", r"when.*(go|goes) up|upload mode|public right away", ""),
    "color": ("Colour", "{p}/settings", "Project", r"\bcolou?r\b", ""),
    "voice": ("Voice", "{p}/settings", "How videos are made", r"\bvoice\b|\bnarrat", "story"),
    "minutes": ("Length to aim for", "{p}/settings", "How videos are made", r"video length|how long.*videos?|length (of|to)", "story"),
    "style_notes": ("Style notes", "{p}/settings", "How videos are made", r"style notes?|\btone\b", "story"),
    "effects": ("Sound effects", "{p}/settings", "How videos are made", r"sound ?effects?|\bsfx\b|\bsounds\b|\bsound (on|for|with|of) (the|all|every|big|main)", "story"),
    "genre": ("Kind of video", "{p}/settings", "How videos are made", r"kind of video|real footage|(drawn|stickman) (style|videos?)", "story"),
}


def number(s: str) -> float:
    return float(WORDS.get(s, s) if not re.fullmatch(r"[\d.]+", s) else s)


def zone_named(text: str) -> str | None:
    """"dubai", "New York", "Pakistan" or "Asia/Karachi" -> the zone."""
    t = " " + re.sub(r"[^a-z/_ ]", " ", text.lower()) + " "
    zones = available_timezones()
    for z in zones:
        if "/" in z and f" {z.lower()} " in t:
            return z
    for name in sorted(PLACES, key=len, reverse=True):
        if f" {name} " in t:
            return PLACES[name]
    cities = {z.rsplit("/", 1)[1].replace("_", " ").lower(): z for z in sorted(zones, reverse=True) if z.count("/") >= 1 and not z.startswith(("Etc/", "SystemV/", "US/", "posix/", "right/"))}
    for city in sorted(cities, key=len, reverse=True):
        if len(city) > 3 and f" {city} " in t:
            return cities[city]
    return None


def effects_wish(low: str) -> str | None:
    """How they want the sound effects of drawn videos: on, soft, scenes (none on the big words) or off."""
    fx = r"(?:sound ?effects?|sfx|effects? sounds?|sounds)"
    if not re.search(rf"\b{fx}\b|\bsound\b.{{0,24}}\bwords?\b|\bwords?\b.{{0,24}}\bsound\b", low) or re.search(r"\bsounds (like|good|great|fine|nice|ok(ay)?)\b", low):
        return None
    no = r"(?:no|without|remove|stop|mute|disable|cut|delete|(?:turn|switch) off|don'?t (?:want|use|add|put|play))"
    if re.search(r"\bwords?\b", low) and re.search(rf"\b{no}\b|\b(off|silent)\b", low):
        return "scenes"
    if re.search(rf"\b{no} (?:\w+ ){{0,3}}?{fx}\b|\b{fx} (?:\w+ )?off\b", low):
        return "off"
    if re.search(r"\b(quiet(er)?|soft(er)?|low(er)?|less loud|too loud|turn (\w+ ){0,4}down|calmer|gentler)\b", low):
        return "soft"
    if re.search(rf"\b(turn|switch|put) (\w+ ){{0,4}}?(on|back|up)\b|\b{fx} (?:\w+ )?on\b|\b(loud(er)?|normal|enable|add|bring back)\b", low):
        return "on"
    return None


def changes(text: str) -> list[dict]:
    """Settings the words really set to something. Nothing is guessed: no value, no change."""
    low = " " + re.sub(r"\s+", " ", text.lower()) + " "
    out = []

    def put(what, value):
        if not any(o["what"] == what for o in out):
            out.append({"do": "set", "what": what, "value": value})
    cap = r"(?:the |my |all |word-by-word |word by word )*(?:captions?|subtitles?)"
    if re.search(rf"\b(turn|switch) off {cap}|\b(turn|switch) {cap} off\b|\b(no|without|remove|hide|disable|stop|don'?t (?:want|use|add|show)) {cap}", low):
        put("captions", False)
    elif re.search(rf"\b(turn|switch) on {cap}|\b(turn|switch) {cap} on\b|\b(add|show|enable|use|with) {cap}", low):
        put("captions", True)
    m = re.search(rf"\b{NUM} words? (?:in|per|a|for|at|on)\b(?: (?:one|each|every|a))? ?(?:caption|subtitle|time)", low)
    if m:
        put("words_per_caption", int(max(1, min(5, number(m.group(1))))))
    if re.search(r"\btime ?-?zone\b", low):
        z = zone_named(re.sub(r"time ?-?zone", " ", low))
        if z:
            put("learner.timezone", z)
    m = re.search(rf"\b{NUM} hours? (?:between|apart|gap)\b|\b(?:gap|space|wait) (?:of )?(?:at least )?{NUM} hours?\b", low)
    if m:
        put("learner.min_gap_hours", max(.5, min(48.0, number(m.group(1) or m.group(2)))))
    m = re.search(rf"\b(?:at most|max(?:imum)?(?: of)?|no more than|never more than|up to|not more than) {NUM}(?: \w+){{0,2}}? (?:a|per|each|every) day\b", low)
    if m:
        put("learner.max_per_day", int(max(1, min(10, number(m.group(1))))))
    m = re.search(rf"\bupload {NUM} hours? (?:ahead|early|before)\b", low)
    if m:
        put("schedule.upload_ahead_hours", int(max(1, min(168, number(m.group(1))))))
    if re.search(r"\bprecision\b", low) and re.search(r"\b(balanced|max|maximum|fast(er)?)\b", low):
        put("precision", "max" if re.search(r"\bmax", low) else "balanced")
    if re.search(r"\b(blur|blurred|blurry) (background|sides?|bars?)\b", low):
        put("layout", "blur_fill")
    elif re.search(r"\b(follow|track)\w* (?:\w+ ){0,2}face\b", low):
        put("layout", "face_crop")
    elif re.search(r"\bfacecam (?:on|at) (?:the )?top\b|\bsplit (?:layout|screen)\b", low):
        put("layout", "split")
    elif re.search(r"\bcent(re|er) crop\b", low):
        put("layout", "center_crop")
    m = re.search(r"\b(turn|switch|use|no|without|stop|remove|add)\b[^.]{0,20}\bzooms?\b|\bzooms? (on|off)\b", low)
    if m:
        put("punch_zoom", "off" if re.search(r"\b(off|no|without|stop|remove)\b", m.group(0)) else "on")
    m = re.search(r"\bcategory\b", low)
    if m:
        for k, name in CATEGORIES.items():
            if re.search(rf"\b{name.split()[0].lower()}", low):
                put("youtube.category_id", k)
    m = re.search(r"\bfont (?:to|called|named|=) [\"“']?([\w][\w .-]{1,38}?)[\"”']?(?: please)?[ .!]*$", low)
    if m:
        raw = re.search(re.escape(m.group(1)), text, re.I)
        put("edit.caption_font", (raw.group(0) if raw else m.group(1)).strip())
    e = effects_wish(low)
    if e:
        put("effects", e)
    if re.search(r"\b(upload|post|publish|go(es)? (up|public|live))\w*\b[^.]{0,30}\b(right at|exactly at|at) (the|its|their) (post(ing)?|exact|scheduled|set) time\b|\bpublic right away\b", low):
        put("upload_mode", "live")
    elif re.search(r"\bupload (them |videos )?(early|ahead)\b", low):
        put("upload_mode", "ahead")
    if re.search(r"\b(learn|find|pick|choose)\b[^.]{0,20}\bbest (posting )?times?\b", low):
        put("timetable", False)
    elif re.search(r"\buse my (own |weekly )*(times?|timetable|schedule)\b", low):
        put("timetable", True)
    if re.search(r"\b(mark|set|turn|make)\b[^.]{0,40}\bkids\b", low):
        put("youtube.made_for_kids", not re.search(r"\bnot\b|\boff\b|n'?t\b", low))
    return out


def asked_for(text: str) -> str | None:
    """The setting this is about, when no new value was given."""
    low = text.lower()
    best = None
    for table in (APP, PROJECT):
        for key, row in table.items():
            m = re.search(row[3], low)
            if m and (best is None or len(m.group(0)) > best[1]):
                best = (key, len(m.group(0)))
    return best[0] if best else None


def value_now(key: str, cfg: dict, p: dict | None) -> str:
    """What it is set to, as a person would say it."""
    if key in APP:
        sec, _, k = key.partition(".")
        v = cfg.get(sec) if not k else (cfg.get(sec) or {}).get(k)
        if key in ("ai", "pexels", "drive", "voicetool"):
            return ""
        if key == "youtube.category_id":
            return CATEGORIES.get(str(v), str(v))
        if key == "youtube.made_for_kids":
            return "on" if v else "off"
        if key == "edit.crf":
            return {16: "sharpest", 18: "very sharp", 20: "sharp", 23: "smaller files"}.get(v, str(v))
        return {"max": "max", "balanced": "balanced"}.get(str(v), str(v)) if v not in (None, "") else "not set"
    if not p:
        return ""
    edit, story = json.loads(p.get("edit_json") or "{}"), json.loads(p.get("story_json") or "{}")
    if key == "captions":
        return "off" if edit.get("captions") is False else "on"
    if key == "words_per_caption":
        return str(edit.get(key) or (cfg.get("edit") or {}).get(key) or 3)
    if key == "layout":
        return LAYOUTS.get(str(edit.get("layout") or "auto"), str(edit.get("layout")))
    if key == "punch_zoom":
        return {"on": "on", "off": "off"}.get(str(edit.get(key)), "auto, as learned from your samples")
    if key == "facecam_rect":
        return "set by you" if edit.get(key) else "found by itself"
    if key == "channel_key":
        return p.get("channel_key") or "no channel yet"
    if key == "upload_mode":
        return "at the posting time" if p.get("upload_mode") == "live" else "early, public at the time"
    if key == "minutes":
        return f"about {story.get('minutes') or 8} minutes"
    if key == "effects":
        return EFFECTS.get(story.get(key) or "on", "on")
    if key == "genre":
        return "drawn, with your stickman" if story.get("genre") == "stickman" else str(story.get("genre") or "story")
    if key in ("title_template", "description_template", "permission_note"):
        return f"“{str(p.get(key))[:80]}”" if p.get(key) else "empty"
    return ""


def say_value(key: str, v, cfg: dict) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if key in ("layout", "effects"):
        return (LAYOUTS if key == "layout" else EFFECTS)[v]
    if key == "youtube.category_id":
        return CATEGORIES[v]
    if key == "upload_mode":
        return "at the posting time" if v == "live" else "early, public at the time"
    return f"{v:g}" if isinstance(v, float) else str(v)


def valid(key: str, v):
    """The value in the shape the app stores, or an error in plain words. An AI can suggest anything, so this decides."""
    if key == "captions" or key == "youtube.made_for_kids" or key == "timetable":
        return v if isinstance(v, bool) else str(v).lower() in ("true", "on", "yes", "1")
    if key == "words_per_caption":
        return int(max(1, min(5, float(v))))
    if key == "layout" and v in LAYOUTS or key == "youtube.category_id" and str(v) in CATEGORIES or key == "upload_mode" and v in ("live", "ahead") or key == "precision" and v in ("max", "balanced"):
        return str(v)
    if key == "effects":
        v = {"true": "on", "false": "off"}.get(str(v).lower(), str(v))
        if v in EFFECTS:
            return v
    if key == "punch_zoom" and str(v) in ("on", "off", "auto"):
        return str(v)
    if key == "learner.timezone":
        z = v if v in available_timezones() else zone_named(str(v))
        if z:
            return z
    if key == "learner.max_per_day":
        return int(max(1, min(10, float(v))))
    if key == "learner.min_gap_hours":
        return max(.5, min(48.0, float(v)))
    if key == "schedule.upload_ahead_hours":
        return int(max(1, min(168, float(v))))
    if key == "youtube.uploads_per_day":
        return int(max(1, min(100, float(v))))
    if key == "edit.caption_font" and str(v).strip():
        return str(v).strip()[:60]
    raise ValueError(f"I can't set that to “{v}”.")


SETTABLE = ["captions", "words_per_caption", "layout", "punch_zoom", "effects", "upload_mode", "timetable", "learner.timezone", "learner.max_per_day", "learner.min_gap_hours", "schedule.upload_ahead_hours", "youtube.uploads_per_day",
            "youtube.category_id", "youtube.made_for_kids", "precision", "edit.caption_font"]
