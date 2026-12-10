"""Part 6 drew Mount Fuji and a Japanese-looking Olave for a scene set in Kenya."""
from videobot import picture_check
from videobot.styles import build_prompt


def test_anime_keeps_the_described_people_and_place():
    p = build_prompt("Olave, a White British woman, at a grave in Nyeri, Kenya", "Anime-like")
    assert "never Japanese unless" in p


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
