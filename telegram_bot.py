"""Telegram bot: send it a topic, get a YouTube Shorts video back.

It checks for new messages, makes a video for each one, replies, and exits.
GitHub Actions runs it on a schedule (see .github/workflows/telegram-bot.yml),
so no server is needed. You can also run it on your own computer with:

    python telegram_bot.py --loop

Settings (GitHub secrets, or the .env file when run locally):
  TELEGRAM_BOT_TOKEN      from @BotFather (required)
  GEMINI_API_KEY          writes the script (required)
  HF_TOKEN                better pictures (optional)
  TELEGRAM_ALLOWED_USERS  optional: comma-separated Telegram user IDs allowed to use the bot.
                          If not set, the first person to message the bot becomes its owner
                          and nobody else can use it.
"""
from __future__ import annotations

import os
import re
import sys
import time
import traceback
from dataclasses import dataclass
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

HELP = """🎬 Send me a topic and I'll make a YouTube Shorts video about it.

Example:
  Why octopuses are so smart

Add #tags to change things (optional):
  Language: #hindi #malayalam #tamil #telugu #english
  Voice: #female #male
  Style: #cartoon #anime #minimal #whiteboard #3d
  Length: #30s up to #60s

Example: Why octopuses are so smart #hindi #female #anime #40s

I check for messages every few minutes, and a video takes a few more minutes to make."""

STYLE_TAGS = {
    "cartoon": "Cartoon", "anime": "Anime-like", "minimal": "Minimal",
    "whiteboard": "Whiteboard", "3d": "3D",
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
    style: str = "Cartoon"
    seconds: int = 45


def pick_voice(language: str, gender: str | None) -> str:
    language = language.capitalize()
    matches = [label for label, (_, lang) in VOICES.items() if lang == language]
    if language == "English":  # prefer the US voices for English
        matches.sort(key=lambda label: "US" not in label)
    if gender:
        gendered = [m for m in matches if m.endswith(", " + gender)]
        matches = gendered or matches
    return matches[0] if matches else DEFAULT_VOICE


def parse_request(text: str) -> Request:
    tags = [t.lower() for t in re.findall(r"#(\w+)", text)]
    topic = re.sub(r"\s+", " ", re.sub(r"#\w+", "", text)).strip()
    req = Request(topic=topic)
    language = next((t for t in tags if t in LANG_TAGS), None)
    if not language:
        language = next((lang for pattern, lang in SCRIPT_LANGS if re.search(pattern, topic)), "english")
    gender = "female" if "female" in tags else ("male" if "male" in tags else None)
    req.voice = pick_voice(language, gender)
    for t in tags:
        if t in STYLE_TAGS:
            req.style = STYLE_TAGS[t]
        m = re.fullmatch(r"(\d{2})s?", t)
        if m:
            req.seconds = min(60, max(30, int(m.group(1))))
    return req


def tg(method: str, **kwargs):
    files = kwargs.pop("files", None)
    r = requests.post(f"{API}/{method}", data=kwargs, files=files, timeout=300 if files else 60)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
    return data["result"]


def send(chat_id: int, text: str) -> None:
    try:
        tg("sendMessage", chat_id=chat_id, text=text[:4000])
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
    return True, True


def handle(chat_id: int, text: str) -> None:
    text = (text or "").strip()
    if not text or text.startswith("/start") or text.startswith("/help"):
        send(chat_id, HELP)
        return
    req = parse_request(text)
    if len(req.topic) < 3:
        send(chat_id, "Please send a topic, for example: Why octopuses are so smart")
        return
    send(chat_id, f"👍 Making your video about \"{req.topic}\"\n"
                  f"Voice: {req.voice} · Style: {req.style} · About {req.seconds}s\n"
                  "This takes a few minutes...")
    from videobot.images import default_provider
    from videobot.pipeline import make_video
    from videobot.script_writer import ScriptError, write_script

    try:
        n_scenes = max(5, min(10, round(req.seconds / 6.5)))
        script = write_script(req.topic, req.seconds, n_scenes, voice_language(req.voice), req.style)
        rows = [[s.narration, s.visual] for s in script.scenes]
        log_lines: list[str] = []
        video = make_video(rows, script.title, req.style, req.voice, default_provider(),
                           "720p (faster)", log=log_lines.append)
        if video.stat().st_size > MAX_UPLOAD_BYTES:
            send(chat_id, "⚠️ The video came out bigger than Telegram allows (50 MB). "
                          "Try a shorter length, like #30s.")
            return
        with open(video, "rb") as f:
            tg("sendVideo", chat_id=chat_id, caption=f"🎬 {script.title}"[:1000], supports_streaming="true",
               width="720", height="1280", files={"video": (video.name, f, "video/mp4")})
        narration = "\n\n".join(f"{i + 1}. {s.narration}" for i, s in enumerate(script.scenes))
        send(chat_id, f"📝 Title (copy for YouTube): {script.title}\n\nScript:\n{narration}")
        if any("failed" in m for m in log_lines):
            send(chat_id, "Note: some pictures couldn't be made, so plain backgrounds were used for them.")
    except ScriptError as e:
        send(chat_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Sorry, something went wrong making the video: {e}\nPlease try again.")


def run_once(started: float) -> int:
    """Handle all waiting messages. Returns how many were handled."""
    updates = tg("getUpdates", timeout=0, allowed_updates='["message"]')
    handled = 0
    for upd in updates:
        # Confirm this message straight away so it is never handled twice, even if a video fails.
        tg("getUpdates", offset=upd["update_id"] + 1, timeout=0)
        msg = upd.get("message") or {}
        chat_id = msg.get("chat", {}).get("id")
        user_id = msg.get("from", {}).get("id")
        if not chat_id or not user_id:
            continue
        allowed, new_owner = is_allowed(user_id)
        if not allowed:
            send(chat_id, "Sorry, this is a private bot.")
            continue
        if new_owner:
            send(chat_id, "🔒 This bot is now yours. Only you can use it.")
        if time.time() - started > MAX_RUN_SECONDS:
            send(chat_id, "I'm busy right now. Please send that again in a few minutes.")
            continue
        handle(chat_id, msg.get("text") or msg.get("caption") or "")
        handled += 1
    return handled


def main() -> None:
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is not set, so the bot is off. See the README.")
        return
    if "--loop" in sys.argv:  # keep running on your own computer
        print("Bot running. Press Ctrl+C to stop.")
        while True:
            run_once(time.time())
            time.sleep(3)
    started = time.time()
    total = 0
    # Keep going while new messages arrive (for example, ones sent while a video was being made).
    while time.time() - started < MAX_RUN_SECONDS:
        n = run_once(started)
        total += n
        if not n:
            break
    print(f"Handled {total} message(s).")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()
