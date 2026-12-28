"""Scout & Guide history Shorts (K, Dec 18): one a day at 12 PM in the "Scout & Guide History" playlist, made
the evening before and sent to K by 8 PM, K's changed version is the one posted, Part N = topic N."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from videobot import schedule as sch  # noqa: E402
from test_morse_series import IST, bot, ts  # noqa: E402,F401  (the bot fixture)


def test_list_parts_and_rules():
    ideas, parts = sch.series_ideas("scout"), sch.series_parts("scout")
    assert parts[0] == 12 and parts == list(range(12, 12 + len(parts)))
    assert ideas[0].startswith("1896, the left handshake") and not ideas[0][0:3].endswith(".")
    cfg = sch.SERIES["scout"]
    assert cfg["time"] == "12:00" and cfg["channel"] == "scout" and cfg["playlist"] == "Scout & Guide History"
    assert sch.series_ideas("morse")[0].startswith("What is Morse code")  # Morse lines have no numbers
    assert sch.series_parts("morse")[0] is None


def test_timing_and_published_parts_skipped():
    done = {"series": {"scout": {"since": ts("2026-12-18 21:00"), "slots": {}}}}
    # Started after 8 PM: tomorrow can't be reviewed in time, so the first Short is for the day after.
    assert sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-18 22:00")) == []
    due = sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-19 17:00"))
    assert due == [("make", "scout", "2026-12-20", 0)]
    done["series"]["scout"]["published"] = [0]  # K published Part 12 by hand
    due = sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-19 17:00"))
    assert due == [("make", "scout", "2026-12-20", 1)]
    done["series"]["scout"]["slots"]["2026-12-20"] = {"n": 1, "state": "ready", "msg": {"message_id": 1}}
    assert sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-20 07:30")) == []
    assert sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-20 08:05")) == \
        [("post", "scout", "2026-12-20", None)]
    coming = sch.series_coming({}, done, "scout", count=2, now=ts("2026-12-19 18:00"))
    assert [k for k, _ in coming] == ["2026-12-20", "2026-12-21"] and coming[1][1] == sch.series_ideas("scout")[2]


def test_made_with_part_number_and_posted_at_noon(bot, monkeypatch):
    bot.PARTS_FILE.write_text(json.dumps({"scout_posted": 12}))  # Part 12 is already on YouTube
    sch.save_done(bot.STATE_DIR, {"series": {"scout": {"since": ts("2026-12-18 21:00"), "slots": {}},
                                             "morse": {"since": ts("2026-12-18 21:00"), "slots": {}}}})
    sch.save(bot.STATE_DIR, {"series": {"morse": {"paused": True}}})
    real = sch.series_due
    clock = [ts("2026-12-19 17:05")]
    monkeypatch.setattr(sch, "series_due", lambda s, d, now=None: real(s, d, clock[0]))
    wishes = []

    def fake_write(req):
        wishes.append((req.topic, req.instructions))
        raise RuntimeError("stop here")
    monkeypatch.setattr(bot, "write_for", fake_write)
    bot.run_series()
    topic, inst = wishes[0]
    assert "Scout sign and the Scout salute" in topic and inst.startswith("This is Part 13 ")
    assert bot.channel_for(topic) == "scout" and bot.playlist_for("scout", topic) == "history"

    from videobot.script_writer import Scene, Script
    s = Script(title="The Boys Who Ran Through the Siege", hook="Bullets overhead.",
               scenes=[Scene(narration="Bullets overhead.", visual="town")])
    s = bot.add_part(s, "scout", inst, topic)
    assert s.title.endswith("| Part 13") and s.scenes[0].narration.startswith("Part 13!")

    legend = bot.history_wishes("scout", 0)
    assert "Part 12" in legend and "not a proven fact" in legend

    # A Scout history Short K publishes early goes live at 12 PM on its own day.
    slots = sch.load_done(bot.STATE_DIR)["series"]["scout"]["slots"]
    done = sch.load_done(bot.STATE_DIR)
    done["series"]["scout"]["slots"]["2026-12-20"] = {"n": 1, "state": "ready", "vid": "abc"}
    sch.save_done(bot.STATE_DIR, done)
    msg = {"reply_markup": {"inline_keyboard": [[{"callback_data": "edit:abc"}]]}}
    at, day = bot.series_time_for(msg, "scout")
    assert day == "2026-12-20" and at.astimezone(IST).strftime("%H:%M") == "12:00"
    assert slots is not None


def test_scout_messages(bot, monkeypatch):
    bot.handle(111, "pause Scout")
    assert sch.series_paused(sch.load(bot.STATE_DIR), "scout") and "paused" in bot.SENT[-1]
    assert not sch.series_paused(sch.load(bot.STATE_DIR), "morse")
    bot.handle(111, "resume scout")
    assert not sch.series_paused(sch.load(bot.STATE_DIR), "scout") and "12:00 PM" in bot.SENT[-1]
    assert "Scout & Guide History" in bot.SENT[-1]
    calls = []
    monkeypatch.setattr(bot, "run_series", lambda force="", chat_id=None, redo=False: calls.append(force))
    bot.handle(111, "/scout now")
    bot.handle(111, "/morse now")
    assert calls == ["scout", "morse"]
    assert not bot.SCOUT_RE.search("Why Scouts salute with three fingers")  # a one-off video


def test_k_is_told_once_when_five_topics_are_left(bot, monkeypatch):
    """K, Dec 28: say so when the Scout history list is down to its last 5 topics."""
    total, last = len(sch.series_ideas("scout")), sch.series_parts("scout")[-1]
    since = ts("2026-12-18 21:00")
    sch.save_done(bot.STATE_DIR, {"series": {n: {"since": since, "slots": {}} for n in sch.SERIES}})
    due = []
    monkeypatch.setattr(sch, "series_due", lambda *a, **k: due)
    monkeypatch.setattr(bot, "pictures_out", lambda: False)
    monkeypatch.setattr(bot, "make_series_video", lambda *a: {"message_id": 1, "video": {"file_id": "F"}})

    def told():
        return [t for t in bot.SENT if "left on the list" in t]
    bot.PARTS_FILE.write_text(json.dumps({"scout_posted": last - 6}))
    bot.run_series()
    assert not told()  # 6 left
    due[:] = [("make", "scout", "2027-01-12", total - 6)]
    bot.run_series()  # the 6th from last is made: 5 left
    assert len(told()) == 1 and "Only 5 Scout & Guide history topics are left" in told()[0]
    assert told()[0].count("• Part ") == 5 and f"• Part {last}: " in told()[0]
    due[:] = [("make", "scout", "2027-01-13", total - 5)]
    bot.run_series()
    assert len(told()) == 1  # told once, not every day

    ideas = sch.series_ideas("scout")  # K adds 10 topics: told again only when those run low
    monkeypatch.setattr(sch, "series_ideas", lambda n: ideas + [f"new {k}" for k in range(10)])
    done = sch.load_done(bot.STATE_DIR)
    assert sch.series_running_low({}, done, "scout") == []
    done["series"]["scout"]["published"] = list(range(total + 5))
    assert len(sch.series_running_low({}, done, "scout")) == 5
    assert sch.series_running_low({"series": {"scout": {"paused": True}}}, done, "scout") == []
