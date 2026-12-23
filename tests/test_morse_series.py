"""Morse code Shorts: the code is drawn and played from the official table, and the daily series is made the
evening before (ready for K's review by 8 PM) and uploaded on the day to go live at 12 PM."""
import importlib
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from videobot import morse, puzzles  # noqa: E402
from videobot import schedule as sch  # noqa: E402
from videobot.script_writer import Scene, Script  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")


def ts(s: str) -> float:
    return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=IST).timestamp()


def lesson() -> Script:
    return Script(title="Morse code: E and T", hook="Two beeps.", scenes=[
        Scene(narration="Imagine a torch blinking across the lake.", visual="camp at night"),
        Scene(narration="E is one short dit. Listen...", visual="torch", morse="e"),
        Scene(narration="Now, can you read this word?", visual="torch", morse="tee!", morse_quiz=True),
        Scene(narration="It's TEE! Subscribe for the next letters.", visual="torch", morse="TEE"),
    ])


def test_official_codes_and_timing():
    assert morse.encode("sos") == "... --- ..."
    assert morse.encode("Be prepared") == "-... . / .--. .-. . .--. .- .-. . -.."
    assert len(morse.CODE) == 40 and all(set(c) <= {".", "-"} for c in morse.CODE.values())
    tl = morse.timeline("ET", 1.0)  # E: dot 0-1, gap 3, T: dash 4-7
    assert [(a, b) for _, _, a, b in tl] == [(0, 1), (4, 7)]
    sos = morse.timeline("SOS", 1.0)  # one unbroken signal: 1-unit gaps between the letters too
    assert sos[3][2] - sos[2][3] == 1
    assert morse.beeps_seconds("BE PREPARED") <= morse.MAX_BEEPS + 0.5
    assert morse.clean("hello, world!!") == "HELLO, WORLD"


def test_scripts_keep_only_real_morse_and_quiz_gets_thinking_time():
    s = morse.tidy(puzzles.strip(lesson()), morse_topic=True)
    # K, Dec 18: code on screen from the first scene (the first code taught, never the quiz answer)
    assert [x.morse for x in s.scenes] == ["E", "E", "TEE", "TEE"]
    assert s.scenes[2].countdown == 4 and s.scenes[1].countdown == 0 and s.scenes[0].countdown == 0
    ex = morse.scene_extras(s)
    assert not ex[0]["quiz"] and ex[0]["beeps"] > 0 and ex[2]["quiz"] and ex[2]["countdown"] == 4 and ex[1]["beeps"] > 0
    assert morse.is_lesson(s)
    other = morse.tidy(lesson(), morse_topic=False)  # not a Morse topic: no Morse cards at all
    assert not morse.is_lesson(other)
    only_quiz = Script(title="t", hook="h", scenes=[Scene(narration="a", visual="v"),
                                                     Scene(narration="b", visual="v", morse="hi", morse_quiz=True)])
    assert morse.tidy(only_quiz, True).scenes[0].morse == "E"  # never gives the quiz answer away


def test_card_draws_every_letter(tmp_path):
    im = morse.card("SCOUT", 720, lit=(1, 0))
    assert im.width > 600 and im.height > 100
    assert morse.card("BE PREPARED", 720, quiz=True).height > im.height  # wraps onto more rows


def test_morse_video_renders_with_beeps(tmp_path: Path):
    pytest.importorskip("moviepy")
    import imageio_ffmpeg
    from PIL import Image

    from videobot.render import SceneClip, render_video
    from videobot.voice import SpokenScene, Word

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    pic = tmp_path / "pic.png"
    Image.new("RGB", (576, 1024), (120, 180, 230)).save(pic)
    audio = tmp_path / "a.mp3"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "1", str(audio)], check=True)
    s = morse.tidy(lesson(), True)
    clips = [SceneClip(image=pic, spoken=SpokenScene(audio, 1.0, [Word("Listen", 0.1, 0.5)]), extras=e or None)
             for e in morse.scene_extras(s)]
    out = render_video(clips, tmp_path / "v.mp4")
    assert out.stat().st_size > 20_000
    assert clips[2].duration >= 1.0 + clips[2].beeps + 4  # voice, then the beeps, then time to think


def test_series_list_and_conversational_rules():
    ideas = sch.series_ideas("morse")
    assert len(ideas) >= 16 and ideas[0].startswith("What is Morse code")
    notes = (ROOT / "videobot" / "knowledge" / "morse.md").read_text()
    assert "never" in notes and "lesson 5" in notes  # talks to the viewer, not a numbered course


def test_series_timing():
    since = ts("2026-12-16 09:00")
    done = {"series": {"morse": {"since": since, "slots": {}}}}
    assert sch.series_due({}, done, ts("2026-12-16 16:30")) == []  # too early
    assert sch.series_due({}, done, ts("2026-12-16 17:05")) == [("make", "morse", "2026-12-17", 0)]
    # Started after 8 PM: the next day can't be reviewed the evening before, so it starts a day later.
    late = {"series": {"morse": {"since": ts("2026-12-16 21:00"), "slots": {}}}}
    assert sch.series_due({}, late, ts("2026-12-16 21:30")) == []
    assert sch.series_due({}, late, ts("2026-12-17 17:00")) == [("make", "morse", "2026-12-18", 0)]
    # Being made by another run: not started twice.
    done["series"]["morse"]["slots"]["2026-12-17"] = {"n": 0, "state": "trying", "tries": 1,
                                                       "started": ts("2026-12-16 17:05")}
    assert sch.series_due({}, done, ts("2026-12-16 17:35")) == []
    assert sch.series_due({}, done, ts("2026-12-16 18:00")) == [("make", "morse", "2026-12-17", 0)]
    # Ready: uploaded on the day from 10:30, and the next one is made that evening.
    done["series"]["morse"]["slots"]["2026-12-17"] = {"n": 0, "state": "ready", "msg": {"message_id": 1}}
    assert sch.series_due({}, done, ts("2026-12-17 09:00")) == []
    assert sch.series_due({}, done, ts("2026-12-17 10:35")) == [("post", "morse", "2026-12-17", None)]
    assert ("post", "morse", "2026-12-17", None) in sch.series_due({}, done, ts("2026-12-18 09:00"))  # late
    done["series"]["morse"]["slots"]["2026-12-17"]["state"] = "posted"
    assert sch.series_due({}, done, ts("2026-12-17 17:00")) == [("make", "morse", "2026-12-18", 1)]
    assert sch.series_due({"series": {"morse": {"paused": True}}}, done, ts("2026-12-17 17:00")) == []
    # A skipped day's Short is made for the next day instead of being lost.
    done["series"]["morse"]["slots"]["2026-12-18"] = {"n": 1, "state": "skipped"}
    assert sch.series_due({}, done, ts("2026-12-18 17:00")) == [("make", "morse", "2026-12-19", 1)]
    coming = sch.series_coming({}, done, "morse", count=3, now=ts("2026-12-18 17:00"))
    assert [k for k, _ in coming] == ["2026-12-19", "2026-12-20", "2026-12-21"]
    assert coming[0][1] == sch.series_ideas("morse")[1] and coming[1][1] == sch.series_ideas("morse")[2]


def test_workflow_check_sees_series(tmp_path):
    import json
    import zipfile
    z = tmp_path / "state.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(sch.DONE, json.dumps({"series": {"morse": {"since": time.time() - 3 * 86400, "slots": {}}}}))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "schedule_due.py"), str(z)],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "1"  # a 7 PM Short can be made from 5 PM the day before until 6 PM on its day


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
    monkeypatch.setattr(b, "send", lambda chat_id, text, **k: sent.append(text))
    monkeypatch.setattr(b, "backup_pictures", lambda: None)
    b.SENT = sent
    b.STATE_DIR.mkdir(parents=True, exist_ok=True)
    b.OWNER_FILE.write_text("111")
    return b


def test_made_evening_before_changed_version_goes_live(bot, monkeypatch):
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-16 09:00"), "slots": {}}}})
    real = sch.series_due
    clock = [ts("2026-12-16 17:05")]
    monkeypatch.setattr(sch, "series_due", lambda s, d, now=None: real(s, d, clock[0]))
    made = []

    def fake_make(chat_id, name, idea, day, live):
        made.append((idea, day, live.strftime("%H:%M")))
        return {"message_id": 7, "caption": "Morse", "video": {"file_id": "F1"},
                "reply_markup": {"inline_keyboard": [[{"callback_data": "edit:aaa"}]]}}
    monkeypatch.setattr(bot, "make_series_video", fake_make)
    assert bot.run_series() == 1
    assert made == [(sch.series_ideas("morse")[0], "2026-12-17", "19:00")]
    slot = sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2026-12-17"]
    assert slot["state"] == "ready" and slot["vid"] == "aaa" and slot["msg"]["video"]["file_id"] == "F1"
    assert bot.run_series() == 0  # not made twice

    # K changes it in the evening: the changed video replaces it.
    bot.series_swap(111, "aaa", {"message_id": 9, "caption": "Morse v2", "video": {"file_id": "F2"},
                                 "reply_markup": {"inline_keyboard": [[{"callback_data": "edit:bbb"}]]}})
    assert "goes live on Thu 17 Dec at 7:00 PM" in bot.SENT[-1]

    # On the day it's uploaded, set to go live at 12 PM.
    clock[0] = ts("2026-12-17 10:35")
    posted = {}
    monkeypatch.setattr(bot, "post_to_youtube", lambda chat_id, msg, channel="scout", publish_at=None:
                        posted.update(msg=msg, channel=channel, at=publish_at) or "https://youtu.be/x")
    assert bot.run_series() == 1
    assert posted["msg"]["video"]["file_id"] == "F2" and posted["channel"] == "scout"
    assert posted["at"].astimezone(IST).strftime("%Y-%m-%d %H:%M") == "2026-12-17 19:00"
    assert sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2026-12-17"]["state"] == "posted"


def test_morse_messages(bot, monkeypatch):
    bot.handle(111, "pause Morse")
    assert sch.series_paused(sch.load(bot.STATE_DIR), "morse") and "paused" in bot.SENT[-1]
    bot.handle(111, "resume morse")
    assert not sch.series_paused(sch.load(bot.STATE_DIR), "morse") and "7:00 PM" in bot.SENT[-1]
    calls = []
    monkeypatch.setattr(bot, "run_series", lambda force="", chat_id=None: calls.append(force))
    bot.handle(111, "/morse now")
    assert calls == ["morse"]
    assert not bot.MORSE_RE.search("Make a Morse code lesson about the letters A and N")  # a one-off video


def test_morse_topic_goes_to_morse_playlist():
    import telegram_bot as b
    topics = [sch.series_topic("morse", i) for i in sch.series_ideas("morse")]
    assert all(b.channel_for(t) == "scout" and b.playlist_for("scout", t) == "morse" for t in topics)
    assert all(b.is_morse(t) for t in topics)


def test_series_request_settings(bot, monkeypatch):
    from videobot import script_writer
    seen = {}
    monkeypatch.setattr(script_writer, "write_script", lambda topic, seconds, *a, **k: seen.update(topic=topic, seconds=seconds) or Script(title="E and T in Morse code", hook="h", scenes=[Scene(narration="a", visual="b")]))
    monkeypatch.setattr(bot, "make_and_send", lambda chat_id, req, script, intro="": seen.update(req=req, intro=intro, script=script) or {"message_id": 1})
    live = sch._at(datetime(2026, 12, 17).date(), "12:00")
    bot.make_series_video(111, "morse", sch.series_ideas("morse")[3], "2026-12-17", live)
    req = seen["req"]
    assert seen["topic"] == "Morse code: " + sch.series_ideas("morse")[3] and seen["seconds"] == 35
    assert req.style == "Minimal" and "Ava" in req.voice and not req.puzzle
    assert "Thu 17 Dec" in seen["intro"] and "Make changes" in seen["intro"]
    assert "Part" not in seen["script"].title and "ONLY" in req.instructions


def test_morse_now_fills_the_next_day(bot, monkeypatch):
    done = {"series": {"morse": {"since": ts("2026-12-16 00:30"), "slots": {}}}}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(ts("2026-12-16 00:35"), tz)
    monkeypatch.setattr(bot, "datetime", Clock)
    assert bot.next_series_day("morse", done) == "2026-12-16"  # past midnight: today's 12 PM slot
    done["series"]["morse"]["slots"]["2026-12-16"] = {"n": 0, "state": "ready"}
    assert bot.next_series_day("morse", done) == "2026-12-17"
    # The next one is still made the evening before, with the next idea.
    assert sch.series_due({}, done, ts("2026-12-16 17:00")) == [("post", "morse", "2026-12-16", None),
                                                             ("make", "morse", "2026-12-17", 1)]


def test_series_wishes_keep_each_short_to_its_idea():
    import telegram_bot as b
    ideas = sch.series_ideas("morse")
    w = b.series_wishes(ideas, 0)
    assert "ONLY" in w and ideas[1] in w and "already know" not in w
    assert ideas[3] in b.series_wishes(ideas, 5)


def test_morse_shorts_in_a_row_get_different_places_and_people():
    import telegram_bot as b
    from videobot import schedule as sch
    ideas = sch.series_ideas("morse")
    looks = [(p, h) for k in range(len(ideas)) for p in b.MORSE_PLACES if p in b.series_wishes(ideas, k)
             for h in b.MORSE_HEROES if h in b.series_wishes(ideas, k)]
    assert len(looks) == len(ideas) and len(set(looks)) == len(ideas)
    assert all(a[0] != c[0] and a[1] != c[1] for a, c in zip(looks, looks[1:]))
    assert "dark lake" in b.series_wishes(ideas, 8)  # told to stay away from it


def test_morse_videos_never_get_a_part_number():
    import telegram_bot as b
    s = Script(title="Can You Talk With Just Two Sounds?", hook="h", scenes=[Scene(narration="Hi", visual="v")])
    s = b.add_part(s, "scout", "", "Morse code: What is Morse code?")
    assert "Part" not in s.title and "Part" not in s.scenes[0].narration


def test_morse_redo_replaces_the_coming_short(bot, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(ts("2026-12-16 00:45"), tz)
    monkeypatch.setattr(bot, "datetime", Clock)
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": time.time() - 3600, "slots": {
        "2026-12-16": {"n": 0, "state": "ready", "vid": "old", "msg": {"message_id": 1}}}}}})
    made = []
    monkeypatch.setattr(bot, "make_series_video", lambda chat_id, name, idea, day, live: made.append((idea, day)) or
                        {"message_id": 3, "video": {"file_id": "N"}, "reply_markup": {"x": "edit:new"}})
    bot.handle(111, "/morse redo")
    assert made == [(sch.series_ideas("morse")[0], "2026-12-16")]
    slot = sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2026-12-16"]
    assert slot["state"] == "ready" and slot["vid"] == "new"


def test_morse_hold_stops_the_automatic_upload(bot):
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-15 09:00"), "slots": {
        "2026-12-16": {"n": 0, "state": "ready", "msg": {"message_id": 1}}}}}})
    bot.handle(111, "/morse hold")
    done = sch.load_done(bot.STATE_DIR)
    assert done["series"]["morse"]["slots"]["2026-12-16"]["hold"]
    assert not [d for d in sch.series_due({}, done, ts("2026-12-16 10:45")) if d[0] == "post"]
    assert not [d for d in sch.series_due({}, done, ts("2026-12-17 10:45")) if d[0] == "post"]


def test_morse_redo_moves_a_skipped_day_to_the_next_day(bot, monkeypatch):
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-15 09:00"), "slots": {
        "2026-12-16": {"n": 0, "state": "ready", "hold": True, "vid": "old", "msg": {"message_id": 1}}}}}})

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(ts("2026-12-17 00:45"), tz)
    monkeypatch.setattr(bot, "datetime", Clock)
    made = []
    monkeypatch.setattr(bot, "make_series_video", lambda chat_id, name, idea, day, live: made.append((idea, day)) or
                        {"message_id": 3, "video": {"file_id": "N"}, "reply_markup": {"x": "edit:new"}})
    bot.handle(111, "/morse redo")
    assert made == [(sch.series_ideas("morse")[0], "2026-12-17")]
    slots = sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]
    assert slots["2026-12-16"]["state"] == "skipped"
    assert slots["2026-12-17"]["state"] == "ready" and slots["2026-12-17"]["hold"]


def test_publish_early_waits_for_7pm(bot, monkeypatch):
    from videobot import youtube
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-15 09:00"), "slots": {
        "2030-01-10": {"n": 1, "state": "ready", "vid": "abc", "msg": {}}}}}})
    msg = {"message_id": 5, "caption": "Can you hear SOS?\n\nLearn Morse code with us.\n\n#MorseCode",
           "reply_markup": {"inline_keyboard": [[{"callback_data": "edit:abc"}]]}}
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda *a: "r")
    monkeypatch.setattr(bot, "download_video", lambda m: Path("v.mp4"))
    monkeypatch.setattr(bot, "already_posted", lambda *a: None)
    monkeypatch.setattr(bot, "add_to_its_playlist", lambda *a: "")
    monkeypatch.setattr(bot, "tg", lambda *a, **k: None)
    seen = {}
    monkeypatch.setattr(youtube, "upload", lambda video, meta, refresh: seen.update(meta=meta) or "https://youtu.be/s")
    assert bot.post_to_youtube(111, msg, "scout") == "https://youtu.be/s"
    assert seen["meta"]["status"]["publishAt"] == "2030-01-10T13:30:00Z"  # 7 PM India time on its own day
    assert sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2030-01-10"]["state"] == "posted"


def test_brain_publish_waits_for_730pm(bot, monkeypatch):
    from videobot import youtube
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda *a: "r")
    monkeypatch.setattr(bot, "download_video", lambda m: Path("v.mp4"))
    monkeypatch.setattr(bot, "already_posted", lambda *a: None)
    monkeypatch.setattr(bot, "add_to_its_playlist", lambda *a: "")
    monkeypatch.setattr(bot, "tg", lambda *a, **k: None)
    seen = {}
    monkeypatch.setattr(youtube, "upload", lambda video, meta, refresh: seen.update(meta=meta) or "https://youtu.be/b")
    bot.post_to_youtube(111, {"message_id": 6, "caption": "Why You Yawn\n\nA fact.\n\n#brain"}, "brain")
    at = datetime.strptime(seen["meta"]["status"]["publishAt"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC"))
    local = at.astimezone(IST)
    assert local.strftime("%H:%M") == "19:30" and 0 < at.timestamp() - time.time() <= 86400 + 900
    assert "7:30 PM on" in bot.SENT[-1]


def test_short_published_by_hand_counts_and_next_one_follows(bot, monkeypatch):
    import json
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-15 09:00"), "slots": {
        "2026-12-16": {"n": 0, "state": "ready", "hold": True, "vid": "v1",
                       "msg": {"caption": "🎬 What Is Morse Code? Read Your First Word in Seconds\n\nText"}}}}}})
    bot.POSTED_FILE.write_text(json.dumps({"scout": {"what is morse code read your first word in seconds": "https://y/1"}}))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(ts("2026-12-17 00:50"), tz)
    monkeypatch.setattr(bot, "datetime", Clock)
    made = []
    monkeypatch.setattr(bot, "make_series_video", lambda chat_id, name, idea, day, live: made.append((idea, day)) or
                        {"message_id": 3, "video": {"file_id": "N"}, "reply_markup": {"x": "edit:v2"}})
    bot.handle(111, "/morse now")
    assert made == [(sch.series_ideas("morse")[1], "2026-12-17")]
    slots = sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]
    assert slots["2026-12-16"]["state"] == "posted" and slots["2026-12-17"]["state"] == "ready"


def _publish_setup(bot, monkeypatch, seen):
    from videobot import youtube
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda *a: "r")
    monkeypatch.setattr(bot, "download_video", lambda m: Path("v.mp4"))
    monkeypatch.setattr(bot, "already_posted", lambda *a: None)
    monkeypatch.setattr(bot, "add_to_its_playlist", lambda *a: "")
    monkeypatch.setattr(bot, "tg", lambda *a, **k: None)
    monkeypatch.setattr(youtube, "upload", lambda video, meta, refresh: seen.append(meta["status"]["publishAt"]) or "l")


def test_second_video_moves_to_next_free_day(bot, monkeypatch):
    seen = []
    _publish_setup(bot, monkeypatch, seen)
    for k in range(3):
        bot.post_to_youtube(111, {"message_id": k, "caption": f"Brain fact {k}\n\nText.\n\n#brain"}, "brain")
    days = [datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(IST) for x in seen]
    assert [d.strftime("%H:%M") for d in days] == ["19:30"] * 3
    assert (days[1] - days[0]).days == 1 and (days[2] - days[1]).days == 1


def test_extra_morse_video_skips_plan_days_and_plan_moves_on(bot, monkeypatch):
    seen = []
    _publish_setup(bot, monkeypatch, seen)
    now = datetime.now(IST)
    today = now.date()
    from datetime import timedelta
    ready = (today + timedelta(days=1)).isoformat()
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": time.time() - 86400 * 3, "slots": {
        ready: {"n": 2, "state": "ready", "vid": "p"}}}}})
    bot.post_to_youtube(111, {"message_id": 9, "caption": "Extra Morse code fun\n\nMorse code.\n\n#morse"}, "scout")
    at = datetime.strptime(seen[0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=ZoneInfo("UTC")).astimezone(IST)
    assert at.date().isoformat() != ready and at.strftime("%H:%M") == "19:00"
    done = sch.load_done(bot.STATE_DIR)
    assert at.date().isoformat() in done["taken"]["morse"]
    # The plan doesn't make a Short for the day the extra video took.
    eve = datetime.combine(at.date() - timedelta(days=1), datetime.min.time()).replace(hour=17, minute=5, tzinfo=IST)
    assert not [d for d in sch.series_due({}, done, eve.timestamp()) if d[0] == "make" and d[2] == at.date().isoformat()]


def redo_after_upload(bot, monkeypatch, make):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromtimestamp(ts("2026-12-23 10:20"), tz)
    monkeypatch.setattr(bot, "datetime", Clock)
    sch.save_done(bot.STATE_DIR, {"series": {"morse": {"since": ts("2026-12-15 09:00"), "slots": {
        "2026-12-22": {"n": 6, "state": "posted", "vid": "m", "link": "https://youtube.com/shorts/live"},
        "2026-12-23": {"n": 7, "state": "posted", "vid": "old", "link": "https://youtube.com/shorts/OLD"}}}}})
    monkeypatch.setattr(bot, "make_series_video", make)
    bot.handle(111, "/morse redo")
    return sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2026-12-23"]


def test_morse_redo_after_the_upload_swaps_the_scheduled_short(bot, monkeypatch):
    from videobot import youtube
    made = []
    sent = {"message_id": 3, "caption": "🎬 New camp word\n\nMorse", "video": {"file_id": "N"},
            "reply_markup": {"x": "edit:new"}}
    slot = redo_after_upload(bot, monkeypatch, lambda c, name, idea, day, live: made.append((idea, day)) or sent)
    assert made == [(sch.series_ideas("morse")[7], "2026-12-23")]
    assert slot["state"] == "ready" and slot["replaces"].endswith("OLD")
    assert bot.series_replaces(sent).endswith("OLD")

    stopped = []
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda *a: "r")
    monkeypatch.setattr(youtube, "recent_uploads", lambda r: {"New camp word": "https://youtube.com/shorts/OLD"})
    monkeypatch.setattr(youtube, "upload", lambda *a: "https://youtube.com/shorts/NEW")
    monkeypatch.setattr(youtube, "unschedule", lambda r, vid: stopped.append(vid))
    monkeypatch.setattr(bot, "download_video", lambda m: "v.mp4")
    monkeypatch.setattr(bot, "add_to_its_playlist", lambda *a: "")
    # Even with the same title, the new version is uploaded and only the old one is held back.
    assert bot.post_to_youtube(111, sent, "scout", publish_at=sch._at(date(2026, 12, 23), "19:00")).endswith("NEW")
    assert stopped == ["OLD"]
    assert sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]["2026-12-23"]["state"] == "posted"


def test_failed_redo_leaves_the_uploaded_short_alone(bot, monkeypatch):
    def fail(*a):
        raise RuntimeError("no pictures")
    slot = redo_after_upload(bot, monkeypatch, fail)
    assert slot == {"n": 7, "state": "posted", "vid": "old", "link": "https://youtube.com/shorts/OLD"}


def test_waiting_for_a_sign_in_does_not_use_up_upload_tries(bot, monkeypatch):
    monkeypatch.setattr(bot, "signed_in", lambda channel: False)
    monkeypatch.setattr(bot, "post_to_youtube", lambda *a, **k: 1 / 0)
    monkeypatch.setattr(sch, "series_due", lambda *a, **k: [("post", "scout", "2026-12-23", None)])
    said = []
    monkeypatch.setattr(bot, "send", lambda chat_id, text, *a, **k: said.append(text))
    sch.save_done(bot.STATE_DIR, {"series": {"scout": {"since": 1, "slots": {
        "2026-12-23": {"n": 3, "state": "ready", "post_tries": 2, "msg": {"message_id": 1}}}}}})
    for _ in range(2):
        bot.run_series(chat_id=111)
    assert sch.load_done(bot.STATE_DIR)["series"]["scout"]["slots"]["2026-12-23"]["post_tries"] == 2
    assert len([t for t in said if "/youtube scout" in t]) == 1  # asked once, not every hour


def test_unschedule_keeps_the_video_private_without_a_go_live_time(monkeypatch):
    from videobot import youtube

    class R:
        status_code = 200
        def json(self):
            return {"items": [{"status": {"privacyStatus": "private", "publishAt": "x", "license": "youtube"}}]}
    put = []
    monkeypatch.setattr(youtube, "_access_token", lambda r: "t")
    monkeypatch.setattr(youtube.requests, "get", lambda *a, **k: R())
    monkeypatch.setattr(youtube.requests, "put", lambda *a, **k: put.append(k["json"]["status"]) or R())
    youtube.unschedule("r", "OLD")
    assert put == [{"license": "youtube", "privacyStatus": "private"}]
