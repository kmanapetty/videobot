"""Brain fact Shorts (K, Dec 28): one a day from K's topic list, made at 5 PM, sent to K, uploaded at 6:30 PM
with any changes and live at 7:30 PM the same day on the Brain channel. "/brain" makes the next one now."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from videobot import schedule as sch  # noqa: E402
from test_morse_series import IST, bot, ts  # noqa: E402,F401  (the bot fixture)

OTHERS_OFF = {"series": {"morse": {"paused": True}, "scout": {"paused": True}}}


def test_list_is_brain_topics(bot):
    ideas = sch.series_ideas("brain")
    assert len(ideas) == 30 and ideas[0] == "Why you can't see your own eyes move in a mirror"
    assert all(bot.channel_for(i) == "brain" for i in ideas)
    assert sch.series_topic("brain", ideas[0]) == ideas[0]  # no "Brain fact:" label in front
    assert sch.off_days("brain") == set() and sch.how_often("brain") == "one every day"
    req = bot.parse_request(ideas[0])
    from videobot.brain_playbook import BRAIN_SECONDS
    assert req.seconds == BRAIN_SECONDS


def test_made_at_5_pm_and_posted_at_6_30_the_same_day():
    done = {"series": {"brain": {"since": ts("2026-12-28 22:00"), "slots": {}}}}
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-29 16:30")) == []
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-29 17:00")) == [("make", "brain", "2026-12-29", 0)]
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-29 18:35")) == []  # too late to make today's
    done["series"]["brain"]["slots"]["2026-12-29"] = {"n": 0, "state": "ready", "msg": {"message_id": 1}}
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-29 18:00")) == []  # K can still change it
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-29 18:30")) == [("post", "brain", "2026-12-29", None)]
    # A day another Brain video already has is skipped; the list carries on the next day.
    done["series"]["brain"]["slots"]["2026-12-29"]["state"] = "posted"
    done["taken"] = {"brain": ["2026-12-30"]}
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-30 17:10")) == []
    assert sch.series_due(OTHERS_OFF, done, ts("2026-12-31 17:10")) == [("make", "brain", "2026-12-31", 1)]
    coming = sch.series_coming(OTHERS_OFF, done, "brain", count=2, now=ts("2026-12-29 20:00"))
    assert [k for k, _ in coming] == ["2026-12-31", "2027-01-01"]


def test_slash_brain_makes_the_next_one_now(bot, monkeypatch):
    calls = []
    monkeypatch.setattr(bot, "run_series", lambda **k: calls.append(k))
    bot.handle(1, "/brain")
    assert calls == [{"force": "brain", "chat_id": 1}] and "Making the next Brain fact Short" in bot.SENT[-1]
    bot.handle(1, "/brain list")
    assert len(calls) == 1 and "7:30 PM" in bot.SENT[-1] and "on the Brain channel" in bot.SENT[-1]
    bot.handle(1, "pause brain")
    assert "paused" in bot.SENT[-1] and sch.series_paused(sch.load(bot.STATE_DIR), "brain")


def test_run_makes_brain_short_with_its_wishes(bot, monkeypatch):
    sch.save_done(bot.STATE_DIR, {"series": {n: {"since": ts("2026-12-28 22:00"), "slots": {}}
                                             for n in ("brain", "morse", "scout")}})
    sch.save(bot.STATE_DIR, OTHERS_OFF)
    real = sch.series_due
    monkeypatch.setattr(sch, "series_due", lambda s, d, now=None: real(s, d, ts("2026-12-29 17:05")))
    seen = []

    def fake_write(req):
        seen.append(req)
        raise RuntimeError("stop here")
    monkeypatch.setattr(bot, "write_for", fake_write)
    bot.run_series(chat_id=1)
    req = seen[0]
    assert req.topic == sch.series_ideas("brain")[0] and "Brain fact series" in req.instructions
    slot = sch.load_done(bot.STATE_DIR)["series"]["brain"]["slots"]["2026-12-29"]
    assert slot["state"] == "trying" and slot["n"] == 0


def test_series_brain_video_keeps_its_day_and_other_brain_videos_avoid_it(bot):
    done = sch.load_done(bot.STATE_DIR)
    done["series"] = {"brain": {"since": 0, "slots": {"2026-12-29": {"n": 0, "state": "ready", "vid": "abc"}}}}
    sch.save_done(bot.STATE_DIR, done)
    msg = {"reply_markup": {"inline_keyboard": [[{"callback_data": "edit:abc"}]]}}
    at, day = bot.series_time_for(msg, "brain")
    assert day == "2026-12-29" and at.astimezone(IST).strftime("%H:%M") == "19:30"
    assert "2026-12-29" in bot.taken_days("brain")  # an instant Brain video goes to another day
    other = {"reply_markup": {"inline_keyboard": [[{"callback_data": "edit:zzz"}]]}}
    assert bot.series_time_for(other, "brain")[1] is None
