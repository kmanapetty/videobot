"""Official marks are never drawn: close-ups use the official file; Storybook never falls back to clip-art."""
import pytest
from PIL import Image

from videobot import emblems, images


def test_no_official_file_means_no_close_up(monkeypatch, tmp_path):
    monkeypatch.setattr(emblems, "FOLDER", tmp_path)
    assert emblems.official_files() == []
    assert emblems.close_up("Close-up of a gold trefoil badge, no people") is None


def test_close_up_uses_no_free_pictures(monkeypatch, tmp_path):
    Image.new("RGBA", (40, 40), (250, 200, 0, 255)).save(tmp_path / "t.png")
    (tmp_path / "index.json").write_text('[{"name": "World Trefoil", "file": "t.png", "keywords": ["trefoil"]}]')
    monkeypatch.setattr(emblems, "FOLDER", tmp_path)
    seen = []
    monkeypatch.setattr(images, "_generate_one", lambda *a, **k: seen.append(1) or Image.new("RGB", (576, 1024)))
    out = images._generate(images.CLOUDFLARE, "p", "Storybook", 1, 0, log=lambda *a: None,
                           visual="Close-up of the gold trefoil on blue cloth, no people.")
    assert seen == [] and out.size == (1152, 2048)
    images._generate(images.CLOUDFLARE, "p", "Storybook", 1, 0, log=lambda *a: None,
                     visual="A Guide of about 13 carrying a basket, exactly 1 person.")
    assert seen == [1]


def test_storybook_waits_instead_of_clip_art(monkeypatch):
    """Dec 14: Cloudflare ran out at scene 9 and Claude redrew the Storybook video as clip-art ("looks awful")."""
    from videobot import pipeline, svg_art

    def out(*a, **k):
        e = images.PictureError("used up")
        e.quota_used_up = True
        raise e

    monkeypatch.setattr(pipeline, "_make_pictures", out)
    monkeypatch.setattr(svg_art, "available", lambda: True)
    with pytest.raises(images.PictureError):
        pipeline.make_pictures([("a", "b")], "Storybook", images.CLOUDFLARE)
