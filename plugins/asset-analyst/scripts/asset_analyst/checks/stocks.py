"""Checks for companies: B3 stocks, stocks abroad and the origin of a BDR."""

from __future__ import annotations

from . import thresholds as limits
from .base import (
    ATTENTION, DEBT, GOOD, GROWTH, INCOME, NEUTRAL, NOT_AVAILABLE, PROFITABILITY, VALUATION,
    Check, dividend_growth_check, higher_is_better, lower_is_better, percent,
)

# Banks and insurers have no EBITDA and live on leverage, so debt checks do not apply.
FINANCIAL_SECTORS = frozenset({"Financial Services", "Financial"})


def _pe_check(fundamentals: dict, market: dict, source: str) -> Check:
    pe = fundamentals.get("trailingPE")
    good, neutral = market["pe_max"]
    rule = f"P/L: good <= {good}, neutral <= {neutral}"
    if pe is None and (fundamentals.get("trailingEps") or 0) < 0:
        return Check(VALUATION, "price_earnings", None, ATTENTION, rule, source, "the company had a loss in the last 12 months")
    if pe is not None and pe <= 0:
        return Check(VALUATION, "price_earnings", pe, ATTENTION, rule, source, "negative earnings")
    return Check(VALUATION, "price_earnings", pe, lower_is_better(pe, good, neutral), rule, source,
                 "compare with companies of the same sector")


def _pb_check(pb: float | None, source: str, book_value: float | None = None) -> Check:
    good, neutral = limits.STOCK["pb_max"]
    rule = f"P/VP: good <= {good}, neutral <= {neutral}"
    if pb is None and book_value is not None and book_value < 0:
        return Check(VALUATION, "price_to_book", None, NOT_AVAILABLE, rule, source,
                     "negative book value (liabilities above assets): P/VP does not apply")
    if pb is not None and pb > limits.STOCK["pb_implausible"]:
        return Check(VALUATION, "price_to_book", pb, NOT_AVAILABLE, rule, source,
                     "implausible value: the source likely mixed the currencies of price and book value")
    return Check(VALUATION, "price_to_book", pb, lower_is_better(pb, good, neutral) if pb and pb > 0 else NOT_AVAILABLE,
                 rule, source)


def _net_debt_to_ebitda(fundamentals: dict) -> float | None:
    debt, cash, ebitda = fundamentals.get("totalDebt"), fundamentals.get("totalCash"), fundamentals.get("ebitda")
    if debt is None or ebitda is None:
        return None
    net_debt = debt - (cash or 0)
    if ebitda <= 0:
        return None
    return net_debt / ebitda


def _payout_check(payout: float | None, source: str) -> Check:
    low, high = limits.STOCK["payout_range"]
    rule = f"payout: good between {percent(low)} and {percent(high)}, attention above 100%"
    if payout is None:
        status = NOT_AVAILABLE
    elif payout > 1:
        status = ATTENTION
    elif low <= payout <= high:
        status = GOOD
    else:
        status = NEUTRAL
    note = "paying more than it earns is not sustainable for long" if payout and payout > 1 else ""
    return Check(INCOME, "payout_ratio", payout, status, rule, source, note)


def stock_checks(fundamentals: dict, dividends: dict, region: str, fundamentals_source: str, price_source: str) -> list[Check]:
    """`region` is "br", "us" or "intl"; it picks the valuation and yield ranges."""
    market = limits.STOCK[region]
    source = fundamentals_source
    checks = [_pe_check(fundamentals, market, source)]

    checks.append(_pb_check(fundamentals.get("priceToBook"), source, fundamentals.get("bookValue")))

    for criterion, field, key in (("return_on_equity", "returnOnEquity", "roe"), ("net_margin", "profitMargins", "net_margin")):
        value = fundamentals.get(field)
        good, neutral = limits.STOCK[key]
        rule = f"{criterion.replace('_', ' ')}: good >= {percent(good)}, neutral >= {percent(neutral)}"
        if value == 0:
            # Yahoo writes exactly 0 when it has no figure (seen on recent IPOs);
            # a real margin or ROE is never exactly zero.
            checks.append(Check(PROFITABILITY, criterion, None, NOT_AVAILABLE, rule, source,
                                "the source reports exactly 0, treated as missing"))
            continue
        checks.append(Check(PROFITABILITY, criterion, value, higher_is_better(value, good, neutral), rule, source))

    if fundamentals.get("sector") in FINANCIAL_SECTORS:
        checks.append(Check(DEBT, "net_debt_to_ebitda", None, NOT_AVAILABLE, "does not apply to financial companies", source))
    else:
        ratio = _net_debt_to_ebitda(fundamentals)
        good, neutral = limits.STOCK["net_debt_to_ebitda_max"]
        status = lower_is_better(ratio, good, neutral)
        note = "net cash: more cash than debt" if ratio is not None and ratio < 0 else ""
        checks.append(Check(DEBT, "net_debt_to_ebitda", ratio, status,
                            f"net debt / EBITDA: good <= {good}x, neutral <= {neutral}x", source, note))

    for criterion, field in (("revenue_growth", "revenueGrowth"), ("earnings_growth", "earningsGrowth")):
        value = fundamentals.get(field)
        good, neutral = limits.STOCK["growth"]
        checks.append(Check(GROWTH, criterion, value, higher_is_better(value, good, neutral),
                            f"{criterion.replace('_', ' ')} (last quarter, year over year): good >= {percent(good)}, neutral >= 0%",
                            source))

    dividend_yield = dividends.get("yield_12m")
    good, neutral = market["dividend_yield"]
    status = higher_is_better(dividend_yield, good, neutral)
    if status == ATTENTION:
        status = NEUTRAL  # a low yield is a choice (growth companies reinvest), not a flaw
    checks.append(Check(INCOME, "dividend_yield_12m", dividend_yield, status,
                        f"dividends paid in 12 months / price: good >= {percent(good)}, neutral >= {percent(neutral)}",
                        price_source, "computed from the dividend history"))
    checks.append(dividend_growth_check(dividends, price_source))
    checks.append(_payout_check(fundamentals.get("payoutRatio"), source))
    return checks
