"""K, Dec 21: two Brain videos were both scheduled for Tue 22 Dec (two Publish taps 9 seconds apart)."""
import importlib
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "1")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    import telegram_bot
    b = importlib.reload(telegram_bot)
    from videobot import projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    b.SENT = []
    monkeypatch.setattr(b, "send", lambda chat_id, text, **k: b.SENT.append(text))
    return b


def test_a_day_another_run_claimed_is_skipped(bot, monkeypatch):
    from videobot import projects
    claimed = {"2026-12-22"}  # the other run got there first

    def claim(lineup, day):
        if day in claimed:
            return False
        claimed.add(day)
        return True
    monkeypatch.setattr(projects, "claim_day", claim)
    at = bot.claim_free("brain", datetime(2026, 12, 22, 19, 30, tzinfo=IST))
    assert at.date().isoformat() == "2026-12-23"
    # a second run asking for the same day now gets the day after
    assert bot.claim_free("brain", datetime(2026, 12, 22, 19, 30, tzinfo=IST)).date().isoformat() == "2026-12-24"


def test_two_videos_on_one_day_are_spread_out(bot, monkeypatch):
    from videobot import projects, youtube
    monkeypatch.setattr(projects, "claim_day", lambda lineup, day: True)
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda path, secret: "r")
    monkeypatch.setattr(youtube, "scheduled", lambda refresh: [
        {"id": "a", "title": "How to Catch a Dream", "publish_at": "2026-12-22T14:00:00Z"},
        {"id": "b", "title": "Why Some Songs Give You Chills", "publish_at": "2026-12-22T14:00:00Z"},
        {"id": "c", "title": "Another", "publish_at": "2026-12-23T14:00:00Z"},
    ])
    moved = []
    monkeypatch.setattr(youtube, "reschedule", lambda refresh, vid, when: moved.append((vid, when)))
    bot.fix_clashes(chat_id=1)
    assert moved == [("b", "2026-12-24T14:00:00Z")]  # Wed 23 already has a video: Thu 24, 7:30 PM India time
    assert "Why Some Songs Give You Chills" in bot.SENT[0] and "Thu 24 Dec" in bot.SENT[0]


def test_youtube_days_count_as_taken(bot):
    at = bot.next_free("brain", datetime(2026, 12, 22, 19, 30, tzinfo=IST), extra={"2026-12-22"})
    assert at.date().isoformat() == "2026-12-23"
