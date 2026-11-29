import gzip
import io
import ssl
import urllib.error

import pytest

from asset_analyst import net
from asset_analyst.net import HttpClient, SourceError


class FakeResponse:
    def __init__(self, body: bytes, encoding: str | None = None):
        self._body = body
        self.headers = {"Content-Encoding": encoding} if encoding else {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class ScriptedOpener:
    """Raises or answers in order, one item per call."""

    def __init__(self, *steps):
        self.steps = list(steps)
        self.calls = 0

    def open(self, request, timeout=None):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://x", code, "error", {}, io.BytesIO(b""))


def cert_error() -> urllib.error.URLError:
    return urllib.error.URLError(ssl.SSLCertVerificationError("self-signed certificate in chain"))


def client_with(opener) -> HttpClient:
    client = HttpClient(backoff=0)
    client._opener = opener
    return client


def test_retries_temporary_errors_then_succeeds():
    opener = ScriptedOpener(http_error(503), FakeResponse(b"ok"))
    assert client_with(opener).get("https://x", "test") == b"ok"
    assert opener.calls == 2


def test_not_found_is_not_retried_and_keeps_status():
    opener = ScriptedOpener(http_error(404))
    with pytest.raises(SourceError) as error:
        client_with(opener).get("https://x", "test")
    assert error.value.status == 404
    assert opener.calls == 1


def test_gzip_body_is_decompressed():
    opener = ScriptedOpener(FakeResponse(gzip.compress(b'{"a": 1}'), "gzip"))
    assert client_with(opener).get_json("https://x", "test") == {"a": 1}


def test_certificate_error_moves_to_fallback_trust_store(monkeypatch):
    monkeypatch.setattr(net, "_fallback_contexts", lambda: [ssl.create_default_context()])
    second = ScriptedOpener(FakeResponse(b"ok"))
    client = client_with(ScriptedOpener(cert_error()))
    monkeypatch.setattr(client, "_build_opener", lambda context: second)
    assert client.get("https://x", "test") == b"ok"


def test_certificate_error_without_fallback_explains_the_cause(monkeypatch):
    monkeypatch.setattr(net, "_fallback_contexts", lambda: [])
    with pytest.raises(SourceError, match="antivirus or proxy"):
        client_with(ScriptedOpener(cert_error())).get("https://x", "test")


def test_invalid_json_is_a_source_error():
    with pytest.raises(SourceError, match="invalid JSON"):
        client_with(ScriptedOpener(FakeResponse(b"<html>"))).get_json("https://x", "test")
