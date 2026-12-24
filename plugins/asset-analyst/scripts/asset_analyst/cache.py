"""File cache for HTTP responses.

Lives in ${CLAUDE_PLUGIN_DATA} when running as a plugin, because the plugin
root is replaced on every update. Entries are raw bytes keyed by URL.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from .net import SourceError


def default_cache_dir() -> Path:
    if os.environ.get("AA_CACHE_DIR"):
        return Path(os.environ["AA_CACHE_DIR"])
    if os.environ.get("CLAUDE_PLUGIN_DATA"):
        return Path(os.environ["CLAUDE_PLUGIN_DATA"]) / "cache"
    return Path.home() / ".cache" / "asset-analyst"


class Cache:
    def __init__(self, root: Path | None = None, enabled: bool = True):
        self.root = root or default_cache_dir()
        self.enabled = enabled

    def _path(self, key: str) -> Path:
        return self.root / hashlib.sha256(key.encode()).hexdigest()[:32]

    def get(self, key: str, ttl_seconds: float) -> bytes | None:
        if not self.enabled:
            return None
        path = self._path(key)
        try:
            if time.time() - path.stat().st_mtime > ttl_seconds:
                return None
            return path.read_bytes()
        except OSError:
            return None

    def set(self, key: str, data: bytes) -> None:
        if not self.enabled:
            return
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self._path(key).with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(self._path(key))
        except OSError:
            pass  # a cache that cannot be written must not break the analysis


class CachedFetcher:
    """Wraps an HttpClient so sources can ask for cached bytes or JSON."""

    def __init__(self, http, cache: Cache):
        self.http = http
        self.cache = cache

    def get(self, url: str, source: str, ttl_seconds: float, cache_key: str | None = None,
            headers: dict[str, str] | None = None) -> bytes:
        # cache_key lets callers drop volatile URL parts (such as Yahoo's crumb).
        key = cache_key or url
        cached = self.cache.get(key, ttl_seconds)
        if cached is not None:
            return cached
        data = self.http.get(url, source, headers)
        self.cache.set(key, data)
        return data

    def get_json(self, url: str, source: str, ttl_seconds: float, cache_key: str | None = None,
                 headers: dict[str, str] | None = None):
        data = self.get(url, source, ttl_seconds, cache_key, headers)
        try:
            return json.loads(data)
        except ValueError as error:
            raise SourceError(source, f"invalid JSON from {url}") from error
