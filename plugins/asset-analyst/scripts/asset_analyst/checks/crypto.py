"""Checks for crypto assets. There are no fundamentals, only market data."""

from __future__ import annotations

from . import thresholds as limits
from .base import NOT_AVAILABLE, PRICE_RISK, SIZE, Check, higher_is_better, lower_is_better, percent


def crypto_checks(market: dict | None) -> list[Check]:
    if not market:
        return [Check(SIZE, "market_cap_rank", None, NOT_AVAILABLE, "CoinGecko data unavailable", "CoinGecko")]
    source = market.get("source", "CoinGecko")
    rank = market.get("market_cap_rank")
    good, neutral = limits.CRYPTO["market_cap_rank_max"]
    checks = [Check(SIZE, "market_cap_rank", rank, lower_is_better(rank, good, neutral),
                    f"market cap rank: good <= {good}, neutral <= {neutral}", source,
                    "small coins are easier to manipulate and can disappear")]

    price, ath = market.get("price"), market.get("ath")
    from_ath = price / ath - 1 if price and ath else None
    good, neutral = limits.RISK["drawdown_from_high_min"]["crypto"]
    checks.append(Check(PRICE_RISK, "drawdown_from_all_time_high", from_ath, higher_is_better(from_ath, good, neutral),
                        f"distance from the all-time high ({market.get('ath_date')}): good >= {percent(good)}, neutral >= {percent(neutral)}",
                        source))
    return checks
