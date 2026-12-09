import wave

import numpy as np

from videobot import music
from videobot.voices import louder


def test_every_mood_makes_clean_music(tmp_path):
    for mood in list(music.STYLES) + ["", "unknown"]:
        m = music.compose(mood, 6.0)
        assert len(m) == 6 * music.SR
        assert np.isfinite(m).all() and np.max(np.abs(m)) <= 1.0 + 1e-9
        assert np.std(m[music.SR:-music.SR]) > 0.05  # not silent


def test_music_is_quieter_under_the_voice(tmp_path):
    out = music.bed("energetic", 8.0, [(1.0, 5.0)], tmp_path / "m.wav")
    with wave.open(str(out)) as f:
        assert f.getframerate() == music.SR
        pcm = np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(float)
    sr = music.SR
    under = np.sqrt(np.mean(pcm[int(3 * sr):int(4.5 * sr)] ** 2))
    gap = np.sqrt(np.mean(pcm[int(6 * sr):int(6.8 * sr)] ** 2))
    assert 0 < under < gap


def test_hook_is_said_with_more_punch():
    assert louder("+15%", "+4Hz") == ("+21%", "+7Hz")
    assert louder("-3%", "-2Hz") == ("+3%", "+1Hz")


def test_claude_switches_model_when_one_hits_its_limit(monkeypatch):
    from videobot import claude_cli, config
    from pydantic import BaseModel

    class A(BaseModel):
        x: int

    monkeypatch.setattr(claude_cli, "available", lambda: True)
    monkeypatch.setattr(config, "CLAUDE_MODEL", "big")
    monkeypatch.setattr(config, "CLAUDE_FALLBACK_MODELS", ["mid", "small"])
    claude_cli._SKIP.clear()
    tried = []

    def once(prompt, model, timeout, name, read_dir=""):
        tried.append(name)
        if name == "big":
            raise claude_cli.ClaudeError("Claude didn't return an answer: Claude AI usage limit reached")
        return A(x=1)

    monkeypatch.setattr(claude_cli, "_ask_once", once)
    assert claude_cli.ask("hi", A).x == 1 and tried == ["big", "mid"]
    assert claude_cli.ask("hi", A).x == 1 and tried[-1] == "mid"  # the full model is skipped for the rest of the run
    claude_cli._SKIP.clear()

    def broken(prompt, model, timeout, name, read_dir=""):
        tried.append(name)
        raise claude_cli.ClaudeError("Claude took too long to answer.")

    monkeypatch.setattr(claude_cli, "_ask_once", broken)
    tried.clear()
    try:
        claude_cli.ask("hi", A)
    except claude_cli.ClaudeError:
        pass
    assert tried == ["big"]  # a slow answer isn't a limit, so it doesn't burn through every model
