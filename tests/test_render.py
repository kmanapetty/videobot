"""Renders a tiny video with moving layers (needs the video tools from requirements-bot.txt)."""
import subprocess
from pathlib import Path

import pytest

pytest.importorskip("moviepy")
pytest.importorskip("rembg")


def test_moving_layers_video(tmp_path: Path):
    import imageio_ffmpeg
    from PIL import Image, ImageDraw

    from videobot.layers import cut_subject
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
    out = render_video([clip], tmp_path / "v.mp4")
    assert out.stat().st_size > 20_000
