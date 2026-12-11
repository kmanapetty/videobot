"""Puzzle videos: scripts keep their puzzle parts, and the video shows the cards, grid and countdown."""
import subprocess
from pathlib import Path

import pytest

from videobot import puzzles
from videobot.script_writer import Scene, Script


def memory_script() -> Script:
    return Script(
        title="Can you pass this 5-second memory test?", hook="Think your memory is sharp?", puzzle="memory",
        items=["apple", "Kites", "owl", "rocket", "not-a-thing", "guitar", "cactus"], missing="rocket",
        scenes=[
            Scene(narration="Think your memory is sharp?", visual="an owl", screen_text="Memory test!"),
            Scene(narration="Memorize these six things. Go!", visual="an owl", show_items="all", countdown=5,
                  screen_text="Memorize!"),
            Scene(narration="One vanished. Which one?", visual="an owl", show_items="missing", countdown=5,
                  screen_text="Which one is missing?"),
            Scene(narration="The rocket!", visual="an owl", show_items="answer", screen_text="The rocket!",
                  is_answer=True),
            Scene(narration="Working memory holds about four things. Subscribe for more brain puzzles!",
                  visual="an owl"),
        ])


def test_items_are_cleaned_and_extras_line_up():
    s = puzzles.fix(memory_script(), "memory")
    assert s.items == ["apple", "kite", "owl", "rocket", "guitar", "cactus"]
    ex = puzzles.scene_extras(s)
    assert ex[1]["countdown"] == 5 and ex[1]["items"] == s.items and "hide" not in ex[1]
    assert ex[2]["hide"] == 3 and ex[3]["highlight"] == 3 and ex[3]["answer"]
    assert ex[4] == {}


def test_riddle_gets_a_countdown_and_story_videos_are_stripped():
    s = Script(title="t", hook="h", scenes=[Scene(narration="a", visual="b"), Scene(narration="c", visual="d"),
                                            Scene(narration="e", visual="f", show_items="all")])
    puzzles.fix(s, "riddle")
    assert s.scenes[1].countdown == 5 and not s.scenes[2].show_items
    s.scenes[0].screen_text = "x"
    puzzles.strip(s)
    assert not puzzles.is_puzzle(s) and not any(sc.screen_text or sc.countdown for sc in s.scenes)


def test_fact_check_keeps_puzzle_fields(monkeypatch):
    from videobot import fact_check
    s = puzzles.fix(memory_script(), "memory")
    copy = s.scenes[2].model_copy(update={"narration": "changed"})
    assert copy.show_items == "missing" and copy.countdown == 5
    assert "PUZZLE" in fact_check.PUZZLE_NOTE


def test_parse_request_puzzle_tags():
    import telegram_bot as bot
    req = bot.parse_request("animals #riddle")
    assert req.puzzle == "riddle"
    assert bot.parse_request("why cats purr").puzzle == ""


def test_puzzle_video_renders(tmp_path: Path):
    pytest.importorskip("moviepy")
    import imageio_ffmpeg
    from PIL import Image

    from videobot.render import SceneClip, render_video
    from videobot.voice import SpokenScene, Word

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    pic = tmp_path / "pic.png"
    Image.new("RGB", (576, 1024), (120, 180, 230)).save(pic)
    audio = tmp_path / "a.mp3"
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", "1", str(audio)], check=True)
    s = puzzles.fix(memory_script(), "memory")
    clips = [SceneClip(image=pic, spoken=SpokenScene(audio, 1.0, [Word("Go!", 0.1, 0.5)]), extras=e or None)
             for e in puzzles.scene_extras(s)]
    out = render_video(clips, tmp_path / "v.mp4")
    assert out.stat().st_size > 20_000
    assert clips[1].duration >= 6.0  # 1s of voice + 5s to think


def test_no_maths_puzzles():
    """K, Dec 11: no maths puzzles in Brain videos."""
    for kind in puzzles.KINDS:
        p = puzzles.prompt(kind, "brain puzzle", 40, "English", "Minimal").lower()
        assert "no maths" in p
        assert "$1.10" not in p and "5 cents" not in p and "47 days" not in p
