"""CoinGecko public API: backup source for crypto, quoted in BRL."""

from __future__ import annotations

import datetime as dt
import urllib.parse
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "CoinGecko"
BASE = "https://api.coingecko.com/api/v3"
PRICE_TTL = 15 * 60
SEARCH_TTL = 7 * 86400


class CoinGeckoClient:
    def __init__(self, fetcher: CachedFetcher):
        self.fetcher = fetcher

    def coin_id(self, symbol: str) -> str | None:
        """Many tokens share a symbol; the best-ranked exact match is the real one."""
        url = f"{BASE}/search?query={urllib.parse.quote(symbol)}"
        coins = self.fetcher.get_json(url, SOURCE, SEARCH_TTL).get("coins") or []
        exact = [coin for coin in coins if (coin.get("symbol") or "").upper() == symbol.upper()]
        if not exact:
            return None
        exact.sort(key=lambda coin: coin.get("market_cap_rank") or 10**9)
        return exact[0]["id"]

    def market(self, coin_id: str, currency: str = "brl") -> dict[str, Any]:
        url = f"{BASE}/coins/markets?vs_currency={currency}&ids={urllib.parse.quote(coin_id)}"
        rows = self.fetcher.get_json(url, SOURCE, PRICE_TTL)
        if not rows:
            raise SourceError(SOURCE, f"coin not found: {coin_id}", 404)
        row = rows[0]
        return {
            "id": row["id"],
            "symbol": (row.get("symbol") or "").upper(),
            "name": row.get("name"),
            "currency": currency.upper(),
            "price": row.get("current_price"),
            "market_cap": row.get("market_cap"),
            "market_cap_rank": row.get("market_cap_rank"),
            "volume_24h": row.get("total_volume"),
            "ath": row.get("ath"),
            "ath_date": (row.get("ath_date") or "")[:10] or None,
            "circulating_supply": row.get("circulating_supply"),
            "max_supply": row.get("max_supply"),
            "source": SOURCE,
            "as_of": (row.get("last_updated") or "")[:10] or dt.date.today().isoformat(),
        }

    def history(self, coin_id: str, days: int = 365, currency: str = "brl") -> list[dict[str, Any]]:
        url = f"{BASE}/coins/{urllib.parse.quote(coin_id)}/market_chart?vs_currency={currency}&days={days}"
        payload = self.fetcher.get_json(url, SOURCE, PRICE_TTL)
        by_day: dict[str, float] = {}
        for timestamp_ms, price in payload.get("prices") or []:
            day = dt.datetime.fromtimestamp(timestamp_ms / 1000, dt.timezone.utc).date().isoformat()
            by_day[day] = price  # keep the last price of each day
        return [{"date": day, "close": price} for day, price in sorted(by_day.items())]
