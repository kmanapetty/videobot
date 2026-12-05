"""Daily videos from an idea list, published on YouTube at set times.

Two files in the bot's memory:
- schedule.json: what the person asked for (ideas, posting times, time zone). Only changed by their messages.
- schedule_done.json: what the bot already made. Only changed by the runs that make the videos.
Keeping them apart means a message and a video run never overwrite each other's changes.

Standard library only, so the quick check in the GitHub workflow can use it without installing anything.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = "Asia/Kolkata"
LEAD = timedelta(hours=2, minutes=30)  # start making a video this long before it goes live
GIVE_UP = timedelta(hours=20)  # a slot that couldn't be made by then is skipped
MAX_PER_DAY = 3  # the free pictures allow a few videos a day, with room left for instant videos
MAX_TRIES = 3

SCHEDULE = "schedule.json"
DONE = "schedule_done.json"


def _read(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def load(folder: Path) -> dict:
    return _read(folder / SCHEDULE, {})


def load_done(folder: Path) -> dict:
    return _read(folder / DONE, {})


def save(folder: Path, sched: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SCHEDULE).write_text(json.dumps(sched, ensure_ascii=False, indent=1))


def save_done(folder: Path, done: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / DONE).write_text(json.dumps(done, ensure_ascii=False, indent=1))


def clean_times(times: list[str]) -> list[str]:
    """Keeps valid "HH:MM" times (24-hour), sorted, at most MAX_PER_DAY."""
    out = []
    for t in times or []:
        try:
            h, m = (int(x) for x in str(t).strip().split(":"))
        except ValueError:
            continue
        if 0 <= h < 24 and 0 <= m < 60:
            out.append(f"{h:02d}:{m:02d}")
    return sorted(set(out))[:MAX_PER_DAY]


def used_ideas(done: dict) -> set[str]:
    return {d["idea"] for d in done.get("slots", {}).values() if d.get("state") in ("made", "skipped")}


def ideas_left(sched: dict, done: dict) -> list[str]:
    used = used_ideas(done)
    return [i for i in sched.get("ideas", []) if i not in used]


def slot_time(key: str, tz: str = TZ) -> datetime:
    return datetime.strptime(key, "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz))


def due_slot(sched: dict, done: dict, now: float | None = None) -> tuple[str, str] | None:
    """The slot to make now and its idea, as ("2026-12-06 18:00", "idea"), or None."""
    if not sched.get("ideas") or not sched.get("times") or sched.get("paused"):
        return None
    tz = sched.get("tz", TZ)
    now_dt = datetime.fromtimestamp(now if now is not None else time.time(), ZoneInfo(tz))
    since = datetime.fromtimestamp(sched.get("since", 0), ZoneInfo(tz))
    slots = done.get("slots", {})
    used = used_ideas(done)
    for day in (now_dt.date() - timedelta(days=1), now_dt.date(), now_dt.date() + timedelta(days=1)):
        for t in sched["times"]:
            key = f"{day.isoformat()} {t}"
            at = slot_time(key, tz)
            if at <= since or not (at - LEAD <= now_dt < at + GIVE_UP):
                continue
            s = slots.get(key, {})
            if s.get("state") in ("made", "skipped"):
                continue
            if s.get("state") == "trying":
                return key, s["idea"]
            busy = {d["idea"] for d in slots.values() if d.get("state") == "trying"}
            idea = next((i for i in sched["ideas"] if i not in used and i not in busy), None)
            return (key, idea) if idea else None
    return None


def next_slots(sched: dict, done: dict, count: int = 3, now: float | None = None) -> list[tuple[str, str]]:
    """The coming slots and the ideas they will use, for showing the plan."""
    if not sched.get("times") or sched.get("paused"):
        return []
    tz = sched.get("tz", TZ)
    now_dt = datetime.fromtimestamp(now if now is not None else time.time(), ZoneInfo(tz))
    since = datetime.fromtimestamp(sched.get("since", 0), ZoneInfo(tz))
    slots = done.get("slots", {})
    ideas = [i for i in sched.get("ideas", []) if i not in used_ideas(done)
             and i not in {d["idea"] for d in slots.values() if d.get("state") == "trying"}]
    out = []
    day = now_dt.date()
    while len(out) < count and day < now_dt.date() + timedelta(days=60):
        for t in sched["times"]:
            key = f"{day.isoformat()} {t}"
            at = slot_time(key, tz)
            if at <= since or at + GIVE_UP <= now_dt or slots.get(key, {}).get("state") in ("made", "skipped"):
                continue
            if slots.get(key, {}).get("state") == "trying":
                out.append((key, slots[key]["idea"]))
            elif ideas:
                out.append((key, ideas.pop(0)))
            if len(out) >= count:
                break
        day += timedelta(days=1)
    return out


def pretty(key: str) -> str:
    """ "2026-12-06 18:00" -> "Sun 6 Dec, 6:00 PM" """
    at = datetime.strptime(key, "%Y-%m-%d %H:%M")
    return at.strftime("%a %-d %b, %-I:%M %p")


def pretty_time(t: str) -> str:
    return datetime.strptime(t, "%H:%M").strftime("%-I:%M %p")
