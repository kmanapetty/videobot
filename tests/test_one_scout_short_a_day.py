"""K, Dec 28: for two weeks the Scout channel gets one Short a day: Morse on Wed and Sat, history on the rest."""
from datetime import date, datetime, timedelta

from test_morse_series import IST, bot, ts  # noqa: F401  (the bot fixture)
from videobot import schedule as sch

DAYS = [(date(2026, 12, 29) + timedelta(days=k)).isoformat() for k in range(14)]
MORSE = ["2026-12-30", "2027-01-02", "2027-01-06", "2027-01-09"]


def started():
    return {"series": {n: {"since": ts("2026-12-18 12:00"), "slots": {}} for n in sch.SERIES}}


def test_every_trial_day_has_exactly_one_short():
    assert [d for d in DAYS if d not in sch.off_days("morse")] == MORSE
    assert [d for d in DAYS if d not in sch.off_days("scout")] == [d for d in DAYS if d not in MORSE]
    assert sch.off_days("brain") == set()


def test_the_bot_makes_only_that_days_series():
    """Runs the evening of every day from 28 Dec to 12 Jan, making and posting whatever is due."""
    done = started()
    done["series"]["morse"]["slots"]["2026-12-28"] = {"n": 11, "state": "posted"}
    for k in range(16):
        eve = date(2026, 12, 28) + timedelta(days=k)
        for what, name, day, n in sch.series_due({}, done, ts(f"{eve} 17:05")):
            done["series"][name]["slots"].setdefault(day, {"n": n})["state"] = "posted"
    made = {n: sorted(d for d in done["series"][n]["slots"] if d > "2026-12-28") for n in sch.SERIES}
    after = ["2027-01-12", "2027-01-13"]  # both are daily again
    assert made["morse"] == MORSE + after
    assert made["scout"] == [d for d in DAYS if d not in MORSE] + after


def test_a_short_already_made_for_an_off_day_moves(bot, monkeypatch):  # noqa: F811
    """The K Short was made for Tue 29 Dec just before the two weeks were switched on."""
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 29, 10, 35, tzinfo=IST)
    monkeypatch.setattr(bot, "datetime", Clock)
    done = started()
    short = {"n": 12, "state": "ready", "vid": "k", "msg": {"message_id": 1, "caption": "Find Your Way"}}
    done["series"]["morse"]["slots"]["2026-12-29"] = dict(short)
    done["series"]["scout"]["slots"]["2026-12-29"] = {"n": 8, "state": "posted"}
    sch.save_done(bot.STATE_DIR, done)
    posted = []
    monkeypatch.setattr(bot, "post_to_youtube", lambda *a, **k: posted.append(k["publish_at"]) or "link")
    bot.run_series()
    slots = sch.load_done(bot.STATE_DIR)["series"]["morse"]["slots"]
    assert slots == {"2026-12-30": short} and not posted
    assert "Wed 30 Dec at 7:00 PM" in bot.SENT[-1]
    said = len(bot.SENT)
    bot.run_series()  # moved once, said once, and not made again
    assert len(bot.SENT) == said and not posted
    Clock.now = classmethod(lambda cls, tz=None: datetime(2026, 12, 30, 10, 35, tzinfo=IST))
    bot.run_series()
    assert [f"{at:%Y-%m-%d %H:%M}" for at in posted] == ["2026-12-30 19:00"]


def test_the_plan_shown_to_k():
    now = ts("2026-12-28 21:00")
    assert [d for d, _ in sch.series_coming({}, started(), "morse", 4, now)] == MORSE
    assert [d for d, _ in sch.series_coming({}, started(), "scout", 3, now)] == ["2026-12-29", "2026-12-31", "2027-01-01"]
    assert "Wednesday and Saturday until 11 January" in sch.how_often("morse", date(2026, 12, 28))
    assert sch.how_often("scout", date(2027, 1, 12)) == "one every day"


def test_publishing_by_hand_moves_to_the_series_own_day(bot):  # noqa: F811
    at = datetime(2026, 12, 29, 19, tzinfo=IST)
    assert bot.next_free("morse", at).date().isoformat() == "2026-12-30"
    assert bot.next_free("scout", at + timedelta(days=1)).date().isoformat() == "2026-12-31"
    assert bot.next_free("brain", at).date().isoformat() == "2026-12-29"


def test_make_the_next_one_now_picks_the_series_own_day(bot, monkeypatch):  # noqa: F811
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 28, 21, tzinfo=IST)
    monkeypatch.setattr(bot, "datetime", Clock)
    assert bot.next_series_day("morse", started()) == "2026-12-30"
    assert bot.next_series_day("scout", started()) == "2026-12-29"


def test_the_trial_morse_shorts_only_use_known_letters():
    ideas = sch.series_ideas("morse")
    assert len(ideas) == 16 and ideas[11].startswith("R:")  # R went live on 28 Dec: its place must not move
    known = set("ETSOHIANMDUR")
    for idea, new, word in zip(ideas[12:15], "KWG", ("OK", "WATER", "DIG")):
        known.add(new)
        assert word in idea and f"letter {new} " in idea and set(word) <= known
