"""Shared fixtures: recorded API answers served by a fake HTTP client."""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "asset-analyst" / "scripts"))

from asset_analyst import service  # noqa: E402
from asset_analyst.cache import Cache  # noqa: E402
from asset_analyst.net import SourceError  # noqa: E402
from asset_analyst.sources import yahoo  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 11, 28)  # date the fixtures were recorded


class FakeHttp:
    """Answers from tests/fixtures; `overrides` maps a URL fragment to bytes or an exception."""

    def __init__(self, overrides: dict | None = None):
        self.index = json.loads((FIXTURES / "index.json").read_text())
        self.overrides = overrides or {}
        self.calls: list[str] = []

    def get(self, url: str, source: str, headers=None) -> bytes:
        self.calls.append(url)
        for fragment, answer in self.overrides.items():
            if fragment in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        if url == yahoo.COOKIE_URL:
            raise SourceError(source, "HTTP 404", 404)
        if url == yahoo.CRUMB_URL:
            return b"testcrumb"
        name = self.index.get(url)
        if name is None:
            raise SourceError(source, f"HTTP 404 for {url}", 404)
        return (FIXTURES / name).read_bytes()


@pytest.fixture(autouse=True)
def no_personal_settings(monkeypatch):
    """Tests never use the contact or token of whoever runs them."""
    for name in ("SEC_USER_AGENT", "BRAPI_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def make_sources(http: FakeHttp | None = None):
    return service.build_sources(http=http or FakeHttp(), cache=Cache(enabled=False), today=TODAY)


@pytest.fixture
def sources():
    return make_sources()
