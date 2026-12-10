"""Offline checks for pictures drawn by Claude (Claude and the picture checker are replaced by canned answers)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from videobot import config, picture_check, svg_art  # noqa: E402

POSE = '<g id="hero-{p}"><circle cx="0" cy="-150" r="140" fill="#f9a"/><circle cx="-40" cy="-180" r="15"/></g>'
HERO = "<g>" + "".join(POSE.format(p=p) for p in svg_art.POSES) + "</g>"
SCENE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 576 1024"><rect width="576" height="1024" '
         'fill="#8cf"/><rect y="800" width="576" height="224" fill="#6b4"/>'
         '<use href="#hero-walk" transform="translate(288,850) scale(1.5)"/><script>alert(1)</script></svg>')
NO_HERO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 576 1024"><rect width="576" height="1024"/></svg>'


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(svg_art, "_HEROES", {})
    monkeypatch.setattr(config, "PICTURE_CHECK", True)
    monkeypatch.setattr(config, "PICTURE_TRIES", 3)
    state = {"asked": [], "rendered": [], "verdicts": [], "scene": SCENE, "prompts": []}

    def fake_ask(prompt, model):
        state["asked"].append(model.__name__)
        state["prompts"].append(prompt)
        return model(svg=HERO if model is svg_art.Hero else state["scene"])
    monkeypatch.setattr(svg_art, "_ask", fake_ask)
    monkeypatch.setattr(svg_art, "render", lambda svg, size=svg_art.RENDER: state["rendered"].append(svg) or svg)
    monkeypatch.setattr(picture_check, "check", lambda img, d, s, sheet=False: (
        state["verdicts"].pop(0) if state["verdicts"] else picture_check.Verdict(problems=[], score=8)))
    return state


def test_split_character():
    assert svg_art.split_character("A brain lifts weights. The main character is a pink brain") == \
        ("A brain lifts weights", "a pink brain")
    assert svg_art.split_character("Just a sunset") == ("Just a sunset", "")


def test_scene_puts_the_same_character_in_with_a_pose(fake):
    svg_art.scene("A brain at the gym", "a pink brain", "Cartoon")
    svg_art.scene("A brain asleep", "a pink brain", "Cartoon")
    assert fake["asked"] == ["Hero", "SceneArt", "SceneArt"]  # the character is drawn once
    scenes = [r for r in fake["rendered"] if "#hero-walk" in r and "translate(288" in r]
    assert len(scenes) == 2 and all(HERO in r and "<script" not in r for r in scenes)
    assert "#hero-wave" in fake["prompts"][1]  # the drawer is told which poses exist


def test_a_scene_may_leave_the_character_out(fake):
    """Agnes was pasted into scenes about the 1909 rally, which she wasn't part of."""
    fake["scene"] = NO_HERO
    out = svg_art.scene("Thousands of Scouts at Crystal Palace", "Agnes Baden-Powell", "Anime-like")
    assert "hero-stand" not in out
    assert "ONLY if this scene's description shows" in fake["prompts"][1]


def test_broken_limbs_are_redrawn_with_the_problems_pointed_out(fake):
    broken = picture_check.Verdict(problems=["the girl's left arm is detached from her shoulder"], score=4)
    fake["verdicts"] = [picture_check.Verdict(problems=[], score=8), broken]  # hero fine, scene 1st try broken
    svg_art.scene("Girls march in", "a Girl Guide", "Anime-like")
    assert fake["asked"] == ["Hero", "SceneArt", "SceneArt"]
    assert "left arm is detached" in fake["prompts"][-1] and "REJECTED" in fake["prompts"][-1]


def test_the_best_drawing_is_kept_when_none_pass(fake):
    worse = picture_check.Verdict(problems=["a", "b"], score=3)
    better = picture_check.Verdict(problems=["a"], score=5)
    fake["verdicts"] = [picture_check.Verdict(problems=[], score=9), worse, better, worse]
    scenes = iter(["<svg viewBox='0 0 576 1024'>1</svg>", "<svg viewBox='0 0 576 1024'>2</svg>",
                   "<svg viewBox='0 0 576 1024'>3</svg>"])
    real = svg_art._ask
    svg_art._ask = lambda p, m: (m(svg=next(scenes)) if m is svg_art.SceneArt else real(p, m))
    try:
        out = svg_art.scene("x", "a girl", "Anime-like")
    finally:
        svg_art._ask = real
    assert ">2<" in out and fake["asked"].count("SceneArt") == 0  # 3 tries, the 2nd (fewest problems) kept


def test_a_broken_character_is_redrawn(fake):
    fake["verdicts"] = [picture_check.Verdict(problems=["the face has no mouth"], score=5)]
    svg_art.hero("a Girl Guide", "Anime-like")
    assert fake["asked"] == ["Hero", "Hero"] and "no mouth" in fake["prompts"][1]


def test_no_checker_free_still_draws(fake, monkeypatch):
    monkeypatch.setattr(picture_check, "check", lambda *a, **k: None)
    svg_art.scene("x", "a girl", "Anime-like")
    assert fake["asked"] == ["Hero", "SceneArt"]


def test_render_makes_a_full_size_picture():
    pytest.importorskip("resvg_py")
    img = svg_art.render(SCENE.replace("<use", "<defs>" + HERO + "</defs><use"))
    assert img.size == svg_art.RENDER
    assert img.getpixel((50, 50)) != img.getpixel((50, 1900))  # sky and grass differ: not a blank picture
    sheet = svg_art.hero_sheet(HERO, svg_art.hero_poses(HERO))
    assert sheet.size == (300 * len(svg_art.POSES), 480)


def test_picture_check_uses_gemini_then_claude(monkeypatch):
    from PIL import Image
    monkeypatch.setattr(config, "GEMINI_API_KEY", "key")
    used = []

    def busy(img, prompt):
        used.append("gemini")
        raise RuntimeError("503")

    monkeypatch.setattr(picture_check, "_gemini", busy)
    monkeypatch.setattr(picture_check, "_claude", lambda img, p: used.append("claude") or
                        picture_check.Verdict(problems=[" arm detached ", ""], score=4))
    from videobot import claude_cli
    monkeypatch.setattr(claude_cli, "available", lambda: True)
    v = picture_check.check(Image.new("RGB", (576, 1024)), "a girl", "Anime-like")
    assert used == ["gemini", "claude"] and v.problems == ["arm detached"] and not picture_check.good(v)


def test_drawing_the_character_yourself_is_redrawn(fake):
    """The baby video: the drawer drew its own, different baby (arms out of its head) instead of the real one."""
    own = NO_HERO.replace("</svg>", "<circle r='50'/></svg>")
    scenes = iter([own, SCENE])
    real = svg_art._ask
    svg_art._ask = lambda p, m: (fake["prompts"].append(p) or m(svg=next(scenes)) if m is svg_art.SceneArt
                                 else real(p, m))
    try:
        out = svg_art.scene("Low angle shot of a cute chubby baby laughing", "a cute chubby baby with brown eyes",
                            "Minimal")
    finally:
        svg_art._ask = real
    assert "#hero-walk" in out and "instead of drawing them yourself" in fake["prompts"][-1]
    assert svg_art.shows_character("Agnes Baden-Powell smiling", "Agnes Baden-Powell, a 51-year-old woman")
    assert not svg_art.shows_character("Thousands of Scouts at the rally", "Agnes Baden-Powell, a woman")


def test_anime_uses_the_image_model_and_redraws_broken_pictures(monkeypatch):
    from PIL import Image
    from videobot import images
    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setattr(images, "CF_OUT", [False])
    monkeypatch.setattr(images, "cloudflare_has_pictures", lambda: True)
    assert images.default_provider("Anime-like") == images.CLOUDFLARE
    monkeypatch.setattr(images, "cloudflare_has_pictures", lambda: False)  # used up: Claude draws the video
    monkeypatch.setattr(svg_art, "available", lambda: True)
    assert images.default_provider("Anime-like") != images.CLOUDFLARE
    monkeypatch.setattr(config, "PICTURE_CHECK", True)
    monkeypatch.setattr(config, "PICTURE_TRIES", 3)
    prompts = []
    monkeypatch.setattr(images, "_cloudflare", lambda p, seed: prompts.append((p, seed)) or Image.new("RGB", (4, 4)))
    verdicts = [picture_check.Verdict(problems=["her right hand has six fingers"], score=5),
                picture_check.Verdict(problems=[], score=8)]
    monkeypatch.setattr(picture_check, "check", lambda *a, **k: verdicts.pop(0))
    images._checked_cloudflare("Agnes waves", "Anime-like", 7, "Agnes waves")
    assert len(prompts) == 2 and prompts[1][1] != prompts[0][1] and "six fingers" in prompts[1][0]


def test_cloudflare_running_out_switches_the_whole_video_to_claude(monkeypatch, tmp_path):
    """K: Cloudflare first, and once it's used up, Claude."""
    from videobot import images, pipeline
    monkeypatch.setattr(config, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(svg_art, "available", lambda: True)
    used = []

    def fake(visual, style, provider, i, cache, **k):
        used.append(provider)
        if provider == images.CLOUDFLARE and i == 1:
            e = images.PictureError("used up")
            e.quota_used_up = True
            raise e
        return tmp_path / f"{provider[:5]}{i}.png", "ok"

    monkeypatch.setattr(pipeline, "make_image", fake)
    monkeypatch.setattr(pipeline, "_draw_ahead", lambda *a, **k: None)
    paths = pipeline.make_pictures([["a", "x"], ["b", "y"], ["c", "z"]], "Anime-like", images.CLOUDFLARE, strict=True)
    assert used == [images.CLOUDFLARE, images.CLOUDFLARE] + [images.CLAUDE_ART] * 3
    assert all(p.name.startswith(images.CLAUDE_ART[:5]) for p in paths)
