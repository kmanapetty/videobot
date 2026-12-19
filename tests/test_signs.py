"""K, Dec 18: hand signs must match the narration. The Scout sign and the left handshake get a small code-drawn
inset in the corner (no words), only where the narration describes them; left-handshake pictures are drawn as
a right-hand shake and mirrored."""
from PIL import Image

from videobot import images, signs
from videobot.render import PuzzleOverlay
from videobot.script_writer import Scene, Script


def test_which_scenes_get_an_inset():
    assert signs.kind_for("Raise three fingers, and let your thumb hold down your little finger.") == "scout_sign"
    assert signs.kind_for("Scouts shake hands with their left hand, the one nearest the heart.") == "left_handshake"
    assert signs.kind_for("He offered his left handshake to the chief.") == "left_handshake"
    assert signs.kind_for("Cubs use the Cub sign: two fingers, like a wolf's ears.") == ""
    assert signs.kind_for("In 1907, twenty boys camped on Brownsea Island.") == ""
    assert signs.kind_for("She held a map in her left hand.") == ""
    s = Script(title="t", hook="h", scenes=[Scene(narration=n, visual="v") for n in (
        "Three fingers up.", "Camp at night.", "Thumb over the little finger.", "Three fingers again.",
        "And again: three fingers.", "Once more, three fingers.")])
    assert signs.scene_extras(s) == [{"sign": "scout_sign"}, {}] + [{"sign": "scout_sign"}] * 3 + [{}]  # at most 4
    assert signs.kind_for("Two Guides saluting, three fingers raised to the brim of their hats") == "scout_salute"


def test_inset_is_small_and_in_the_corner():
    bg = Image.new("RGB", (720, 1280), (40, 120, 40))
    for kind in ("scout_sign", "left_handshake"):
        out = PuzzleOverlay({"sign": kind}, 720, 1280, 1.0).draw(bg, 2.0)
        assert out.getpixel((360, 640)) == (40, 120, 40)  # the picture stays as it is in the middle
        assert out.getpixel((40, 100)) == (40, 120, 40)  # and on the left
        assert out.getpixel((600, 200)) != (40, 120, 40)  # the inset is top right
        assert signs.card(kind, 720).width < 720 * 0.4


def test_left_handshake_is_mirrored(monkeypatch):
    seen = []

    def fake(prompt, style, seed, visual, log=print):
        seen.append(visual)
        im = Image.new("RGB", (4, 2), (0, 0, 0))
        im.putpixel((0, 0), (255, 0, 0))
        return im
    monkeypatch.setattr(images, "_checked_cloudflare", fake)
    out = images._generate_one(images.CLOUDFLARE, "p", "Storybook", 1, 0, log=lambda *a: None,
                               visual="Two Scouts shake hands with their left hands; the boy on the left smiles")
    assert out.getpixel((3, 0)) == (255, 0, 0)  # mirrored
    assert "right hands" in seen[0] and "boy on the right" in seen[0]
    assert images.left_handshake("a left-handed handshake") and not images.left_handshake("a handshake")


def test_claude_drawings_are_mirrored_too(monkeypatch):
    from videobot import svg_art
    seen = []

    def fake(scene_text, character, style):
        seen.append(scene_text)
        im = Image.new("RGB", (4, 2), (0, 0, 0))
        im.putpixel((0, 0), (255, 0, 0))
        return im
    monkeypatch.setattr(svg_art, "scene", fake)
    monkeypatch.setattr(svg_art, "split_character", lambda v: (v, ""))
    out = images._generate_one(images.CLAUDE_ART, "p", "Storybook", 1, 0, log=lambda *a: None,
                               visual="Two Scouts shaking hands with their LEFT hands")
    assert out.getpixel((3, 0)) == (255, 0, 0) and "RIGHT HANDS" in seen[0].upper() and "LEFT" not in seen[0].upper()


def test_storybook_waits_for_cloudflare(monkeypatch):
    """Dec 19: Part 12 was drawn by Claude because the free pictures were already out when it started."""
    from videobot import config
    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setattr(images, "CF_OUT", [True])
    assert images.default_provider("Storybook") == images.CLOUDFLARE


def test_pictures_never_try_to_draw_the_sign(monkeypatch):
    """Dec 19, Part 13: every try drew a V sign, one finger or four. The sign is taken out of the picture."""
    v = "A White British boy of about 12 raising the three-finger Scout sign with his right hand, at a 1910s Scout camp"
    out = signs.without_gesture(v)
    assert "Scout sign" not in out and "three-finger" not in out and "at a 1910s Scout camp" in out
    assert "no hand signs" in out
    assert "hand" not in signs.without_gesture("Close-up of a hand making the Scout sign at a camp field with tents"
                                               ).split(";")[0]
    assert not signs.shows_gesture("Scouts cooking at a campfire")
    seen = []
    monkeypatch.setattr(images, "_checked_cloudflare", lambda prompt, style, seed, visual, log=print:
                        seen.append(visual) or Image.new("RGB", (2, 2)))
    images._generate_one(images.CLOUDFLARE, v, "Storybook", 1, 0, log=lambda *a: None, visual=v)
    assert "Scout sign" not in seen[0] and "arms relaxed" in seen[0]
