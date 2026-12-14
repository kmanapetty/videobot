"""Part 6 drew Mount Fuji and a Japanese-looking Olave for a scene set in Kenya."""
from videobot import picture_check
from videobot.styles import build_prompt


def test_anime_keeps_the_described_people_and_place():
    p = build_prompt("Olave, a White British woman, at a grave in Nyeri, Kenya", "Anime-like")
    assert "exactly as described" in p and "Japanese" not in p  # naming it pulled faces the wrong way


def test_the_check_treats_a_wrong_place_or_people_as_serious():
    p = picture_check._prompt("a grave in Nyeri, Kenya", "Anime-like", False)
    assert "Mount Fuji" in p and "5 or lower" in p


def test_redraw_puts_the_fixes_first(monkeypatch):
    from videobot import config, images
    prompts = []
    monkeypatch.setattr(config, "PICTURE_CHECK", True)
    monkeypatch.setattr(images, "_cloudflare", lambda prompt, seed: prompts.append(prompt) or object())
    verdicts = iter([picture_check.Verdict(problems=["she looks Japanese"], score=5),
                     picture_check.Verdict(problems=[], score=9)])
    monkeypatch.setattr(picture_check, "check", lambda *a, **k: next(verdicts))
    images._checked_cloudflare("Olave in Kenya", "Anime-like", 1, "Olave in Kenya", log=lambda *_: None)
    assert prompts[1].startswith("Make sure: she looks Japanese")


def test_brain_videos_use_cloudflare_first(monkeypatch):
    """K chose (Dec 10): brain (Minimal) pictures come from Cloudflare first, like Scout, to save the Claude plan."""
    from videobot import config, images
    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "a")
    monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", "t")
    monkeypatch.setattr(images, "cloudflare_has_pictures", lambda: True)
    monkeypatch.setattr(images, "CF_OUT", [False])
    assert images.default_provider("Minimal") == images.CLOUDFLARE
    assert "pastel" not in build_prompt("a cat", "Minimal")


def test_claude_plan_limit_offers_to_make_it_later(monkeypatch, tmp_path):
    """The yawning video stopped when Claude's 5-hour limit was hit; it should be saved for later instead."""
    import pytest
    from videobot import images

    def limit(*a, **k):
        raise RuntimeError("Claude didn't return an answer: You've hit your 5-hour limit · resets 4:30pm (UTC)")
    monkeypatch.setattr(images, "_generate", limit)
    with pytest.raises(images.PictureError) as e:
        images.make_image("a cat", "Minimal", images.CLAUDE_ART, 0, tmp_path, strict=True, log=lambda *_: None)
    assert e.value.quota_used_up
