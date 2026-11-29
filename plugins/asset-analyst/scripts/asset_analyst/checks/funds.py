"""Checks for ETFs listed on B3 or abroad."""

from __future__ import annotations

from . import thresholds as limits
from .base import COSTS, INCOME, INFO, NOT_AVAILABLE, SIZE, Check, higher_is_better, lower_is_better, money, percent


def etf_checks(fundamentals: dict, dividends: dict, source: str, price_source: str) -> list[Check]:
    expense = fundamentals.get("expenseRatio")
    good, neutral = limits.ETF["expense_ratio_max"]
    checks = [Check(COSTS, "expense_ratio", expense, lower_is_better(expense, good, neutral),
                    f"yearly fee: good <= {percent(good)}, neutral <= {percent(neutral)}", source,
                    "" if expense is not None else "not published by the data source; look it up on the manager's site")]

    assets = fundamentals.get("totalAssets")
    good, neutral = limits.ETF["total_assets"]
    checks.append(Check(SIZE, "total_assets", assets, higher_is_better(assets, good, neutral),
                        f"assets under management: good >= {money(good)}, neutral >= {money(neutral)}", source))

    dividend_yield = dividends.get("yield_12m")
    checks.append(Check(INCOME, "dividend_yield_12m", dividend_yield,
                        INFO if dividend_yield is not None else NOT_AVAILABLE,
                        "informative: many ETFs reinvest instead of paying", price_source))
    return checks
