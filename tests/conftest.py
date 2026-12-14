"""Shared test setup: no test reaches Google Trends or YouTube search unless it asks to."""
import pytest


@pytest.fixture(autouse=True)
def _no_live_trends(monkeypatch, request):
    if "live" in request.keywords:
        return
    from videobot import trends
    monkeypatch.setattr(trends, "trending_now", lambda geos=None: [])
    monkeypatch.setattr(trends, "suggestions", lambda query, country="IN": [])


@pytest.fixture(autouse=True)
def _no_visual_lookup(monkeypatch, request):
    """The real-things lookup needs Gemini and the internet; tests of it ask for it (marker real_looks)."""
    if "real_looks" in request.keywords:
        return
    from videobot import visual_refs
    monkeypatch.setattr(visual_refs, "check_looks", lambda script, *a, **k: script)


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs the internet (Google Trends, YouTube search)")
    config.addinivalue_line("markers", "real_looks: runs the real visual_refs.check_looks")
