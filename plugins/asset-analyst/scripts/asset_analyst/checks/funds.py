"""Checks for ETFs listed on B3 or abroad."""

from __future__ import annotations

from typing import Any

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


# Yahoo fund category -> Treasury tenor of a similar maturity. First match wins.
# "Long Government" mixes 7-10 year funds (IEF) with 20+ year ones (TLT), so the
# match is approximate and the whole curve goes along with it.
TENOR_BY_CATEGORY = (
    (("ultrashort", "money market", "bank loan"), "3m"),
    (("short",), "2y"),
    (("long",), "20y"),
)
DEFAULT_TENOR = "5y"


def treasury_reference(category: str | None, dividends: dict, curve: dict) -> dict[str, Any]:
    """The fund's 12-month yield next to the Treasury yield of a similar maturity."""
    name = (category or "").lower()
    tenor = next((tenor for words, tenor in TENOR_BY_CATEGORY if any(word in name for word in words)), DEFAULT_TENOR)
    fund_yield, reference = dividends.get("yield_12m"), curve["yields"].get(tenor)
    notes = ["the tenor is approximate, taken from the fund category: check the fund's duration",
             "the fund yield looks back 12 months, the Treasury yield is today's"]
    if "muni" in name:
        notes.append("municipal bond income is usually exempt from US federal tax, Treasury income is not")
    if "inflation" in name:
        notes.append("this is the nominal curve; inflation-protected funds pay a real yield plus an inflation adjustment")
    return {
        "tenor": tenor, "yield": reference,
        "fund_yield_minus_treasury": fund_yield - reference if fund_yield is not None and reference is not None else None,
        "curve": curve["yields"], "date": curve["date"], "source": curve["source"], "note": "; ".join(notes),
    }


def treasury_check(reference: dict) -> Check:
    gap = reference["fund_yield_minus_treasury"]
    return Check(INCOME, "yield_minus_treasury", gap, INFO if gap is not None else NOT_AVAILABLE,
                 f"informative: 12-month fund yield minus the {reference['tenor']} US Treasury yield",
                 reference["source"], reference["note"])
