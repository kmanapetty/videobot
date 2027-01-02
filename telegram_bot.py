"""Telegram bot: send it a topic, get a YouTube Shorts video back.

It checks for new messages, makes a video for each one, replies, and exits.
GitHub Actions runs it on a schedule (see .github/workflows/telegram-bot.yml),
so no server is needed. You can also run it on your own computer with:

    python telegram_bot.py --loop

Settings (GitHub secrets, or the .env file when run locally):
  TELEGRAM_BOT_TOKEN      from @BotFather (required)
  GEMINI_API_KEY          writes the script (required)
  HF_TOKEN                better pictures (optional)
  YOUTUBE_CLIENT_ID,
  YOUTUBE_CLIENT_SECRET   optional: lets the bot post videos to YouTube (see the README)
  TELEGRAM_ALLOWED_USERS  optional: comma-separated Telegram user IDs allowed to use the bot.
                          If not set, the first person to message the bot becomes its owner
                          and nobody else can use it.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

import requests

from videobot import config
from videobot.voices import DEFAULT_VOICE, VOICES, voice_language

TOKEN = re.sub(r"\s+", "", config.get("TELEGRAM_BOT_TOKEN"))
API = f"https://api.telegram.org/bot{TOKEN}"
ALLOWED = {u.strip() for u in config.get("TELEGRAM_ALLOWED_USERS").split(",") if u.strip()}
STATE_DIR = Path(config.get("BOT_STATE_DIR", str(config.ROOT / ".bot")))
OWNER_FILE = STATE_DIR / "owner.txt"
MAX_RUN_SECONDS = int(config.get("BOT_MAX_RUN_SECONDS", "1800"))  # stop picking up new work after this
MAX_UPLOAD_BYTES = 49 * 1024 * 1024  # Telegram bots can send files up to 50 MB
LINGER_SECONDS = int(config.get("BOT_LINGER_SECONDS", "300"))  # after a video, keep listening this long
YT_TOKEN_FILE = STATE_DIR / "youtube.token"  # the Scout channel (connected first)
# The YouTube channels the bot can post to. Both can be on the same Google account (pick the channel when
# Google asks "Choose an account").
CHANNELS = {"scout": "Scout", "brain": "Brain"}


def yt_token_file(channel: str) -> Path:
    return YT_TOKEN_FILE if channel == "scout" else STATE_DIR / f"youtube-{channel}.token"


PARTS_FILE = STATE_DIR / "parts.json"  # the last part number used on each channel
POSTED_FILE = STATE_DIR / "posted.json"  # videos already on each channel, so one is never uploaded twice
PLAYLISTS_FILE = STATE_DIR / "playlists.json"  # channels whose older videos were already sorted into playlists


# The Scout channel has one extra video that isn't part of the series, so its count is one too high (K, Dec 9).
PART_OFFSET = {"scout": -1}
PART_RE = re.compile(r"\|\s*Part\s+(\d+)\s*$", re.I)


def next_part(channel: str) -> int:
    """The next part number for this channel: one more than the last PUBLISHED part, so videos that were made
    but never published don't use up a number (K, Dec 10). Before anything was published through the bot,
    it follows the channel's published videos."""
    try:
        parts = json.loads(PARTS_FILE.read_text())
    except Exception:
        parts = {}
    if f"{channel}_posted" in parts:
        return int(parts[f"{channel}_posted"]) + 1
    from videobot import youtube
    try:
        refresh = youtube.load_refresh_token(yt_token_file(channel), TOKEN) if youtube.configured() else None
        if refresh:
            return max(1, youtube.video_count(refresh) + 1 + PART_OFFSET.get(channel, 0))
    except Exception as e:
        print(f"Could not count the {channel} channel's videos: {e}")
    for h in history():  # not connected to YouTube: follow the newest video's part
        m = PART_RE.search(h.get("title", ""))
        if m and channel_for(h.get("topic", ""), h.get("title", "")) == channel:
            return int(m.group(1)) + 1
    return int(parts.get(channel, 0)) + 1


def posted_part(channel: str, title: str) -> None:
    """Remembers the part number of a video that was just published, so the next video gets the next one."""
    m = PART_RE.search(title or "")
    if not m:
        return
    try:
        parts = json.loads(PARTS_FILE.read_text())
    except Exception:
        parts = {}
    parts[f"{channel}_posted"] = max(int(m.group(1)), int(parts.get(f"{channel}_posted", 0)))
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_FILE.write_text(json.dumps(parts))
    persist()


def _title_key(title: str) -> str:
    return " ".join(re.sub(r"#\w+|[^\w\s]", " ", (title or "").lower()).split())


def already_posted(channel: str, title: str, refresh: str | None = None) -> str | None:
    """The YouTube link if a video with this title is already on this channel (YouTube buries repeats).
    Looks at the bot's own list first, then at the channel's latest uploads on YouTube."""
    key = _title_key(title)
    if not key:
        return None
    try:
        link = json.loads(POSTED_FILE.read_text()).get(channel, {}).get(key)
        if link:
            return link
    except Exception:
        pass
    if refresh:
        try:
            from videobot import youtube
            for t, link in youtube.recent_uploads(refresh).items():
                if _title_key(t) == key:
                    return link
        except Exception as e:
            print(f"Could not check the channel's uploads: {e}")
    return None


def remember_posted(channel: str, title: str, link: str) -> None:
    try:
        posted = json.loads(POSTED_FILE.read_text())
    except Exception:
        posted = {}
    posted.setdefault(channel, {})[_title_key(title)] = link
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    POSTED_FILE.write_text(json.dumps(posted))
    persist()


def set_part(channel: str, number: int) -> None:
    try:
        parts = json.loads(PARTS_FILE.read_text())
    except Exception:
        parts = {}
    parts[channel] = number
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PARTS_FILE.write_text(json.dumps(parts))
    persist()


# Only Scout and Guide videos are a numbered series (K, Dec 11): Brain videos (facts and puzzles) get no number.
NUMBERED_CHANNELS = {"scout"}


def add_part(script, channel: str, wishes: str = "", topic: str = ""):
    """Starts the video with its part number on its channel ("Part 12!") and adds it to the title.
    A part number the creator gave ("this is part 5") wins over the bot's own count, and the number is never
    said twice (for example after "Welcome back to part 5")."""
    from videobot.script_writer import Scene
    from videobot.titles import clean_title

    script.title = clean_title(PART_RE.sub("", script.title), brain=channel not in NUMBERED_CHANNELS)
    if channel not in NUMBERED_CHANNELS or is_morse(script.title, wishes, topic):  # Morse lessons aren't numbered
        return script
    m = re.search(r"\bpart\s*(\d+)\b", wishes or "", re.I)
    n = int(m.group(1)) if m else next_part(channel)
    said = re.compile(rf"\bpart\s*{n}\b", re.I)
    first = script.scenes[0]
    if not said.search(first.narration):
        script.scenes[0] = Scene(narration=f"Part {n}! {first.narration}", visual=first.visual)
    if not said.search(script.hook):
        script.hook = f"Part {n}! {script.hook}"
    title = PART_RE.sub("", script.title).strip()
    script.title = f"{title[:88]} | Part {n}"
    set_part(channel, n)
    print(f"{CHANNELS.get(channel, channel)} channel: part {n}")
    return script


SCOUT_PACKS = {"scouting", "morse"}  # topics that belong on the Scout channel


def channel_for(*texts: str) -> str:
    """Scout and Guide topics (and Morse code lessons) go to the Scout channel; everything else to Brain."""
    from videobot.knowledge import find
    return "scout" if any(p.name in SCOUT_PACKS for p in find(*texts)) else "brain"


def is_morse(*texts: str) -> bool:
    from videobot.knowledge import find
    return any(p.name == "morse" for p in find(*texts))


# Playlists on each channel (K, Dec 15). Every video goes into exactly one; the first is the default.
PLAYLISTS = {
    "scout": {
        "history": ("Scout & Guide History",
                    "The story of Scouting and Guiding: Baden-Powell, Olave, the first camps, badges and symbols."),
        "morse": ("Learn Morse Code", "Learn Morse code step by step, a few letters at a time."),
    },
}


def playlist_for(channel: str, *texts: str) -> str | None:
    """Which playlist a video belongs in on this channel (None if the channel has no playlists)."""
    lists = PLAYLISTS.get(channel)
    if not lists:
        return None
    return "morse" if is_morse(*texts) else next(iter(lists))


PLAYLIST_RE = re.compile(r"^\s*/playlists?\b|\b(sort|organi[sz]e|segregate|separate|move|put|arrange|fix)\b.*\bplaylists?\b",
                         re.I)


def sort_into_playlists(channel: str, refresh: str) -> dict[str, int]:
    """Puts every video on the channel that isn't in one of its playlists into the right one.
    Returns how many went into each playlist."""
    from videobot import youtube
    lists = PLAYLISTS.get(channel) or {}
    ids = {key: youtube.playlist_id(refresh, title, about) for key, (title, about) in lists.items()}
    inside = set().union(*(youtube.playlist_videos(refresh, pid) for pid in ids.values())) if ids else set()
    moved: dict[str, int] = {}
    for v in reversed(youtube.all_uploads(refresh)):  # oldest first, so playlists play in order
        if v["id"] in inside:
            continue
        key = playlist_for(channel, v["title"], v["description"])
        youtube.add_to_playlist(refresh, ids[key], v["id"])
        moved[key] = moved.get(key, 0) + 1
    try:
        done = json.loads(PLAYLISTS_FILE.read_text())
    except Exception:
        done = {}
    done[channel] = True
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PLAYLISTS_FILE.write_text(json.dumps(done))
    persist()
    return moved


def playlists_sorted(channel: str) -> bool:
    try:
        return bool(json.loads(PLAYLISTS_FILE.read_text()).get(channel))
    except Exception:
        return False


def add_to_its_playlist(channel: str, refresh: str, title: str, description: str, link: str) -> str:
    """Puts a just-posted video into its playlist (and, the first time, sorts the channel's older videos).
    Returns a line for the person, or "" if the channel has no playlists."""
    from videobot import youtube
    key = playlist_for(channel, title, description)
    if not key:
        return ""
    name = PLAYLISTS[channel][key][0]
    try:
        if not playlists_sorted(channel):
            sort_into_playlists(channel, refresh)  # this also files the new video
        else:
            youtube.add_to_playlist(refresh, youtube.playlist_id(refresh, *PLAYLISTS[channel][key]),
                                    youtube.video_id(link))
        return f"\n📂 Added to the playlist \"{name}\"."
    except Exception as e:
        print(f"Could not add the video to a playlist: {e}")
        return f"\n⚠️ I couldn't add it to the playlist \"{name}\" ({e}). Send /playlists to try again."


def sort_playlists(chat_id: int) -> None:
    """/playlists: sorts every channel's videos into its playlists now."""
    from videobot import youtube
    if not youtube.configured():
        send(chat_id, YT_SETUP_NEEDED)
        return
    for channel, lists in PLAYLISTS.items():
        name = CHANNELS.get(channel, channel)
        token_file = yt_token_file(channel)
        refresh = youtube.load_refresh_token(token_file, TOKEN)
        if not refresh:
            send(chat_id, f"First connect your {name} channel: send /youtube {channel}. Then send /playlists again.")
            continue
        send(chat_id, f"📂 Sorting your {name} videos into playlists...")
        for attempt in (1, 2):
            try:
                moved = sort_into_playlists(channel, refresh)
                break
            except youtube.SignInExpired:
                token_file.write_bytes(b"")
                persist()
                send(chat_id, f"🔑 Your {name} channel sign-in has expired. Let's sign in again, then I'll sort it.")
                if attempt == 2 or not connect_youtube(chat_id, channel):
                    moved = None
                    break
                refresh = youtube.load_refresh_token(token_file, TOKEN)
            except youtube.YouTubeError as e:
                send(chat_id, f"⚠️ {e}")
                moved = None
                break
        if moved is None:
            continue
        lines = [f"• {title}: {moved.get(key, 0)} video(s) added" for key, (title, _) in lists.items()]
        send(chat_id, f"✅ {name} channel sorted.\n" + "\n".join(lines)
             + "\nFrom now on, every video I post there goes into its playlist by itself.")
HISTORY_FILE = STATE_DIR / "history.json"
MADE_FILE = STATE_DIR / "made_topics.json"  # every Brain video ever made here (never trimmed), so trends don't repeat one
LAST_FILE = STATE_DIR / "last_request.json"  # the last video request, so "try again" knows what to redo
QUEUE_FILE = STATE_DIR / "queue.json"  # requests waiting for tomorrow's free pictures
PICTURES_OUT_FILE = STATE_DIR / "pictures_out.txt"  # when (seconds since 1970) the free pictures ran out  # recent videos, so the bot can answer questions about them
YT_BUTTON = "📤 Publish to {}"
DL_BUTTON = "📥 Download"
EDIT_BUTTON = "✏️ Make changes"
VIDEOS: dict[int, Path] = {}
# Set when the instant-replies helper (Cloudflare) started this run for one Telegram update.
WEBHOOK_UPDATE = os.environ.get("BOT_UPDATE", "").strip()  # Telegram message id -> video file made in this run

HELP = """🎬 Send me a topic and I'll make a YouTube Shorts video about it.

Example:
  Why octopuses are so smart

I pick the language, voice, style and length myself. Write the topic in Hindi
(or say "in Tamil") and the video will be in that language.

Under every video:
  📤 Publish to Scout / 📤 Publish to Brain (send /youtube once to connect each channel, or add #post to post
     right away: Scout and Guide topics go to Scout, everything else to Brain)
  📥 Download, to save the full-quality file
  ✏️ Make changes, then tell me what to change, like "make scene 3 funnier", "female voice"
     or "shorter". I keep the pictures you didn't ask to change. You can also just reply to a video.

🧩 Puzzle videos for the Brain channel: ask for "a riddle", "a trick question" or "a memory test"
(or just "a brain puzzle" and I'll take turns). Viewers get 5 seconds on a ticking timer to answer.

🗓 Daily videos: send a list of ideas and a time, like "daily at 6 pm: 1. Why cats purr 2. ...".
I make one each day, send it here first, and YouTube posts it at that time. /schedule shows the plan.

📂 Playlists: on the Scout channel, every video I post goes into a playlist by itself: "Scout & Guide
History", or "Learn Morse Code" for Morse code lessons (ask for one, like "Morse code lesson: A, E and T").
/playlists sorts the videos already there.

📡 Morse code Shorts: at 7 PM in "Learn Morse Code" (Wednesdays and Saturdays until 11 January), sent here by 8 PM the day before so you can
change it first. /morse shows what's coming; "pause Morse" and "resume Morse" stop and restart them.

⚜️ Scout & Guide history Shorts: at 12 PM in "Scout & Guide History" (every day except Wednesdays and
Saturdays until 11 January), the next Part from the list,
sent here by 8 PM the day before so you can change it first. /scout shows what's coming; "pause Scout" and
"resume Scout" stop and restart them.

🧠 Brain fact Shorts: one a day from your topic list, made at 5 PM and sent here, then live at 7:30 PM on the
Brain channel. Send /brain to make the next one straight away; /brain list shows what's coming.

📈 Google Trends: /trends shows today's trending searches turned into Brain video ideas, with a button to
make one. Daily Brain videos use a trending idea when one fits well, and every Brain video's title and
hashtags use the words people actually search for on YouTube.

You can still choose with #tags if you like:
  Language: #hindi #malayalam #tamil #telugu #english
  Voice: #female #male
  Style: #cartoon #anime #minimal #whiteboard #3d
  Length: #30s up to #60s
  Puzzle: #riddle #trick #memory #puzzle

Example: Why octopuses are so smart #hindi #female #anime #40s

I check for messages every few minutes, and a video takes a few more minutes to make."""

STYLE_TAGS = {
    "cartoon": "Cartoon", "anime": "Anime-like", "minimal": "Minimal",
    "whiteboard": "Whiteboard", "3d": "3D", "realistic": "Realistic", "storybook": "Storybook",
}
LANG_TAGS = {"english", "hindi", "malayalam", "tamil", "telugu"}
# If the topic is typed in an Indian script, use that language without needing a tag.
SCRIPT_LANGS = [
    (r"[ऀ-ॿ]", "hindi"), (r"[ഀ-ൿ]", "malayalam"),
    (r"[஀-௿]", "tamil"), (r"[ఀ-౿]", "telugu"),
]


@dataclass
class Request:
    topic: str
    voice: str = DEFAULT_VOICE
    style: str = "Minimal"  # the creator's default, unless they name another style
    seconds: int = 45
    post: bool = False
    instructions: str = ""
    voice_fixed: bool = False  # they chose the voice, so the script's mood doesn't change it
    puzzle: str = ""  # riddle, trick or memory: a puzzle video for the Brain channel


PUZZLE_TAGS = {"riddle": "riddle", "trick": "trick", "memory": "memory", "puzzle": "any"}


def pick_puzzle(kind: str) -> str:
    """The puzzle kind; "any" takes turns, so the channel gets a mix (the kind made least recently)."""
    from videobot.puzzles import KINDS
    if kind in KINDS:
        return kind
    recent = [h.get("puzzle", "") for h in history()]
    return max(KINDS, key=lambda k: recent.index(k) if k in recent else len(recent) + 1)


def recent_puzzles() -> str:
    return "; ".join(h.get("title", "") for h in history()[:15] if h.get("puzzle"))


def write_for(req: "Request"):
    """Writes the script: a puzzle for puzzle requests, a story for everything else (both fact-checked)."""
    from videobot.script_writer import write_script
    if req.puzzle:
        from videobot.puzzles import write_puzzle
        return write_puzzle(req.puzzle, req.topic, req.seconds, voice_language(req.voice), req.style,
                            req.instructions, avoid=recent_puzzles())
    n_scenes = max(6, min(14, round(req.seconds / 4.5)))
    hints = []
    channel = channel_for(req.topic, req.instructions)
    if voice_language(req.voice) == "English" and channel == "brain":
        from videobot.trends import search_hints
        hints = search_hints(req.topic)  # the words people type into YouTube, for a title that gets found
        print("YouTube searches: " + ("; ".join(hints) or "none"))
    return write_script(req.topic, req.seconds, n_scenes, voice_language(req.voice), req.style,
                        req.instructions, hints=hints, channel=channel)


def pick_voice(language: str, gender: str | None, avoid: str | None = None) -> str:
    language = language.capitalize()
    matches = [label for label, (_, lang) in VOICES.items() if lang == language]
    if language == "English":  # prefer the US voices for English
        matches.sort(key=lambda label: "US" not in label)
    if gender:
        gendered = [m for m in matches if m.endswith(", " + gender)]
        matches = gendered or matches
    if avoid:  # someone asked for a different voice
        matches = [m for m in matches if m != avoid] or [m for m in VOICES if m != avoid and
                                                         VOICES[m][1] == language] or matches
    return matches[0] if matches else DEFAULT_VOICE


def parse_request(text: str, plan=None) -> Request:
    """Settings come from the #tags first, then from the planner's choices, then from defaults."""
    tags = [t.lower() for t in re.findall(r"#(\w+)", text)]
    topic = re.sub(r"\s+", " ", re.sub(r"#\w+", "", text)).strip()
    if plan is not None and plan.topic:
        topic = plan.topic
    req = Request(topic=topic, post="post" in tags,
                  instructions=(getattr(plan, "instructions", "") or "").strip())
    language = next((t for t in tags if t in LANG_TAGS), None)
    if not language and plan is not None:
        language = plan.language.lower()
    if not language:
        language = next((lang for pattern, lang in SCRIPT_LANGS if re.search(pattern, topic)), "english")
    gender = "female" if "female" in tags else ("male" if "male" in tags else None)
    req.voice_fixed = bool(gender)
    if not gender and plan is not None and getattr(plan, "voice_asked", False):
        gender = plan.gender
        req.voice_fixed = True
    req.voice = pick_voice(language, gender or "female")  # a female voice unless they ask otherwise
    name = (getattr(plan, "voice_name", "") or "").strip().lower()
    if name:  # they named a narrator, like "Ava"
        named = [label for label, (_, lang) in VOICES.items()
                 if lang == language.capitalize() and f" - {name}" in label.lower()]
        if named:
            req.voice, req.voice_fixed = named[0], True
    if not req.voice_fixed and voice_language(req.voice) == "English":
        from videobot.knowledge import voice_for
        topic_voice = voice_for(topic, req.instructions)  # K's choice for this topic (Scouts and Guides: Ava)
        if topic_voice:
            req.voice, req.voice_fixed = topic_voice, True
    if plan is not None:
        req.style, req.seconds = plan.style, plan.seconds
    # The planner only picks a style other than Minimal when they named one.
    if not (getattr(plan, "style_asked", False) or getattr(plan, "style", "Minimal") != "Minimal"):
        # K's standing choice: Minimal, except topics with their own style (Scouts and Guides: anime).
        from videobot.knowledge import style_for
        req.style = style_for(topic, req.instructions) or "Minimal"
    kind = next((PUZZLE_TAGS[t] for t in tags if t in PUZZLE_TAGS), "") or (getattr(plan, "puzzle", "") or "")
    if kind:
        req.puzzle = pick_puzzle(kind)
        if plan is None or not getattr(plan, "seconds", 0):
            req.seconds = 35  # plus the beeps and thinking time, so the Short stays around 45 seconds
    for t in tags:
        if t in STYLE_TAGS:
            req.style = STYLE_TAGS[t]
        m = re.fullmatch(r"(\d{2})s?", t)
        if m:
            req.seconds = min(55, max(30, int(m.group(1))))
    # Brain facts: short videos won the most views and subscribers (videobot/brain_playbook.py), unless a
    # length was asked for in words or as a #tag.
    asked_length = any(re.fullmatch(r"\d{2}s?", t) for t in tags) or re.search(
        r"\b\d+\s*(s|secs?|seconds?|min|mins|minutes?)\b|\bminute\b", text, re.I)
    if not req.puzzle and not asked_length and channel_for(topic, req.instructions) == "brain":
        from videobot.brain_playbook import BRAIN_SECONDS
        req.seconds = BRAIN_SECONDS
    return req


def tg(method: str, **kwargs):
    """Calls Telegram, retrying a few times if the connection drops."""
    files = kwargs.pop("files", None)
    last: Exception | None = None
    for attempt in range(5):
        if files:  # rewind uploads before each try
            for value in files.values():
                if hasattr(value[1], "seek"):
                    value[1].seek(0)
        try:
            r = requests.post(f"{API}/{method}", data=kwargs, files=files, timeout=300 if files else 60)
            data = r.json()
        except (requests.ConnectionError, requests.Timeout, ValueError) as e:
            last = e
            print(f"Telegram {method}: connection problem ({e.__class__.__name__}), retrying...")
            time.sleep(3 * (attempt + 1))
            continue
        if data.get("ok"):
            return data["result"]
        retry_after = (data.get("parameters") or {}).get("retry_after")
        if r.status_code == 429 or r.status_code >= 500:
            last = RuntimeError(data.get("description"))
            time.sleep(retry_after or 3 * (attempt + 1))
            continue
        raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
    raise RuntimeError(f"Telegram {method} failed after retries: {last}")


def send(chat_id: int, text: str, **extra) -> None:
    print(f"Bot says: {text[:300]}")
    try:
        tg("sendMessage", chat_id=chat_id, text=text[:4000], **extra)
    except Exception as e:
        print(f"Could not send message: {e}")


def is_allowed(user_id) -> tuple[bool, bool]:
    """Returns (allowed, just_became_owner)."""
    if ALLOWED:
        return str(user_id) in ALLOWED, False
    if OWNER_FILE.exists():
        return OWNER_FILE.read_text().strip() == str(user_id), False
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    OWNER_FILE.write_text(str(user_id))
    persist()
    return True, True


def persist() -> None:
    """Saves the bot's memory (owner, YouTube sign-in, recent videos) so the next run has it."""
    from videobot import projects

    if STATE_DIR.exists():
        projects.save_state(STATE_DIR)


def history() -> list[dict]:
    try:
        return json.loads(HISTORY_FILE.read_text())
    except Exception:
        return []


def remember_video(vid: str | None, req: "Request", title: str) -> None:
    item = {"id": vid, "topic": req.topic, "title": title, "date": time.strftime("%d %b %H:%M")}
    if req.puzzle:
        item["puzzle"] = req.puzzle
    items = [item] + history()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    HISTORY_FILE.write_text(json.dumps(items[:15], ensure_ascii=False))
    remember_made(items)
    persist()


def _topic_line(text: str) -> str:
    return (text or "").strip().split("\n")[0][:120]


def made_list() -> list[dict]:
    try:
        return json.loads(MADE_FILE.read_text())
    except Exception:
        return []


def remember_made(items: list[dict]) -> None:
    """Adds Brain videos to the permanent list. Starts from the newest saved list, because another video may
    have finished while this one was being made."""
    from videobot import projects
    saved = projects.saved_state_file(MADE_FILE.name)
    try:
        made = json.loads(saved) if saved else made_list()
    except ValueError:
        made = made_list()
    known = {(m["title"], m["topic"]) for m in made}
    for h in reversed(items):
        entry = (h.get("title", ""), _topic_line(h.get("topic", "")))
        if entry not in known and channel_for(*entry) == "brain":
            known.add(entry)
            made.append({"title": entry[0], "topic": entry[1]})
    MADE_FILE.write_text(json.dumps(made, ensure_ascii=False))


def history_text() -> str:
    return "\n".join(f"{i + 1}. {h['title']} (topic: {h['topic']}" + (f", {h['date']}" if h.get('date') else '') + ")" for i, h in enumerate(history()[:8]))


def rebuild_history() -> None:
    """Fills the list of recent videos from the saved videos (once, for videos made before the list existed)."""
    from videobot import projects

    items = []
    try:
        for vid in projects.recent(5):
            data = projects.load(vid, config.OUTPUT_DIR / "work" / f"hist_{vid}")
            items.append({"id": vid, "topic": data.get("topic", ""), "title": data["script"]["title"],
                          "date": ""})
    except Exception as e:
        print(f"Could not rebuild the video list: {e}")
    if items:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps(items, ensure_ascii=False))
        persist()


CONFIRM_PREFIX = "🤔 Should I make a video about this?\n"


def with_character(visual: str, character: str, history: bool = False) -> str:
    """Makes sure every picture prompt describes the main character the same way. The scene comes first,
    because picture makers draw what comes first most faithfully; the character's look follows briefly.
    History videos (a topic with a reference pack, like Scouting) show the main character only where the
    script's visual names it: adding it everywhere floated a giant compass in front of marching Scouts."""
    character = (character or "").strip().rstrip(".")
    if not character or history:
        return visual
    key = " ".join(character.lower().split()[:4])
    return visual if key in visual.lower() else f"{visual.rstrip('.')}. The main character is {character}"


def caption_for(script) -> str:
    tags = " ".join("#" + h.strip().lstrip("#").replace(" ", "") for h in (script.hashtags or []) if h.strip())
    if "#shorts" not in tags.lower():
        tags = (tags + " #Shorts").strip()
    desc = (script.description or "").strip()
    from videobot.titles import clean_title
    script.title = clean_title(script.title, brain=False)  # never hashtags or emojis in a title (edits too)
    room = 1000 - len(script.title) - len(tags) - 10
    if len(desc) > room:
        desc = desc[:max(0, room - 1)].rstrip() + "…"
    return "\n\n".join(x for x in [f"🎬 {script.title}", desc, tags] if x)


def parse_caption(caption: str) -> tuple[str, str, list[str]]:
    """Gets (title, description, hashtags) back from a video's caption."""
    parts = [p.strip() for p in (caption or "").split("\n\n") if p.strip()]
    title = parts[0].removeprefix("🎬").strip() if parts else "Short"
    hashtags: list[str] = []
    if len(parts) > 1 and all(w.startswith("#") for w in parts[-1].split()):
        hashtags = [w.lstrip("#") for w in parts.pop().split()]
    return title, "\n\n".join(parts[1:]), hashtags


def video_keyboard(vid: str | None = None, youtube_link: str | None = None, channel: str = "") -> str:
    """The buttons under a video: publish to each channel (or watch it where it was posted), download, change."""
    if youtube_link:
        first = [{"text": f"▶️ Watch on {CHANNELS.get(channel, 'YouTube')}", "url": youtube_link}]
    else:
        first = [{"text": YT_BUTTON.format(name), "callback_data": f"yt:{key}"} for key, name in CHANNELS.items()]
    second = [{"text": DL_BUTTON, "callback_data": "dl"}]
    if vid:
        second.append({"text": EDIT_BUTTON, "callback_data": f"edit:{vid}"})
    return json.dumps({"inline_keyboard": [first, second]})


def channel_buttons(action: str) -> str:
    return json.dumps({"inline_keyboard": [[{"text": f"{CHANNELS[k]} channel", "callback_data": f"{action}:{k}"}
                                            for k in CHANNELS]]})


def video_id_of(message: dict | None) -> str | None:
    """Finds which saved video a message belongs to (from its buttons or from the "what to change" question)."""
    if not message:
        return None
    m = re.search(r'"edit:([0-9a-z]+)"', json.dumps(message.get("reply_markup") or {}))
    if not m:
        m = re.search(r"\(video ([0-9a-z]+)\)", message.get("text") or "")
    return m.group(1) if m else None


def ask_for_changes(chat_id: int, vid: str) -> None:
    try:
        tg("sendMessage", chat_id=chat_id, text=CHANGE_QUESTION.format(vid=vid),
           reply_markup=json.dumps({"force_reply": True, "input_field_placeholder": "What should I change?"}))
    except Exception as e:
        print(f"Could not ask for changes: {e}")


CHANGE_QUESTION = ("✏️ What should I change? Reply to this message, for example:\n"
                   "• make scene 3 funnier\n• use a female voice\n• make it shorter\n• change the ending\n"
                   "(video {vid})")


def handle(chat_id: int, text: str, confirmed: bool = False) -> None:
    text = (text or "").strip()
    if not text or text.startswith("/start") or text.startswith("/help"):
        if not WEBHOOK_UPDATE:  # the instant-replies helper already answered
            send(chat_id, HELP)
        return
    if text.startswith("/youtube"):
        named = [k for k in CHANNELS if k in text.lower()]
        if named:
            connect_youtube(chat_id, named[0])
        else:
            send(chat_id, "Which YouTube channel should I connect?", reply_markup=channel_buttons("yc"))
        return
    if text.startswith("/schedule"):
        send(chat_id, schedule_text())
        for name in SERIES_RES:
            send(chat_id, series_text(name))
        return
    for name, rx in SERIES_RES.items():
        if rx.search(text):
            handle_series(chat_id, text, name)
            return
    if PLAYLIST_RE.search(text):
        sort_playlists(chat_id)
        return
    if TRENDS_OFF_RE.search(text) or TRENDS_ON_RE.search(text):
        set_daily_trends(chat_id, not TRENDS_OFF_RE.search(text))
        return
    if TRENDS_RE.search(text) or is_trends_follow_up(text):
        show_trends(chat_id, text)
        return
    if text.startswith("/videos"):
        send(chat_id, ("🎞 Your recent videos:\n" + history_text() +
                       "\n\nScroll up to a video and use its buttons, or reply to it to change it.")
             if history() else "No videos yet. Send me a topic to make one!")
        return
    if not confirmed and STOP_RE.fullmatch(text):  # "stop", "cancel", "no": stop whatever is being made
        stop_everything(chat_id)
        return
    if len(re.sub(r"#\w+", "", text).strip()) < 3:
        send(chat_id, "Please send a topic, for example: Why octopuses are so smart")
        return
    from videobot.planner import plan_video

    answer = {"trends": "a list of trending Brain video ideas (or that none were found today)"}.get(last_answer(), "")
    plan = plan_video(text, history_text(), last_request_text(), answer)
    if not confirmed and plan.intent in ("stop", "change_current") and being_made(last_request()):
        change_current(chat_id, text, plan)
        return
    if not confirmed and plan.intent == "stop":
        stop_everything(chat_id)
        return
    if not confirmed and plan.intent == "change_current":
        plan.intent = "change_last"  # the video already finished, so change it
    if not confirmed and plan.intent == "retry" and retry_last(chat_id):
        return
    if not confirmed and plan.intent == "schedule":
        apply_schedule(chat_id, plan)
        return
    if not confirmed and plan.intent == "change_last" and history():
        handle_edit(chat_id, history()[0]["id"], text)
        return
    if not confirmed and plan.intent != "video":
        if plan.intent == "unclear":
            tg_quiet("sendMessage", chat_id=chat_id, text=CONFIRM_PREFIX + f"“{text[:300]}”",
                     reply_markup=json.dumps({"inline_keyboard": [[
                         {"text": "🎬 Yes, make it", "callback_data": "mk"},
                         {"text": "No", "callback_data": "no"}]]}))
        else:
            send(chat_id, plan.reply or "Send me a topic and I'll make a video about it. "
                                         "Send /videos to see your recent videos.")
        return
    from videobot import svg_art
    if not svg_art.available() and pictures_out() and not config.BACKUP_PICTURES:  # say so straight away
        save_for_later(chat_id, {"kind": "video", "text": text})
        return
    req = parse_request(text, plan)
    backup = backup_pictures()
    send(chat_id, f"🎬 Making your video: {req.topic}\n"
                  f"Voice: {req.voice} · Style: {req.style} · About {req.seconds}s"
                  + (f"\nYour wishes: {req.instructions}" if req.instructions else "")
                  + (BACKUP_NOTE if backup else "\nIt'll be here in about 5 minutes."))
    def job():
        script = write_for(req)
        from videobot.script_writer import LAST_WRITER
        print(f"Script written by {LAST_WRITER[0]}: {script.title}")
        from videobot.visual_refs import left_out
        if left_out():  # official marks with no official file, or looks that couldn't be confirmed
            send(chat_id, "ℹ️ Not shown in the pictures, because I couldn't use the official version: "
                          + ", ".join(left_out()))
        script = add_part(script, channel_for(req.topic, req.instructions, script.title), req.instructions, req.topic)
        make_and_send(chat_id, req, script, post=req.post)

    run_job(chat_id, job, later={"kind": "video", "text": text})


# ---- Google Trends: Brain video ideas linked to what people are searching for today ----

TRENDS_RE = re.compile(r"^\s*/trends?\b|\btrending\b.*\b(videos?|topics?|ideas?|brain)\b|"
                       r"\b(google )?trends?\b.*\b(ideas?|topics?|today)\b|"
                       # just "trends", "trends today", "show trends", or a typo like "trenda today" (K, Dec 20)
                       r"^\s*(show( me)?\s+|check\s+|any\s+)?(google\s+)?tre[nm]d\w{0,2}"
                       r"(\s+(for\s+)?(today|now|please|pls))?\s*[.!?]*\s*$", re.I)


TRENDS_OFF_RE = re.compile(r"\b(stop|no|turn off|switch off|don'?t use|without|disable)\b.{0,30}\b(google )?trend(s|ing)?\b", re.I)
TRENDS_ON_RE = re.compile(r"^\s*(please\s+)?(use|turn on|switch on|start|enable|bring back)\b.{0,30}\b(google )?trend(s|ing)?\b"
                          r".{0,30}\b(daily|schedule|again|back)\b", re.I)


def set_daily_trends(chat_id: int, on: bool) -> None:
    from videobot import schedule as sch
    sched = sch.load(STATE_DIR)
    sched["trends"] = on
    sch.save(STATE_DIR, sched)
    persist()
    send(chat_id, "📈 OK! Daily Brain videos will use a Google trend when one fits well." if on else
             "OK, daily videos will follow your list only, with no Google trends. "
             "Say \"use trends again for daily videos\" to turn them back on.")


def made_titles() -> list[str]:
    """Every Brain video made so far, by title and by the topic asked for: made in this chat (published or
    not), plus everything on the Brain channel, including videos waiting for their day (K, Dec 21)."""
    from videobot import youtube
    found = [t for h in history() + made_list()[::-1] for t in (h.get("title", ""), _topic_line(h.get("topic", "")))]
    try:
        found += json.loads(POSTED_FILE.read_text()).get("brain", {})
    except Exception:
        pass
    try:
        refresh = youtube.load_refresh_token(yt_token_file("brain"), TOKEN) if youtube.configured() else None
        if refresh:
            found += [v["title"] for v in youtube.all_uploads(refresh)]
    except Exception as e:
        print(f"Could not read the Brain channel's videos: {e}")
    out: dict[str, str] = {}
    for t in found:
        t = re.sub(r"#\w+|\|.*", "", t).strip()
        if t and channel_for(t) == "brain":
            out.setdefault(_title_key(t), t)
    return list(out.values())


LAST_ANSWER_FILE = STATE_DIR / "last_answer.json"  # what the bot last answered (not a video), for follow-ups
TRENDS_FOLLOW_UP_MINUTES = 30
TRENDS_FOLLOW_UP_RE = re.compile(r"\b(trend\w*|countr\w*|world|global|everywhere|other places|more places)\b", re.I)


def remember_answer(kind: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LAST_ANSWER_FILE.write_text(json.dumps({"kind": kind, "time": time.time()}))
    persist()


def last_answer(max_minutes: float = TRENDS_FOLLOW_UP_MINUTES) -> str:
    """The kind of the bot's last non-video answer ("trends"), if it was recent."""
    try:
        a = json.loads(LAST_ANSWER_FILE.read_text())
        return a["kind"] if time.time() - a.get("time", 0) < max_minutes * 60 else ""
    except Exception:
        return ""


def is_trends_follow_up(text: str) -> bool:
    """ "not just India, US, UK" or "check other countries" right after a trends answer is about trends,
    never a change to their last video."""
    from videobot.trends import geos_in
    return last_answer() == "trends" and bool(geos_in(text) or TRENDS_FOLLOW_UP_RE.search(text))


def trend_geos(text: str) -> list[str] | None:
    """Which countries to check: the usual list, plus any they named ("only Japan" checks just Japan)."""
    from videobot.trends import GEOS, geos_in
    named = geos_in(text or "")
    if named and re.search(r"\bonly\b|\bjust\b", text, re.I) and not re.search(r"\bnot (only|just)\b", text, re.I):
        return named
    return list(dict.fromkeys(list(GEOS) + named))


def show_trends(chat_id: int, text: str = "") -> None:
    """Today's Brain video ideas from Google Trends (many countries) and YouTube searches, each with a
    button to make it."""
    from videobot import trends
    geos = trend_geos(text)
    ideas = trends.brain_ideas(avoid=made_titles(), geos=geos)
    remember_answer("trends")
    places = len({t["geo"] for t in trends.LAST.get("trends", [])})
    if not ideas:
        send(chat_id, f"📈 I checked today's Google trends in {places} countries and what people search on "
                      "YouTube, and nothing links well to the brain, so I won't force it. Ask me again later, "
                      "or send me any topic.")
        return
    send(chat_id, f"📈 Today's Google trends ({places} countries) and YouTube searches, turned into Brain "
                  "video ideas. Tap one to make it:")
    for i in ideas:
        place = trends.where(i.trend)
        if trends.is_youtube_search(i.trend):
            lead = f"🔎 People are searching YouTube for \"{i.trend}\"."
        else:
            lead = f"🔥 \"{i.trend}\" is trending{' in ' + place if place else ''}."
        tg_quiet("sendMessage", chat_id=chat_id,
                 text=f"{lead}\n{i.why}\n\n{CONFIRM_PREFIX}“{i.idea}”",
                 reply_markup=json.dumps({"inline_keyboard": [[{"text": "🎬 Yes, make it", "callback_data": "mk"}]]}))


def trend_for_slot(done: dict) -> tuple[str, str]:
    """A trending Brain idea for a daily video, as (idea, trend), or ("", "") to use the next idea on the list."""
    from videobot import trends
    used = done.setdefault("trends_used", [])
    ideas = [i for i in trends.brain_ideas(avoid=made_titles() + [u["idea"] for u in used])
             if i.trend.lower() not in {u["trend"].lower() for u in used[-30:]}]
    if not ideas:
        return "", ""
    best = ideas[0]
    used.append({"trend": best.trend, "idea": best.idea, "time": time.time()})
    return best.idea, best.trend


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


BACKUP_NOTE = ("\nToday's free Cloudflare pictures are used up, so I'm using a slower free backup for the "
               "pictures. It'll be here in about 15 minutes.")


def backup_pictures() -> bool:
    """If Cloudflare's free pictures are used up, switch this run to the free backup service."""
    from videobot import svg_art
    if svg_art.available():  # Claude draws the pictures, so Cloudflare's allowance doesn't matter
        return False
    if pictures_out():
        from videobot.images import use_backup
        use_backup()
        return True
    return False


def mark_pictures_out() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    PICTURES_OUT_FILE.write_text(str(int(time.time())))


def pictures_out() -> bool:
    """True while Cloudflare's free pictures are used up. Cloudflare doesn't reliably reset at midnight
    UTC (it is often about a day after they ran out), so once they ran out, ask Cloudflare each time."""
    try:
        since = float(PICTURES_OUT_FILE.read_text().strip())
    except (OSError, ValueError):
        return False  # never ran out (or an old file from before this change)
    if time.time() - since > 30 * 3600:
        back = True
    else:
        from videobot.images import cloudflare_has_pictures
        back = cloudflare_has_pictures()
    if back:
        PICTURES_OUT_FILE.write_text("")  # empty, so the saved copy is replaced too
        persist()
    return not back


def queue() -> list[dict]:
    try:
        return json.loads(QUEUE_FILE.read_text())
    except Exception:
        return []


QUEUE_QUESTION = ("📅 Today's free pictures are used up (Cloudflare gives about 6 to 10 videos' worth a day, "
                  "and they come back about a day after they run out). "
                  "Should I make this automatically as soon as they're back?\n")


def save_for_later(chat_id: int, later: dict) -> None:
    """Asks whether to make the request after the reset. It is only saved if they tap Yes."""
    text = QUEUE_QUESTION + f"“{later.get('text', '')[:300]}”"
    if later.get("kind") == "edit":
        text += f"\n[change of video {later['vid']}]"
    tg_quiet("sendMessage", chat_id=chat_id, text=text, reply_markup=json.dumps({"inline_keyboard": [[
        {"text": "✅ Yes, make it when they're back", "callback_data": "q"}, {"text": "No", "callback_data": "no"}]]}))


def add_to_queue(chat_id: int, question: str) -> None:
    m = re.search(r"“(.+)”", question or "", re.S)
    if not m:
        send(chat_id, "Sorry, I couldn't read that request. Please send it again tomorrow.")
        return
    item = {"kind": "video", "text": m.group(1), "chat_id": chat_id, "date": today()}
    e = re.search(r"\[change of video ([0-9a-z]+)\]", question)
    if e:
        item.update(kind="edit", vid=e.group(1))
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    QUEUE_FILE.write_text(json.dumps(queue() + [item], ensure_ascii=False))
    persist()
    send(chat_id, "📅 Saved! I'll make it as soon as the free pictures are back and send it here.")


def run_queue() -> int:
    """Makes the saved requests once the free pictures have reset. Returns how many were started."""
    items = queue()
    ready = list(items)
    if not ready or pictures_out():
        return 0
    QUEUE_FILE.write_text(json.dumps([q for q in items if q not in ready], ensure_ascii=False))
    persist()
    for q in ready:
        print(f"Making a saved request: {q}")
        send(q["chat_id"], f"⏰ The free pictures are back! Making the video you asked for: \"{q.get('text', '')[:80]}\"")
        if q.get("kind") == "edit":
            handle_edit(q["chat_id"], q["vid"], q["text"], announce=False)
        else:
            handle(q["chat_id"], q["text"], confirmed=True)
    return len(ready)


# ---- Daily videos from an idea list ----

def schedule_text(intro: str = "") -> str:
    from videobot import schedule as sch

    sched, done = sch.load(STATE_DIR), sch.load_done(STATE_DIR)
    left = sch.ideas_left(sched, done)
    if not sched.get("ideas") and not sched.get("times"):
        return ("🗓 No daily videos planned yet. Send me a list of ideas and a time, for example:\n"
                "Daily videos at 6 pm:\n1. Why cats purr\n2. How volcanoes work\n3. The story of chess")
    times = ", ".join(sch.pretty_time(t) for t in sched.get("times", []))
    lines = [intro] if intro else []
    if sched.get("paused"):
        lines.append(f"⏸ Daily videos are paused. {len(left)} idea(s) waiting. Say \"start daily videos\" to continue.")
    else:
        lines.append(f"🗓 A video every day at {times} (India time). {len(left)} idea(s) waiting.")
        nxt = sch.next_slots(sched, done, count=5)
        if nxt:
            lines.append("Coming up:\n" + "\n".join(f"• {sch.pretty(k)}: {i}" for k, i in nxt))
        elif not left:
            lines.append("The list is empty, so nothing is planned. Send more ideas anytime.")
    if sched.get("trends", True):
        lines.append("📈 On days when something trending on Google links well to the brain, the Brain video "
                     "uses that instead, and your list idea moves to the next day. Say \"stop using trends\" "
                     "to turn this off. Send /trends to see today's trending ideas.")
    lines.append("Each video comes here about 2 hours before it goes live, so you can watch it first. "
                 "Send /schedule to see this again.")
    missing = [n for k, n in CHANNELS.items()
               if not yt_token_file(k).exists() or not yt_token_file(k).read_bytes().strip()]
    if missing:
        lines.append(f"⚠️ The {' and '.join(missing)} channel isn't connected, so I can't post those videos "
                     "(Scout and Guide ideas go to Scout, the rest to Brain). Send /youtube to connect.")
    return "\n\n".join(lines)


def apply_schedule(chat_id: int, plan) -> None:
    from videobot import schedule as sch

    sched = sch.load(STATE_DIR)
    action = plan.schedule_action
    ideas = [i.strip() for i in plan.ideas if i and i.strip()]
    times = sch.clean_times(plan.times)
    if action == "show":
        send(chat_id, schedule_text())
        return
    if action == "pause":
        sched["paused"] = True
    elif action == "resume":
        sched["paused"] = False
    elif action == "clear":
        done = sch.load_done(STATE_DIR)
        sched["ideas"] = [i for i in sched.get("ideas", []) if i in sch.used_ideas(done)]
    else:
        if action == "replace":
            done = sch.load_done(STATE_DIR)
            sched["ideas"] = [i for i in sched.get("ideas", []) if i in sch.used_ideas(done)]
        if action in ("add", "replace"):
            if not ideas:
                send(chat_id, "Which ideas should I make? Send them as a list, one per line.")
                return
            sched["ideas"] = sched.get("ideas", []) + [i for i in ideas if i not in sched.get("ideas", [])]
            sched["paused"] = False
        if times:
            sched["times"] = times
            sched["since"] = time.time()
        elif action == "times":
            send(chat_id, "What time should they go live? For example: 6 pm, or 9 am and 6 pm.")
            return
        if not sched.get("times"):
            sched["times"] = ["18:00"]
            sched["since"] = time.time()
    sched.update(chat_id=chat_id, tz=sch.TZ)
    sch.save(STATE_DIR, sched)
    persist()
    intro = {"pause": "⏸ OK, daily videos are paused.", "resume": "▶️ Daily videos are back on.",
             "clear": "🗑 OK, I removed the ideas that weren't made yet."}.get(action, "✅ Saved!")
    if action in ("add", "replace") and not plan.times:
        intro += " I'll post at 6 PM India time unless you tell me another time."
    send(chat_id, schedule_text(intro))


def run_schedule() -> int:
    """Makes the next scheduled video when its time is near. Runs only in the regular checks, so it never
    slows down instant videos. Returns 1 if it made one."""
    from videobot import schedule as sch
    from videobot.images import PictureError

    sched, done = sch.load(STATE_DIR), sch.load_done(STATE_DIR)
    due = sch.due_slot(sched, done)
    if not due:
        return 0
    key, idea = due
    chat_id = sched["chat_id"]
    slots = done.setdefault("slots", {})
    trend = ""
    if key not in slots and sched.get("trends", True) and channel_for(idea) == "brain":
        try:  # a Brain idea linked to today's Google trends goes first; the list idea waits for the next slot
            trend_idea, trend = trend_for_slot(done)
            if trend_idea:
                print(f"Using a trending idea instead of \"{idea}\": {trend} -> {trend_idea}")
                idea = trend_idea
        except Exception as e:
            print(f"Trends: {e}")
    slot = slots.setdefault(key, {"idea": idea, "state": "trying", "tries": 0})
    if trend:
        slot["trend"] = trend
    at = sch.slot_time(key, sched.get("tz", sch.TZ))
    print(f"Scheduled video for {key}: {idea}")
    backup_pictures()  # if Cloudflare is out, the slower free backup makes the pictures
    slot["tries"] = slot.get("tries", 0) + 1
    sch.save_done(STATE_DIR, done)
    persist()
    try:
        link, vid = make_scheduled(chat_id, idea, key, at)
        slot.update(state="made", link=link or "", vid=vid or "", made=time.time())
        if not sch.ideas_left(sched, done):
            send(chat_id, "🗓 That was the last idea on your list. Send more ideas anytime and I'll keep going.")
    except PictureError as e:
        print(e)
        if e.quota_used_up:
            mark_pictures_out()
            if not slot.get("told_out"):
                slot["told_out"] = True
                send(chat_id, f"🗓 Today's free pictures ran out and the backup is busy, so the video for {sch.pretty(key)} "
                              f"(\"{idea}\") will be made as soon as they're back.")
        elif slot["tries"] >= sch.MAX_TRIES:
            slot["state"] = "skipped"
            send(chat_id, f"⚠️ I couldn't make the pictures for the {sch.pretty(key)} video (\"{idea}\"), "
                          "so I skipped it. The next idea will be made as planned.")
    except Exception as e:
        traceback.print_exc()
        if slot["tries"] >= sch.MAX_TRIES:
            slot["state"] = "skipped"
            send(chat_id, f"⚠️ I couldn't make the {sch.pretty(key)} video (\"{idea}\"): {str(e)[:300]}\n"
                          "I skipped it. The next idea will be made as planned.")
    sch.save_done(STATE_DIR, done)
    persist()
    return 1


def make_scheduled(chat_id: int, idea: str, key: str, at: datetime) -> tuple[str | None, str | None]:
    """Makes the video for one idea, sends it here, and uploads it to go live at its time."""
    from videobot import schedule as sch
    from videobot.planner import plan_video

    plan = plan_video(idea, history_text())
    req = parse_request(idea, plan)
    script = write_for(req)
    script = add_part(script, channel_for(idea, req.topic), req.instructions, f"{idea} {req.topic}")
    trend = sch.load_done(STATE_DIR).get("slots", {}).get(key, {}).get("trend", "")
    intro = f"🗓 Your scheduled video for {sch.pretty(key)}."
    if trend:
        intro += f"\n📈 Picked because \"{trend}\" is trending on Google today. Your list idea is kept for next time."
    sent = make_and_send(chat_id, req, script, intro=intro)
    if not sent:
        raise RuntimeError("the video was too big to send")
    return post_to_youtube(chat_id, sent, channel_for(idea, req.topic), publish_at=at), video_id_of(sent)


# ---- Series (Morse code Shorts): one a day, ready for review the evening before (K, Dec 15) ----

MORSE_RE = re.compile(r"^\s*/morse\b|\b(pause|resume|restart|continue|stop)\s+(the\s+|my\s+|daily\s+)*morse\b", re.I)
# The Scout & Guide history Shorts (K, Dec 18): /scout, "pause Scout history", "resume Scout".
SCOUT_RE = re.compile(r"^\s*/(scout|history)\b|\b(pause|resume|restart|continue|stop)\s+(the\s+|my\s+|daily\s+)*"
                      r"(scout|history)\b", re.I)
# The daily Brain fact Shorts (K, Dec 28): "/brain" makes the next one now, "/brain list" shows the plan.
BRAIN_RE = re.compile(r"^\s*/brain\b|\b(pause|resume|restart|continue|stop)\s+(the\s+|my\s+|daily\s+)*brain\b", re.I)
SERIES_RES = {"morse": MORSE_RE, "scout": SCOUT_RE, "brain": BRAIN_RE}
SAY = {"morse": "Morse", "scout": "Scout", "brain": "Brain"}  # the word K uses to pause or resume each series


ICON = {"morse": "📡", "scout": "⚜️", "brain": "🧠"}


def series_text(name: str = "morse") -> str:
    from videobot import schedule as sch

    cfg = sch.SERIES[name]
    sched, done = sch.load(STATE_DIR), sch.load_done(STATE_DIR)
    ideas = sch.series_ideas(name)
    slots = done.get("series", {}).get(name, {}).get("slots", {})
    made = sum(1 for x in slots.values() if x.get("state") == "posted")
    if sch.series_paused(sched, name):
        return (f"⏸ The {cfg['name']} Shorts are paused ({made} of {len(ideas)} posted). "
                f"Say \"resume {SAY[name]}\" to carry on.")
    where = f"in the \"{cfg['playlist']}\" playlist" if cfg.get("playlist") else \
        f"on the {CHANNELS.get(cfg['channel'], cfg['channel'])} channel"
    lines = [f"{ICON.get(name, '📡')} {cfg['name']} Shorts: {sch.how_often(name)}, at {sch.pretty_time(cfg['time'])} (India time) "
             f"{where}. {made} of {len(ideas)} posted so far."]
    if cfg.get("days_before", 1):
        lines.append(f"Each one comes here by {sch.pretty_time(cfg['review_by'])} the day before. To change it, tap "
                     "\"Make changes\" under it, and the changed video is the one that goes live.")
    else:
        lines.append(f"Each one is made at {sch.pretty_time(cfg['make_from'])} and comes here first. To change it, tap "
                     f"\"Make changes\" under it before {sch.pretty_time(cfg['post_from'])}, and the changed video is "
                     "the one that goes live.")
    nxt = sch.series_coming(sched, done, name)
    if nxt:
        lines.append("Coming up:\n" + "\n".join(f"• {sch.pretty_day(k)}: {i}" for k, i in nxt))
    elif sch.series_next(done, name) is None:
        lines.append("All the Shorts on the list are done.")
    now_cmd = f"/{cfg['command']}" if name == "brain" else f"/{cfg['command']} now"
    lines.append(f"Say \"pause {SAY[name]}\" to stop for a while, or \"{now_cmd}\" to make the next one "
                 "straight away.")
    return "\n\n".join(lines)


def handle_series(chat_id: int, text: str, name: str = "morse") -> None:
    from videobot import schedule as sch

    cfg = sch.SERIES[name]
    what = f"{cfg['name']} Short"
    low = text.lower()
    if re.search(r"\b(pause|stop|off)\b", low):
        sched = sch.load(STATE_DIR)
        sched.setdefault("series", {}).setdefault(name, {})["paused"] = True
        sch.save(STATE_DIR, sched)
        persist()
        send(chat_id, f"⏸ OK, the {cfg['name']} Shorts are paused. Say \"resume {SAY[name]}\" to carry on.")
        return
    if re.search(r"\b(resume|restart|start|continue|on)\b", low):  # "resume Morse", "/morse on"
        sched = sch.load(STATE_DIR)
        sched.setdefault("series", {}).setdefault(name, {})["paused"] = False
        sch.save(STATE_DIR, sched)
        persist()
        send(chat_id, series_text(name))
        return
    if re.search(r"^\s*/\w+\s+(hold|wait)\b", low):  # K checks it first (K, Dec 16): no automatic upload
        done = sch.load_done(STATE_DIR)
        slots = sch.series_state(done, name)["slots"]
        coming = sorted(k for k, v in slots.items() if v.get("state") in ("ready", "trying"))
        if not coming:
            send(chat_id, f"There's no {what} waiting to go live.")
            return
        slots[coming[0]]["hold"] = True
        sch.save_done(STATE_DIR, done)
        persist()
        send(chat_id, f"⏸ OK, {sch.pretty_day(coming[0])}'s {what} won't be uploaded by itself. When you're happy "
                      f"with it, tap \"Publish to {CHANNELS.get(cfg['channel'], cfg['channel'])}\" under it.")
        return
    if re.search(r"^\s*/\w+\s+(redo|again|remake)\b", low):  # make the coming Short again from scratch
        send(chat_id, f"{ICON[name]} Making the coming {what} again from scratch. It'll be here in about 20 minutes.")
        run_series(force=name, chat_id=chat_id, redo=True)
        return
    # A bare "/brain" makes the next Brain Short now (K, Dec 28); "/brain list" shows the plan.
    if re.search(r"^\s*/\w+\s+(now|next|make)\b", low) or (name == "brain" and re.fullmatch(r"\s*/brain\s*", low)):
        send(chat_id, f"{ICON[name]} Making the next {what} now. It'll be here in about 20 minutes.")
        run_series(force=name, chat_id=chat_id)
        return
    send(chat_id, series_text(name))


def owner_chat() -> int | None:
    """The owner's chat (in a private chat it's the same number as their Telegram user id)."""
    try:
        return int(OWNER_FILE.read_text().strip())
    except Exception:
        return int(sorted(ALLOWED)[0]) if ALLOWED and sorted(ALLOWED)[0].isdigit() else None


def run_series(force: str = "", chat_id: int | None = None, redo: bool = False) -> int:
    """Makes a series video the evening before its day, and uploads the latest version (with any changes) on
    the day, set to go live at the series time. `force` makes the next one straight away. Returns 1 if it did
    something."""
    from videobot import schedule as sch
    from videobot.images import PictureError

    sched, done = sch.load(STATE_DIR), sch.load_done(STATE_DIR)
    chat_id = chat_id or sched.get("chat_id") or owner_chat()
    if not chat_id:
        return 0
    for name, cfg in sch.SERIES.items():
        state = sch.series_state(done, name)
        for slot in state["slots"].values():  # K published it by hand (maybe before this code knew to note it)
            if slot.get("state") == "ready" and slot.get("msg"):
                link = already_posted(cfg["channel"], parse_caption(slot["msg"].get("caption", ""))[0])
                if link and link != slot.get("replaces"):  # not the old version this one takes over from
                    slot.update(state="posted", link=link)
                    sch.save_done(STATE_DIR, done)
                    persist()
        parts = sch.series_parts(name)
        if any(parts):  # topics whose Part K already published (by hand, or before the series) are skipped
            posted = scout_posted_part(cfg["channel"])
            done_n = sorted(i for i, p in enumerate(parts) if p is not None and p <= posted)
            old = [d for d, s in state["slots"].items() if s.get("state") == "trying" and s.get("n") in done_n
                   and not s.get("replaces") and time.time() - s.get("started", 0) > 45 * 60]
            for d in old:  # this topic is on YouTube already (Dec 22: Part 15 was made twice); make the next one
                del state["slots"][d]
            if old or done_n != state.get("published", []):
                state["published"] = done_n
                sch.save_done(STATE_DIR, done)
                persist()
        for day in sorted(state["slots"]):  # made before this day went to the other series (K, Dec 28)
            if state["slots"][day].get("state") != "ready" or day not in sch.off_days(name) \
                    or day < datetime.now(ZoneInfo(sch.TZ)).date().isoformat():
                continue
            to = next_series_day(name, done)
            if to:
                state["slots"][to] = state["slots"].pop(day)
                sch.save_done(STATE_DIR, done)
                persist()
                send(chat_id, f"{ICON[name]} The {cfg['name']} Short I made for {sch.pretty_day(day)} now goes live on "
                              f"{sch.pretty_day(to)} at {sch.pretty_time(cfg['time'])}, so there's one Scout Short a day.")
        if "since" not in state:  # the series starts now: the first video is for a day K can review before
            state["since"] = time.time()
            sch.save_done(STATE_DIR, done)
            persist()
    due = sch.series_due(sched, done, now=datetime.now(ZoneInfo(sch.TZ)).timestamp())
    before_redo = None
    if force:
        mk = next((d for d in due if d[0] == "make" and d[1] == force), None)
        slots = sch.series_state(done, force)["slots"]
        ready = sorted(k for k, v in slots.items() if v.get("state") == "ready")
        now = datetime.now(ZoneInfo(sch.TZ))
        uploaded = sorted(k for k, v in slots.items() if v.get("state") == "posted" and v.get("link") and now < sch._at(
            datetime.strptime(k, "%Y-%m-%d").date(), sch.SERIES[force]["time"]) - timedelta(hours=1))
        if redo and uploaded and (not ready or uploaded[0] < ready[0]):
            # Already on YouTube, waiting for its time (K, Dec 23): the old one stays set to go live until the
            # new one is uploaded, so the day is never left empty.
            old = slots[uploaded[0]]
            before_redo = dict(old)
            old.update(state="trying", tries=0, replaces=old["link"])
            mk = ("make", force, uploaded[0], old["n"])
        elif redo and ready:  # the coming Short, made again; the new one replaces it
            old = slots[ready[0]]
            live = sch._at(datetime.strptime(ready[0], "%Y-%m-%d").date(), sch.SERIES[force]["time"])
            if datetime.now(ZoneInfo(sch.TZ)) < live - timedelta(hours=1):
                mk = ("make", force, ready[0], old["n"])
                old.update(state="trying", tries=0)  # a hold stays on the remade one
            else:  # its day has passed (K skipped it): it moves to the next free day, hold and all
                old["state"] = "skipped"
                day = next_series_day(force, done)
                if day:
                    slots[day] = {"n": old["n"], "state": "trying", "tries": 0, "hold": bool(old.get("hold"))}
                    mk = ("make", force, day, old["n"])
        if not mk:
            day, n = next_series_day(force, done), sch.series_next(done, force)
            if n is None or not day:
                send(chat_id, f"{ICON[force]} There's no {sch.SERIES[force]['name']} Short left to make. All the ones "
                              "on the list are done.")
                return 0
            mk = ("make", force, day, n)
        due = [mk] + [d for d in due if d[0] == "post"]
    did = 0
    for what, name, day, n in due:
        cfg = sch.SERIES[name]
        slot = sch.series_state(done, name)["slots"].setdefault(day, {"n": n, "state": "trying", "tries": 0})
        live = sch._at(datetime.strptime(day, "%Y-%m-%d").date(), cfg["time"])
        if what == "post":
            if not signed_in(cfg["channel"]):  # doesn't use up a try: it uploads by itself once K has signed in
                print(f"Series {name}: {day}'s upload waits for a YouTube sign-in ({cfg['channel']})")
                continue  # check_signins asks for it
            slot["post_tries"] = slot.get("post_tries", 0) + 1
            link = post_to_youtube(chat_id, slot["msg"], cfg["channel"], publish_at=live)
            if link:
                slot.update(state="posted", link=link)
            elif slot["post_tries"] >= sch.MAX_TRIES:
                send(chat_id, f"⚠️ I couldn't upload today's {cfg['name']} Short. Scroll up to it and tap "
                              f"\"Publish to {CHANNELS.get(cfg['channel'], cfg['channel'])}\" to post it now.")
            sch.save_done(STATE_DIR, done)
            persist()
            did = 1
            continue
        if did:
            continue  # one video per run, so a run never takes too long
        if name in WAIT_FOR_PICTURES and pictures_out():
            # Storybook pictures only come from Cloudflare (never Claude's drawings, Dec 14 and 19), so wait for
            # them without writing the script yet (that would use the Claude plan for nothing).
            print(f"Series {name}: waiting for Cloudflare's free pictures before making the video for {day}")
            continue
        idea = sch.series_ideas(name)[slot["n"]]
        print(f"Series {name}: making the video for {day}: {idea}")
        backup_pictures()
        slot["tries"] = slot.get("tries", 0) + 1
        slot.update(state="trying", n=n, started=time.time())
        sch.save_done(STATE_DIR, done)
        persist()
        try:
            sent = make_series_video(chat_id, name, idea, day, live)
            slot.update(state="ready", vid=video_id_of(sent) or "", msg=keep_message(sent), made=time.time())
            if sch.series_next(done, name) is None:  # the list is planned about two weeks ahead (K, Dec 17)
                send(chat_id, f"{ICON[name]} That was the last {cfg['name']} Short on the plan. Ask me to plan the "
                              "next ones and I'll add them.")
        except PictureError as e:
            print(e)
            if e.quota_used_up:
                mark_pictures_out()
                # Waiting for the free pictures doesn't use up a try: a later run makes it once they are back
                # (they come back about 24 hours after running out), as long as it's before its live time.
                slot["tries"] -= 1
                slot["state"] = "trying"
                slot["started"] = 0
            if slot["tries"] >= sch.SERIES_TRIES:
                slot["state"] = "skipped"
                send(chat_id, f"⚠️ I couldn't make the pictures for {sch.pretty_day(day)}'s {cfg['name']} Short, so "
                              "there's none that day. The same Short will be made for its next day.")
        except Exception as e:
            traceback.print_exc()
            if slot["tries"] >= sch.SERIES_TRIES:
                slot["state"] = "skipped"
                send(chat_id, f"⚠️ I couldn't make {sch.pretty_day(day)}'s {cfg['name']} Short: {str(e)[:300]}\n"
                              "The same Short will be made for its next day.")
            elif force:  # K asked for it and was told "about 20 minutes": never leave that unanswered
                send(chat_id, f"⚠️ I couldn't make {sch.pretty_day(day)}'s {cfg['name']} Short just now: "
                              f"{str(e)[:300]}\nI'll try again by myself later. "
                              f"Or send /{name} now to try again yourself.")
        if before_redo and slot["state"] != "ready":  # the remake failed: the version on YouTube still goes live
            slot.clear()
            slot.update(before_redo)
            send(chat_id, f"The {cfg['name']} Short that's already uploaded for {sch.pretty_day(day)} stays as it is.")
        sch.save_done(STATE_DIR, done)
        persist()
        did = 1
    warn_running_low(chat_id, sched, done)
    return did


def warn_running_low(chat_id: int, sched: dict, done: dict) -> None:
    """Tells K once when a series is down to its last few topics (K, Dec 28), in time to plan more."""
    from videobot import schedule as sch
    for name, cfg in sch.SERIES.items():
        left = sch.series_running_low(sched, done, name)
        if not left:
            continue
        ideas, parts = sch.series_ideas(name), sch.series_parts(name)
        lines = [f"• Part {parts[ideas.index(i)]}: {i}" if parts[ideas.index(i)] else f"• {i}" for i in left]
        count = f"Only {len(left)} {cfg['name']} topics are" if len(left) > 1 else f"Only 1 {cfg['name']} topic is"
        send(chat_id, f"{ICON[name]} {count} left on the list:\n" + "\n".join(lines) +
             "\n\nTo keep the Shorts going, ask Claude in your Video Bot project to plan the next ones.")
        sch.series_state(done, name)["low_told"] = len(ideas)
        sch.save_done(STATE_DIR, done)
        persist()


def scout_posted_part(channel: str) -> int:
    """The last Part number published on this channel (0 if none is known yet)."""
    try:
        return int(json.loads(PARTS_FILE.read_text()).get(f"{channel}_posted", 0))
    except Exception:
        return 0


WAIT_FOR_PICTURES = {"scout"}  # series whose pictures are Storybook (Cloudflare only)


def next_series_day(name: str, done: dict) -> str | None:
    """The first day that has no video yet and whose upload time hasn't passed (for "/morse now")."""
    from videobot import schedule as sch
    cfg = sch.SERIES[name]
    slots = done.get("series", {}).get(name, {}).get("slots", {})
    now = datetime.now(ZoneInfo(sch.TZ))
    for k in range(0, 30):
        day = now.date() + timedelta(days=k)
        if day.isoformat() in slots and slots[day.isoformat()].get("state") != "skipped":
            continue
        if day.isoformat() in done.get("taken", {}).get(name, []) or day.isoformat() in sch.off_days(name):
            continue
        if now < sch._at(day, cfg["time"]) - timedelta(hours=1):  # asked for now (K, Dec 16): the very next day
            return day.isoformat()
    return None


def keep_message(sent: dict) -> dict:
    """The parts of a sent video message needed to upload it later (Telegram keeps the file)."""
    return {"message_id": sent.get("message_id"), "caption": sent.get("caption", ""),
            "video": {"file_id": (sent.get("video") or sent.get("document") or {}).get("file_id")},
            "reply_markup": sent.get("reply_markup") or {}}


def make_series_video(chat_id: int, name: str, idea: str, day: str, live: datetime) -> dict:
    from videobot import schedule as sch

    cfg = sch.SERIES[name]
    ideas = sch.series_ideas(name)
    k = ideas.index(idea) if idea in ideas else -1
    idea = sch.series_topic(name, idea)
    req = parse_request(idea)  # no planner needed: the topic's own notes pick the voice and style
    if cfg.get("seconds"):
        req.seconds = cfg["seconds"]
    req.instructions = series_wishes(ideas, k) if name == "morse" else \
        brain_wishes(ideas, k) if name == "brain" else history_wishes(name, k)
    script = write_for(req)
    script = add_part(script, cfg["channel"], req.instructions, req.topic)
    if name == "morse" and "morse" not in f"{script.title} {script.description}".lower():  # filed in the Morse playlist
        script.description += " Learn Morse code with us, one Short a day."
    intro = (f"{ICON.get(name, '📡')} Your {cfg['name']} Short for {sch.pretty_day(day)}. It goes live by itself at "
             f"{sch.pretty_time(cfg['time'])} that day. Want anything changed? Tap \"Make changes\" under it"
             + (f" before {sch.pretty_time(cfg['post_from'])}" if not cfg.get("days_before", 1) else "")
             + ", and the changed video is the one that goes live.")
    sent = make_and_send(chat_id, req, script, intro=intro)
    if not sent:
        raise RuntimeError("the video was too big to send")
    return sent


def brain_wishes(ideas: list[str], k: int) -> str:
    """Brain fact Shorts from K's list: only this Short's fact (the usual Brain notes and winning formula apply)."""
    if k < 0:
        return ""
    out = ["This Short is one of a daily Brain fact series. Cover ONLY this Short's fact."]
    if k + 1 < len(ideas):
        out.append(f"The next Short is: {ideas[k + 1]}. Don't cover it.")
    return " ".join(out)


def history_wishes(name: str, k: int) -> str:
    """Scout & Guide history: the Short's Part number (topic N of K's list is Part N) and where it sits in the
    story, so it covers only its own topic. The usual Scout notes still apply (Storybook pictures, voice by
    story, places and people that match the time and place, official emblems, the fact check)."""
    from videobot import schedule as sch
    ideas, parts = sch.series_ideas(name), sch.series_parts(name)
    if k < 0:
        return ""
    out = []
    if parts[k]:
        out.append(f"This is Part {parts[k]} of the daily Scout & Guide history series.")
    out.append("Cover ONLY this Short's topic, as one gripping true story set in its own place and time.")
    if k:
        out.append(f"The Short before this one was: {ideas[k - 1]}. Don't retell it.")
    if k + 1 < len(ideas):
        out.append(f"The next Short is: {ideas[k + 1]}. Don't cover it yet.")
    if re.search(r"\bstory\b.*\btold\b|\blegend\b", ideas[k], re.I):
        out.append("This is a story Baden-Powell told, not a proven fact: say so plainly, and tell it as his story.")
    return " ".join(out)


# A different place, time of day and way of signalling for each Morse Short, in turn. On 22 Dec the A, N and M
# Shorts were still at 0 views after YouTube's own problem was fixed: nearly every Short since the SOS one
# opened on the same night camp, torch and curly-haired girl, so they looked like copies of each other.
MORSE_PLACES = [
    "a rocky mountain ridge in bright morning sun, one patrol signalling to another with a small mirror",
    "a rainy city street in the daytime, a friend blinking a bicycle lamp from a window across the road",
    "thick white fog on a green hiking trail in the daytime, with whistle blasts",
    "a snowy forest in pale winter daylight, knocking on a hollow tree trunk with a stick",
    "a lighthouse on a stormy coast at orange sunset, its lamp blinking to a small boat",
    "a wide golden desert at midday, a hike team blinking a car's headlights from far away",
    "a busy train ride through green hills in the afternoon, tapping on the seat to a friend",
    "a sunny beach in the morning, two teams signalling with one flag held left or right",
    "a cosy radio room with a brass Morse key and headphones on a rainy afternoon",
    "a steep cave entrance in daylight, tapping on the rock to a friend further inside",
]
MORSE_HEROES = [
    "a South Asian boy with glasses and short straight hair", "a blonde White girl with two plaits",
    "a Black African boy with very short hair", "an East Asian girl with a short black bob",
    "a Latino boy with wavy brown hair", "a Middle Eastern girl in a plain headscarf",
    "a red-haired White boy with freckles",
]


def series_wishes(ideas: list[str], k: int) -> str:
    """Where this Short sits in the series, so it covers only its own idea (the first test Short, Dec 16,
    taught E and T although it was the "What is Morse code?" intro)."""
    if k < 0:
        return ""
    out = ["This Short is one of a daily series. Cover ONLY this Short's idea, in the style K liked best (the "
           "torch-and-SOS Short): a gripping you-are-there moment, the new letters taught with a tap-along, then a "
           "\"can you read it?\" quiz with a countdown and the answer.",
           f"SETTING: unless this idea names its own place, the whole Short happens in {MORSE_PLACES[k % len(MORSE_PLACES)]}. "
           f"The main character is {MORSE_HEROES[k % len(MORSE_HEROES)]}, about 13. Earlier Shorts looked alike, so do NOT "
           "use a night camp, a dark lake, a torch beam across water or a campfire, and don't open with a light "
           "blinking across something.",
           "TITLE: promise something the viewer can do or find out (\"Read Your First Word in Seconds\", \"How to "
           "Say Hi Without a Sound\"). Never \"X in Morse Code: ...\" or \"Learn X\".",
           "ENDING: ask a question that only fits this story. Not \"What word would you flash back?\"."]
    if k:
        out.append("Earlier Shorts already covered: " + "; ".join(ideas[:k]) + ". Don't repeat them: SOS, S and O "
                   "were already taught, so don't build this Short around SOS again. Letters taught before are never "
                   "taught or explained again (K, Dec 18: E and T kept coming back in every Short); they only appear "
                   "briefly inside a quiz word. Spend the Short on this Short's new letter.")
    if k + 1 < len(ideas):
        out.append(f"Don't teach what comes next yet (the next Short is: {ideas[k + 1]}). "
                   "In the Morse scenes, only use letters already taught or taught in this Short.")
    return " ".join(out)


# When a published video goes live, whatever time K taps Publish (K, Dec 17). Morse Shorts: see SERIES.
GO_LIVE = {"brain": "19:30"}


def next_at(hhmm: str) -> datetime:
    """The next time it's hhmm in India (today, or tomorrow if that's less than 15 minutes away or past)."""
    from videobot import schedule as sch
    now = datetime.now(ZoneInfo(sch.TZ))
    at = sch._at(now.date(), hhmm)
    return at if now < at - timedelta(minutes=15) else at + timedelta(days=1)


def taken_days(lineup: str) -> set[str]:
    """Days (India time) that already have a video going live in this line-up ("brain" or "morse"): uploads
    scheduled earlier, plus the days the Morse plan has already made or posted a Short for."""
    from videobot import schedule as sch
    done = sch.load_done(STATE_DIR)
    days = set(done.get("taken", {}).get(lineup, [])) | sch.off_days(lineup)
    if lineup in sch.SERIES:
        slots = done.get("series", {}).get(lineup, {}).get("slots", {})
        days |= {k for k, v in slots.items() if v.get("state") in ("trying", "ready", "posted")}
    return days


def youtube_days_safe(channel: str) -> set[str]:
    try:
        return set(youtube_days(channel))
    except Exception as e:
        print(f"Could not read the {channel} channel's go-live days: {e}")
        return set()


def next_free(lineup: str, at: datetime, extra: set[str] | None = None) -> datetime:
    """`at`, or the same time on the next day with nothing going live in this line-up (K, Dec 17: one video a
    day; another one moves to the next free day, and the Morse plan moves along after it)."""
    taken = taken_days(lineup) | (extra or set())
    while at.date().isoformat() in taken:
        at += timedelta(days=1)
    return at


def claim_free(lineup: str, at: datetime) -> datetime:
    """`at`, or the next day after it that no other run has reserved for this line-up."""
    from videobot import projects
    for _ in range(60):
        if at.date().isoformat() not in taken_days(lineup) and \
                projects.claim_day(lineup, at.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()):
            return at
        at += timedelta(days=1)
    return at


def youtube_days(channel: str) -> dict[str, list[dict]]:
    """Day (India time) -> the channel's videos waiting to go live that day, read from YouTube itself, so a day
    counts as taken even when the bot's memory missed an upload (two runs saved it at once, Dec 21)."""
    from videobot import youtube
    refresh = youtube.load_refresh_token(yt_token_file(channel), TOKEN) if youtube.configured() else None
    if not refresh:
        return {}
    days: dict[str, list[dict]] = {}
    for v in youtube.scheduled(refresh):
        at = datetime.strptime(v["publish_at"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        days.setdefault(at.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat(), []).append(v)
    return days


def fix_clashes(chat_id: int | None = None) -> None:
    """If two Brain videos are set to go live on the same day, moves the later upload to the next free day
    (K, Dec 17: one video a day; Dec 21: two went to Tue 22 Dec) and says so."""
    from videobot import projects, youtube
    from videobot import schedule as sch
    chat_id = chat_id or owner_chat()
    for channel, hhmm in GO_LIVE.items():
        try:
            days = youtube_days(channel)
            refresh = youtube.load_refresh_token(yt_token_file(channel), TOKEN)
            for day, vids in sorted(days.items()):
                for v in vids[1:]:
                    at = sch._at(datetime.strptime(day, "%Y-%m-%d").date(), hhmm)
                    while True:
                        at += timedelta(days=1)
                        key = at.date().isoformat()
                        if key not in days and key not in taken_days(channel) and projects.claim_day(channel, key):
                            break
                    youtube.reschedule(refresh, v["id"], at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
                    days.setdefault(at.date().isoformat(), []).append(v)
                    take_day(channel, at)
                    print(f"Moved {v['title']} from {day} to {at.date()}")
                    if chat_id:
                        send(chat_id, f"📅 Two {CHANNELS.get(channel, channel)} videos were set to go live on "
                                      f"{sch.pretty_day(day)}, so I moved \"{v['title']}\" to "
                                      f"{at.strftime('%-I:%M %p on %a %-d %b')} India time (one video a day).")
        except Exception as e:
            print(f"Could not check the {channel} channel's go-live days: {e}")


def take_day(lineup: str, at: datetime) -> None:
    from videobot import schedule as sch
    done = sch.load_done(STATE_DIR)
    today = datetime.now(ZoneInfo(sch.TZ)).date().isoformat()
    day = at.astimezone(ZoneInfo(sch.TZ)).date().isoformat()
    taken = done.setdefault("taken", {})
    taken[lineup] = sorted({d for d in taken.get(lineup, []) if d >= today} | {day})
    sch.save_done(STATE_DIR, done)
    persist()


def series_time_for(message: dict, name: str = "morse") -> tuple[datetime, str | None]:
    """When a series video goes live: its own day's series time, or the next series time if it has no day."""
    from videobot import schedule as sch
    cfg = sch.SERIES[name]
    vid = video_id_of(message)
    slots = sch.load_done(STATE_DIR).get("series", {}).get(name, {}).get("slots", {})
    day = next((k for k, v in slots.items() if vid and v.get("vid") == vid and v.get("state") == "ready"), None)
    if day:
        return sch._at(datetime.strptime(day, "%Y-%m-%d").date(), cfg["time"]), day
    return next_free(name, next_at(cfg["time"])), None


def note_signin(channel: str, **what) -> None:
    from videobot import schedule as sch
    f = STATE_DIR / sch.SIGNINS
    signins = sch._read(f, {})
    signins.setdefault(channel, {}).update(what)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(signins))
    persist()


def check_signins() -> None:
    """Google ends each YouTube sign-in after 7 days. Asks K to connect again a day before, or as soon as it has
    stopped working, with a Connect button (K, Dec 23: the bot only noticed when an upload failed)."""
    from videobot import schedule as sch, youtube
    chat_id = owner_chat()
    if not chat_id or not youtube.configured():
        return
    for channel, name in CHANNELS.items():
        token = yt_token_file(channel)
        signins = sch._read(STATE_DIR / sch.SIGNINS, {})
        if not token.exists() or not sch.signin_due(channel, signins, signed_in(channel)):
            continue  # never connected, or nothing to ask yet
        works = False
        if signed_in(channel):
            try:
                youtube._access_token(youtube.load_refresh_token(token, TOKEN))
                works = True
            except youtube.SignInExpired:
                token.write_bytes(b"")
            except Exception as e:
                print(f"Could not check the {channel} sign-in: {e}")
                continue
        if works and "at" not in signins.get(channel, {}):  # signed in before the bot noted the time
            note_signin(channel, at=time.time() - sch.SIGNIN_LASTS + 2 * sch.WARN_BEFORE)  # ask again tomorrow
            continue
        send(chat_id, (f"🔑 Your {name} channel's YouTube sign-in runs out within a day. " if works else
                       f"🔑 Your {name} channel's YouTube sign-in has stopped, so nothing can be uploaded there. ")
             + "Google does this every 7 days. Tap the button when you have 2 minutes.",
             reply_markup=json.dumps({"inline_keyboard": [[{"text": f"🔑 Connect {name}",
                                                            "callback_data": f"yc:{channel}"}]]}))
        note_signin(channel, told=time.time())


def signed_in(channel: str) -> bool:
    from videobot import youtube
    return not youtube.configured() or bool(youtube.load_refresh_token(yt_token_file(channel), TOKEN))


def series_replaces(message: dict) -> str:
    """The link of the older upload this series video takes over from ("/morse redo" after the upload)."""
    from videobot import schedule as sch
    vid = video_id_of(message)
    for state in sch.load_done(STATE_DIR).get("series", {}).values():
        for slot in state.get("slots", {}).values():
            if vid and slot.get("vid") == vid and slot.get("state") == "ready":
                return slot.get("replaces") or ""
    return ""


def series_posted(message: dict, link: str) -> None:
    """A series video K published by hand counts as posted, so it's never uploaded again."""
    from videobot import schedule as sch
    vid = video_id_of(message)
    if not vid:
        return
    done = sch.load_done(STATE_DIR)
    for state in done.get("series", {}).values():
        for slot in state.get("slots", {}).values():
            if slot.get("vid") == vid and slot.get("state") == "ready":
                slot.update(state="posted", link=link)
                sch.save_done(STATE_DIR, done)
                persist()
                return


def series_swap(chat_id: int, old_vid: str, sent: dict | None) -> None:
    """After K changes a series video that isn't uploaded yet, the changed one is the one that goes live."""
    from videobot import schedule as sch

    if not sent or not old_vid:
        return
    done = sch.load_done(STATE_DIR)
    for name, state in done.get("series", {}).items():
        for day, slot in state.get("slots", {}).items():
            if slot.get("vid") == old_vid and slot.get("state") == "ready":
                slot.update(vid=video_id_of(sent) or "", msg=keep_message(sent), changed=time.time())
                sch.save_done(STATE_DIR, done)
                persist()
                cfg = sch.SERIES.get(name, {})
                send(chat_id, f"✅ This changed version is the one that goes live on {sch.pretty_day(day)} at "
                              f"{sch.pretty_time(cfg.get('time', '19:00'))}.")
                return


def remember_request(req: dict, done: bool, failed: bool = False) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LAST_FILE.write_text(json.dumps(dict(req, done=done, failed=failed, time=time.time(),
                                         run=os.environ.get("GITHUB_RUN_ID", "")), ensure_ascii=False))
    persist()


def last_request() -> dict | None:
    try:
        return json.loads(LAST_FILE.read_text())
    except Exception:
        return None


def last_request_text() -> str:
    last = last_request()
    if not last:
        return ""
    what = "a change to a video" if last.get("kind") == "edit" else "a new video"
    if being_made(last):
        state = "STILL BEING MADE right now"
    else:
        state = "it was made" if last.get("done") else "it did NOT finish (it failed or is waiting)"
    return f"{what}: \"{last.get('text', '')[:300]}\" ({state})"


def being_made(last: dict | None) -> bool:
    """True while the last request's video is still being made (by another run that started recently)."""
    return bool(last and not last.get("done") and not last.get("failed") and last.get("run") and last.get("run") != os.environ.get("GITHUB_RUN_ID")
                and time.time() - last.get("time", 0) < 25 * 60)


def stop_run(run_id: str) -> bool:
    """Stops another run of the bot (the one making a video). Needs `actions: write` in the workflow."""
    from videobot.projects import API, _github
    gh = _github()
    if not (gh and run_id):
        return False
    repo, headers = gh
    try:
        r = requests.post(f"{API}/repos/{repo}/actions/runs/{run_id}/cancel", headers=headers, timeout=30)
        print("Stopping run", run_id, "->", r.status_code)
        return r.status_code in (202, 409)  # 409: it had already finished
    except Exception as e:
        print("Could not stop run", run_id, e)
        return False


STOP_RE = re.compile(r"(?i)\s*(stop|stop it|cancel|cancel it|no|nope|wait|never ?mind|don'?t|abort|halt)\W*")


def other_runs() -> list[str]:
    """The bot's other runs that are still going (making videos or changes), newest first."""
    from videobot.projects import API, _github
    gh = _github()
    if not gh:
        return []
    repo, headers = gh
    me = os.environ.get("GITHUB_RUN_ID", "")
    out = []
    for status in ("in_progress", "queued"):
        try:
            r = requests.get(f"{API}/repos/{repo}/actions/workflows/telegram-bot.yml/runs",
                             params={"status": status, "per_page": 20}, headers=headers, timeout=30)
            out += [str(x["id"]) for x in r.json().get("workflow_runs", []) if str(x["id"]) != me]
        except Exception as e:
            print("Could not list the bot's runs:", e)
    return out


def stop_everything(chat_id: int) -> None:
    """"stop": stops every video or change being made, and says so plainly."""
    last = last_request() or {}
    runs = list(dict.fromkeys(([last["run"]] if being_made(last) else []) + other_runs()))
    stopped = [r for r in runs if stop_run(r)]
    if last and not last.get("done"):
        remember_request(last, done=True)
    if stopped:
        what = "everything I was making" if len(stopped) > 1 else "what I was making"
        send(chat_id, f"🛑 OK, I stopped {what}. Nothing will be sent. Send me a topic whenever you like.")
    else:
        send(chat_id, "OK! Nothing is being made right now. Send me a topic whenever you like.")


def change_current(chat_id: int, text: str, plan) -> None:
    """A message sent while a video is still being made: stop it, or restart it with the change."""
    last = last_request() or {}
    stop_run(last.get("run", ""))
    topic = (last.get("text", "") or "").strip()
    if plan.intent == "stop":
        stop_everything(chat_id)
        return
    send(chat_id, f"🔁 OK! I stopped the first try and I'm making “{topic[:80]}” again with your change: {text[:200]}")
    handle(chat_id, f"{topic}\nChange: {text}", confirmed=True)


def retry_last(chat_id: int) -> bool:
    """Redoes the last request (for "try again"). Returns False if there is none."""
    last = last_request()
    if not last:
        return False
    if last.get("kind") == "edit" and last.get("vid"):
        handle_edit(chat_id, last["vid"], last.get("text", ""))
    else:
        handle(chat_id, last.get("text", ""), confirmed=True)
    return True


def run_job(chat_id: int, job, later: dict | None = None) -> None:
    """Runs a video job and tells the user plainly if something goes wrong.
    `later` describes the request, so it can be saved for tomorrow if the free pictures run out."""
    from videobot.images import PictureError
    from videobot.script_writer import ScriptError

    if later:
        remember_request(later, done=False)
    try:
        job()
        if later:
            remember_request(later, done=True)
    except PictureError as e:
        print(e)
        if e.quota_used_up:
            mark_pictures_out()
            if later:
                save_for_later(chat_id, later)
                return
            persist()
        send(chat_id, "⚠️ I couldn't make the pictures for this video, so I didn't send a video with "
                      f"plain backgrounds. What went wrong: {str(e)[:500]}\nPlease try again in a few minutes.")
    except ScriptError as e:
        send(chat_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Sorry, something went wrong making the video: {e}\nPlease try again.")
    else:
        return
    if later:  # it failed: it is no longer "being made", so sending it again starts a new try
        remember_request(later, done=False, failed=True)


def video_frames(video: Path, count: int = 4) -> list[Path]:
    """A few small stills from the finished video, saved with it so the result can be checked later."""
    try:
        from moviepy import VideoFileClip
        from PIL import Image

        clip = VideoFileClip(str(video))
        out = []
        for k in range(count):
            t = clip.duration * (k + 0.5) / count
            path = video.with_name(f"frame_{video.stem[-12:]}_{k}.jpg")
            Image.fromarray(clip.get_frame(t)).resize((360, 640)).save(path, quality=80)
            out.append(path)
        clip.close()
        return out
    except Exception as e:
        print(f"Could not keep stills from the video: {e}")
        return []


def make_and_send(chat_id: int, req: Request, script, post: bool = False,
                  reuse: dict | None = None, intro: str = "") -> None:
    """Turns a script into a video, saves it so it can be changed later, and sends it with its buttons."""
    from videobot import projects
    from videobot.images import default_provider
    from videobot.pipeline import make_video, reuse_key

    from videobot.voices import delivery

    # Checked notes (uniforms, people, era) for this topic, so Claude draws them right.
    from videobot import svg_art
    from videobot.knowledge import notes_for
    svg_art.set_context(notes_for(req.topic, req.instructions, script.title))
    svg_art.set_palette(script.title)
    from videobot.knowledge import find as find_packs
    history = bool(find_packs(req.topic, req.instructions, script.title))
    rows = [[s.narration, with_character(s.visual, script.character, history)] for s in script.scenes]
    used: list[Path] = []
    # The voice's speed and pitch (and, for English, which voice) follow the script's mood.
    req.voice, rate, pitch = delivery(getattr(script, "mood", ""), req.voice, req.voice_fixed)
    print(f"Voice: {req.voice}, mood {getattr(script, 'mood', '?')}, speed {rate}, pitch {pitch}")
    video = make_video(rows, script.title, req.style, req.voice, default_provider(req.style),
                       "720p (faster)", speed=rate, pitch=pitch, log=print, strict=True, reuse=reuse,
                       used=used, mood=getattr(script, "mood", "") or "energetic",
                       extras=extras_for(script))
    if video.stat().st_size > MAX_UPLOAD_BYTES:
        send(chat_id, "⚠️ The video came out bigger than Telegram allows (50 MB). "
                      "Try a shorter length, like #30s.")
        return None
    vid = projects.new_id()
    try:
        projects.save(vid, {
            "topic": req.topic, "instructions": req.instructions, "voice": req.voice, "style": req.style, "seconds": req.seconds,
            "script": script.model_dump(),
            "pictures": [[reuse_key(req.style, row[1]), path.name] for row, path in zip(rows, used)],
        }, used, frames=video_frames(video))
    except Exception as e:
        print(f"Could not save the video for later changes: {e}")
        vid = None
    caption = caption_for(script)
    with open(video, "rb") as f:
        sent = tg("sendVideo", chat_id=chat_id, caption=caption, supports_streaming="true",
                  width="720", height="1280", reply_markup=video_keyboard(vid),
                  files={"video": (video.name, f, "video/mp4")})
    VIDEOS[sent["message_id"]] = video
    remember_video(vid, req, script.title)
    narration = "\n\n".join(f"{i + 1}. {s.narration}" for i, s in enumerate(script.scenes))
    send(chat_id, (intro + "\n\n" if intro else "") + f"📝 Script:\n{narration}")
    if post:
        post_to_youtube(chat_id, sent, channel_for(req.topic, req.instructions, script.title))
    return sent


def extras_for(script) -> list[dict] | None:
    """What scenes show on top of their pictures: puzzle cards, or Morse code cards and beeps."""
    from videobot import morse, signs
    from videobot.puzzles import is_puzzle, scene_extras
    if is_puzzle(script):
        return scene_extras(script)
    out = morse.scene_extras(script) if morse.is_lesson(script) else [{} for _ in script.scenes]
    # Scout channel videos: the Scout sign and the left handshake are drawn by code wherever the narration
    # describes them (K, Dec 18: the pictures never matched the words).
    if channel_for(script.title, script.description, *(s.narration for s in script.scenes[:3])) == "scout":
        for ex, sign in zip(out, signs.scene_extras(script)):
            if sign and not ex.get("morse"):
                ex.update(sign)
    return out if any(out) else None


FRESH_RE = re.compile(r"\b(new|fresh|another|different|brand[- ]new)\s+(video|one|version|short)\b|"
                      r"\b(from scratch|start (again|over)|remake|redo|re-do|make it again)\b", re.I)


def handle_edit(chat_id: int, vid: str, request: str, announce: bool = True) -> None:
    """Changes a saved video as asked, keeping the pictures that don't need to change."""
    from videobot import projects

    request = (request or "").strip()
    if len(request) < 2:
        ask_for_changes(chat_id, vid)
        return
    try:
        data = projects.load(vid, config.OUTPUT_DIR / "work" / f"edit_{vid}")
    except Exception as e:
        print(f"Could not load video {vid}: {e}")
        send(chat_id, "⚠️ I can't find the saved parts of that video, so I can't change it. "
                      "(Videos made before the Make changes button can't be changed.) "
                      "Send the topic again to make a new one.")
        return
    if announce:
        title = data.get("script", {}).get("title", "your video")
        send(chat_id, f"✏️ Changing \"{title}\": {request[:100]}\nIt'll be here in a few minutes.")

    def job():
        from videobot.editor import LAST_EDITOR, edit_video
        from videobot.pipeline import reuse_key
        from videobot.script_writer import Script

        script = Script.model_validate(data["script"])
        voice = data.get("voice", DEFAULT_VOICE)
        current = {
            "topic": data.get("topic", script.title),
            "language": voice_language(voice), "gender": "female" if voice.endswith("female") else "male",
            "style": data.get("style", "Minimal"), "seconds": data.get("seconds", 45),
            "script": script.model_dump(),
        }
        if data.get("instructions"):
            current["creator_wishes"] = data["instructions"]
        if FRESH_RE.search(request):  # "a new video on the same topic": write it fresh with all of today's rules,
            # not as an edit of the old script (an edit kept the old setting and old pictures, Dec 15)
            req = Request(topic=data.get("topic", script.title), voice=voice, voice_fixed=True,
                          style=data.get("style", "Minimal"), seconds=data.get("seconds", 45),
                          instructions=data.get("instructions", ""))
            fresh = write_for(req)
            fresh = add_part(fresh, channel_for(req.topic, req.instructions, fresh.title), req.instructions, req.topic)
            series_swap(chat_id, vid, make_and_send(chat_id, req, fresh, intro="✏️ A brand-new video on the same topic."))
            return
        edited = edit_video(current, request)
        print(f"Changes made by {LAST_EDITOR[0]}: {edited.summary}")
        if edited.other_voice or (edited.language, edited.gender) != (current["language"], current["gender"]):
            new_voice = pick_voice(edited.language, edited.gender, avoid=voice if edited.other_voice else None)
        else:
            new_voice = voice  # a change to the words or pictures keeps the same voice (Scout videos stay Ava)
        req = Request(topic=data.get("topic", script.title), voice=new_voice, voice_fixed=True,
                      style=edited.style, seconds=edited.seconds, instructions=data.get("instructions", ""),
                      puzzle=getattr(edited.script, "puzzle", "") or "")
        reuse = {key: Path(path) for (key, _), path in zip(data.get("pictures", []), data["image_paths"])}
        from videobot.knowledge import find as find_packs
        history = bool(find_packs(req.topic, req.instructions, edited.script.title))
        keys = [reuse_key(req.style, with_character(s.visual, edited.script.character, history))
                for s in edited.script.scenes]
        kept = sum(k in reuse for k in keys)
        intro = f"✏️ {edited.summary}\nKept {kept} of {len(keys)} pictures."
        series_swap(chat_id, vid, make_and_send(chat_id, req, edited.script, reuse=reuse, intro=intro))

    run_job(chat_id, job, later={"kind": "edit", "vid": vid, "text": request})


def send_file(chat_id: int, message: dict) -> None:
    """Sends the video as a file, so it can be saved in full quality."""
    try:
        video = VIDEOS.get(message.get("message_id"))
        if not video or not video.exists():
            video = download_video(message)
        title, _, _ = parse_caption(message.get("caption", ""))
        name = re.sub(r"[^\w\- ]+", "", title).strip()[:60] or "short"
        with open(video, "rb") as f:
            tg("sendDocument", chat_id=chat_id, caption=f"📥 {title}",
               files={"document": (f"{name}.mp4", f, "video/mp4")})
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Couldn't send the file: {e}")


YT_SETUP_NEEDED = ("To post to YouTube, the bot needs a one-time setup first "
                   "(see \"Post to YouTube\" in the README on GitHub). Then send /youtube.")


def connect_youtube(chat_id: int, channel: str = "scout") -> bool:
    from videobot import youtube

    if not youtube.configured():
        send(chat_id, YT_SETUP_NEEDED)
        return False
    name = CHANNELS[channel]
    asked = time.time()
    try:
        device = youtube.start_sign_in()
        send(chat_id, f"🔑 Connect your {name} channel:\n1. Open {device['verification_url']}\n"
                      f"2. Enter this code: {device['user_code']}\n"
                      f"3. When Google asks you to choose an account, pick the {name} channel "
                      "(both channels can be on the same email), then allow access.\n"
                      "If Google says the app isn't verified, tap Advanced, then Go to (app name).\n"
                      "I'll wait 10 minutes.")
        refresh = youtube.wait_for_sign_in(device, max_wait=600)
        try:
            title = youtube.channel_name(refresh)
        except youtube.YouTubeError as e:
            print(f"Could not read the channel name: {e}")
            title = ""
        youtube.save_refresh_token(yt_token_file(channel), refresh, TOKEN)
        note_signin(channel, at=time.time(), told=0)
        send(chat_id, f"✅ {name} button connected" + (f" to the YouTube channel \"{title}\"" if title else "")
                      + f". Tap \"Publish to {name}\" under any video."
                      + ("\nIf that's the wrong channel, send /youtube again and pick the other one in Google's list."
                         if title else ""))
        return True
    except youtube.YouTubeError as e:
        if signed_in_since(channel, asked):
            print(f"The {channel} channel was connected with another code meanwhile, so this one isn't needed.")
            return True
        send(chat_id, f"⚠️ {e}")
    return False


def signed_in_since(channel: str, since: float) -> bool:
    """Whether another run connected this channel after `since`. If K taps Connect twice, two codes wait and only
    one gets used; on Dec 28 the other said "Sign-in timed out" 9 minutes after the channel was connected."""
    from videobot import projects, schedule as sch
    try:
        at = json.loads(projects.saved_state_file(sch.SIGNINS) or b"{}").get(channel, {}).get("at", 0)
    except ValueError:
        return False
    token_file = yt_token_file(channel)
    token = projects.saved_state_file(token_file.name) if at >= since else None
    if not token:
        return False
    token_file.write_bytes(token)  # use the working sign-in for the rest of this run
    return True


def post_to_youtube(chat_id: int, message: dict, channel: str = "scout",
                    publish_at: datetime | None = None) -> str | None:
    """Uploads the video in this message to one of the channels. With publish_at (a future time) YouTube makes
    it public then. Returns the YouTube link, or None if it couldn't post (the person has been told why)."""
    name = CHANNELS.get(channel, channel)
    token_file = yt_token_file(channel)
    from videobot import schedule as sch, youtube

    if not youtube.configured():
        send(chat_id, YT_SETUP_NEEDED)
        return None
    refresh = youtube.load_refresh_token(token_file, TOKEN)
    if not refresh:
        send(chat_id, f"First connect your {name} channel: send /youtube {channel}"
              + (f"\nThen tap \"Publish to {name}\" under this video." if publish_at else ""))
        return None
    if publish_at and publish_at.timestamp() < time.time() + 15 * 60:
        publish_at = None  # too close (or already past): just post it now
    claimed, lineup = "", channel
    video = VIDEOS.get(message.get("message_id"))
    try:
        if not video or not video.exists():
            video = download_video(message)
        title, description, hashtags = parse_caption(message.get("caption", ""))
        lineup = "morse" if playlist_for(channel, title, description) == "morse" else channel
        # A Brain Short from the daily list is a series video; any other Brain video keeps the 7:30 PM rule below.
        series_video = lineup in sch.SERIES and (lineup not in GO_LIVE
                                                 or series_time_for(message, lineup)[1] is not None)
        if publish_at is None and series_video:
            # Series Shorts always go live at the series time (Morse 7 PM, K Dec 17; Scout & Guide history
            # 12 PM, K Dec 18), even when published early, on the next day that has no video yet.
            publish_at, _ = series_time_for(message, lineup)
            if publish_at.timestamp() < time.time() + 15 * 60:
                publish_at = None
        elif publish_at is None and channel in GO_LIVE:  # Brain videos: 7:30 PM, whenever K taps Publish
            publish_at = next_free(lineup, next_at(GO_LIVE[channel]), extra=youtube_days_safe(channel))
        old_link = series_replaces(message)
        earlier = already_posted(channel, title, refresh)
        if earlier and earlier != old_link:
            send(chat_id, f"✅ This video is already on your {name} channel, so I didn't upload it again "
                          f"(YouTube hides repeats): {earlier}")
            return earlier
        if publish_at and channel in GO_LIVE and not series_video:
            # Another run may be scheduling a video right now: reserve the day first (one video a day, K Dec 17).
            publish_at = claim_free(lineup, publish_at)
            claimed = publish_at.astimezone(ZoneInfo(sch.TZ)).date().isoformat()
        when = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if publish_at else None
        meta = youtube.build_metadata(title, description, hashtags, publish_at=when)
        send(chat_id, f"📤 Posting to your {name} channel...")
        try:
            link = youtube.upload(video, meta, refresh)
        except youtube.SignInExpired:
            token_file.write_bytes(b"")  # forget it (an empty file also replaces the saved copy)
            persist()
            send(chat_id, f"🔑 Your {name} channel sign-in has expired. Google does this every 7 days while your "
                          "Google app is in \"Testing\". Let's sign in again, then I'll post this video.")
            if not connect_youtube(chat_id, channel):
                return None
            refresh = youtube.load_refresh_token(token_file, TOKEN)
            link = youtube.upload(video, meta, refresh)
        if old_link:  # the version it replaces must not go live as well
            try:
                youtube.unschedule(refresh, youtube.video_id(old_link))
                send(chat_id, "The older version stays private on YouTube and won't go live.")
            except Exception as e:
                print(f"Could not unschedule {old_link}: {e}")
                send(chat_id, f"⚠️ I couldn't stop the older version from going live too. Please set it to Private in "
                              f"YouTube Studio: {old_link}")
        posted_part(channel, title)
        remember_posted(channel, title, link)
        series_posted(message, link)
        if publish_at:
            take_day(lineup, publish_at)
        filed = add_to_its_playlist(channel, refresh, title, description, link)
        if publish_at:
            send(chat_id, f"✅ Uploaded to your {name} channel. It goes live by itself at "
                          f"{publish_at.astimezone(ZoneInfo('Asia/Kolkata')).strftime('%-I:%M %p on %a %-d %b')} "
                          f"India time: {link}" + filed)
        else:
            send(chat_id, f"✅ Posted to your {name} channel: {link}" + filed)
        try:
            tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message["message_id"],
               reply_markup=video_keyboard(video_id_of(message), youtube_link=link, channel=channel))
        except Exception as e:
            print(f"Could not update the button: {e}")
        return link
    except youtube.YouTubeError as e:
        send(chat_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Couldn't post to YouTube: {e}")
    if claimed:  # nothing was scheduled, so the day is free again
        from videobot import projects
        projects.unclaim_day(lineup, claimed)
    return None


def download_video(message: dict) -> Path:
    file_id = (message.get("video") or message.get("document") or {}).get("file_id")
    if not file_id:
        raise RuntimeError("I can't find the video in that message.")
    for wait in (0, 3, 10, 30):  # Telegram sometimes drops the connection ("Connection reset by peer")
        time.sleep(wait)
        try:
            info = tg("getFile", file_id=file_id)  # Telegram lets bots download files up to 20 MB
            r = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{info['file_path']}", timeout=300)
            r.raise_for_status()
            break
        except requests.RequestException as e:
            print(f"Downloading the video from Telegram failed ({e}); trying again")
    else:
        raise RuntimeError("Telegram kept dropping the connection while I fetched the video. "
                           "Please tap the button again in a few minutes.")
    path = config.OUTPUT_DIR / f"tg_{message['message_id']}.mp4"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return path


def handle_update(upd: dict, started: float) -> bool:
    """Handles one update. Returns True if it was real work from the owner."""
    cb = upd.get("callback_query")
    msg = upd.get("message") or (cb or {}).get("message") or {}
    chat_id = msg.get("chat", {}).get("id")
    user_id = ((cb or msg).get("from") or {}).get("id")
    if not chat_id or not user_id:
        return False
    allowed, new_owner = is_allowed(user_id)
    if not allowed:
        if cb:
            tg_quiet("answerCallbackQuery", callback_query_id=cb["id"], text="This is a private bot.")
        else:
            send(chat_id, "Sorry, this is a private bot.")
        return False
    if new_owner:
        send(chat_id, "🔒 This bot is now yours. Only you can use it.")
    if cb:
        tg_quiet("answerCallbackQuery", callback_query_id=cb["id"])
        data = cb.get("data") or ""
        if data == "yt" or data.startswith("yt:"):  # "yt" is the old single button (the Scout channel)
            post_to_youtube(chat_id, msg, data.split(":", 1)[1] if ":" in data else "scout")
        elif data.startswith("yc:") and data[3:] in CHANNELS:
            connect_youtube(chat_id, data[3:])
        elif data == "dl":
            send_file(chat_id, msg)
        elif data.startswith("edit:"):
            ask_for_changes(chat_id, data.split(":", 1)[1])
        elif data == "mk":
            m = re.search(r"“(.+)”", msg.get("text") or "", re.S)
            if m:
                handle(chat_id, m.group(1), confirmed=True)
        elif data == "q":
            add_to_queue(chat_id, msg.get("text") or "")
        elif data == "no":
            send(chat_id, "OK! Send me a topic whenever you like.")
        return True
    if time.time() - started > MAX_RUN_SECONDS:
        send(chat_id, "I'm busy right now. Please send that again in a few minutes.")
        return False
    text = msg.get("text") or msg.get("caption") or ""
    vid = video_id_of(msg.get("reply_to_message"))
    if vid and STOP_RE.fullmatch(text):  # "stop" in reply to "What should I change?" cancels, it isn't a change
        stop_everything(chat_id)
    elif vid and not text.startswith("/"):
        handle_edit(chat_id, vid, text)
    else:
        handle(chat_id, text)
    return True


def tg_quiet(method: str, **kwargs) -> None:
    try:
        tg(method, **kwargs)
    except Exception as e:
        print(e)


def run_once(started: float, wait: int = 0) -> int:
    """Handle all waiting messages. Returns how many were handled."""
    try:
        updates = tg("getUpdates", timeout=wait, allowed_updates='["message","callback_query"]')
    except RuntimeError as e:
        if "webhook is active" not in str(e):
            raise
        print("Instant replies are on, so messages go to the helper. Nothing to check here.")
        return 0
    handled = 0
    for upd in updates:
        # Confirm this message straight away so it is never handled twice, even if a video fails.
        tg("getUpdates", offset=upd["update_id"] + 1, timeout=0)
        if handle_update(upd, started):
            handled += 1
    return handled


def main() -> None:
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is not set, so the bot is off. See the README.")
        return
    from videobot import projects

    # The bot's memory lives on GitHub (a private release), so every run sees the latest sign-in.
    if not projects.load_state(STATE_DIR) and STATE_DIR.exists() and any(STATE_DIR.iterdir()):
        persist()  # first run with this storage: move the old memory over
    if not HISTORY_FILE.exists():
        rebuild_history()
    if WEBHOOK_UPDATE:  # started by the instant-replies helper for one message
        handle_update(json.loads(WEBHOOK_UPDATE), time.time())
        print("Handled 1 message from the instant-replies helper.")
        return
    if "--loop" in sys.argv:  # keep running on your own computer
        print("Bot running. Press Ctrl+C to stop.")
        while True:
            run_once(time.time(), wait=50)
    check_signins()  # ask K to connect YouTube again before (or as soon as) a sign-in runs out
    fix_clashes()  # two Brain videos set for the same day: move one to the next free day
    run_schedule()  # daily videos from the idea list, when one is due
    run_series()  # the Morse code Shorts: made the evening before, uploaded on the day
    run_queue()  # videos saved for after the free pictures reset (only ones you said yes to)
    started = time.time()
    total = 0
    last_work = time.time()
    # Keep going while messages arrive, and listen a little longer after each piece of work,
    # so a quick follow-up (like tapping "Post to YouTube") is handled straight away.
    while time.time() - started < MAX_RUN_SECONDS:
        listen = LINGER_SECONDS - (time.time() - last_work)
        if total and listen <= 0:
            break
        n = run_once(started, wait=int(min(50, max(0, listen))) if total else 0)
        if n:
            total += n
            last_work = time.time()
        elif not total:
            break
    print(f"Handled {total} message(s).")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
