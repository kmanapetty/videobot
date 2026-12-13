"""Shared test setup: no test reaches Google Trends or YouTube search unless it asks to."""
import pytest


@pytest.fixture(autouse=True)
def _no_live_trends(monkeypatch, request):
    if "live" in request.keywords:
        return
    from videobot import trends
    monkeypatch.setattr(trends, "trending_now", lambda geos=None: [])
    monkeypatch.setattr(trends, "suggestions", lambda query, country="IN": [])


def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs the internet (Google Trends, YouTube search)")
