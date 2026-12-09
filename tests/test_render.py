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


def test_ai_clip_opening_scene(tmp_path: Path):
    """An AI clip (480x832, 16 fps like Wan 2.2) replaces scene 1's camera moves; a broken one is ignored."""
    import imageio_ffmpeg
    from PIL import Image

    from videobot.render import SceneClip, _clip_index, render_video
    from videobot.voice import SpokenScene, Word

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    clip_path = tmp_path / "motion.mp4"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=480x832:rate=16",
                    "-t", "2", "-pix_fmt", "yuv420p", str(clip_path)], check=True)
    pic = tmp_path / "pic.png"
    Image.new("RGB", (576, 1024), (120, 180, 230)).save(pic)
    audio = tmp_path / "a.mp3"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "3", str(audio)], check=True)
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    scenes = [SceneClip(image=pic, spoken=SpokenScene(audio, 3.0, [Word("Hi", 0.1, 0.5)]), video=clip_path),
              SceneClip(image=pic, spoken=SpokenScene(audio, 1.0, [Word("Bye", 0.1, 0.5)]), video=broken)]
    out = render_video(scenes, tmp_path / "v.mp4")
    assert out.stat().st_size > 20_000
    # A 2s clip slowed to fill a 3s scene, then played back and forth, never runs off either end.
    idx = [_clip_index(t / 10, 32, 16, 3.0) for t in range(0, 80)]
    assert min(idx) == 0 and max(idx) <= 31
    assert idx[:5] == sorted(idx[:5])


def test_ai_motion_falls_back_quietly(monkeypatch, tmp_path):
    from videobot import ai_motion, config

    monkeypatch.setattr(config, "AI_MOTION", True)
    monkeypatch.setattr(ai_motion, "OUT", [False])
    calls = []

    def used_up(space, *a):
        calls.append(space)
        raise RuntimeError("You have exceeded your free GPU quota (60s requested vs. 12s left).")

    monkeypatch.setattr(ai_motion, "_call", used_up)
    assert ai_motion.animate(tmp_path / "p.png", "a brain", "Minimal", 4, tmp_path / "o.mp4",
                             log=lambda m: None) is None
    assert len(calls) == 1 and ai_motion.OUT[0]  # used up: the other app isn't asked (same quota)
    assert ai_motion.animate(tmp_path / "p.png", "a brain", "Minimal", 4, tmp_path / "o.mp4",
                             log=lambda m: None) is None
    assert len(calls) == 1  # and not asked again in this run

    monkeypatch.setattr(ai_motion, "OUT", [False])
    monkeypatch.setattr(ai_motion, "_call", lambda *a: (_ for _ in ()).throw(ConnectionError("down")))
    assert ai_motion.animate(tmp_path / "p.png", "a brain", "Minimal", 4, tmp_path / "o.mp4",
                             log=lambda m: None) is None
    assert not ai_motion.OUT[0]
