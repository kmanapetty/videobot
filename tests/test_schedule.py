"""Offline checks for daily videos from an idea list."""
import importlib
import json
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from videobot import schedule as sch  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")


def ts(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp()


def test_due_slot_timing():
    sched = {"ideas": ["cats", "dogs"], "times": ["18:00"], "since": ts("2026-12-05 12:00"), "chat_id": 1}
    done = {}
    assert sch.due_slot(sched, done, ts("2026-12-05 15:00")) is None  # too early
    assert sch.due_slot(sched, done, ts("2026-12-05 15:40")) == ("2026-12-05 18:00", "cats")
    done = {"slots": {"2026-12-05 18:00": {"idea": "cats", "state": "made"}}}
    assert sch.due_slot(sched, done, ts("2026-12-05 19:00")) is None
    assert sch.due_slot(sched, done, ts("2026-12-06 15:45")) == ("2026-12-06 18:00", "dogs")
    # A time set after today's slot doesn't make a video for a slot that's already past.
    late = dict(sched, since=ts("2026-12-05 19:00"))
    assert sch.due_slot(late, {}, ts("2026-12-05 19:10")) is None
    # A slot still being tried keeps its idea; a skipped one moves on.
    trying = {"slots": {"2026-12-05 18:00": {"idea": "cats", "state": "trying"}}}
    assert sch.due_slot(sched, trying, ts("2026-12-05 18:30")) == ("2026-12-05 18:00", "cats")
    # Paused or out of ideas: nothing.
    assert sch.due_slot(dict(sched, paused=True), {}, ts("2026-12-05 16:00")) is None
    used = {"slots": {"a": {"idea": "cats", "state": "made"}, "b": {"idea": "dogs", "state": "skipped"}}}
    assert sch.due_slot(sched, used, ts("2026-12-06 16:00")) is None


def test_two_a_day_and_upcoming():
    sched = {"ideas": ["a", "b", "c"], "times": sch.clean_times(["18:00", "9:00", "25:00"]),
             "since": ts("2026-12-05 09:30")}
    assert sched["times"] == ["09:00", "18:00"]
    up = sch.next_slots(sched, {}, count=3, now=ts("2026-12-05 10:00"))
    assert up == [("2026-12-05 18:00", "a"), ("2026-12-06 09:00", "b"), ("2026-12-06 18:00", "c")]
    assert sch.pretty("2026-12-06 18:00") == "Sun 6 Dec, 6:00 PM"


def test_workflow_check_script(tmp_path):
    soon = time.time() + 3600
    at = datetime.fromtimestamp(soon, IST).strftime("%H:%M")
    z = tmp_path / "state.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("schedule.json", json.dumps({"ideas": ["cats"], "times": [at], "since": time.time() - 60}))
    out = subprocess.run([sys.executable, str(ROOT / "scripts/schedule_due.py"), str(z)],
                         capture_output=True, text=True, cwd=tmp_path)
    assert out.stdout.strip() == "1", out.stderr
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("owner.txt", "1")
        f.writestr("schedule.json", json.dumps({"series": {"morse": {"paused": True}}}))  # Morse may be due now
    out = subprocess.run([sys.executable, str(ROOT / "scripts/schedule_due.py"), str(z)],
                         capture_output=True, text=True, cwd=tmp_path)
    assert out.stdout.strip() == "0"


def test_youtube_scheduled_publish():
    from videobot import youtube
    meta = youtube.build_metadata("T", "D", ["x"], publish_at="2026-12-06T12:30:00Z")
    assert meta["status"]["privacyStatus"] == "private" and meta["status"]["publishAt"] == "2026-12-06T12:30:00Z"
    assert "publishAt" not in youtube.build_metadata("T", "D", ["x"])["status"]


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    import telegram_bot
    b = importlib.reload(telegram_bot)
    from videobot import projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    sent = []
    monkeypatch.setattr(b, "send", lambda chat_id, text: sent.append(text))
    b.SENT = sent
    return b


def test_idea_list_message_then_daily_video(bot, monkeypatch):
    from videobot import planner
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": planner.Plan(
        intent="schedule", schedule_action="add", ideas=["Why cats purr", "How volcanoes work"],
        times=["18:00"], topic="x", language="English", gender="male", style="Cartoon", seconds=40))
    bot.handle(111, "daily at 6 pm: 1. why cats purr 2. how volcanoes work")
    assert "Why cats purr" in bot.SENT[-1] and "6:00 PM" in bot.SENT[-1]
    sched = sch.load(bot.STATE_DIR)
    assert sched["ideas"] == ["Why cats purr", "How volcanoes work"] and sched["chat_id"] == 111

    # Pretend it's 3:45 PM on a day after the schedule was set: the first video is made and scheduled.
    sched["since"] = ts("2026-12-05 12:00")
    sch.save(bot.STATE_DIR, sched)
    now = ts("2026-12-06 15:45")
    real_due = sch.due_slot
    monkeypatch.setattr(sch, "due_slot", lambda s, d, n=None: real_due(s, d, now))
    monkeypatch.setattr(bot, "pictures_out", lambda: False)
    made = []

    def fake_make(chat_id, idea, key, at):
        made.append((idea, key, at.astimezone(ZoneInfo("UTC")).strftime("%H:%M")))
        return "https://youtube.com/shorts/abc", "vid1"
    monkeypatch.setattr(bot, "make_scheduled", fake_make)
    assert bot.run_schedule() == 1
    assert made == [("Why cats purr", "2026-12-06 18:00", "12:30")]
    assert sch.load_done(bot.STATE_DIR)["slots"]["2026-12-06 18:00"]["state"] == "made"
    assert bot.run_schedule() == 0  # not made twice


def test_scheduled_video_uses_backup_then_waits_if_backup_fails(bot, monkeypatch):
    from videobot import images
    sch.save(bot.STATE_DIR, {"ideas": ["cats"], "times": ["18:00"], "since": 0, "chat_id": 1})
    now = ts("2026-12-06 16:00")
    real_due = sch.due_slot
    monkeypatch.setattr(sch, "due_slot", lambda s, d, n=None: real_due(s, d, now))
    monkeypatch.setattr(bot, "pictures_out", lambda: True)
    monkeypatch.setattr(images, "CF_OUT", [False])

    def busy(*a):
        assert images.cloudflare_out()  # switched to the backup
        e = images.PictureError("busy")
        e.quota_used_up = True
        raise e
    monkeypatch.setattr(bot, "make_scheduled", busy)
    assert bot.run_schedule() == 1 and bot.run_schedule() == 1
    assert sum("used up" in m or "ran out" in m for m in bot.SENT) == 1  # told once, not every half hour
    assert sch.load_done(bot.STATE_DIR)["slots"]["2026-12-06 18:00"]["state"] == "trying"


def test_make_scheduled_uploads_for_its_time(bot, monkeypatch):
    from videobot import planner, script_writer
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": planner.Plan(
        topic="Cats", language="English", gender="male", style="Cartoon", seconds=40))
    monkeypatch.setattr(script_writer, "write_script", lambda *a, **k: "script")
    monkeypatch.setattr(bot, "add_part", lambda script, channel, wishes="", topic="": script)
    monkeypatch.setattr(bot, "make_and_send", lambda chat_id, req, script, intro="": {"message_id": 5})
    seen = {}
    monkeypatch.setattr(bot, "post_to_youtube", lambda chat_id, msg, channel="scout", publish_at=None: seen.update(at=publish_at, channel=channel) or "link")
    at = sch.slot_time("2026-12-06 18:00")
    assert bot.make_scheduled(1, "why cats purr", "2026-12-06 18:00", at)[0] == "link"
    assert seen["at"] == at
