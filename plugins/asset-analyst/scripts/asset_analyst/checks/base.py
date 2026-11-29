"""Building blocks shared by every check: the Check record and rating helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .thresholds import DIVIDEND_GROWTH

GOOD = "good"
NEUTRAL = "neutral"
ATTENTION = "attention"
NOT_AVAILABLE = "n/a"
INFO = "info"  # shown in the report but not scored (RSI, yield of an accumulating ETF)
POINTS = {GOOD: 10, NEUTRAL: 5, ATTENTION: 0}

# Categories in report order.
VALUATION = "valuation"
PROFITABILITY = "profitability"
DEBT = "debt"
GROWTH = "growth"
INCOME = "income"
LIQUIDITY = "liquidity"
SIZE = "size"
COSTS = "costs"
PRICE_RISK = "price_risk"
TREND = "trend"
CATEGORIES = (VALUATION, PROFITABILITY, DEBT, GROWTH, INCOME, LIQUIDITY, SIZE, COSTS, PRICE_RISK, TREND)


@dataclass
class Check:
    category: str
    criterion: str
    value: float | int | str | bool | None
    status: str
    rule: str
    source: str
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def higher_is_better(value: float | None, good: float, neutral: float) -> str:
    if value is None:
        return NOT_AVAILABLE
    if value >= good:
        return GOOD
    return NEUTRAL if value >= neutral else ATTENTION


def lower_is_better(value: float | None, good: float, neutral: float) -> str:
    if value is None:
        return NOT_AVAILABLE
    if value <= good:
        return GOOD
    return NEUTRAL if value <= neutral else ATTENTION


def dividend_growth_check(dividends: dict, source: str) -> Check:
    growth = dividends.get("growth_12m")
    good, neutral = DIVIDEND_GROWTH
    return Check(INCOME, "dividend_growth_12m", growth, higher_is_better(growth, good, neutral),
                 f"dividends of the last 12 months vs the 12 before: good >= {percent(good)}, neutral >= {percent(neutral)}",
                 source, "a cut often follows lower earnings or a one-off payment the year before")


def percent(value: float) -> str:
    return f"{value * 100:.1f}%".replace(".0%", "%")


def money(value: float) -> str:
    for size, suffix in ((1e9, " bi"), (1e6, " mi"), (1e3, " mil")):
        if abs(value) >= size:
            return f"{value / size:.1f}{suffix}"
    return f"{value:.0f}"


def scores(checks: list[Check]) -> dict[str, dict]:
    """0-10 score per category: good = 10, neutral = 5, attention = 0.

    There is deliberately no overall score or buy/sell signal: weighing the
    categories depends on each investor's goals.
    """
    result: dict[str, dict] = {}
    for category in CATEGORIES:
        rated = [check for check in checks if check.category == category and check.status in POINTS]
        if not rated:
            continue
        result[category] = {
            "score": round(sum(POINTS[check.status] for check in rated) / len(rated), 1),
            "good": sum(check.status == GOOD for check in rated),
            "neutral": sum(check.status == NEUTRAL for check in rated),
            "attention": sum(check.status == ATTENTION for check in rated),
        }
    return result
