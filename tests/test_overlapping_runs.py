"""Dec 21-23: overlapping runs wiped each other's notes (Part 15 was made twice), and the bot only noticed an
ended YouTube sign-in when an upload failed."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from test_morse_series import bot, ts  # noqa: F401  (the bot fixture)
from videobot import projects, schedule as sch, youtube


def slots(scout, morse=None):
    return {"series": {"scout": {"slots": {"23": scout}}, "morse": {"slots": {"24": morse} if morse else {}}},
            "taken": {"scout": ["22"]}}


def test_two_runs_keep_both_changes(tmp_path):
    sch.save_done(tmp_path, slots({"state": "trying"}))
    mine = sch.load_done(tmp_path)  # /morse now starts while Part 15 is being made
    sch.save_done(tmp_path, dict(slots({"state": "ready", "vid": "v"}), taken={"scout": ["22", "23"]}))
    mine["series"]["morse"]["slots"]["24"] = {"state": "trying"}
    sch.save_done(tmp_path, mine)
    mine["series"]["morse"]["slots"]["24"]["state"] = "ready"
    sch.save_done(tmp_path, mine)  # a second save with the same old copy
    got = sch.load_done(tmp_path)
    assert got == dict(slots({"state": "ready", "vid": "v"}, {"state": "ready"}), taken={"scout": ["22", "23"]})


def test_removed_things_stay_removed():
    assert sch.merge({"a": 1, "b": 1}, {"b": 1}, {"a": 1, "b": 2}) == {"b": 2}
    assert sch.merge([1, 2], [2, 3], [1, 2, 4]) == [2, 3, 4]


def test_saved_memory_keeps_the_other_runs_notes(tmp_path, monkeypatch):
    remote = {"schedule_done.json": json.dumps(slots({"state": "trying"})).encode()}
    monkeypatch.setattr(projects, "_find_asset", lambda name: ({"id": 1}, {"id": 2}, ("o/r", {})))
    monkeypatch.setattr(projects, "_download_state", lambda: dict(remote))
    saved = {}

    def upload(repo, headers, rel, name, blob, timeout):
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            saved.update({n: json.loads(z.read(n)) for n in z.namelist()})
    monkeypatch.setattr(projects, "_replace_asset", upload)
    assert projects.load_state(tmp_path)
    done = sch.load_done(tmp_path)
    remote["schedule_done.json"] = json.dumps(slots({"state": "ready"})).encode()  # the other run finishes
    done["series"]["morse"]["slots"]["24"] = {"state": "trying"}
    import time
    time.sleep(0.05)
    sch.save_done(tmp_path, done)
    projects.save_state(tmp_path)
    assert saved["schedule_done.json"] == slots({"state": "ready"}, {"state": "trying"})


def test_sign_in_is_asked_for_a_day_early_once_a_day_in_the_daytime():
    signed = ts("2026-12-16 09:00")
    s = {"scout": {"at": signed}}
    assert not sch.signin_due("scout", s, True, ts("2026-12-21 12:00"))
    assert sch.signin_due("scout", s, True, ts("2026-12-22 09:30"))
    assert not sch.signin_due("scout", s, True, ts("2026-12-22 23:30"))  # not at night
    s["scout"]["told"] = ts("2026-12-22 09:30")
    assert not sch.signin_due("scout", s, True, ts("2026-12-22 15:00"))
    assert sch.signin_due("scout", s, False, ts("2026-12-23 09:00"))


def test_ended_sign_in_sends_one_message_with_a_button(bot, monkeypatch):  # noqa: F811
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(bot, "owner_chat", lambda: 111)
    monkeypatch.setattr(sch.time, "time", lambda: ts("2026-12-23 09:00"))
    bot.STATE_DIR.mkdir(parents=True, exist_ok=True)
    youtube.save_refresh_token(bot.yt_token_file("scout"), "r", bot.TOKEN)

    def ended(refresh):
        raise youtube.SignInExpired("ended")
    monkeypatch.setattr(youtube, "_access_token", ended)
    said = []
    monkeypatch.setattr(bot, "send", lambda chat, text, **k: said.append((text, k["reply_markup"])))
    bot.check_signins()
    bot.check_signins()
    assert len(said) == 1 and "Scout" in said[0][0] and "yc:scout" in said[0][1]  # Brain was never connected here
    assert not bot.signed_in("scout")


def test_a_topic_already_on_youtube_is_not_made_again(bot, monkeypatch):  # noqa: F811
    monkeypatch.setattr(bot, "scout_posted_part", lambda channel: 15)
    n = sch.series_parts("scout").index(15)
    now = datetime.now(ZoneInfo(sch.TZ)).date().isoformat()
    sch.save_done(bot.STATE_DIR, {"series": {"scout": {"since": 1, "slots": {
        now: {"n": n, "state": "trying", "tries": 1, "started": 1}}}}})
    monkeypatch.setattr(sch, "series_due", lambda *a, **k: [])
    bot.run_series(chat_id=111)
    assert now not in sch.load_done(bot.STATE_DIR)["series"]["scout"]["slots"]


def test_connect_tapped_twice_gives_no_false_timed_out(bot, monkeypatch):  # noqa: F811
    """Dec 28: K tapped Connect twice and used one code; the other said "Sign-in timed out" after it had worked."""
    import time
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "start_sign_in", lambda: {"verification_url": "u", "user_code": "c"})

    def timed_out(device, max_wait):
        raise youtube.YouTubeError("Sign-in timed out.")
    monkeypatch.setattr(youtube, "wait_for_sign_in", timed_out)
    said, saved = [], {}
    monkeypatch.setattr(bot, "send", lambda chat, text, **k: said.append(text))
    monkeypatch.setattr(projects, "saved_state_file", lambda name: saved.get(name))
    other = bot.STATE_DIR.parent / "other.token"
    youtube.save_refresh_token(other, "new", bot.TOKEN)
    saved[bot.yt_token_file("scout").name] = other.read_bytes()

    saved["signins.json"] = json.dumps({"scout": {"at": time.time() - 7 * 86400}}).encode()  # last week's sign-in
    assert not bot.connect_youtube(111, "scout")
    assert "timed out" in said[-1]

    said.clear()
    saved["signins.json"] = json.dumps({"scout": {"at": time.time() + 60}}).encode()  # the other code was used
    assert bot.connect_youtube(111, "scout")
    assert not any("timed out" in t for t in said)
    assert youtube.load_refresh_token(bot.yt_token_file("scout"), bot.TOKEN) == "new"


def test_instant_replies_do_not_end_the_run_in_an_error(bot, monkeypatch):  # noqa: F811
    import pytest

    def tg(method, **k):
        raise RuntimeError("Telegram getUpdates failed: Conflict: can't use getUpdates method while webhook is active")
    monkeypatch.setattr(bot, "tg", tg)
    assert bot.run_once(0) == 0
    monkeypatch.setattr(bot, "tg", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Unauthorized")))
    with pytest.raises(RuntimeError):
        bot.run_once(0)
