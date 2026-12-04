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
YT_TOKEN_FILE = STATE_DIR / "youtube.token"
YT_BUTTON = "📤 Post to YouTube"
VIDEOS: dict[int, Path] = {}
# Set when the instant-replies helper (Cloudflare) started this run for one Telegram update.
WEBHOOK_UPDATE = os.environ.get("BOT_UPDATE", "").strip()  # Telegram message id -> video file made in this run

HELP = """🎬 Send me a topic and I'll make a YouTube Shorts video about it.

Example:
  Why octopuses are so smart

I pick the language, voice, style and length myself. Write the topic in Hindi
(or say "in Tamil") and the video will be in that language.

To post to YouTube, tap the button under a video, or add #post to post right away.
Send /youtube once to connect your channel.

You can still choose with #tags if you like:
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
    post: bool = False


def pick_voice(language: str, gender: str | None) -> str:
    language = language.capitalize()
    matches = [label for label, (_, lang) in VOICES.items() if lang == language]
    if language == "English":  # prefer the US voices for English
        matches.sort(key=lambda label: "US" not in label)
    if gender:
        gendered = [m for m in matches if m.endswith(", " + gender)]
        matches = gendered or matches
    return matches[0] if matches else DEFAULT_VOICE


def parse_request(text: str, plan=None) -> Request:
    """Settings come from the #tags first, then from the planner's choices, then from defaults."""
    tags = [t.lower() for t in re.findall(r"#(\w+)", text)]
    topic = re.sub(r"\s+", " ", re.sub(r"#\w+", "", text)).strip()
    if plan is not None and plan.topic:
        topic = plan.topic
    req = Request(topic=topic, post="post" in tags)
    language = next((t for t in tags if t in LANG_TAGS), None)
    if not language and plan is not None:
        language = plan.language.lower()
    if not language:
        language = next((lang for pattern, lang in SCRIPT_LANGS if re.search(pattern, topic)), "english")
    gender = "female" if "female" in tags else ("male" if "male" in tags else None)
    if not gender and plan is not None:
        gender = plan.gender
    req.voice = pick_voice(language, gender)
    if plan is not None:
        req.style, req.seconds = plan.style, plan.seconds
    for t in tags:
        if t in STYLE_TAGS:
            req.style = STYLE_TAGS[t]
        m = re.fullmatch(r"(\d{2})s?", t)
        if m:
            req.seconds = min(60, max(30, int(m.group(1))))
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


def with_character(visual: str, character: str) -> str:
    """Makes sure every picture prompt describes the main character the same way."""
    character = (character or "").strip().rstrip(".")
    if not character:
        return visual
    key = " ".join(character.lower().split()[:4])
    return visual if key in visual.lower() else f"{character}: {visual}"


def caption_for(script) -> str:
    tags = " ".join("#" + h.strip().lstrip("#").replace(" ", "") for h in (script.hashtags or []) if h.strip())
    if "#shorts" not in tags.lower():
        tags = (tags + " #Shorts").strip()
    desc = (script.description or "").strip()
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


def youtube_keyboard() -> str:
    return json.dumps({"inline_keyboard": [[{"text": YT_BUTTON, "callback_data": "yt"}]]})


def handle(chat_id: int, text: str) -> None:
    text = (text or "").strip()
    if not text or text.startswith("/start") or text.startswith("/help"):
        if not WEBHOOK_UPDATE:  # the instant-replies helper already answered
            send(chat_id, HELP)
        return
    if text.startswith("/youtube"):
        connect_youtube(chat_id)
        return
    if len(re.sub(r"#\w+", "", text).strip()) < 3:
        send(chat_id, "Please send a topic, for example: Why octopuses are so smart")
        return
    from videobot.planner import plan_video

    req = parse_request(text, plan_video(text))
    if WEBHOOK_UPDATE:  # "Got it" was already sent instantly
        send(chat_id, f"🎬 Voice: {req.voice} · Style: {req.style} · About {req.seconds}s")
    else:
        send(chat_id, f"👍 Making your video about \"{req.topic}\"\n"
                      f"Voice: {req.voice} · Style: {req.style} · About {req.seconds}s\n"
                      "This takes a few minutes...")
    from videobot.images import PictureError, default_provider
    from videobot.pipeline import make_video
    from videobot.script_writer import ScriptError, write_script

    log_lines: list[str] = []

    def log(line: str) -> None:
        print(line)
        log_lines.append(line)

    try:
        n_scenes = max(6, min(14, round(req.seconds / 4.5)))
        script = write_script(req.topic, req.seconds, n_scenes, voice_language(req.voice), req.style)
        from videobot.script_writer import LAST_WRITER
        print(f"Script written by {LAST_WRITER[0]}: {script.title}")
        rows = [[s.narration, with_character(s.visual, script.character)] for s in script.scenes]
        video = make_video(rows, script.title, req.style, req.voice, default_provider(),
                           "720p (faster)", log=log, strict=True)
        if video.stat().st_size > MAX_UPLOAD_BYTES:
            send(chat_id, "⚠️ The video came out bigger than Telegram allows (50 MB). "
                          "Try a shorter length, like #30s.")
            return
        caption = caption_for(script)
        with open(video, "rb") as f:
            sent = tg("sendVideo", chat_id=chat_id, caption=caption, supports_streaming="true",
                      width="720", height="1280", reply_markup=youtube_keyboard(),
                      files={"video": (video.name, f, "video/mp4")})
        VIDEOS[sent["message_id"]] = video
        narration = "\n\n".join(f"{i + 1}. {s.narration}" for i, s in enumerate(script.scenes))
        send(chat_id, f"📝 Script:\n{narration}")
        if req.post:
            post_to_youtube(chat_id, sent)
    except PictureError as e:
        print(e)
        send(chat_id, "⚠️ I couldn't make the pictures for this video, so I didn't send a video with "
                      f"plain backgrounds. What went wrong: {str(e)[:500]}\nPlease try again in a few minutes.")
    except ScriptError as e:
        send(chat_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Sorry, something went wrong making the video: {e}\nPlease try again.")


YT_SETUP_NEEDED = ("To post to YouTube, the bot needs a one-time setup first "
                   "(see \"Post to YouTube\" in the README on GitHub). Then send /youtube.")


def connect_youtube(chat_id: int) -> None:
    from videobot import youtube

    if not youtube.configured():
        send(chat_id, YT_SETUP_NEEDED)
        return
    try:
        device = youtube.start_sign_in()
        send(chat_id, f"🔑 Connect your YouTube channel:\n1. Open {device['verification_url']}\n"
                      f"2. Enter this code: {device['user_code']}\n"
                      "3. Choose your channel's Google account and allow access.\n"
                      "If Google says the app isn't verified, tap Advanced, then Go to (app name).\n"
                      "I'll wait 10 minutes.")
        refresh = youtube.wait_for_sign_in(device, max_wait=600)
        youtube.save_refresh_token(YT_TOKEN_FILE, refresh, TOKEN)
        send(chat_id, "✅ YouTube connected! Tap \"Post to YouTube\" under any video.")
    except youtube.YouTubeError as e:
        send(chat_id, f"⚠️ {e}")


def post_to_youtube(chat_id: int, message: dict) -> None:
    from videobot import youtube

    if not youtube.configured():
        send(chat_id, YT_SETUP_NEEDED)
        return
    refresh = youtube.load_refresh_token(YT_TOKEN_FILE, TOKEN)
    if not refresh:
        send(chat_id, "First connect your YouTube channel: send /youtube")
        return
    video = VIDEOS.get(message.get("message_id"))
    try:
        if not video or not video.exists():
            video = download_video(message)
        title, description, hashtags = parse_caption(message.get("caption", ""))
        send(chat_id, "📤 Posting to YouTube...")
        link = youtube.upload(video, youtube.build_metadata(title, description, hashtags), refresh)
        send(chat_id, f"✅ Posted to YouTube: {link}")
        try:
            tg("editMessageReplyMarkup", chat_id=chat_id, message_id=message["message_id"],
               reply_markup=json.dumps({"inline_keyboard": [[{"text": "▶️ Watch on YouTube", "url": link}]]}))
        except Exception as e:
            print(f"Could not update the button: {e}")
    except youtube.YouTubeError as e:
        send(chat_id, f"⚠️ {e}")
    except Exception as e:
        traceback.print_exc()
        send(chat_id, f"⚠️ Couldn't post to YouTube: {e}")


def download_video(message: dict) -> Path:
    file_id = (message.get("video") or message.get("document") or {}).get("file_id")
    if not file_id:
        raise RuntimeError("I can't find the video in that message.")
    info = tg("getFile", file_id=file_id)  # Telegram lets bots download files up to 20 MB
    r = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{info['file_path']}", timeout=300)
    r.raise_for_status()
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
        if cb.get("data") == "yt":
            post_to_youtube(chat_id, msg)
        return True
    if time.time() - started > MAX_RUN_SECONDS:
        send(chat_id, "I'm busy right now. Please send that again in a few minutes.")
        return False
    handle(chat_id, msg.get("text") or msg.get("caption") or "")
    return True


def tg_quiet(method: str, **kwargs) -> None:
    try:
        tg(method, **kwargs)
    except Exception as e:
        print(e)


def run_once(started: float, wait: int = 0) -> int:
    """Handle all waiting messages. Returns how many were handled."""
    updates = tg("getUpdates", timeout=wait, allowed_updates='["message","callback_query"]')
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
    if WEBHOOK_UPDATE:  # started by the instant-replies helper for one message
        handle_update(json.loads(WEBHOOK_UPDATE), time.time())
        print("Handled 1 message from the instant-replies helper.")
        return
    if "--loop" in sys.argv:  # keep running on your own computer
        print("Bot running. Press Ctrl+C to stop.")
        while True:
            run_once(time.time(), wait=50)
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
