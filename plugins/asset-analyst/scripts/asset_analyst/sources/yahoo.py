"""Yahoo Finance: prices, dividends and key statistics.

Uses the same public endpoints as the browser. The chart endpoint works
anonymously; quoteSummary needs a session cookie plus a "crumb" token, which
we fetch once per run and refresh when Yahoo answers 401.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
import urllib.parse
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "Yahoo Finance"
BASE = "https://query1.finance.yahoo.com"
COOKIE_URL = "https://fc.yahoo.com"
CRUMB_URL = f"{BASE}/v1/test/getcrumb"
PRICE_TTL = 15 * 60
SUMMARY_TTL = 6 * 3600
SEARCH_TTL = 7 * 86400

SUMMARY_MODULES = (
    "price",
    "quoteType",
    "summaryProfile",
    "summaryDetail",
    "defaultKeyStatistics",
    "financialData",
    "fundProfile",
)
US_EXCHANGES = frozenset({"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NAS", "NYS"})
B3_EXCHANGE = "SAO"
B3_SYMBOL = re.compile(r"^([A-Z]{4}\d{1,2})\.SA$")  # skips PETR4F.SA (fractional market)
# Some exchanges quote in the minor unit: London in pence, Johannesburg in cents.
MINOR_UNITS = {"GBp": ("GBP", 0.01), "GBX": ("GBP", 0.01), "ZAc": ("ZAR", 0.01), "ILA": ("ILS", 0.01)}


def _raw(value: Any) -> Any:
    """Yahoo wraps numbers as {"raw": 1.2, "fmt": "1.20"}; keep the raw value."""
    if isinstance(value, dict):
        return value.get("raw")
    return value


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def flatten_summary(result: dict) -> dict[str, Any]:
    """Merge quoteSummary modules into one flat dict of scalar fields.

    Modules are merged in SUMMARY_MODULES order, so later modules win when
    the same field appears twice (financialData's price beats summaryDetail's).
    """
    flat: dict[str, Any] = {}
    for module in SUMMARY_MODULES:
        for key, value in (result.get(module) or {}).items():
            scalar = _raw(value)
            if scalar is not None and not isinstance(scalar, (dict, list)):
                flat[key] = scalar
    fees = (result.get("fundProfile") or {}).get("feesExpensesInvestment") or {}
    if _raw(fees.get("annualReportExpenseRatio")) is not None:
        flat["expenseRatio"] = _raw(fees["annualReportExpenseRatio"])
    return flat


def parse_chart(payload: dict) -> dict[str, Any]:
    try:
        result = payload["chart"]["result"][0]
    except (KeyError, IndexError, TypeError) as error:
        message = ((payload.get("chart") or {}).get("error") or {}).get("description", "empty chart")
        raise SourceError(SOURCE, message) from error
    meta = result.get("meta", {})
    offset = meta.get("gmtoffset") or 0

    def to_date(timestamp: int) -> str:
        return dt.datetime.fromtimestamp(timestamp + offset, dt.timezone.utc).date().isoformat()

    quote = (result.get("indicators", {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []
    prices = []
    for index, timestamp in enumerate(result.get("timestamp") or []):
        close = closes[index] if index < len(closes) else None
        if close is None:  # Yahoo leaves holes on days without trades
            continue
        volume = volumes[index] if index < len(volumes) else None
        prices.append({"date": to_date(timestamp), "close": close, "volume": volume or 0})

    dividends = [
        {"date": to_date(event["date"]), "amount": event["amount"]}
        for event in (result.get("events", {}).get("dividends") or {}).values()
    ]
    dividends.sort(key=lambda event: event["date"])
    return {
        "symbol": meta.get("symbol"),
        "currency": meta.get("currency"),
        "exchange": meta.get("exchangeName"),
        "price": meta.get("regularMarketPrice"),
        "price_time": to_date(meta["regularMarketTime"]) if meta.get("regularMarketTime") else None,
        # Crypto trades around the clock and Yahoo dates it in UTC, which can be
        # "tomorrow" late in the evening in Brazil.
        "timezone": meta.get("exchangeTimezoneName"),
        "prices": prices,
        "dividends": dividends,
        "source": SOURCE,
    }


class YahooClient:
    def __init__(self, fetcher: CachedFetcher):
        self.fetcher = fetcher
        self._crumb: str | None = None

    def _get_crumb(self, refresh: bool = False) -> str:
        if self._crumb and not refresh:
            return self._crumb
        try:
            self.fetcher.http.get(COOKIE_URL, SOURCE)
        except SourceError:
            pass  # fc.yahoo.com answers 404 but still sets the session cookie
        crumb = self.fetcher.http.get(CRUMB_URL, SOURCE).decode().strip()
        if not crumb or "<" in crumb:
            raise SourceError(SOURCE, "could not get a session crumb")
        self._crumb = crumb
        return crumb

    def chart(self, symbol: str, range_: str = "2y") -> dict[str, Any]:
        # Two years: dividend growth compares the last 12 months with the 12 before.
        quoted = urllib.parse.quote(symbol)
        url = f"{BASE}/v8/finance/chart/{quoted}?range={range_}&interval=1d&events=div"
        return parse_chart(self.fetcher.get_json(url, SOURCE, PRICE_TTL))

    def summary(self, symbol: str) -> dict[str, Any]:
        quoted = urllib.parse.quote(symbol)
        path = f"{BASE}/v10/finance/quoteSummary/{quoted}?modules={','.join(SUMMARY_MODULES)}"
        for refresh in (False, True):
            url = f"{path}&crumb={urllib.parse.quote(self._get_crumb(refresh))}"
            try:
                payload = self.fetcher.get_json(url, SOURCE, SUMMARY_TTL, cache_key=path)
                break
            except SourceError as error:
                if error.status == 401 and not refresh:
                    continue
                if error.status == 404:
                    raise SourceError(SOURCE, f"ticker not found: {symbol}", 404) from error
                raise
        results = (payload.get("quoteSummary") or {}).get("result") or []
        if not results:
            raise SourceError(SOURCE, f"ticker not found: {symbol}", 404)
        flat = flatten_summary(results[0])
        flat["source"] = SOURCE
        flat["as_of"] = dt.date.today().isoformat()
        return flat

    def search(self, query: str) -> list[dict[str, Any]]:
        params = urllib.parse.urlencode({"q": query, "quotesCount": 8, "newsCount": 0})
        payload = self.fetcher.get_json(f"{BASE}/v1/finance/search?{params}", SOURCE, SEARCH_TTL)
        return [
            {
                "symbol": quote.get("symbol"),
                "exchange": quote.get("exchange"),
                "quote_type": quote.get("quoteType"),
                "name": quote.get("longname") or quote.get("shortname"),
            }
            for quote in payload.get("quotes") or []
        ]

    def find_us_listing(self, company_name: str) -> str | None:
        """Ticker of a company on a US exchange, used to map BDRs to their origin."""
        for quote in self.search(company_name):
            if quote["exchange"] in US_EXCHANGES and quote["quote_type"] in ("EQUITY", "ETF"):
                return quote["symbol"]
        return None

    def find_b3_listing(self, *queries: str | None) -> str | None:
        """B3 ticker of a company listed abroad (an ADR such as PBR -> PETR4).

        Yahoo's search misses names with accents ("Petróleo") and long legal
        names, so each query is also tried without accents and, for names like
        "Petróleo Brasileiro S.A. - Petrobras", with the brand after the dash.
        """
        tried = set()
        for query in queries:
            plain = _plain(query or "")
            brand = plain.rsplit(" - ", 1)[1] if " - " in plain else None
            for variant in (query, plain, brand):
                if not variant or variant in tried:
                    continue
                tried.add(variant)
                for quote in self.search(variant):
                    match = B3_SYMBOL.match(quote["symbol"] or "")
                    if quote["exchange"] == B3_EXCHANGE and quote["quote_type"] == "EQUITY" and match:
                        return match.group(1)
        return None

    def fx_rate(self, currency: str, quote: str = "BRL") -> dict[str, Any]:
        """Price of one unit of `currency` in `quote` (GBp is pence: 1/100 GBP)."""
        base, scale = MINOR_UNITS.get(currency, (currency.upper(), 1.0))
        if base == quote:
            return {"currency": currency, "quote": quote, "value": scale, "date": None, "pair": None, "source": SOURCE}
        pair = f"{base}{quote}=X"
        prices = self.chart(pair, range_="5d")["prices"]
        if not prices:
            raise SourceError(SOURCE, f"no exchange rate for {pair}")
        return {"currency": currency, "quote": quote, "value": prices[-1]["close"] * scale,
                "date": prices[-1]["date"], "pair": pair, "source": SOURCE}
