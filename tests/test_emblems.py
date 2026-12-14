"""Official emblems are drawn by code, not guessed by the picture maker (Dec 14 trefoil video)."""
from PIL import Image

from videobot import emblems, images

CLOSE = ("Extreme close-up of the main character, a small shiny gold three-leaf trefoil badge with no face, on a "
         "bright blue background as its three leaves light up one after another with a soft golden glow, no people.")
WITH_GIRL = ("Warm medium shot on a 1910s English country lane, where a White British Girl Guide of about 13 "
             "wearing a small gold trefoil badge carries a basket, exactly 1 person.")


def test_only_close_ups_without_people_get_the_code_drawn_emblem():
    assert emblems.close_up(CLOSE) == emblems.TREFOIL
    assert emblems.close_up(WITH_GIRL) == ""
    assert emblems.close_up("A white fleur-de-lis on a purple flag in the wind, no people") == emblems.SCOUT
    assert emblems.close_up("A campfire at night, no people") == ""


def test_background_prompt_leaves_the_emblem_out():
    back = emblems.background_prompt(CLOSE)
    assert "trefoil" not in back.lower() and "badge" in back.lower()  # only as "no badge"
    assert "bright blue background" in back and "empty" in back


def test_emblems_render_and_sit_in_the_middle():
    for name, colour in ((emblems.TREFOIL, "gold"), (emblems.SCOUT, "purple")):
        img = emblems.render(name, 300)
        assert img.getchannel("A").getbbox() is not None
        out = emblems.place(Image.new("RGB", (576, 1024), (20, 120, 230)), name)
        r, g, b = out.getpixel((288, int(1024 * 0.46)))
        assert (r, g, b) != (20, 120, 230), colour


def test_emblem_close_ups_use_no_free_pictures(monkeypatch):
    seen = []

    def one(provider, prompt, style, seed, index, log=print, visual=""):
        seen.append(visual)
        return Image.new("RGB", (576, 1024), (20, 120, 230))

    monkeypatch.setattr(images, "_generate_one", one)
    out = images._generate(images.CLOUDFLARE, "p", "Storybook", 1, 0, log=lambda *a: None, visual=CLOSE)
    assert seen == [] and out.size == (1152, 2048)
    images._generate(images.CLOUDFLARE, "p", "Storybook", 1, 0, log=lambda *a: None, visual=WITH_GIRL)
    assert seen == [WITH_GIRL]


def test_storybook_waits_instead_of_clip_art(monkeypatch):
    """Dec 14: Cloudflare ran out at scene 9 and Claude redrew the Storybook video as clip-art ("looks awful")."""
    import pytest

    from videobot import pipeline, svg_art

    def out(*a, **k):
        e = images.PictureError("used up")
        e.quota_used_up = True
        raise e

    monkeypatch.setattr(pipeline, "_make_pictures", out)
    monkeypatch.setattr(svg_art, "available", lambda: True)
    with pytest.raises(images.PictureError):
        pipeline.make_pictures([("a", "b")], "Storybook", images.CLOUDFLARE)
