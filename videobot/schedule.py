"""Daily videos from an idea list, published on YouTube at set times.

Two files in the bot's memory:
- schedule.json: what the person asked for (ideas, posting times, time zone). Only changed by their messages.
- schedule_done.json: what the bot already made. Only changed by the runs that make the videos.
Keeping them apart means a message and a video run never overwrite each other's changes.

Standard library only, so the quick check in the GitHub workflow can use it without installing anything.
"""
from __future__ import annotations

import copy
import json
import re
import time
from datetime import date, datetime, timedelta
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


def merge(base, mine, theirs):
    """Two runs changed the same notes: keeps both runs' changes since `base`. If both changed the very same
    thing, mine wins. (Dec 21: /morse now wiped the note that Part 15 was made, so it was made twice.)"""
    if mine == base:
        return theirs
    if theirs == base or mine == theirs:
        return mine
    if isinstance(mine, dict) and isinstance(theirs, dict):
        base = base if isinstance(base, dict) else {}
        gone, out = object(), {}
        for k in [*theirs, *(k for k in mine if k not in theirs)]:
            v = merge(base.get(k, gone), mine.get(k, gone), theirs.get(k, gone))
            if v is not gone:
                out[k] = v
        return out
    if isinstance(mine, list) and isinstance(theirs, list):
        base = base if isinstance(base, list) else []
        out = [x for x in theirs if x in mine or x not in base] + [x for x in mine if x not in base and x not in theirs]
        try:
            return sorted(out)
        except TypeError:
            return out
    return mine


class Notes(dict):
    """What the bot has made, and how it looked when this copy was read (so saving only adds our changes)."""
    base: dict = {}


def load_done(folder: Path) -> dict:
    done = Notes(_read(folder / DONE, {}))
    done.base = copy.deepcopy(dict(done))
    return done


def save(folder: Path, sched: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SCHEDULE).write_text(json.dumps(sched, ensure_ascii=False, indent=1))


def save_done(folder: Path, done: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    out = dict(done)
    if isinstance(done, Notes):  # the file may have changed since this copy was read
        out = merge(done.base, out, _read(folder / DONE, {}))
        done.base = copy.deepcopy(dict(done))
    (folder / DONE).write_text(json.dumps(out, ensure_ascii=False, indent=1))


# ---- YouTube sign-ins: Google ends them after 7 days while K's Google app is in "Testing" (K, Dec 23) ----
SIGNINS = "signins.json"  # {"scout": {"at": when K signed in, "told": when the bot last asked}}
TOKEN_FILES = {"scout": "youtube.token", "brain": "youtube-brain.token"}
SIGNIN_LASTS = 7 * 86400
WARN_BEFORE = 86400
ASK_AGAIN = 20 * 3600


def signin_due(channel: str, signins: dict, has_token: bool, now: float | None = None) -> bool:
    """Should the bot ask K to connect this channel again now? From a day before the sign-in runs out, once a
    day, between 8 AM and 10 PM India time. A sign-in with no saved time is checked once."""
    now = now if now is not None else time.time()
    s = signins.get(channel, {})
    if not 8 <= datetime.fromtimestamp(now, ZoneInfo(TZ)).hour < 22:
        return False
    if now - s.get("told", 0) < ASK_AGAIN:
        return False
    return not has_token or "at" not in s or now >= s["at"] + SIGNIN_LASTS - WARN_BEFORE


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


# ---- Series: a fixed list of videos, one a day, each ready for review the evening before (K, Dec 15) ----
# The Morse code Shorts go live at 7 PM India time (K, Dec 17; it was 12 PM). Each is made from 5 PM the day before, so it reaches K on
# Telegram by 8 PM. If K changes it ("Make changes"), the changed video is the one uploaded. The upload happens
# on the day (from 10:30 AM), with YouTube set to make it public at 7 PM.
SERIES = {
    "morse": {
        "name": "Morse code",
        "file": "knowledge/morse_series.txt",
        "time": "19:00",  # K, Dec 17: 7 PM, also when K taps "Publish to Scout" early
        "make_from": "17:00",  # the day before
        "review_by": "20:00",  # the day before
        "post_from": "10:30",  # on the day
        "channel": "scout",
        "playlist": "Learn Morse Code",
        "command": "morse",
        "seconds": 35,  # plus the beeps and thinking time, so the Short stays around 45 seconds
    },
    # K, Dec 18: the Scout & Guide history Shorts go live every day at 12 PM in the "Scout & Guide History"
    # playlist, the same way: made from 5 PM the day before, sent to K by 8 PM for changes, uploaded on the
    # morning of the day. Each line of the list starts with its Part number.
    "scout": {
        "name": "Scout & Guide history",
        "file": "knowledge/scout_series.txt",
        "time": "12:00",
        "make_from": "17:00",  # the day before
        "review_by": "20:00",  # the day before
        "post_from": "08:00",  # on the day
        "channel": "scout",
        "playlist": "Scout & Guide History",
        "command": "scout",
        "warn_left": 5,  # K, Dec 28: tell K once when only this many topics are left to make
    },
    # K, Dec 28: Brain fact Shorts from K's topic list, one a day on the Brain channel's usual 7:30 PM slot. Each
    # is made at 5 PM the SAME day and sent to K, then uploaded at 6:30 PM (with any changes K asked for), set to
    # go live at 7:30 PM. "/brain" makes the next one straight away, for the next free day.
    "brain": {
        "name": "Brain fact",
        "file": "knowledge/brain_series.txt",
        "time": "19:30",
        "days_before": 0,  # made on the day itself
        "make_from": "17:00",
        "review_by": "18:30",
        "post_from": "18:30",
        "channel": "brain",
        "playlist": "",
        "command": "brain",
        "topic_label": False,  # the list's topics are used as they are (the Brain channel's winning formula)
    },
}
SERIES_TRIES = 4

# K, Dec 28: new Scout channel Shorts were getting almost no views, so for two weeks the channel gets one Short a
# day instead of two: Morse on these two weekdays, history on the other five. After the last day both series are
# daily again by themselves.
TRIAL = (date(2026, 12, 29), date(2027, 1, 11))  # first and last day
TRIAL_MORSE_DAYS = {2, 5}  # Wednesday and Saturday (Monday is 0)


def off_days(name: str) -> set[str]:
    """Days on which this series has no Short, because the other one has the channel that day."""
    if name not in ("morse", "scout"):  # the Scout channel's one-a-day weeks; Brain is every day
        return set()
    first, last = TRIAL
    days = (first + timedelta(days=k) for k in range((last - first).days + 1))
    return {d.isoformat() for d in days if (d.weekday() in TRIAL_MORSE_DAYS) != (name == "morse")}


def how_often(name: str, today: date | None = None) -> str:
    """How often this series goes live now, in words for K."""
    today = today or datetime.now(ZoneInfo(TZ)).date()
    if today > TRIAL[1] or name not in ("morse", "scout"):
        return "one every day"
    return ("one every Wednesday and Saturday" if name == "morse" else "one every day except Wednesday and Saturday") \
        + f" until {TRIAL[1].strftime('%-d %B')}, then one every day"


def _series_lines(name: str) -> list[tuple[int | None, str]]:
    """Each idea in the list as (its Part number, or None, and its text)."""
    path = Path(__file__).parent / SERIES[name]["file"]
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for x in lines:
        x = x.strip()
        if not x or x.startswith("#"):
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", x)
        out.append((int(m.group(1)), m.group(2).strip()) if m else (None, x))
    return out


def series_ideas(name: str) -> list[str]:
    return [text for _, text in _series_lines(name)]


def series_parts(name: str) -> list[int | None]:
    """The Part number of each idea (Scout & Guide history: Part N is topic N of K's list), or None."""
    return [part for part, _ in _series_lines(name)]


def series_topic(name: str, idea: str) -> str:
    """The idea as a video topic that clearly names the series (so the right notes, channel and playlist apply)."""
    if not SERIES[name].get("topic_label", True):
        return idea
    label = SERIES[name]["name"]
    return idea if label.lower() in idea.lower() else f"{label}: {idea}"


def made_on(name: str, day):
    """The day a series video is made and reviewed: the day before it goes live, or the day itself (Brain)."""
    return day - timedelta(days=SERIES[name].get("days_before", 1))


def _at(day, hhmm: str, tz: str = TZ) -> datetime:
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=ZoneInfo(tz))


def series_state(done: dict, name: str) -> dict:
    return done.setdefault("series", {}).setdefault(name, {"slots": {}})


def series_paused(sched: dict, name: str) -> bool:
    return bool(sched.get("series", {}).get(name, {}).get("paused"))


def series_next(done: dict, name: str) -> int | None:
    """Index of the next idea to make (ideas that were made or are being made don't count twice)."""
    slots = done.get("series", {}).get(name, {}).get("slots", {})
    taken = {s.get("n") for s in slots.values() if s.get("state") in ("trying", "ready", "posted")}
    taken |= set(done.get("series", {}).get(name, {}).get("published", []))  # posted another way (by hand)
    total = len(series_ideas(name))
    return next((i for i in range(total) if i not in taken), None)


def series_running_low(sched: dict, done: dict, name: str) -> list[str]:
    """The topics still to make, if K should hear now that the list is nearly finished, else []. The bot notes
    the list's length in "low_told" once K was told, so K hears it once, and again only after topics are added."""
    state = done.get("series", {}).get(name, {})
    ideas = series_ideas(name)
    if series_paused(sched, name) or state.get("low_told") == len(ideas):
        return []
    made = {s.get("n") for s in state.get("slots", {}).values() if s.get("state") in ("ready", "posted")}
    made |= set(state.get("published", []))
    left = [i for n, i in enumerate(ideas) if n not in made]
    return left if len(left) <= SERIES[name].get("warn_left", 0) else []


def series_due(sched: dict, done: dict, now: float | None = None) -> list[tuple[str, str, str, int | None]]:
    """What the series need now: ("make", name, day, idea index) or ("post", name, day, None). A slot's day is
    "2026-12-17" (it goes live that day at the series time)."""
    out = []
    now_ts = now if now is not None else time.time()
    for name, cfg in SERIES.items():
        if series_paused(sched, name):
            continue
        tz = cfg.get("tz", TZ)
        now_dt = datetime.fromtimestamp(now_ts, ZoneInfo(tz))
        state = done.get("series", {}).get(name, {})
        if "since" not in state:
            continue  # not started yet: the bot notes the start time on its next run (run_series)
        since = datetime.fromtimestamp(state["since"], ZoneInfo(tz))
        slots = state.get("slots", {})
        for key, s in sorted(slots.items()):  # a ready video whose day has passed (the bot was off): post it now
            if key < now_dt.date().isoformat() and s.get("state") == "ready" and s.get("post_tries", 0) < MAX_TRIES \
                    and not s.get("hold"):
                out.append(("post", name, key, None))
        for day in (now_dt.date(), now_dt.date() + timedelta(days=1)):
            key = day.isoformat()
            s = slots.get(key, {})
            live = _at(day, cfg["time"], tz)
            if s.get("state") == "ready" and now_dt >= _at(day, cfg["post_from"], tz) \
                    and s.get("post_tries", 0) < MAX_TRIES and not s.get("hold"):
                out.append(("post", name, key, None))
                continue
            before = made_on(name, day)
            # Only days whose review time came after the series started (K reviews each one the evening before).
            if _at(before, cfg["review_by"], tz) < since - timedelta(minutes=1):
                continue
            if not (_at(before, cfg["make_from"], tz) <= now_dt < live - timedelta(hours=1)):
                continue
            if s.get("state") in ("ready", "posted", "skipped"):
                continue
            if not s and (key in done.get("taken", {}).get(name, []) or key in off_days(name)):
                continue  # another video already goes live that day; the plan moves on a day (K, Dec 17)
            if s.get("state") == "trying":
                busy = now_ts - s.get("started", 0) < 45 * 60  # another run is still making it
                if s.get("tries", 0) < SERIES_TRIES and not busy:
                    out.append(("make", name, key, s.get("n")))
                continue
            n = series_next(done, name)
            if n is not None:
                out.append(("make", name, key, n))
    return out


def series_coming(sched: dict, done: dict, name: str, count: int = 5, now: float | None = None) -> list[tuple[str, str]]:
    """The next days and the ideas they will show, for /schedule."""
    cfg = SERIES[name]
    tz = cfg.get("tz", TZ)
    now_ts = now if now is not None else time.time()
    now_dt = datetime.fromtimestamp(now_ts, ZoneInfo(tz))
    ideas = series_ideas(name)
    state = done.get("series", {}).get(name, {})
    slots = state.get("slots", {})
    since = datetime.fromtimestamp(state.get("since", now_ts), ZoneInfo(tz))
    out = []
    n = series_next(done, name)
    day = now_dt.date()
    while len(out) < count and day < now_dt.date() + timedelta(days=60):
        key = day.isoformat()
        s = slots.get(key)
        if s and s.get("state") in ("trying", "ready", "posted") and _at(day, cfg["time"], tz) > now_dt:
            out.append((key, ideas[s["n"]] if s.get("n") is not None and s["n"] < len(ideas) else ""))
        elif not s and n is not None and key not in done.get("taken", {}).get(name, []) \
                and key not in off_days(name) and _at(made_on(name, day), cfg["review_by"], tz) >= since \
                and now_dt < _at(day, cfg["time"], tz) - timedelta(hours=1):
            out.append((key, ideas[n]))
            taken = {x.get("n") for x in slots.values()} | {ideas.index(i) for _, i in out if i in ideas} \
                | set(state.get("published", []))
            n = next((i for i in range(len(ideas)) if i not in taken), None)
        day += timedelta(days=1)
    return out


def pretty_day(key: str) -> str:
    """ "2026-12-17" -> "Thu 17 Dec" """
    return datetime.strptime(key, "%Y-%m-%d").strftime("%a %-d %b")
