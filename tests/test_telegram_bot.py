"""Offline checks for the Telegram bot (no internet or keys needed).

Run with:  python -m pytest tests
"""
import importlib
import json
import sys
import time
import types
from pathlib import Path

import pytest


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import telegram_bot
    return importlib.reload(telegram_bot)


def test_parse_defaults(bot):
    r = bot.parse_request("Why octopuses are so smart")
    assert r.topic == "Why octopuses are so smart"
    assert r.voice == "English (US) - Emma, female"  # female unless they ask otherwise
    assert r.style == "Minimal" and r.seconds == 38 and not r.voice_fixed  # K's default style; short Brain videos


def test_parse_tags(bot):
    r = bot.parse_request("Why cats purr #hindi #female #anime #40s")
    assert r.topic == "Why cats purr"
    assert r.voice == "Hindi - Swara, female"
    assert r.style == "Anime-like" and r.seconds == 40
    assert bot.parse_request("x #english #female").voice == "English (US) - Emma, female"
    assert bot.parse_request("topic #99s").seconds == 55


def test_language_from_script(bot):
    assert bot.parse_request("आसमान नीला क्यों है").voice.startswith("Hindi")
    assert bot.parse_request("ஏன் வானம் நீலம்").voice.startswith("Tamil")


class FakeTelegram:
    def __init__(self, updates):
        self.updates = updates
        self.sent = []

    def __call__(self, method, **kw):
        if method == "getUpdates":
            if "offset" in kw:
                self.updates = [u for u in self.updates if u["update_id"] >= kw["offset"]]
                return []
            return list(self.updates)
        if method == "sendMessage":
            self.sent.append((kw["chat_id"], kw["text"]))
            self.message_markup = kw.get("reply_markup") or getattr(self, "message_markup", None)
        if method == "sendVideo":
            self.sent.append((kw["chat_id"], "VIDEO " + kw["caption"].split("\n")[0]))
            self.markup = kw.get("reply_markup")
            return {"message_id": 99, "caption": kw["caption"], "reply_markup": json.loads(kw["reply_markup"])}
        if method == "sendDocument":
            self.sent.append((kw["chat_id"], "FILE " + kw["caption"]))
        return {}


def msg(uid, text, update_id):
    return {"update_id": update_id, "message": {"chat": {"id": uid}, "from": {"id": uid}, "text": text}}


def test_first_user_owns_bot_and_video_is_sent(bot, monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 1000)

    class Scene:
        narration, visual = "Hello there.", "a cat"

    class Script:
        title, scenes = "Cats!", [Scene()]
        description, hashtags = "Why do cats purr?", ["cats", "facts"]
        character = "a sleepy orange cat"

    fake_script = types.ModuleType("videobot.script_writer")
    fake_script.ScriptError = RuntimeError
    fake_script.LAST_WRITER = ["test"]
    fake_script.write_script = lambda *a, **k: Script()
    fake_script.has_backup = lambda: False
    fake_script.backup_ask = None
    fake_pipe = types.ModuleType("videobot.pipeline")
    fake_pipe.make_video = lambda *a, **k: video
    fake_pipe.reuse_key = lambda style, visual: f"{style}|{visual}"
    fake_images = types.ModuleType("videobot.images")
    fake_images.default_provider = lambda style="": "Placeholder (fast test)"
    fake_images.PictureError = type("PictureError", (RuntimeError,), {})
    monkeypatch.setitem(sys.modules, "videobot.script_writer", fake_script)
    monkeypatch.setitem(sys.modules, "videobot.pipeline", fake_pipe)
    monkeypatch.setitem(sys.modules, "videobot.images", fake_images)

    monkeypatch.setattr(bot, "add_part", lambda script, channel, wishes="", topic="": script)
    fake = FakeTelegram([msg(111, "/start", 1), msg(111, "Why cats purr", 2), msg(222, "hi there", 3)])
    monkeypatch.setattr(bot, "tg", fake)
    import time
    assert bot.run_once(time.time()) == 2
    assert fake.updates == []  # every message confirmed
    texts = [t for _, t in fake.sent]
    assert any("now yours" in t for t in texts)
    assert ("111", "VIDEO 🎬 Cats!") in [(str(c), t) for c, t in fake.sent]
    assert (222, "Sorry, this is a private bot.") in fake.sent
    assert bot.OWNER_FILE.read_text() == "111"


def test_tags_beat_planner(bot):
    from videobot.planner import Plan
    plan = Plan(topic="Why cats purr", language="Tamil", gender="female", style="3D", seconds=55)
    r = bot.parse_request("why cats purr in tamil", plan)
    assert r.voice == "Tamil - Pallavi, female" and r.style == "3D" and r.seconds == 38  # Brain videos stay short unless a length is asked for
    assert r.topic == "Why cats purr"
    r = bot.parse_request("why cats purr #hindi #male #cartoon #30s #post", plan)
    assert r.voice == "Hindi - Madhur, male" and r.style == "Cartoon" and r.seconds == 30 and r.post


def test_caption_round_trip(bot):
    class S:
        title, description, hashtags = "Cats purr!", "They purr to heal.", ["cats", "#Facts"]
    cap = bot.caption_for(S())
    assert cap.startswith("🎬 Cats purr!") and "#Shorts" in cap and len(cap) <= 1024
    assert bot.parse_caption(cap) == ("Cats purr!", "They purr to heal.", ["cats", "Facts", "Shorts"])
    S.description = "x" * 3000
    assert len(bot.caption_for(S())) <= 1024


def test_youtube_metadata_and_token(tmp_path):
    from videobot import youtube
    meta = youtube.build_metadata("T" * 150, "Desc", ["cats", "Cats", "my tag"])
    assert len(meta["snippet"]["title"]) == 100
    assert meta["snippet"]["tags"] == ["cats", "mytag", "Shorts"]
    assert "#Shorts" in meta["snippet"]["description"]
    path = tmp_path / "yt.token"
    youtube.save_refresh_token(path, "refresh-123", "bot-token")
    assert b"refresh-123" not in path.read_bytes()
    assert youtube.load_refresh_token(path, "bot-token") == "refresh-123"
    assert youtube.load_refresh_token(path, "other") is None


def test_youtube_button_press_without_setup(bot, monkeypatch):
    fake = FakeTelegram([{"update_id": 5, "callback_query": {
        "id": "c1", "data": "yt", "from": {"id": 111},
        "message": {"message_id": 99, "chat": {"id": 111}, "caption": "🎬 Hi"}}}])
    monkeypatch.setattr(bot, "tg", fake)
    import time
    assert bot.run_once(time.time()) == 1
    assert any("one-time setup" in t for _, t in fake.sent)


def test_two_youtube_channels(bot, monkeypatch):
    from videobot import youtube
    assert bot.channel_for("1909 Crystal Palace Rally: Girls Join Scouts") == "scout"
    assert bot.channel_for("Why your brain forgets names") == "brain"
    assert bot.yt_token_file("scout") == bot.YT_TOKEN_FILE  # the channel connected before keeps working
    assert bot.yt_token_file("brain") != bot.YT_TOKEN_FILE
    monkeypatch.setattr(youtube, "configured", lambda: True)
    fake = FakeTelegram([
        {"update_id": 6, "callback_query": {"id": "c2", "data": "yt:brain", "from": {"id": 111},
                                            "message": {"message_id": 98, "chat": {"id": 111}, "caption": "🎬 Hi"}}},
        {"update_id": 7, "message": {"message_id": 97, "chat": {"id": 111}, "from": {"id": 111}, "text": "/youtube"}},
    ])
    monkeypatch.setattr(bot, "tg", fake)
    import time
    bot.run_once(time.time())
    assert any("connect your Brain channel: send /youtube brain" in t for _, t in fake.sent)
    assert any("Which YouTube channel" in t for _, t in fake.sent)
    assert '"yc:brain"' in (fake.message_markup or "")


def test_part_numbers_count_per_channel(bot, monkeypatch):
    from videobot import youtube
    from videobot.script_writer import Scene, Script
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "video_count", lambda refresh: 11)
    youtube.save_refresh_token(bot.yt_token_file("brain"), "r", bot.TOKEN)

    def script():
        return Script(title="Your brain cleans itself", hook="Your brain takes out the trash!",
                      scenes=[Scene(narration="Your brain takes out the trash!", visual="v"),
                              Scene(narration="Subscribe!", visual="w")])

    # Brain videos (facts and puzzles) are not numbered (K, Dec 11).
    s = bot.add_part(script(), "brain")
    assert s.scenes[0].narration == "Your brain takes out the trash!" and s.title == "Your brain cleans itself"
    youtube.save_refresh_token(bot.yt_token_file("scout"), "r", bot.TOKEN)
    s = bot.add_part(script(), "scout")  # the first numbered video follows the channel's videos (11 - the extra one)
    assert s.scenes[0].narration == "Part 11! Your brain takes out the trash!"
    assert s.title == "Your brain cleans itself | Part 11" and s.hook.startswith("Part 11!")
    # Not published yet, so the next video gets the same number (unpublished videos don't use one up).
    assert bot.add_part(script(), "scout").scenes[0].narration.startswith("Part 11!")
    bot.posted_part("scout", "Your brain cleans itself | Part 11")  # published
    assert bot.add_part(script(), "scout").title.endswith("| Part 12")


def test_character_added_to_pictures(bot):
    assert bot.with_character("sitting on a roof", "a sleepy orange cat") == "sitting on a roof. The main character is a sleepy orange cat"
    assert bot.with_character("A sleepy orange cat jumps", "a sleepy orange cat") == "A sleepy orange cat jumps"
    assert bot.with_character("x", "") == "x"
    # Scout history: the compass mascot was pasted in front of marching Scouts (Part 9 remake, Dec 14).
    assert bot.with_character("1908 Scouts march", "an old brass compass", history=True) == "1908 Scouts march"


def test_strict_pictures_never_use_plain_backgrounds(tmp_path, monkeypatch):
    from videobot import images
    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(images, "_generate", boom)
    with pytest.raises(images.PictureError):
        images.make_image("a cat", "Cartoon", images.POLLINATIONS, 0, tmp_path, strict=True, log=lambda m: None)
    path, note = images.make_image("a cat", "Cartoon", images.POLLINATIONS, 0, tmp_path, log=lambda m: None)
    assert note.startswith("placeholder")


def test_webhook_mode_handles_one_update(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "")
    monkeypatch.setenv("BOT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("BOT_UPDATE", json.dumps(msg(111, "/start", 7)))
    import telegram_bot
    bot = importlib.reload(telegram_bot)
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    bot.main()
    texts = [t for _, t in fake.sent]
    assert any("now yours" in t for t in texts)  # owner learned
    assert not any("Send me a topic" in t for t in texts)  # the helper already sent the help text
    monkeypatch.delenv("BOT_UPDATE")
    importlib.reload(telegram_bot)


def test_make_changes_keeps_unchanged_pictures(bot, monkeypatch, tmp_path):
    from videobot import editor, pipeline
    from videobot.script_writer import Scene, Script

    monkeypatch.setenv("VIDEOBOT_OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setattr(bot.config, "OUTPUT_DIR", tmp_path / "out")
    calls = []

    def fake_make_video(rows, title, style, voice, provider, res, reuse=None, used=None, **k):
        calls.append({"rows": rows, "reuse": dict(reuse or {}), "voice": voice})
        for i, row in enumerate(rows):
            old = (reuse or {}).get(pipeline.reuse_key(style, row[1]))
            if old:
                used.append(old)
            else:
                img = tmp_path / f"img_{len(calls)}_{i}.png"
                img.write_bytes(b"png")
                used.append(img)
        video = tmp_path / f"v{len(calls)}.mp4"
        video.write_bytes(b"0" * 100)
        return video

    monkeypatch.setattr(pipeline, "make_video", fake_make_video)
    script = Script(title="Cats!", hook="Cats purr.", character="a cat",
                    scenes=[Scene(narration="One.", visual="a cat sleeps"),
                            Scene(narration="Two.", visual="a cat jumps")])
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    bot.OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    bot.OWNER_FILE.write_text("111")
    req = bot.Request(topic="Cats", voice="English (US) - Andrew, male", style="Cartoon")
    bot.make_and_send(111, req, script)
    markup = json.loads(fake.markup)
    buttons = [b["callback_data"] for row in markup["inline_keyboard"] for b in row]
    assert buttons[:3] == ["yt:scout", "yt:brain", "dl"] and buttons[3].startswith("edit:")
    labels = [b["text"] for b in markup["inline_keyboard"][0]]
    assert labels == ["📤 Publish to Scout", "📤 Publish to Brain"]
    vid = buttons[3].split(":")[1]

    # Pressing "Make changes" asks what to change.
    fake.sent.clear()
    video_msg = {"message_id": 99, "chat": {"id": 111}, "caption": "🎬 Cats!", "reply_markup": markup}
    bot.handle_update({"update_id": 1, "callback_query": {"id": "c", "data": f"edit:{vid}",
                                                          "from": {"id": 111}, "message": video_msg}}, 0)
    question = fake.sent[-1][1]
    assert "What should I change" in question and f"(video {vid})" in question

    # Replying with the change keeps the picture that didn't change, and switches the voice.
    def fake_edit(current, request):
        assert request == "change scene 2 and use another voice"
        assert current["script"]["scenes"][1]["visual"] == "a cat jumps"
        new = Script(title="Cats!", hook="Cats purr.", character="a cat",
                     scenes=[Scene(narration="One.", visual="a cat sleeps"),
                             Scene(narration="Two, funnier.", visual="a cat slips on a banana")])
        return editor.EditedVideo(script=new, language="English", gender="male", style="Cartoon",
                                  seconds=45, summary="Made scene 2 funnier.", other_voice=True)

    monkeypatch.setattr(editor, "edit_video", fake_edit)
    reply = {"message_id": 101, "chat": {"id": 111}, "from": {"id": 111},
             "text": "change scene 2 and use another voice",
             "reply_to_message": {"message_id": 100, "text": question}}
    bot.handle_update({"update_id": 2, "message": reply}, time.time())
    assert len(calls) == 2
    assert pipeline.reuse_key("Cartoon", "a cat sleeps") in calls[1]["reuse"]
    assert calls[1]["voice"] != calls[0]["voice"] and calls[1]["voice"].endswith("male")
    assert any("Kept 1 of 2 pictures" in t for _, t in fake.sent)

    # A change to the words keeps the voice it had (the Girl Guides fix switched Ava to Emma).
    monkeypatch.setattr(editor, "edit_video", lambda current, request: editor.EditedVideo(
        script=Script.model_validate(current["script"]), language="English", gender="male", style="Cartoon",
        seconds=45, summary="Changed the part number.", other_voice=False))
    bot.handle_edit(111, vid, "it's part 5")
    assert len(calls) == 3 and calls[2]["voice"] == calls[0]["voice"]  # the edited video's own voice

    # Replying straight to the video works too, and Download sends the file.
    assert bot.video_id_of(video_msg) == vid
    bot.handle_update({"update_id": 4, "callback_query": {"id": "d", "data": "dl", "from": {"id": 111},
                                                          "message": video_msg}}, 0)
    assert fake.sent[-1][1] == "FILE 📥 Cats!"


def test_changing_an_unsaved_video(bot, monkeypatch):
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    bot.OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    bot.OWNER_FILE.write_text("111")
    reply = {"message_id": 5, "chat": {"id": 111}, "from": {"id": 111}, "text": "shorter",
             "reply_to_message": {"message_id": 4, "text": "✏️ What should I change? (video abc123)"}}
    bot.handle_update({"update_id": 1, "message": reply}, time.time())
    assert "can't find the saved parts" in fake.sent[-1][1]


def test_cloudflare_pictures_models_and_quota(monkeypatch):
    import base64
    import io

    import requests
    from PIL import Image

    from videobot import config, images
    monkeypatch.setattr(config, "CLOUDFLARE_ACCOUNT_ID", "acc")
    monkeypatch.setattr(config, "CLOUDFLARE_API_TOKEN", "tok")
    monkeypatch.setattr(config, "CLOUDFLARE_IMAGE_MODEL", "")
    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, "PNG")
    ok = {"result": {"image": base64.b64encode(buf.getvalue()).decode()}}
    calls = []

    class R:
        def __init__(self, code, data):
            self.status_code, self._d = code, data

        def json(self):
            return self._d

    mode = {"klein": "ok"}

    def fake_post(url, headers, timeout, json=None, files=None):
        model = url.rsplit("/", 1)[-1]
        calls.append((model, dict(json or {}), sorted(files or {})))
        if "klein" in model:
            if mode["klein"] == "quota":
                return R(429, {"errors": [{"message": "you have used up your daily free allocation of 10,000 neurons"}]})
            if mode["klein"] == "down":
                return R(500, {"errors": [{"message": "busy"}]})
            assert files["width"] == (None, "576") and files["height"] == (None, "1024")
            return R(200, ok)
        if "steps" in json:
            return R(400, {"errors": [{"message": "Additional properties '/steps' not allowed"}]})
        return R(200, ok)

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(images.time, "sleep", lambda s: None)
    assert images._cloudflare("a cat", 3).size == (8, 8)
    assert calls[0][0] == "flux-2-klein-4b"  # the cheaper model goes first
    mode["klein"], calls[:] = "down", []
    assert images._cloudflare("a cat", 3).size == (8, 8)  # falls back to schnell, dropping a rejected setting
    assert calls[-1][0] == "flux-1-schnell" and "steps" not in calls[-1][1]
    mode["klein"] = "quota"
    with pytest.raises(images.QuotaUsedUp):
        images._cloudflare("a cat", 3)


def test_planner_keeps_instructions_out_of_topic(bot):
    from videobot.planner import Plan
    plan = Plan(topic="The first scout experiment", instructions="Only facts. Ask viewers to like and comment.",
                language="English", gender="male", style="Anime-like", seconds=50)
    r = bot.parse_request("create a video on the fisrt scout experiment only use facts", plan)
    assert r.topic == "The first scout experiment" and "like and comment" in r.instructions
    from videobot.script_writer import _prompt
    assert "like and comment" in _prompt(r.topic, 50, 10, "English", "Anime-like", r.instructions)


def test_expired_youtube_sign_in_asks_again_then_posts(bot, monkeypatch, tmp_path):
    from videobot import youtube
    monkeypatch.setattr(youtube, "configured", lambda: True)
    youtube.save_refresh_token(bot.YT_TOKEN_FILE, "old", bot.TOKEN)
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0")
    bot.VIDEOS[99] = video
    uploads = []

    def fake_upload(path, meta, refresh):
        uploads.append(refresh)
        if refresh == "old":
            raise youtube.SignInExpired("expired")
        return "https://youtu.be/x"

    def fake_connect(chat_id, channel="scout"):
        youtube.save_refresh_token(bot.YT_TOKEN_FILE, "new", bot.TOKEN)
        return True

    monkeypatch.setattr(youtube, "upload", fake_upload)
    monkeypatch.setattr(bot, "connect_youtube", fake_connect)
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    bot.post_to_youtube(111, {"message_id": 99, "caption": "🎬 Hi"})
    texts = [t for _, t in fake.sent]
    assert uploads == ["old", "new"]
    assert any("sign-in has expired" in t for t in texts)
    # Scout & Guide history videos go live at 12 PM (K, Dec 18), so the upload is scheduled.
    assert any("Uploaded to your Scout channel. It goes live by itself at 12:00 PM" in t for t in texts)


def test_chat_and_unclear_messages_dont_make_videos(bot, monkeypatch):
    from videobot import planner
    plans = {
        "what video did i ask for before": planner.Plan(intent="chat", reply="Your last video was about scouts.",
                                                        topic="x", language="English", gender="male",
                                                        style="Cartoon", seconds=45),
        "volcanoes": planner.Plan(intent="unclear", reply="", topic="Volcanoes", language="English",
                                  gender="male", style="Cartoon", seconds=45),
    }
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": plans[text])
    made = []
    monkeypatch.setattr(bot, "run_job", lambda chat_id, job, **k: made.append(chat_id))
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setattr(bot, "tg_quiet", lambda method, **kw: fake.sent.append((kw.get("chat_id"), kw.get("text"))))
    bot.handle(111, "what video did i ask for before")
    assert fake.sent[-1][1] == "Your last video was about scouts." and not made
    bot.handle(111, "volcanoes")
    question = fake.sent[-1][1]
    assert question.startswith(bot.CONFIRM_PREFIX) and not made
    # Tapping "Yes, make it" makes the video.
    bot.OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    bot.OWNER_FILE.write_text("111")
    bot.handle_update({"update_id": 1, "callback_query": {"id": "c", "data": "mk", "from": {"id": 111},
                       "message": {"message_id": 5, "chat": {"id": 111}, "text": question}}}, 0)
    assert made == [111]


def test_memory_is_saved_and_history_listed(bot, monkeypatch):
    from videobot import projects
    saved = []
    monkeypatch.setattr(projects, "save_state", lambda folder: saved.append(sorted(p.name for p in folder.iterdir())))
    bot.remember_video("abc", bot.Request(topic="Scouts"), "20 Boys, 1 Island")
    assert saved and "history.json" in saved[-1]
    assert "20 Boys, 1 Island" in bot.history_text()
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    bot.handle(111, "/videos")
    assert "20 Boys, 1 Island" in fake.sent[-1][1]


def test_out_of_pictures_asks_before_queueing(bot, monkeypatch):
    from videobot import planner, projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": planner.Plan(
        topic="Volcanoes", language="English", gender="male", style="Cartoon", seconds=45))
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setattr(bot, "tg_quiet", lambda method, **kw: fake.sent.append((kw.get("chat_id"), kw.get("text"))))
    bot.STATE_DIR.mkdir(parents=True, exist_ok=True)
    from videobot import images
    back = [False]
    monkeypatch.setattr(images, "cloudflare_has_pictures", lambda: back[0])
    bot.mark_pictures_out()
    bot.OWNER_FILE.write_text("111")
    # Cloudflare is out: the bot asks straight away (the free backup's pictures are too poor to use).
    tried = []
    monkeypatch.setattr(bot, "make_and_send", lambda *a, **k: tried.append(1))
    bot.handle(111, "why volcanoes erupt")
    assert tried == [] and len(fake.sent) == 1
    question = fake.sent[-1][1]
    assert question.startswith(bot.QUEUE_QUESTION) and bot.queue() == []  # asked, nothing queued yet
    bot.handle_update({"update_id": 1, "callback_query": {"id": "c", "data": "q", "from": {"id": 111},
                       "message": {"message_id": 5, "chat": {"id": 111}, "text": question}}}, 0)
    assert bot.queue()[0]["text"] == "why volcanoes erupt"
    # While Cloudflare still says "used up", nothing is made; once it's back, it is made automatically.
    started = []
    monkeypatch.setattr(bot, "handle", lambda chat_id, text, confirmed=False: started.append(text))
    assert bot.run_queue() == 0 and len(bot.queue()) == 1
    back[0] = True
    assert bot.run_queue() == 1 and not bot.pictures_out() and started == ["why volcanoes erupt"] and bot.queue() == []


def test_follow_up_changes_last_video(bot, monkeypatch):
    from videobot import planner, projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": planner.Plan(
        intent="change_last", topic="x", language="Hindi", gender="male", style="Cartoon", seconds=45))
    bot.remember_video("vid1", bot.Request(topic="Scouts"), "20 Boys, 1 Island")
    edits = []
    monkeypatch.setattr(bot, "handle_edit", lambda chat_id, vid, text, **k: edits.append((vid, text)))
    bot.handle(111, "create in hindi")
    assert edits == [("vid1", "create in hindi")]


def test_try_again_redoes_the_last_request_not_the_last_video(bot, monkeypatch):
    from videobot import images, planner, projects
    monkeypatch.setattr(projects, "save_state", lambda folder: None)
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="": planner.Plan(
        topic="Your brain is tricking you", language="English", gender="male", style="Minimal", seconds=40))
    bot.remember_video("scout1", bot.Request(topic="Scouts"), "20 Boys, 1 Island")
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setattr(bot, "tg_quiet", lambda method, **kw: fake.sent.append((kw.get("chat_id"), kw.get("text"))))
    bot.STATE_DIR.mkdir(parents=True, exist_ok=True)
    bot.OWNER_FILE.write_text("111")
    made = []

    def fail_then_work(chat_id, req, script, **k):
        made.append(req.topic)
        if len(made) == 1:
            e = images.PictureError("busy")
            e.quota_used_up = True
            raise e
    monkeypatch.setattr(bot, "make_and_send", fail_then_work)
    from videobot import script_writer
    monkeypatch.setattr(script_writer, "write_script", lambda *a, **k: types.SimpleNamespace(title="t"))
    monkeypatch.setattr(bot, "add_part", lambda script, channel, wishes="", topic="": script)
    edits = []
    monkeypatch.setattr(bot, "handle_edit", lambda *a, **k: edits.append(a))
    bot.handle(111, "more videos like your brain is deleting this video")
    assert bot.last_request()["done"] is False
    brain = planner.Plan(topic="Your brain is tricking you", language="English", gender="male",
                         style="Minimal", seconds=40)
    monkeypatch.setattr(planner, "plan_video", lambda text, history="", last="", answer="":
                        planner.fallback_plan(text) if planner.RETRY.match(text) else brain)
    bot.handle(111, "try again")
    assert edits == [] and made == ["Your brain is tricking you", "Your brain is tricking you"]
    assert bot.last_request()["done"] is True


def test_female_by_default_and_mood_sets_the_voice(bot):
    from videobot.planner import Plan
    from videobot.voices import delivery
    plan = Plan(topic="Football", language="English", gender="male", style="3D", seconds=40)
    assert bot.parse_request("football facts", plan).voice.endswith("female")  # model guessed male, not asked
    asked = Plan(topic="Football", language="English", gender="male", voice_asked=True, style="3D", seconds=40)
    r = bot.parse_request("football facts with a male voice", asked)
    assert r.voice.endswith("male") and not r.voice.endswith("female") and r.voice_fixed
    assert delivery("mysterious", "English (US) - Emma, female", False) == ("English (US) - Aria, female", "+0%", "-2Hz")
    assert delivery("energetic", "Hindi - Swara, female", False) == ("Hindi - Swara, female", "+15%", "+4Hz")
    assert delivery("", "English (US) - Emma, female", False)[0] == "English (US) - Ava (lively), female"  # lively by default
    assert delivery("energetic", "English (US) - Andrew, male", True)[0] == "English (US) - Andrew (lively), male"
    assert delivery("calm", "English (UK) - Sonia, female", True)[0] == "English (UK) - Sonia, female"
    assert bot.parse_request("Why cats purr #male").voice_fixed


def test_picture_prompt_puts_the_scene_first(bot):
    p = bot.with_character("A brain lifts a heavy dumbbell in a gym", "a cute pink cartoon brain with big eyes")
    assert p.startswith("A brain lifts") and p.endswith("a cute pink cartoon brain with big eyes")


def test_no_other_app_hashtags_on_youtube():
    from videobot import youtube
    tags = youtube.build_metadata("T", "D", ["brain", "learnontiktok", "InstagramReels", "science"])["snippet"]["tags"]
    assert tags == ["brain", "science", "Shorts"]


def test_messages_while_a_video_is_being_made(bot, monkeypatch):
    """K said "no" and "ava voice" while a video was being made: they belong to that video."""
    from videobot import planner
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setenv("GITHUB_RUN_ID", "200")
    stopped, redone = [], []
    monkeypatch.setattr(bot, "stop_run", lambda run: stopped.append(run) or True)
    bot.STATE_DIR.mkdir(parents=True, exist_ok=True)
    bot.LAST_FILE.write_text(json.dumps({"kind": "video", "text": "Scouting for Boys (1908)", "done": False,
                                         "time": time.time(), "run": "100"}))
    assert bot.being_made(bot.last_request())
    assert "STILL BEING MADE" in bot.last_request_text()

    def plan_for(intent, **kw):
        return lambda *a, **k: planner.Plan(intent=intent, topic="x", language="English", gender="female",
                                            seconds=45, **kw)

    real_handle = bot.handle
    monkeypatch.setattr(planner, "plan_video", plan_for("change_current", voice_asked=True, voice_name="Ava"))
    monkeypatch.setattr(bot, "handle", lambda chat, text, confirmed=False: (
        redone.append(text) if confirmed else real_handle(chat, text, confirmed)))
    bot.handle(1, "ava voice")
    assert stopped == ["100"] and redone == ["Scouting for Boys (1908)\nChange: ava voice"]
    assert "making “Scouting for Boys (1908)” again" in fake.sent[-1][1]

    monkeypatch.setattr(planner, "plan_video", plan_for("stop"))
    bot.handle(1, "no")
    assert stopped == ["100", "100"] and "I stopped what I was making" in fake.sent[-1][1]
    assert not bot.being_made(bot.last_request())  # nothing left to stop
    bot.handle(1, "no")
    assert "Nothing is being made" in fake.sent[-1][1]


def test_named_voice(bot):
    from videobot.planner import Plan
    plan = Plan(topic="Scouting for Boys", language="English", gender="female", seconds=45,
                voice_asked=True, voice_name="Ava")
    r = bot.parse_request("Scouting for Boys, ava voice", plan)
    assert r.voice == "English (US) - Ava, female" and r.voice_fixed


def test_a_failed_video_is_not_still_being_made(bot, monkeypatch):
    """K's "hangry" video failed its fact check; sending it again must start a new try, not say "already being made"."""
    from videobot.script_writer import ScriptError
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setenv("GITHUB_RUN_ID", "100")

    def job():
        raise ScriptError("I couldn't fact-check the script")

    bot.run_job(1, job, later={"kind": "video", "text": "hangry", "chat_id": 1})
    monkeypatch.setenv("GITHUB_RUN_ID", "200")  # the next message, handled by another run
    assert not bot.being_made(bot.last_request())
    assert "did NOT finish" in bot.last_request_text()


def test_part_numbers_follow_the_creator(bot, monkeypatch):
    """K: "its part 5, follow my instructions; the scout channel has an extra video so it's always x-1"."""
    from videobot import youtube
    from videobot.script_writer import Scene, Script
    monkeypatch.setattr(youtube, "configured", lambda: True)
    monkeypatch.setattr(youtube, "video_count", lambda refresh: 5)  # 4 parts + 1 extra video
    youtube.save_refresh_token(bot.yt_token_file("scout"), "r", bot.TOKEN)

    def script(first="A group of girls marched in!"):
        return Script(title="How the Girl Guides began", hook=first,
                      scenes=[Scene(narration=first, visual="v"), Scene(narration="Subscribe!", visual="w")])

    assert bot.add_part(script(), "scout").title.endswith("| Part 5")  # count 5 - the extra one + 1
    s = bot.add_part(script("Welcome back to part 5 of Scout Guide history. A group of girls marched in!"),
                     "scout", 'This is part 5 of a series. Open with "Welcome back to part 5".')
    assert s.scenes[0].narration.startswith("Welcome back to part 5")  # not "Part 5!" twice
    assert s.title == "How the Girl Guides began | Part 5"
    bot.posted_part("scout", "How the Girl Guides began | Part 5")
    assert bot.next_part("scout") == 6  # follows the last published part


def test_stop_cancels_everything_even_in_reply_to_a_change_question(bot, monkeypatch):
    """K replied "stop" to "What should I change?": it was taken as a change, and a second edit kept running."""
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    monkeypatch.setenv("GITHUB_RUN_ID", "300")
    bot.OWNER_FILE.parent.mkdir(parents=True, exist_ok=True)
    bot.OWNER_FILE.write_text("111")
    stopped, edits = [], []
    monkeypatch.setattr(bot, "other_runs", lambda: ["201", "202"])  # two changes being made
    monkeypatch.setattr(bot, "stop_run", lambda run: stopped.append(run) or True)
    monkeypatch.setattr(bot, "handle_edit", lambda *a, **k: edits.append(a))
    question = {"message_id": 7, "text": "✏️ What should I change? Reply to this message (video abc123def45)"}
    msg = {"message_id": 8, "chat": {"id": 111}, "from": {"id": 111}, "text": "stop", "reply_to_message": question}
    bot.handle_update({"update_id": 1, "message": msg}, time.time())
    assert edits == [] and stopped == ["201", "202"]
    assert "stopped everything I was making" in fake.sent[-1][1]
    monkeypatch.setattr(bot, "other_runs", lambda: [])
    bot.handle(111, "cancel")
    assert "Nothing is being made" in fake.sent[-1][1]


def test_brain_videos_default_to_the_winning_length(bot):
    assert bot.parse_request("Why we yawn").seconds == 38  # short Brain videos won the most views
    assert bot.parse_request("Why we yawn #50s").seconds == 50  # a length they asked for wins
    assert bot.parse_request("Why we yawn, make it 55 seconds").seconds != 38
    assert bot.parse_request("Baden-Powell and the first Scout camp").seconds != 38  # Scout videos unchanged


def test_brain_playbook_reaches_brain_scripts_only():
    from videobot.script_writer import _prompt
    assert "BRAIN CHANNEL PLAYBOOK" in _prompt("Why we yawn", 38, 8, "English", "Minimal", channel="brain")
    assert "BRAIN CHANNEL PLAYBOOK" not in _prompt("The first Scout camp", 50, 11, "English", "Storybook",
                                                   channel="scout")


def test_same_video_is_never_posted_twice(bot, monkeypatch):
    from videobot import youtube
    monkeypatch.setattr(bot, "persist", lambda: None)
    bot.remember_posted("brain", "Why Words Get Stuck on the Tip of Your Tongue", "https://youtube.com/shorts/a")
    assert bot.already_posted("brain", "why words get stuck on the tip of your tongue #brainfacts") == \
        "https://youtube.com/shorts/a"
    assert bot.already_posted("scout", "Why Words Get Stuck on the Tip of Your Tongue") is None
    # Videos posted before the bot kept a list are found on the channel itself.
    monkeypatch.setattr(youtube, "recent_uploads", lambda refresh: {"Brain Freeze! #facts": "https://youtube.com/shorts/b"})
    assert bot.already_posted("brain", "Brain freeze", "refresh") == "https://youtube.com/shorts/b"
    assert bot.already_posted("brain", "Something new", "refresh") is None


def test_every_brain_video_shows_a_brain():
    from videobot.brain_playbook import prompt_note
    assert "cartoon brain in its natural pinkish-grey" in prompt_note()
