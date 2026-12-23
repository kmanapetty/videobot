"""Dec 10: GitHub failed a delete with 500, so the upload said "already_exists" and the save failed."""
from videobot import projects


class R:
    def __init__(self, code, body=None):
        self.status_code, self._body, self.text = code, body or {}, str(body or "")

    def json(self):
        return self._body


def test_upload_retries_after_a_failed_delete(monkeypatch):
    rel = {"id": 1, "upload_url": "https://up/{?name}", "assets": [{"name": "x.zip", "id": 9}]}
    calls = []
    uploads = iter([R(422, {"errors": [{"code": "already_exists"}]}), R(201)])
    monkeypatch.setattr(projects, "RETRY_WAITS", (0, 0, 0))
    monkeypatch.setattr(projects.requests, "delete", lambda url, **k: calls.append(("delete", url)) or R(500))
    monkeypatch.setattr(projects.requests, "get", lambda url, **k: calls.append(("get", url)) or R(200, rel))
    monkeypatch.setattr(projects.requests, "post", lambda url, **k: calls.append(("post", url)) or next(uploads))
    projects._replace_asset("o/r", {}, rel, "x.zip", b"z", timeout=5)
    assert [c[0] for c in calls] == ["delete", "post", "get", "delete", "post"]


def test_release_is_looked_up_again_when_github_wrongly_says_it_is_missing(monkeypatch):
    """Dec 22: GitHub couldn't find the release for a moment, then said "already_exists" and the save failed."""
    rel = {"id": 1, "assets": []}
    monkeypatch.setattr(projects, "RETRY_WAITS", (0, 0, 0))
    monkeypatch.setattr(projects.requests, "post",
                        lambda url, **k: R(422, {"errors": [{"code": "already_exists"}]}))
    for first in (404, 502):
        answers = iter([R(first), R(200, rel)])
        monkeypatch.setattr(projects.requests, "get", lambda url, **k: next(answers))
        assert projects._release("o/r", {}) == rel
