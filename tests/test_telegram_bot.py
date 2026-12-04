"""Offline checks for the Telegram bot (no internet or keys needed).

Run with:  python -m pytest tests
"""
import importlib
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import telegram_bot
    return importlib.reload(telegram_bot)


def test_parse_defaults(bot):
    r = bot.parse_request("Why octopuses are so smart")
    assert r.topic == "Why octopuses are so smart"
    assert r.voice == "English (US) - Andrew, male"
    assert r.style == "Cartoon" and r.seconds == 45


def test_parse_tags(bot):
    r = bot.parse_request("Why cats purr #hindi #female #anime #40s")
    assert r.topic == "Why cats purr"
    assert r.voice == "Hindi - Swara, female"
    assert r.style == "Anime-like" and r.seconds == 40
    assert bot.parse_request("x #english #female").voice == "English (US) - Emma, female"
    assert bot.parse_request("topic #99s").seconds == 60


def test_language_from_script(bot):
    assert bot.parse_request("आसमान नीला क्यों है").voice.startswith("Hindi")
    assert bot.parse_request("ஏன் வானம் நீலம்").voice.startswith("Tamil")


class FakeTelegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []

    def __call__(self, method, **kw):
        if method == "getUpdates":
            if "offset" in kw:
                self.updates = [u for u in self.updates if u["update_id"] >= kw["offset"]]
                return []
            return list(self.updates)
        if method == "sendMessage":
            self.sent.append((kw["chat_id"], kw["text"]))
        if method == "sendVideo":
            self.sent.append((kw["chat_id"], "VIDEO " + kw["caption"]))
        return {}


def msg(uid, text, update_id):
    return {"update_id": update_id, "message": {"chat": {"id": uid}, "from": {"id": uid}, "text": text}}


def test_first_user_owns_bot_and_video_is_sent(bot, monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 1000)

    class Scene:
        narration, visual = "Hello there.", "a cat"

    class Script:
        title, scenes = "Cats!", [Scene()]

    fake_script = types.ModuleType("videobot.script_writer")
    fake_script.ScriptError = RuntimeError
    fake_script.write_script = lambda *a, **k: Script()
    fake_pipe = types.ModuleType("videobot.pipeline")
    fake_pipe.make_video = lambda *a, **k: video
    fake_images = types.ModuleType("videobot.images")
    fake_images.default_provider = lambda: "Placeholder (fast test)"
    monkeypatch.setitem(sys.modules, "videobot.script_writer", fake_script)
    monkeypatch.setitem(sys.modules, "videobot.pipeline", fake_pipe)
    monkeypatch.setitem(sys.modules, "videobot.images", fake_images)

    fake = FakeTelegram([msg(111, "/start", 1), msg(111, "Why cats purr", 2), msg(222, "hi there", 3)])
    monkeypatch.setattr(bot, "tg", fake)
    import time
    assert bot.run_once(time.time()) == 2
    assert fake.updates == []  # every message confirmed
    texts = [t for _, t in fake.sent]
    assert any("now yours" in t for t in texts)
    assert ("111", "VIDEO 🎬 Cats!") in [(str(c), t) for c, t in fake.sent]
    assert (222, "Sorry, this is a private bot.") in fake.sent
    assert bot.OWNER_FILE.read_text() == "111"
