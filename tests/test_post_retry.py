"""Dec 11: posting to YouTube failed with "Connection reset by peer" while fetching the video from Telegram."""
import requests

from tests.test_telegram_bot import bot  # noqa: F401  (the same bot fixture)

from videobot import youtube


class R:
    def __init__(self, code, body=None, headers=None, content=b""):
        self.status_code, self._b, self.headers, self.content, self.text = code, body or {}, headers or {}, content, ""

    def json(self):
        return self._b

    def raise_for_status(self):
        pass


def test_download_retries_a_dropped_connection(bot, monkeypatch, tmp_path):
    monkeypatch.setattr(bot.time, "sleep", lambda s: None)
    monkeypatch.setattr(bot, "tg", lambda *a, **k: {"file_path": "v.mp4"})
    answers = iter([requests.ConnectionError("Connection reset by peer"), R(200, content=b"mp4")])

    def get(*a, **k):
        x = next(answers)
        if isinstance(x, Exception):
            raise x
        return x
    monkeypatch.setattr(bot.requests, "get", get)
    path = bot.download_video({"message_id": 5, "video": {"file_id": "f"}})
    assert path.read_bytes() == b"mp4"


def test_upload_resumes_after_a_dropped_connection(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0123456789")
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)
    calls = []

    def put(url, data=None, headers=None, **k):
        calls.append(headers.get("Content-Range"))
        if len(calls) == 1:
            raise requests.ConnectionError("Connection reset by peer")
        if headers.get("Content-Range") == "bytes */10":
            return R(308, headers={"Range": "bytes=0-3"})
        assert data.read() == b"456789"
        return R(201, {"id": "abc"})
    monkeypatch.setattr(youtube.requests, "put", put)
    r = youtube._send_file("https://up", video, 10, "t")
    assert r.json()["id"] == "abc" and calls == [None, "bytes */10", "bytes 4-9/10"]
