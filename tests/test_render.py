"""Renders a tiny video with moving layers (needs the video tools from requirements-bot.txt)."""
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("moviepy")
pytest.importorskip("rembg")


@pytest.mark.parametrize("motion", ["classic", "lively"])
def test_moving_layers_video(tmp_path: Path, monkeypatch, motion):
    import imageio_ffmpeg
    from PIL import Image, ImageDraw

    from videobot import config
    from videobot.layers import cut_subject
    monkeypatch.setattr(config, "MOTION", motion)
    from videobot.render import SceneClip, render_video
    from videobot.voice import SpokenScene, Word

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    img = Image.new("RGB", (576, 1024), (120, 180, 230))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 700, 576, 1024], fill=(90, 160, 90))
    d.ellipse([170, 380, 410, 760], fill=(240, 140, 40))
    d.ellipse([230, 300, 350, 420], fill=(240, 140, 40))
    pic = tmp_path / "pic.png"
    img.save(pic)
    audio = tmp_path / "a.mp3"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "2", str(audio)], check=True)
    cut = cut_subject(pic)
    assert cut is not None, "the main subject should be found"
    clip = SceneClip(image=pic, spoken=SpokenScene(audio, 2.0, [Word("Hello", 0.1, 0.6)]), cutout=cut)
    clip2 = SceneClip(image=pic, spoken=SpokenScene(audio, 2.0, [Word("Wonderful!", 0.1, 0.6)]), cutout=cut)
    out = render_video([clip, clip2], tmp_path / "v.mp4")
    assert out.stat().st_size > 20_000


def test_long_voice_is_sped_up_to_stay_under_60s(monkeypatch, tmp_path):
    from videobot import pipeline
    from videobot.voice import SpokenScene

    rates = []

    def fake_speak(text, voice, out, rate="+0%", pitch="+0Hz"):
        rates.append(rate)
        speed = 1 + int(rate.rstrip("%")) / 100
        return SpokenScene(out, 8.0 / speed, [])

    rendered = {}
    monkeypatch.setattr(pipeline, "speak_scene", fake_speak)
    monkeypatch.setattr(pipeline, "make_pictures", lambda rows, *a, **k: [tmp_path / "p.png"] * len(rows))
    monkeypatch.setattr(pipeline.config, "LAYERS", False)
    monkeypatch.setattr(pipeline, "render_video", lambda clips, out, **k: rendered.update(clips=clips))
    rows = [[f"Scene {i}.", "x"] for i in range(9)]  # 9 x 8s = 72s of voice
    pipeline.make_video(rows, "T", "Cartoon", "English (US) - Andrew, male", "Placeholder (fast test)",
                        "720p (faster)", log=lambda m: None)
    clips = rendered["clips"]
    total = sum(c.spoken.duration for c in clips) + pipeline.video_overhead(len(clips))
    assert total <= pipeline.MAX_SECONDS
    assert rates[-1] != "+0%"
    assert len(clips) >= 7  # mostly sped up, few scenes left out
