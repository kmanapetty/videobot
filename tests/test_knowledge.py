from videobot import knowledge


def test_scout_topics_get_notes_and_anime_style():
    assert knowledge.style_for("How Aids to Scouting reached children") == "Storybook"
    assert knowledge.style_for("Lady Baden-Powell's life") == "Storybook"
    notes = knowledge.notes_for("Bharat Scouts and Guides history")
    assert "steel-grey shirt" in notes and "Olave" in notes


def test_other_topics_stay_minimal():
    assert knowledge.style_for("Why your brain uses 20% of your energy") is None
    assert knowledge.notes_for("Female vs male brain myths") == ""
    assert knowledge.find("guidelines for sleeping") == []  # "guide" must be a whole word


def test_bot_uses_topic_style_unless_one_is_named():
    import telegram_bot as bot
    from videobot import planner

    def plan(text, asked=False, style="Minimal"):
        return planner.Plan(topic=text, language="English", gender="female", seconds=45, style=style,
                            style_asked=asked)

    assert bot.parse_request("History of the Scouts", plan("History of the Scouts")).style == "Storybook"
    assert bot.parse_request("Brain facts", plan("Brain facts")).style == "Minimal"
    assert bot.parse_request("Scouts", plan("Scouts", True, "Realistic")).style == "Realistic"
    assert bot.parse_request("History of the Scouts #realistic").style == "Realistic"


def test_scout_videos_pick_ava_or_andrew_by_story():
    """K, Dec 14: Scout and Guide videos use Ava or Andrew, by what the story is about."""
    import telegram_bot as bot
    from videobot.voices import delivery
    r = bot.parse_request("The Guide trefoil and what its three leaves stand for")
    assert r.voice == "English (US) - Ava, female" and r.voice_fixed
    assert delivery("dramatic", r.voice, r.voice_fixed)[0] == "English (US) - Ava (lively), female"
    r = bot.parse_request("History of the Scouts")
    assert r.voice == "English (US) - Andrew, male" and r.voice_fixed
    assert delivery("warm", r.voice, r.voice_fixed)[0] == "English (US) - Andrew (lively), male"
    assert bot.parse_request("Juliette Gordon Low's first Girl Scout meeting").voice == "English (US) - Ava, female"
    assert bot.parse_request("Brain facts").voice == "English (US) - Emma, female"
    assert bot.parse_request("History of the Scouts #female").voice != "English (US) - Andrew, male"
