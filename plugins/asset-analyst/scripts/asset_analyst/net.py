"""HTTP access built on the standard library only.

TLS verification is never disabled. Some machines sit behind an antivirus or a
corporate proxy that re-signs HTTPS with its own root certificate. Python's
default context already trusts the Windows store, but on other systems it may
not, so when a certificate is rejected we retry once with `truststore` (the OS
store) or `certifi`, if either package happens to be installed.
"""

from __future__ import annotations

import gzip
import http.cookiejar
import json
import ssl
import time
import urllib.error
import urllib.request
from typing import Any

# Yahoo answers 429/403 to clients without a browser-like user agent.
USER_AGENT = "Mozilla/5.0"
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class SourceError(Exception):
    """A data source failed or returned something unusable."""

    def __init__(self, source: str, message: str, status: int | None = None):
        super().__init__(f"{source}: {message}")
        self.source = source
        self.status = status


def _fallback_contexts() -> list[ssl.SSLContext]:
    contexts = []
    try:
        import truststore  # type: ignore[import-not-found]

        contexts.append(truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT))
    except Exception:
        pass
    try:
        import certifi  # type: ignore[import-not-found]

        contexts.append(ssl.create_default_context(cafile=certifi.where()))
    except Exception:
        pass
    return contexts


def _is_cert_error(error: BaseException) -> bool:
    reason = getattr(error, "reason", error)
    return isinstance(reason, ssl.SSLCertVerificationError)


class HttpClient:
    """Small HTTP client with retries, gzip and an optional cookie jar."""

    def __init__(self, timeout: float = 20, retries: int = 2, backoff: float = 1.0):
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.cookies = http.cookiejar.CookieJar()
        self._contexts = [ssl.create_default_context()]
        self._fallbacks_loaded = False
        self._opener = self._build_opener(self._contexts[0])

    def _build_opener(self, context: ssl.SSLContext) -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=context),
            urllib.request.HTTPCookieProcessor(self.cookies),
        )

    def _switch_context(self) -> bool:
        """Move to the next trust store after a certificate error."""
        if not self._fallbacks_loaded:
            self._contexts.extend(_fallback_contexts())
            self._fallbacks_loaded = True
        if len(self._contexts) < 2:
            return False
        self._contexts.pop(0)
        self._opener = self._build_opener(self._contexts[0])
        return True

    def get(self, url: str, source: str, headers: dict[str, str] | None = None) -> bytes:
        request_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
        request_headers.update(headers or {})
        attempt = 0
        while True:
            request = urllib.request.Request(url, headers=request_headers)
            try:
                with self._opener.open(request, timeout=self.timeout) as response:
                    body = response.read()
                    if response.headers.get("Content-Encoding") == "gzip":
                        body = gzip.decompress(body)
                    return body
            except urllib.error.HTTPError as error:
                if error.code in RETRY_STATUS and attempt < self.retries:
                    attempt += 1
                    time.sleep(self.backoff * attempt)
                    continue
                raise SourceError(source, f"HTTP {error.code} for {url}", error.code) from error
            except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                if _is_cert_error(error) and self._switch_context():
                    continue
                if attempt < self.retries and not _is_cert_error(error):
                    attempt += 1
                    time.sleep(self.backoff * attempt)
                    continue
                hint = " (certificate rejected: an antivirus or proxy may be intercepting HTTPS)" if _is_cert_error(error) else ""
                raise SourceError(source, f"{error}{hint}") from error

    def get_json(self, url: str, source: str, headers: dict[str, str] | None = None) -> Any:
        body = self.get(url, source, headers)
        try:
            return json.loads(body)
        except ValueError as error:
            raise SourceError(source, f"invalid JSON from {url}") from error
