"""Work out what kind of asset a ticker is.

Yahoo labels B3 ETFs (BOVA11) and units (TAEE11) as plain "EQUITY", so the
type cannot come from Yahoo alone: the official FII list from the CVM goes
first, then the ticker suffix, then Yahoo's metadata.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass

from .net import SourceError
from .sources.yahoo import US_EXCHANGES

BR_STOCK = "br_stock"
FII = "fii"
BR_ETF = "br_etf"
BDR = "bdr"
US_STOCK = "us_stock"
INTL_STOCK = "intl_stock"  # exchanges outside the US: SAP.DE, 7203.T, SHOP.TO
US_ETF = "us_etf"
CRYPTO = "crypto"

B3_TICKER = re.compile(r"^([A-Z]{4})(\d{1,2})F?$")  # trailing F = fractional market
# BRK.B is how brokers write share classes; Yahoo writes BRK-B. A dot followed
# by one letter can also be an exchange (BP.L is London), so the dash is only
# tried when the dotted symbol finds nothing.
SHARE_CLASS = re.compile(r"^([A-Z]{1,5})\.([A-Z])$")
BDR_SUFFIXES = frozenset({"31", "32", "33", "34", "35", "39"})
COMMON_CRYPTO = frozenset(
    {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "BNB", "DOT", "AVAX", "LINK", "LTC", "TRX", "MATIC", "POL", "TON", "XLM", "ATOM", "UNI", "USDT", "USDC"}
)


class UnknownTicker(ValueError):
    pass


@dataclass
class Classification:
    ticker: str
    asset_type: str
    yahoo_symbol: str
    name: str | None = None
    currency: str | None = None
    underlying: str | None = None  # origin ticker of a BDR
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def normalize(ticker: str) -> str:
    cleaned = ticker.strip().upper()
    for suffix in (".SA", "-USD", "-BRL"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
    match = B3_TICKER.match(cleaned)
    if match:
        cleaned = match.group(1) + match.group(2)  # drops the fractional F
    return cleaned


def _plain(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in decomposed if not unicodedata.combining(char)).upper()


def _looks_like_etf(summary: dict) -> bool:
    if summary.get("quoteType") == "ETF":
        return True
    name = _plain(summary.get("longName") or summary.get("shortName"))
    return not summary.get("sector") and any(word in name for word in ("INDICE", " ETF", "ISHARES", "INDEX"))


def classify(raw_ticker: str, yahoo, cvm) -> Classification:
    original = raw_ticker.strip().upper()
    ticker = normalize(raw_ticker)
    if not ticker:
        raise UnknownTicker("empty ticker")

    if original.endswith(("-USD", "-BRL")) or (ticker in COMMON_CRYPTO and not B3_TICKER.match(ticker)):
        return Classification(ticker, CRYPTO, f"{ticker}-USD", currency="USD", reason="crypto symbol")

    match = B3_TICKER.match(ticker)
    if match:
        suffix = match.group(2)
        symbol = f"{ticker}.SA"
        if suffix == "11" and cvm.is_fii(ticker):
            return Classification(ticker, FII, symbol, currency="BRL", reason="listed in the CVM FII monthly reports")
        try:
            summary = yahoo.summary(symbol)
        except SourceError as error:
            if error.status == 404:
                raise UnknownTicker(f"{ticker} not found on B3") from error
            raise
        name = summary.get("longName") or summary.get("shortName")
        if suffix in BDR_SUFFIXES:
            underlying = yahoo.find_us_listing(name) if name else None
            return Classification(ticker, BDR, symbol, name, "BRL", underlying, f"BDR suffix {suffix}")
        if _looks_like_etf(summary):
            return Classification(ticker, BR_ETF, symbol, name, "BRL", reason="index fund on B3")
        return Classification(ticker, BR_STOCK, symbol, name, "BRL", reason=f"B3 share class {suffix}")

    ticker, summary = _summary_abroad(ticker, yahoo)
    name = summary.get("longName") or summary.get("shortName")
    quote_type = summary.get("quoteType")
    currency = summary.get("currency")
    exchange = summary.get("exchange")
    if quote_type == "ETF":
        return Classification(ticker, US_ETF, ticker, name, currency, reason="ETF listed abroad")
    if quote_type == "CRYPTOCURRENCY":
        return Classification(ticker, CRYPTO, ticker, name, currency, reason="crypto on Yahoo")
    if quote_type == "EQUITY":
        if exchange not in US_EXCHANGES and currency != "USD":
            return Classification(ticker, INTL_STOCK, ticker, name, currency,
                                  reason=f"stock listed outside the US ({exchange}, {currency})")
        return Classification(ticker, US_STOCK, ticker, name, currency, reason="stock listed in the US")
    raise UnknownTicker(f"{ticker}: unsupported asset type {quote_type!r}")


def _summary_abroad(ticker: str, yahoo) -> tuple[str, dict]:
    """Yahoo summary of a non-B3 ticker; retries BRK.B as BRK-B."""
    candidates = [ticker]
    share_class = SHARE_CLASS.match(ticker)
    if share_class:
        candidates.append(f"{share_class.group(1)}-{share_class.group(2)}")
    for candidate in candidates:
        try:
            summary = yahoo.summary(candidate)
        except SourceError as error:
            if error.status != 404:
                raise
            continue
        # For an unknown dotted symbol Yahoo answers with a stub (a quoteType but
        # no name and no price), not a 404.
        if summary.get("quoteType") and (summary.get("longName") or summary.get("shortName") or summary.get("regularMarketPrice")):
            return candidate, summary
    raise UnknownTicker(f"{ticker} not found")
