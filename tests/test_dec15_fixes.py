"""Dec 15: "a new video on the same topic" is written fresh, logo close-ups are never reused, extra hands are caught."""
from pathlib import Path

from PIL import Image


def test_fresh_video_requests_are_spotted():
    import telegram_bot as bot

    for text in ("create a new video on same topic", "make another one", "remake it", "start again please"):
        assert bot.FRESH_RE.search(text), text
    for text in ("make scene 3 funnier", "use a female voice", "make it shorter", "change the ending"):
        assert not bot.FRESH_RE.search(text), text


def test_extra_hands_count_as_a_problem():
    from videobot.picture_check import EXTRA_HAND

    assert EXTRA_HAND.search("girl: 2 hands; 1 extra hand near the lamp")
    assert EXTRA_HAND.search("girl: 3 hands")
    assert not EXTRA_HAND.search("girl: 2 hands; boy: 2 hands; no extra hands")


def test_logo_close_up_is_rebuilt_not_reused(tmp_path, monkeypatch):
    from videobot import pipeline

    old = tmp_path / "old.png"
    Image.new("RGB", (10, 10), "red").save(old)
    made = []

    def fake_make_image(visual, style, provider, i, cache, **kw):
        made.append(visual)
        p = tmp_path / f"new{i}.png"
        Image.new("RGB", (10, 10), "blue").save(p)
        return p, ""

    monkeypatch.setattr(pipeline, "make_image", fake_make_image)
    logo = "A clean close-up of the official World Trefoil emblem, no people."
    person = "A girl Guide of about 12 in a 1910s British village, smiling."
    reuse = {pipeline.reuse_key("Storybook", v): old for v in (logo, person)}
    paths = pipeline._make_pictures([["a", logo], ["b", person]], "Storybook", "Cloudflare (FLUX, free daily)",
                                    reuse=reuse)
    assert made == [logo]
    assert paths[1] == Path(old)
