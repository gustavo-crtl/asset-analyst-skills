"""Checks on price behaviour, shared by every asset type."""

from __future__ import annotations

from . import thresholds as limits
from .base import (
    ATTENTION, GOOD, INFO, LIQUIDITY, NOT_AVAILABLE, PRICE_RISK, TREND,
    Check, higher_is_better, lower_is_better, money, percent,
)


def price_checks(technical: dict, profile: str, source: str) -> list[Check]:
    """`profile` picks the volatility range: default, fii, etf or crypto."""
    checks = []
    sessions = technical.get("sessions")
    # A recent listing (IPO) has a "52-week high" of a few days: rating it would
    # give a top risk score to an asset nobody has seen fall yet.
    short = sessions is not None and sessions < limits.RISK["min_sessions"]
    short_note = f"recent listing: only {sessions} sessions of history, at least {limits.RISK['min_sessions']} needed"

    good, neutral = limits.RISK["volatility_max"].get(profile, limits.RISK["volatility_max"]["default"])
    volatility = technical.get("volatility_annual")
    checks.append(Check(
        PRICE_RISK, "volatility_12m", volatility, NOT_AVAILABLE if short else lower_is_better(volatility, good, neutral),
        f"annualized volatility: good <= {percent(good)}, neutral <= {percent(neutral)}", source,
        short_note if short else "",
    ))

    good, neutral = limits.RISK["drawdown_from_high_min"].get(profile, limits.RISK["drawdown_from_high_min"]["default"])
    drawdown = technical.get("drawdown_from_52w_high")
    checks.append(Check(
        PRICE_RISK, "drawdown_from_52w_high", drawdown, NOT_AVAILABLE if short else higher_is_better(drawdown, good, neutral),
        f"distance from the 52-week high: good >= {percent(good)}, neutral >= {percent(neutral)}", source,
        short_note if short else "a large fall can be an opportunity or a sign of a real problem; check the news",
    ))

    above = technical.get("above_sma200")
    checks.append(Check(
        TREND, "price_above_sma200", above,
        NOT_AVAILABLE if above is None else (GOOD if above else ATTENTION),
        "last close above the 200-day moving average = long-term uptrend", source,
    ))

    # RSI describes the last few weeks only; it informs the text but is not scored.
    rsi = technical.get("rsi14")
    if rsi is None:
        note = ""
    elif rsi >= limits.RISK["rsi_overbought"]:
        note = "overbought: price rose fast in the last weeks"
    elif rsi <= limits.RISK["rsi_oversold"]:
        note = "oversold: price fell fast in the last weeks"
    else:
        note = "no short-term excess"
    checks.append(Check(TREND, "rsi14", rsi, INFO if rsi is not None else NOT_AVAILABLE,
                        "RSI 14: >= 70 overbought, <= 30 oversold (informative)", source, note))
    return checks


def liquidity_check(technical: dict, good: float, neutral: float, currency: str, source: str,
                    conversion: float | None = 1.0, conversion_note: str = "") -> Check:
    """`conversion` turns the traded value into `currency` (local currency to USD
    for exchanges outside the US); None means no exchange rate was found."""
    raw = technical.get("avg_daily_traded_value_3m")
    value = raw * conversion if raw is not None and conversion is not None else None
    note = "low liquidity makes it hard to sell without lowering the price"
    if conversion is None and raw is not None:
        note = "no exchange rate to compare the traded value"
    elif conversion_note:
        note = f"{conversion_note}; {note}"
    return Check(
        LIQUIDITY, "avg_daily_traded_value_3m", value, higher_is_better(value, good, neutral),
        f"average traded value per day (3 months): good >= {currency} {money(good)}, neutral >= {currency} {money(neutral)}",
        source, note,
    )
