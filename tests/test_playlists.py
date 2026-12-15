"""Dec 15: Scout channel playlists ("Scout & Guide History" and "Learn Morse Code")."""
from tests.test_telegram_bot import FakeTelegram, bot  # noqa: F401  (the same bot fixture)

from videobot import youtube


class FakeYouTube:
    """A channel with playlists, in memory."""

    def __init__(self, uploads, playlists=None):
        self.uploads = uploads  # newest first, like YouTube
        self.playlists = playlists or {}  # title -> [video ids]
        self.made = []

    def install(self, monkeypatch):
        monkeypatch.setattr(youtube, "all_uploads", lambda r: self.uploads)
        monkeypatch.setattr(youtube, "playlist_id", self.playlist_id)
        monkeypatch.setattr(youtube, "playlist_videos", lambda r, pid: set(self.playlists[pid]))
        monkeypatch.setattr(youtube, "add_to_playlist", lambda r, pid, vid: self.playlists[pid].append(vid))

    def playlist_id(self, refresh, title, about=""):
        if title not in self.playlists:
            self.playlists[title] = []
            self.made.append(title)
        return title


def test_morse_goes_to_scout_without_part_numbers(bot):
    from videobot.script_writer import Scene, Script
    assert bot.channel_for("Morse code lesson: A, E and T") == "scout"
    assert bot.channel_for("Baden-Powell at Mafeking") == "scout"
    assert bot.channel_for("Why we yawn") == "brain"
    assert bot.playlist_for("scout", "Learn Morse Code: E and T") == "morse"
    assert bot.playlist_for("scout", "Olave Baden-Powell | Part 6", "#scouting #history") == "history"
    assert bot.playlist_for("brain", "Why we yawn") is None
    s = Script(title="Morse Code: Learn E and T", hook="One dot is E!",
               scenes=[Scene(narration="One dot is E!", visual="v"), Scene(narration="Subscribe!", visual="w")])
    s = bot.add_part(s, "scout")
    assert "Part" not in s.title and "Part" not in s.scenes[0].narration


def test_sort_existing_videos_once_then_file_each_new_one(bot, monkeypatch):
    yt = FakeYouTube([{"id": "v3", "title": "Morse Code: E and T", "description": ""},
                      {"id": "v2", "title": "The Trefoil | Part 10", "description": ""},
                      {"id": "v1", "title": "Brownsea Island | Part 1", "description": ""}])
    yt.install(monkeypatch)
    moved = bot.sort_into_playlists("scout", "r")
    assert moved == {"history": 2, "morse": 1}
    assert yt.playlists["Scout & Guide History"] == ["v1", "v2"]  # oldest first
    assert yt.playlists["Learn Morse Code"] == ["v3"]
    assert bot.sort_into_playlists("scout", "r") == {}  # nothing is added twice
    assert bot.playlists_sorted("scout")
    line = bot.add_to_its_playlist("scout", "r", "Lord Baden-Powell | Part 11", "", "https://youtube.com/shorts/v4")
    assert "Scout & Guide History" in line and yt.playlists["Scout & Guide History"][-1] == "v4"
    assert bot.add_to_its_playlist("brain", "r", "Why we yawn", "", "https://youtube.com/shorts/b1") == ""


def test_first_post_sorts_the_older_videos(bot, monkeypatch):
    yt = FakeYouTube([{"id": "new", "title": "Agnes | Part 12", "description": ""},
                      {"id": "old", "title": "Brownsea | Part 1", "description": ""}])
    yt.install(monkeypatch)
    line = bot.add_to_its_playlist("scout", "r", "Agnes | Part 12", "", "https://youtube.com/shorts/new")
    assert yt.playlists["Scout & Guide History"] == ["old", "new"] and "Added" in line


def test_playlist_trouble_never_stops_a_post(bot, monkeypatch):
    def boom(*a):
        raise youtube.YouTubeError("YouTube said: quota")
    monkeypatch.setattr(youtube, "playlist_id", boom)
    monkeypatch.setattr(bot, "playlists_sorted", lambda c: True)
    assert "/playlists" in bot.add_to_its_playlist("scout", "r", "X | Part 3", "", "https://youtube.com/shorts/x")


def test_playlists_command(bot, monkeypatch):
    yt = FakeYouTube([{"id": "v1", "title": "Brownsea | Part 1", "description": ""}])
    yt.install(monkeypatch)
    monkeypatch.setattr(youtube, "configured", lambda: True)
    youtube.save_refresh_token(bot.yt_token_file("scout"), "r", bot.TOKEN)
    fake = FakeTelegram([])
    monkeypatch.setattr(bot, "tg", fake)
    for text in ("/playlists", "please sort my scout videos into playlists"):
        assert bot.PLAYLIST_RE.search(text)
    assert not bot.PLAYLIST_RE.search("Why music playlists make you happy")
    bot.handle(111, "/playlists")
    assert any("Scout & Guide History: 1 video(s) added" in t for _, t in fake.sent)


def test_youtube_playlist_calls(monkeypatch):
    class R:
        def __init__(self, code, body):
            self.status_code, self._b = code, body

        def json(self):
            return self._b
    monkeypatch.setattr(youtube, "_access_token", lambda r: "t")
    pages = {None: R(200, {"items": [{"id": "PL1", "snippet": {"title": "Other"}}], "nextPageToken": "p2"}),
             "p2": R(200, {"items": [{"id": "PL2", "snippet": {"title": "learn morse code"}}]})}
    monkeypatch.setattr(youtube.requests, "get", lambda url, params=None, **k: pages[params.get("pageToken")])
    assert youtube.playlist_id("r", "Learn Morse Code") == "PL2"  # found on page 2, not made again
    sent = []
    monkeypatch.setattr(youtube.requests, "post", lambda url, **k: sent.append((url, k["data"])) or R(200, {"id": "N"}))
    assert youtube.playlist_id("r", "Scout & Guide History", "about") == "N"
    assert '"privacyStatus": "public"' in sent[0][1]
    youtube.add_to_playlist("r", "N", "vid")
    assert sent[1][0].endswith("/playlistItems") and '"videoId": "vid"' in sent[1][1]


def test_a_brand_new_playlist_is_waited_for(monkeypatch):
    """Dec 15: right after making a playlist, YouTube said it "cannot be found"."""
    class R:
        def __init__(self, code, body=None):
            self.status_code, self._b, self.text = code, body or {}, ""

        def json(self):
            return self._b
    missing = {"error": {"message": "The playlist identified with the request's playlistId parameter cannot be found.",
                         "errors": [{"reason": "playlistNotFound"}]}}
    monkeypatch.setattr(youtube, "_access_token", lambda r: "t")
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    monkeypatch.setattr(youtube.requests, "get", lambda *a, **k: R(404, missing))
    assert youtube.playlist_videos("r", "PLnew") == set()
    answers = iter([R(404, missing), R(404, missing), R(200, {})])
    monkeypatch.setattr(youtube.requests, "post", lambda *a, **k: next(answers))
    youtube.add_to_playlist("r", "PLnew", "vid")  # no error once YouTube catches up
