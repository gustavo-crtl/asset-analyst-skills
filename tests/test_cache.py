import time

from asset_analyst.cache import Cache, CachedFetcher, default_cache_dir


class CountingHttp:
    def __init__(self):
        self.calls = []

    def get(self, url, source, headers=None):
        self.calls.append(url)
        return b'{"n": 1}'


def test_set_then_get(tmp_path):
    cache = Cache(tmp_path)
    cache.set("k", b"data")
    assert cache.get("k", ttl_seconds=60) == b"data"


def test_expired_entry_is_ignored(tmp_path, monkeypatch):
    cache = Cache(tmp_path)
    cache.set("k", b"data")
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 120)
    assert cache.get("k", ttl_seconds=60) is None


def test_disabled_cache_stores_nothing(tmp_path):
    cache = Cache(tmp_path, enabled=False)
    cache.set("k", b"data")
    assert cache.get("k", 60) is None
    assert list(tmp_path.iterdir()) == []


def test_fetcher_uses_cache_key_instead_of_url(tmp_path):
    http = CountingHttp()
    fetcher = CachedFetcher(http, Cache(tmp_path))
    fetcher.get_json("https://x?crumb=a", "test", 60, cache_key="https://x")
    fetcher.get_json("https://x?crumb=b", "test", 60, cache_key="https://x")
    assert http.calls == ["https://x?crumb=a"]


def test_cache_dir_prefers_plugin_data(monkeypatch, tmp_path):
    monkeypatch.delenv("AA_CACHE_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(tmp_path))
    assert default_cache_dir() == tmp_path / "cache"
