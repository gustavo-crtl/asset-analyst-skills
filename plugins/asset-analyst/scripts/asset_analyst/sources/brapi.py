"""brapi.dev: optional backup for B3 quotes and dividends.

Without a token brapi serves only a few test tickers, so it is used only when
the BRAPI_TOKEN environment variable is set. The token is never logged.
"""

from __future__ import annotations

import os
import urllib.parse
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "brapi.dev"
URL = "https://brapi.dev/api/quote/{ticker}?range=1y&interval=1d&fundamental=true&dividends=true"
TTL = 15 * 60
FREE_TICKERS = frozenset({"PETR4", "VALE3", "ITUB4", "MGLU3"})


class BrapiClient:
    def __init__(self, fetcher: CachedFetcher, token: str | None = None):
        self.fetcher = fetcher
        self.token = token if token is not None else os.environ.get("BRAPI_TOKEN")

    def available(self, ticker: str) -> bool:
        return bool(self.token) or ticker.upper() in FREE_TICKERS

    def quote(self, ticker: str) -> dict[str, Any]:
        if not self.available(ticker):
            raise SourceError(SOURCE, "BRAPI_TOKEN not set")
        url = URL.format(ticker=urllib.parse.quote(ticker.upper()))
        if self.token:
            url_with_token = f"{url}&token={urllib.parse.quote(self.token)}"
        else:
            url_with_token = url
        try:
            payload = self.fetcher.get_json(url_with_token, SOURCE, TTL, cache_key=url)
        except SourceError as error:
            # Error messages carry the URL; rebuild it without the token.
            raise SourceError(SOURCE, f"request failed for {ticker.upper()} (HTTP {error.status})", error.status) from None
        results = payload.get("results") or []
        if not results:
            raise SourceError(SOURCE, f"ticker not found: {ticker}", 404)
        row = results[0]
        dividends = (row.get("dividendsData") or {}).get("cashDividends") or []
        return {
            "symbol": row.get("symbol"),
            "name": row.get("longName"),
            "currency": row.get("currency"),
            "price": row.get("regularMarketPrice"),
            "price_earnings": row.get("priceEarnings"),
            "earnings_per_share": row.get("earningsPerShare"),
            "prices": [
                {"date": item.get("date"), "close": item.get("close"), "volume": item.get("volume") or 0}
                for item in row.get("historicalDataPrice") or []
                if item.get("close") is not None
            ],
            "dividends": [
                {"date": (item.get("paymentDate") or "")[:10], "amount": item.get("rate"), "label": item.get("label")}
                for item in dividends
            ],
            "source": SOURCE,
        }
