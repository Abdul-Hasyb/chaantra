"""Bot 7 - Learner. Learns, separately for every channel, WHEN to post and WHAT works.

Nobody outside YouTube knows the real algorithm, so this learns from results instead:
each posted video is scored by its views (and a bit of likes) around 24h after going
public, compared with that channel's usual. Then a Thompson-sampling bandit picks
posting slots: mostly the slots that have worked, sometimes a less-tried slot so it
keeps discovering. Same idea for moment types (loud / chat / visual...) and lengths;
the moment-type results feed back into the Moment Hunter's ranking.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

NAME = "Learner"


def length_bucket(seconds: float) -> str:
    return "short (<20s)" if seconds < 20 else "medium (20-40s)" if seconds < 40 else "long (40s+)"


def arm_of(dt_local: datetime, block_hours: int) -> str:
    day = "weekend" if dt_local.weekday() >= 5 else "weekday"
    b = dt_local.hour // block_hours * block_hours
    return f"{day} {b:02d}-{b + block_hours:02d}h"


def all_arms(block_hours: int) -> list[str]:
    return [f"{d} {b:02d}-{b + block_hours:02d}h" for d in ("weekday", "weekend")
            for b in range(0, 24, block_hours)]


def prior_mean(arm: str, lcfg: dict) -> float:
    a, b = arm.split()[1].rstrip("h").split("-")
    hours = range(int(a), int(b))
    return lcfg["prior_peak_bonus"] if any(h in lcfg["prior_peak_hours"] for h in hours) else 0.0


# --------------------------------------------------------------------- rewards
def _project_to(views: float, hours: float, target: float) -> float:
    """Rough projection of views at `hours` to views at `target` hours.
    Shorts get most views early, so growth is treated as logarithmic after a day."""
    hours = max(hours, 0.1)
    if hours <= target:
        return views * (target / hours) ** 0.5
    return views * math.log1p(target / 6) / math.log1p(hours / 6)


def clip_reward_raw(stats: list[dict], lcfg: dict) -> float | None:
    """log-views projected to `reward_hours`, from the snapshot nearest that age.
    Snapshots from 12 hours up to 60 days old count, so imported history teaches it too."""
    target = lcfg["reward_hours"]
    ok = [s for s in stats if target * 0.5 <= s["hours"] <= 24 * 60]
    if not ok:
        return None
    s = min(ok, key=lambda x: abs(math.log(max(x["hours"], 0.1) / target)))
    v = _project_to(s["views"], s["hours"], target)
    lk = _project_to(s["likes"], s["hours"], target)
    return math.log1p(v) + lcfg.get("likes_weight", 0.3) * math.log1p(lk)


def rewards(db, channel_key: str, lcfg: dict) -> list[dict]:
    clips = db.q("SELECT id, slot_arm, moment_type, length_bucket, project_id FROM clips "
                 "WHERE channel_key=? AND video_id IS NOT NULL", (channel_key,))
    out = []
    for c in clips:
        st = db.q("SELECT hours, views, likes FROM stats WHERE clip_id=?", (c["id"],))
        r = clip_reward_raw(st, lcfg)
        if r is not None:
            out.append(dict(c, raw=r, views=same_age(st, lcfg)))
    if out:
        base = float(np.median([o["raw"] for o in out]))
        for o in out:
            o["reward"] = o["raw"] - base
    return out


def posterior(rs: list[dict], key: str, arms: list[str], lcfg: dict, prior=None) -> dict:
    k0, sig = lcfg["prior_strength"], lcfg["noise_sigma"]
    acc, seen = defaultdict(list), defaultdict(list)
    for r in rs:
        if r.get(key):
            acc[r[key]].append(r["reward"])
            if r.get("views") is not None:
                seen[r[key]].append(r["views"])
    out = {}
    for a in set(arms) | set(acc):
        m0 = prior(a) if prior else 0.0
        xs = acc.get(a, [])
        n = len(xs)
        mean = (k0 * m0 + sum(xs)) / (k0 + n)
        out[a] = {"mean": mean, "sd": sig / math.sqrt(k0 + n), "n": n,
                  "avg_reward": (sum(xs) / n) if n else None,
                  "typical": float(np.median(seen[a])) if seen.get(a) else None}  # in views, for people to read
    return out


def slot_posterior(db, channel_key: str, lcfg: dict) -> dict:
    rs = rewards(db, channel_key, lcfg)
    arms = all_arms(lcfg["block_hours"])
    return posterior(rs, "slot_arm", arms, lcfg, prior=lambda a: prior_mean(a, lcfg))


def moment_bias(db, channel_key: str, lcfg: dict) -> dict:
    """Multipliers for the Moment Hunter's signal weights, learned from this channel."""
    rs = rewards(db, channel_key, lcfg)
    post = posterior(rs, "moment_type", [], lcfg)
    k = lcfg["moment_type_influence"]
    return {a: float(math.exp(k * p["mean"])) for a, p in post.items() if p["n"] > 0}


def daily_posterior(db, channel_key: str, lcfg: dict) -> dict:
    """How many posts per day works best for this channel?

    Each past day is one observation: arm = how many videos went public that day,
    reward = log of the total (projected 24h) views those videos got, vs the channel's usual.
    """
    tz = ZoneInfo(lcfg["timezone"])
    rows = db.q("SELECT id, publish_at FROM clips WHERE channel_key=? AND video_id IS NOT NULL "
                "AND publish_at IS NOT NULL", (channel_key,))
    days: dict = defaultdict(list)
    for r in rows:
        days[datetime.fromtimestamp(r["publish_at"], tz).date()].append(r["id"])
    obs = []
    for day, ids in days.items():
        views = []
        for cid in ids:
            st = db.q("SELECT hours, views, likes FROM stats WHERE clip_id=?", (cid,))
            raw = clip_reward_raw(st, dict(lcfg, **{"likes_weight": 0}))
            if raw is None:
                break
            views.append(math.expm1(raw))
        else:
            if views:
                obs.append({"per_day": str(min(len(ids), lcfg["max_per_day"])),
                            "raw": math.log1p(sum(views)), "views": sum(views)})
    if obs:
        base = float(np.median([o["raw"] for o in obs]))
        for o in obs:
            o["reward"] = o["raw"] - base
    arms = [str(i) for i in range(1, lcfg["max_per_day"] + 1)]
    start = str(lcfg.get("prior_posts_per_day", 2))
    return posterior(obs, "per_day", arms, lcfg, prior=lambda a: 0.1 if a == start else 0.0)


def daily_caps(db, channel_key: str, lcfg: dict, n_days: int, rng) -> list[int]:
    """Thompson-sample a posts-per-day target for each upcoming day."""
    post = daily_posterior(db, channel_key, lcfg)
    caps = []
    for _ in range(n_days):
        theta = {a: rng.normal(p["mean"], p["sd"]) for a, p in post.items()}
        caps.append(int(max(theta, key=theta.get)))
    return caps


def same_age(stats: list[dict], lcfg: dict) -> float | None:
    """One video's views at `reward_hours` old, from the check closest to that age. None while it is too new to say."""
    target = lcfg["reward_hours"]
    st = [s for s in stats if target * 0.5 <= s["hours"] <= 24 * 60]
    if not st:
        return None
    s = min(st, key=lambda x: abs(math.log(max(x["hours"], 0.1) / target)))
    return _project_to(s["views"], s["hours"], target)


def by_uploader(db, channel_key: str, lcfg: dict) -> list[dict]:
    """Videos you uploaded yourself (imported from the channel) vs videos Chaantra uploaded,
    compared at the same age: views projected to `reward_hours` so a 3-day-old and a
    1-day-old video can be compared. Videos younger than half that age aren't counted yet."""
    groups: dict[str, list[float]] = {"you": [], "chaantra": []}
    waiting = {"you": 0, "chaantra": 0}
    for c in db.q("SELECT id, note FROM clips WHERE channel_key=? AND video_id IS NOT NULL", (channel_key,)):
        who = "you" if (c.get("note") or "").startswith("imported") else "chaantra"
        views = same_age(db.q("SELECT hours, views FROM stats WHERE clip_id=?", (c["id"],)), lcfg)
        if views is None:
            waiting[who] += 1
        else:
            groups[who].append(views)
    return [{"who": k, "videos": len(v), "waiting": waiting[k],
             "median_views": float(np.median(v)) if v else None,
             "mean_views": float(np.mean(v)) if v else None} for k, v in groups.items()]


def summary(db, channel_key: str, lcfg: dict) -> dict:
    rs = rewards(db, channel_key, lcfg)
    return {
        "by_uploader": by_uploader(db, channel_key, lcfg),
        "reward_hours": lcfg["reward_hours"],
        "videos_scored": len(rs),
        "typical": float(np.median([r["views"] for r in rs])) if rs else None,
        "slots": slot_posterior(db, channel_key, lcfg),
        "moment_types": posterior(rs, "moment_type", [], lcfg),
        "lengths": posterior(rs, "length_bucket", [], lcfg),
        "posts_per_day": daily_posterior(db, channel_key, lcfg),
    }


# --------------------------------------------------------------------- planning
def plan(db, channel_key: str, n: int, lcfg: dict, now: float | None = None,
         taken: list[float] | None = None, rng=None) -> list[tuple[float, str]]:
    """Pick n publish times (unix, arm) for this channel, day by day:
    1. Thompson-sample how many posts this day gets (learned posts-per-day),
    2. Thompson-sample how good each time slot is today and take the best ones,
       at least `min_gap_hours` apart. Returned in time order."""
    rng = rng or np.random.default_rng()
    tz = ZoneInfo(lcfg["timezone"])
    now = now or datetime.now(tz).timestamp()
    post = slot_posterior(db, channel_key, lcfg)
    # at least half an hour from now: time to upload it, and for you to change your mind
    start = datetime.fromtimestamp(now + 1800, tz).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    taken = list(taken or [])
    gap = lcfg["min_gap_hours"] * 3600 - 1
    days = lcfg["horizon_days"]
    caps = daily_caps(db, channel_key, lcfg, days + 1, rng)
    out: list[tuple[float, str]] = []
    for i in range(days + 1):
        if len(out) >= n:
            break
        day = (start + timedelta(days=i)).date()
        already = sum(1 for t in taken if datetime.fromtimestamp(t, tz).date() == day)
        want = min(caps[i], lcfg["max_per_day"]) - already
        if want <= 0:
            continue
        theta = {a: rng.normal(p["mean"], p["sd"]) for a, p in post.items()}
        hours = [datetime.combine(day, datetime.min.time(), tz) + timedelta(hours=h) for h in range(24)]
        hours = [h for h in hours if h >= start]
        ranked = sorted(hours, key=lambda h: theta.get(arm_of(h, lcfg["block_hours"]), 0.0), reverse=True)
        picked = []
        for h in ranked:
            if len(picked) >= want or len(out) + len(picked) >= n:
                break
            ts = h.timestamp()
            if any(abs(ts - t) < gap for t in taken):
                continue
            taken.append(ts)
            picked.append((ts, arm_of(h, lcfg["block_hours"])))
        out += sorted(picked)
    return out[:n]


DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def plan_timetable(timetable: dict, n: int, lcfg: dict, now: float | None = None,
                   taken: list[float] | None = None) -> list[tuple[float, str]]:
    """Your own weekly timetable, e.g. {"mon": ["06:00", "12:00"], "wed": ["18:30"]}:
    the next free times on it, in order (min gap still respected)."""
    tz = ZoneInfo(lcfg["timezone"])
    now = now or datetime.now(tz).timestamp()
    slots = timetable.get("slots") or {}
    if not any(slots.get(d) for d in DAYS):
        return []
    taken = list(taken or [])
    gap = lcfg["min_gap_hours"] * 3600 - 1
    start = datetime.fromtimestamp(now, tz)
    out = []
    for i in range(0, 120):
        day = (start + timedelta(days=i)).date()
        for hm in sorted(slots.get(DAYS[day.weekday()], [])):
            try:
                hh, mm = (int(x) for x in hm.split(":"))
            except ValueError:
                continue
            dt = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            ts = dt.timestamp()
            if ts < now + 3600 or any(abs(ts - t) < gap for t in taken):
                continue
            taken.append(ts)
            out.append((ts, arm_of(dt, lcfg["block_hours"])))
            if len(out) >= n:
                return out
    return out
