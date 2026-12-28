"""Checks for the Google Trends link: offline with saved answers, plus one live check (run with -m live)."""
import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from videobot import schedule as sch  # noqa: E402
from videobot import script_writer, trends  # noqa: E402

REAL_TRENDING_NOW = trends.trending_now  # the test setup swaps it out for offline runs
RSS = """<?xml version="1.0" encoding="UTF-8"?><rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
<channel><title>Daily Search Trends</title>
<item><title>daylight saving time</title><ht:approx_traffic>500K+</ht:approx_traffic>
<ht:news_item><ht:news_item_title>Clocks change this weekend &amp; what to know</ht:news_item_title></ht:news_item>
<ht:news_item><ht:news_item_title><![CDATA[Why you feel tired after the time change]]></ht:news_item_title></ht:news_item>
</item>
<item><title>cricket final</title><ht:approx_traffic>2M+</ht:approx_traffic></item>
</channel></rss>"""


def test_parse_rss():
    got = trends.parse_rss(RSS, "US")
    assert got[0] == {"term": "daylight saving time", "traffic": "500K+", "geo": "US",
                      "news": ["Clocks change this weekend & what to know", "Why you feel tired after the time change"]}
    assert got[1]["term"] == "cricket final" and got[1]["news"] == []


def test_parse_suggest():
    raw = json.dumps(["why we yawn", ["why we yawn", "why we yawn when others yawn"]]).encode()
    assert trends.parse_suggest(raw) == ["why we yawn", "why we yawn when others yawn"]
    assert trends.parse_suggest(b"<html>blocked</html>") == []


def test_search_hints_keep_matching_searches(monkeypatch):
    answers = {"why we yawn": ["why we yawn", "why we yawn when others yawn", "minecraft"]}
    monkeypatch.setattr(trends, "suggestions", lambda q, country="IN": answers.get(q, []))
    monkeypatch.setattr(trends.time, "sleep", lambda s: None)
    assert trends.search_hints("Why we yawn") == ["why we yawn", "why we yawn when others yawn"]
    # Searches that only share "why your brain" are a different topic, so they're left out.
    answers["why your brain hates saving money"] = ["why your brain hates saving money", "why your brain hates change",
                                                    "why your brain hates mondays", "why saving money is hard"]
    assert trends.search_hints("Why your brain hates saving money") == [
        "why your brain hates saving money", "why saving money is hard"]
    note = trends.prompt_note(["why we yawn"])
    assert '"why we yawn"' in note and "facts and the story" in note
    assert trends.prompt_note([]) == ""


def test_hints_reach_the_script_prompt():
    p = script_writer._prompt("Why we yawn", 45, 9, "English", "Minimal", hints=["why do we yawn"])
    assert '"why do we yawn"' in p
    assert "YouTube search" not in script_writer._prompt("Why we yawn", 45, 9, "English", "Minimal")


def fake_ideas(monkeypatch, ideas):
    monkeypatch.setattr(trends, "trending_now", lambda geos=None: trends.parse_rss(RSS, "US"))
    monkeypatch.setattr(trends, "_ask", lambda prompt, schema=trends.TrendIdeas:
                        trends.TrendIdeas(ideas=ideas) if schema is trends.TrendIdeas else schema(repeats=[]))


def test_brain_ideas_keep_only_strong_real_links(monkeypatch):
    fake_ideas(monkeypatch, [
        trends.TrendIdea(trend="cricket final", idea="Why your brain feels a team's win", why="fans", score=8),
        trends.TrendIdea(trend="cricket final", idea="The cricket final explained", why="x", score=9),  # not about you
        trends.TrendIdea(trend="daylight saving time", idea="What losing an hour of sleep does to your brain",
                         why="clocks change", score=9),
        trends.TrendIdea(trend="made up trend", idea="Invented", why="x", score=10),  # not really trending
        trends.TrendIdea(trend="cricket final", idea="Why your brain loves weak ideas", why="x", score=7),  # weak link
    ])
    got = trends.brain_ideas()
    assert [i.idea for i in got] == ["What losing an hour of sleep does to your brain", "Why your brain feels a team's win"]
    assert trends.where("daylight saving time") == "the US"
    # An idea already made isn't offered again.
    assert len(trends.brain_ideas(avoid=["What losing an hour of sleep does to your brain"])) == 1


def test_no_trends_means_no_ideas(monkeypatch):
    monkeypatch.setattr(trends, "_ask", lambda prompt, *a: pytest.fail("the AI shouldn't be asked"))
    assert trends.brain_ideas() == []


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    import telegram_bot
    b = importlib.reload(telegram_bot)
    from videobot import projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    b.SENT = []
    monkeypatch.setattr(b, "send", lambda chat_id, text, **k: b.SENT.append(text))
    b.TG = []
    monkeypatch.setattr(b, "tg_quiet", lambda method, **k: b.TG.append(k))
    return b


def test_trends_command_offers_ideas_with_make_button(bot, monkeypatch):
    fake_ideas(monkeypatch, [trends.TrendIdea(trend="daylight saving time", idea="What losing an hour of sleep does to your brain",
                                              why="Clocks change this weekend.", score=9)])
    bot.handle(1, "/trends")
    assert "Google trends" in bot.SENT[-1]
    msg = bot.TG[-1]
    assert "“What losing an hour of sleep does to your brain”" in msg["text"] and "in the US" in msg["text"]
    assert json.loads(msg["reply_markup"])["inline_keyboard"][0][0]["callback_data"] == "mk"
    # Tapping the button makes the idea, the same way as any "Yes, make it".
    made = []
    monkeypatch.setattr(bot, "handle", lambda chat_id, text, confirmed=False: made.append((text, confirmed)))
    bot.handle_update({"update_id": 1, "callback_query": {"id": "c", "data": "mk", "from": {"id": 5},
                       "message": {"chat": {"id": 1}, "text": msg["text"]}}}, 0)
    assert made == [("What losing an hour of sleep does to your brain", True)]


def test_trends_command_when_nothing_fits(bot):
    bot.handle(1, "make a trending brain video")
    assert "nothing links well to the brain" in bot.SENT[-1]


def test_messages_about_trends(bot):
    assert bot.TRENDS_RE.search("show me google trends ideas")
    assert not bot.TRENDS_RE.search("Why fashion trends repeat")  # a normal topic stays a topic
    for short in ("trends", "Trends", "trend", "trends today", "trenda today", "show trends", "trends?"):
        assert bot.TRENDS_RE.search(short), short  # K's own words on Dec 20 got "should I make a video?" instead
    assert not bot.TRENDS_RE.search("trendy hairstyles and the brain")
    bot.handle(1, "stop using trends")
    assert sch.load(bot.STATE_DIR)["trends"] is False
    bot.handle(1, "use trends again for daily videos")
    assert sch.load(bot.STATE_DIR)["trends"] is True


def daily(bot, monkeypatch, ideas, sched_extra=None):
    from tests.test_schedule import ts
    sch.save(bot.STATE_DIR, dict({"ideas": ["Why cats purr", "Scout uniforms in 1910"], "times": ["18:00"],
                                  "since": 0, "chat_id": 1}, **(sched_extra or {})))
    now = ts("2026-12-06 16:00")
    real_due = sch.due_slot
    monkeypatch.setattr(sch, "due_slot", lambda s, d, n=None: real_due(s, d, now))
    monkeypatch.setattr(bot, "pictures_out", lambda: False)
    fake_ideas(monkeypatch, ideas)
    made = []
    monkeypatch.setattr(bot, "make_scheduled", lambda chat_id, idea, key, at: made.append(idea) or ("link", "v"))
    bot.run_schedule()
    return made


SLEEP = trends.TrendIdea(trend="daylight saving time", idea="What losing an hour of sleep does to your brain",
                         why="clocks change", score=9)


def test_daily_brain_video_uses_a_trend_and_keeps_the_list_idea(bot, monkeypatch):
    assert daily(bot, monkeypatch, [SLEEP]) == [SLEEP.idea]
    done = sch.load_done(bot.STATE_DIR)
    assert done["slots"]["2026-12-06 18:00"]["trend"] == "daylight saving time"
    assert "Why cats purr" in sch.ideas_left(sch.load(bot.STATE_DIR), done)  # waits for the next day
    assert done["trends_used"][0]["trend"] == "daylight saving time"


def test_daily_video_follows_the_list_without_a_good_trend_or_when_off(bot, monkeypatch):
    assert daily(bot, monkeypatch, []) == ["Why cats purr"]


def test_daily_trends_can_be_turned_off(bot, monkeypatch):
    assert daily(bot, monkeypatch, [SLEEP], {"trends": False}) == ["Why cats purr"]


def test_scout_daily_videos_never_use_trends(bot, monkeypatch):
    assert daily(bot, monkeypatch, [SLEEP], {"ideas": ["Scout uniforms in 1910 Baden-Powell"]}) == [
        "Scout uniforms in 1910 Baden-Powell"]


def test_brain_scripts_get_search_hints_scout_scripts_dont(bot, monkeypatch):
    seen = []
    monkeypatch.setattr(trends, "search_hints", lambda topic: seen.append(topic) or ["why do we yawn"])
    got = {}
    monkeypatch.setattr(script_writer, "write_script", lambda *a, **k: got.update(k) or "script")
    bot.write_for(bot.Request(topic="Why we yawn"))
    assert got["hints"] == ["why do we yawn"]
    bot.write_for(bot.Request(topic="Baden-Powell and the first Scout camp"))
    assert got["hints"] == [] and seen == ["Why we yawn"]


@pytest.mark.live
def test_live_google_answers():
    """Needs the internet (GitHub Actions): Google's trending feed and YouTube suggestions still work."""
    got = trends.trending_now(("US",))
    assert len(got) >= 5 and all(t["term"] for t in got), got
    assert trends.suggestions("why do we yawn"), "no YouTube suggestions"
    print(json.dumps(got[:5], indent=1))
    print(trends.search_hints("Why we yawn"))


# K's title rule (Dec 13): Brain titles are short, clean and curious, with no hashtags in the title.
@pytest.mark.parametrize("before,after", [
    ("Why Your Baby Memories Vanished | Part 12 #brain #memory #science #neuroscience #babies #funfacts",
     "Why Your Baby Memories Vanished"),
    ("Your Brain Takes Out the Trash While You Sleep! #sleepsolution", "Your Brain Takes Out the Trash While You Sleep!"),
    ("5-Second Memory Test: Can You Spot What Vanished? #MemoryTest #BrainPuzzle #Puzzlef#MemoryGame",
     "5-Second Memory Test: Can You Spot What Vanished?"),
    ("Why Your Brain Hates Saving Money (It Thinks Future You Is a Stranger)", "Why Your Brain Hates Saving Money"),
    ("🧠 Why We Yawn", "Why We Yawn"),
])
def test_brain_titles_are_cleaned(before, after):
    assert script_writer.clean_title(before) == after


def test_title_rules_reach_brain_prompts_only():
    from videobot import puzzles
    brain = script_writer._prompt("Why we yawn", 45, 9, "English", "Minimal")
    assert "Why You Can't Remember Being a Baby" in brain
    assert "Why You Can't Remember Being a Baby" in puzzles.prompt("memory", "x", 40, "English", "Minimal")
    scout = script_writer._prompt("Baden-Powell and the first Scout camp", 45, 9, "English", "Anime-like")
    assert "Why You Can't Remember Being a Baby" not in scout


def test_titles_on_youtube_never_have_hashtags(bot):
    s = script_writer.Script(title="Why We Yawn #brain #yawn", hook="h", scenes=[script_writer.Scene(narration="n", visual="v")],
                             hashtags=["brain"])
    s = bot.add_part(s, "brain")
    assert s.title == "Why We Yawn"
    title, _, tags = bot.parse_caption(bot.caption_for(s))
    assert title == "Why We Yawn" and "brain" in tags
    scout = script_writer.Script(title="The First Scout Camp #scouts", hook="h",
                                 scenes=[script_writer.Scene(narration="n", visual="v")])
    bot.next_part = lambda channel: 7
    assert bot.add_part(scout, "scout").title == "The First Scout Camp | Part 7"


def test_many_countries_and_named_ones(bot):
    assert {"IN", "US", "GB", "AU", "CA"} <= set(trends.GEOS) and len(trends.GEOS) >= 10
    assert set(bot.trend_geos("not just india us uk etc")) >= set(trends.GEOS)
    assert bot.trend_geos("trends only in Japan") == ["JP"]
    assert "DE" in bot.trend_geos("trends, also Germany")


def test_trend_lists_take_turns_between_countries(monkeypatch):
    feeds = {"IN": RSS, "US": RSS.replace("daylight saving time", "nba finals")}
    monkeypatch.setattr(trends, "_get", lambda url, params=None, timeout=20: feeds[url.split("geo=")[1]].encode())
    got = REAL_TRENDING_NOW(("IN", "US"))
    assert [t["geo"] for t in got[:2]] == ["IN", "US"]


def test_follow_up_to_trends_is_not_a_video_edit(bot, monkeypatch):
    fake_ideas(monkeypatch, [])
    asked = []
    monkeypatch.setattr(bot, "handle_edit", lambda *a: asked.append("edit"))
    import videobot.planner as planner
    monkeypatch.setattr(planner, "plan_video", lambda *a, **k: asked.append("planner"))
    bot.handle(1, "trend today")
    bot.handle(1, "not just india us uk etc")
    assert asked == [] and len(bot.SENT) == 2 and "countries" in bot.SENT[-1]
    # Long after the trends answer, the same words go to the planner as usual.
    bot.LAST_ANSWER_FILE.write_text(json.dumps({"kind": "trends", "time": 0}))
    assert not bot.is_trends_follow_up("not just india us uk etc")


def test_planner_hears_the_bots_last_answer():
    from videobot.planner import _prompt
    p = _prompt("not just india us uk etc", answer="a list of trending Brain video ideas")
    assert "The bot's last answer to them" in p and "never\n  change_last" in p


def test_ideas_already_made_in_other_words_are_skipped():
    """19 Dec 2026: /trends offered "brain feels foggy" again after "Why Your Brain Feels Foggy" was made."""
    from videobot.trends import already_made
    made = ["Why Your Brain Remembers Embarrassing Moments", "Why Your Brain Feels Foggy",
            "Why Scouts Shake Hands With Their Left Hand | Part 12"]
    assert already_made("Why your brain feels foggy when you are exhausted", made)
    assert already_made("Why your brain makes you remember your most embarrassing moments", made)
    assert not already_made("Why your brain never stops thinking even when you try", made)
    assert not already_made("Why your brain feels tired after exams", made)
    assert not already_made("Why your brain feels foggy", [])


# K, 21 Dec 2026: these three were offered although "Why Your Brain Feels Foggy" and two dream videos were made.
DEC_21 = [
    trends.TrendIdea(trend="why does my brain never stop thinking", idea="Why your brain never stops talking to itself",
                     why="x", score=10),
    trends.TrendIdea(trend="why does my brain feel foggy", idea="Why your brain feels foggy when you are exhausted",
                     why="x", score=10),
    trends.TrendIdea(trend="psychology facts about dreams",
                     idea="Why your brain hallucinates entire worlds while you sleep", why="x", score=9)]


def test_searches_about_a_video_already_made_are_skipped():
    made = ["Why You Forget Your Dreams So Fast", "Why Your Brain Feels Foggy"]
    assert trends.covered("psychology facts about dreams", made)
    assert trends.covered("why does my brain feel foggy", made)
    assert not trends.covered("why does my brain never stop thinking", made)
    assert not trends.covered("psychology facts", made)  # says nothing about the subject
    assert not trends.covered("psychology facts about dreams", [])


def test_old_videos_are_never_offered_again(bot, monkeypatch):
    fake_ideas(monkeypatch, DEC_21)
    monkeypatch.setattr(trends, "suggestions", lambda q, country="IN": [i.trend for i in DEC_21])
    bot.remember_video("a", bot.Request(topic="What happens in your brain when it feels foggy"), "Why Your Brain Feels Foggy")
    # The title doesn't name the subject the same way, but the topic asked for does.
    bot.remember_video("b", bot.Request(topic="Why your brain forgets dreams after waking"), "Gone by Breakfast")
    for n in range(20):  # the recent list only keeps 15 videos: older ones must still count
        bot.remember_video(f"m{n}", bot.Request(topic=f"Morse code: lesson {n}"), f"Morse code lesson {n}")
    assert len(bot.history()) == 15 and not any("Foggy" in h["title"] for h in bot.history())
    assert not any("Morse" in t for t in bot.made_titles())
    bot.handle(1, "trends today")
    offered = [m["text"] for m in bot.TG if "Should I make" in m.get("text", "")]
    assert len(offered) == 1 and "never stops talking" in offered[0]


def test_videos_on_the_brain_channel_count_as_made(bot, monkeypatch):
    from videobot import youtube
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "load_refresh_token", lambda *a: "r")
    monkeypatch.setattr(youtube, "all_uploads", lambda r: [{"title": "Why Hunger Turns You Into a Grump #facts"}])
    assert bot.made_titles() == ["Why Hunger Turns You Into a Grump"]

    def down(r):
        raise youtube.YouTubeError("down")
    monkeypatch.setattr(youtube, "all_uploads", down)
    assert bot.made_titles() == []  # YouTube being down never stops the trends


def test_two_videos_made_at_once_are_both_remembered(bot, monkeypatch):
    from videobot import projects
    other = json.dumps([{"title": "Why Some Songs Give You Chills", "topic": "music chills"}]).encode()
    monkeypatch.setattr(projects, "saved_state_file", lambda name: other)
    bot.remember_video("a", bot.Request(topic="Why we yawn"), "Why You Yawn")
    assert [m["title"] for m in bot.made_list()] == ["Why Some Songs Give You Chills", "Why You Yawn"]


def test_second_look_drops_repeats_in_other_words(monkeypatch):
    monkeypatch.setattr(trends, "_ask", lambda prompt, schema: schema(repeats=[3, 9]))
    assert trends.drop_repeats(DEC_21, ["Why You Forget Your Dreams So Fast"]) == DEC_21[:2]

    def down(prompt, schema):
        raise RuntimeError("no AI")
    monkeypatch.setattr(trends, "_ask", down)
    assert trends.drop_repeats(DEC_21, ["x"]) == DEC_21
