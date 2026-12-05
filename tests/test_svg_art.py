"""Offline checks for pictures drawn by Claude (Claude itself is replaced by canned answers)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from videobot import svg_art  # noqa: E402

HERO = '<g id="hero"><circle cx="0" cy="-150" r="140" fill="#f9a"/><circle cx="-40" cy="-180" r="15"/></g>'
SCENE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 576 1024"><rect width="576" height="1024" '
         'fill="#8cf"/><rect y="800" width="576" height="224" fill="#6b4"/>'
         '<use href="#hero" transform="translate(288,850) scale(1.5)"/><script>alert(1)</script></svg>')


def test_split_character():
    assert svg_art.split_character("A brain lifts weights. The main character is a pink brain") == \
        ("A brain lifts weights", "a pink brain")
    assert svg_art.split_character("Just a sunset") == ("Just a sunset", "")


def test_scene_puts_the_same_character_in(monkeypatch):
    asked, rendered = [], []
    monkeypatch.setattr(svg_art, "_HEROES", {})

    def fake_ask(prompt, model):
        asked.append(model.__name__)
        return model(svg=HERO if model is svg_art.Hero else SCENE)
    monkeypatch.setattr(svg_art, "_ask", fake_ask)
    monkeypatch.setattr(svg_art, "render", lambda svg, size=svg_art.RENDER: rendered.append(svg) or "img")
    svg_art.scene("A brain at the gym", "a pink brain", "Cartoon")
    svg_art.scene("A brain asleep", "a pink brain", "Cartoon")
    assert asked == ["Hero", "SceneArt", "SceneArt"]  # the character is drawn once
    assert all(HERO in r and "<script" not in r for r in rendered)


def test_scene_without_the_character_is_refused(monkeypatch):
    monkeypatch.setattr(svg_art, "_HEROES", {"Cartoon|x": HERO})
    monkeypatch.setattr(svg_art, "_ask", lambda p, m: m(svg="<svg viewBox='0 0 576 1024'></svg>"))
    with pytest.raises(svg_art.DrawError):
        svg_art.scene("y", "x", "Cartoon")


def test_render_makes_a_full_size_picture():
    pytest.importorskip("resvg_py")
    img = svg_art.render(SCENE.replace("<use", "<defs>" + HERO + "</defs><use"))
    assert img.size == svg_art.RENDER
    assert img.getpixel((50, 50)) != img.getpixel((50, 1900))  # sky and grass differ: not a blank picture
