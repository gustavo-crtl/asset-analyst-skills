"""Price and dividend indicators, computed from raw series.

Everything here is a pure function over lists of {"date", "close"} and
{"date", "amount"} dicts sorted by date, so results are reproducible and the
language model never has to do arithmetic.
"""

from __future__ import annotations

import datetime as dt
import math
import statistics
from typing import Any

TRADING_DAYS = 252
CRYPTO_DAYS = 365  # crypto trades every day


def _date(text: str) -> dt.date:
    return dt.date.fromisoformat(text[:10])


def close_on_or_before(prices: list[dict], day: dt.date) -> float | None:
    """Last close on or before `day`; None when the series starts later."""
    best = None
    for point in prices:
        if _date(point["date"]) > day:
            break
        best = point["close"]
    return best


def period_return(prices: list[dict], days: int) -> float | None:
    if not prices:
        return None
    end = _date(prices[-1]["date"])
    start_close = close_on_or_before(prices, end - dt.timedelta(days=days))
    if not start_close:
        return None
    return prices[-1]["close"] / start_close - 1


def year_to_date_return(prices: list[dict]) -> float | None:
    if not prices:
        return None
    end = _date(prices[-1]["date"])
    start_close = close_on_or_before(prices, dt.date(end.year - 1, 12, 31))
    return prices[-1]["close"] / start_close - 1 if start_close else None


def simple_moving_average(closes: list[float], window: int) -> float | None:
    if len(closes) < window:
        return None
    return sum(closes[-window:]) / window


def rsi(closes: list[float], period: int = 14) -> float | None:
    """Wilder's Relative Strength Index of the last close."""
    if len(closes) <= period:
        return None
    changes = [later - earlier for earlier, later in zip(closes, closes[1:])]
    gains = [max(change, 0) for change in changes]
    losses = [max(-change, 0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        average_gain = (average_gain * (period - 1) + gain) / period
        average_loss = (average_loss * (period - 1) + loss) / period
    if average_loss == 0:
        return 100.0
    return 100 - 100 / (1 + average_gain / average_loss)


def last_year(prices: list[dict]) -> list[dict]:
    if not prices:
        return []
    start = _date(prices[-1]["date"]) - dt.timedelta(days=365)
    return [point for point in prices if _date(point["date"]) > start]


def annual_volatility(prices: list[dict], periods_per_year: int = TRADING_DAYS) -> float | None:
    """Standard deviation of daily log returns over the last year, annualized."""
    closes = [point["close"] for point in last_year(prices) if point["close"] > 0]
    if len(closes) < 30:
        return None
    returns = [math.log(later / earlier) for earlier, later in zip(closes, closes[1:])]
    return statistics.stdev(returns) * math.sqrt(periods_per_year)


def max_drawdown(prices: list[dict]) -> float | None:
    """Largest peak-to-trough fall over the series, as a negative fraction."""
    peak = None
    worst = 0.0
    for point in prices:
        close = point["close"]
        peak = close if peak is None else max(peak, close)
        worst = min(worst, close / peak - 1)
    return worst if prices else None


def drawdown_from_high(prices: list[dict]) -> float | None:
    """How far the last close is below the highest close of the last year."""
    window = last_year(prices)
    if not window:
        return None
    return window[-1]["close"] / max(point["close"] for point in window) - 1


def average_traded_value(prices: list[dict], sessions: int = 63) -> float | None:
    """Mean of close x volume over about three months of sessions."""
    recent = [point for point in prices[-sessions:] if point.get("volume")]
    if len(recent) < 10:
        return None
    return sum(point["close"] * point["volume"] for point in recent) / len(recent)


def _total_return_since(prices: list[dict], dividends: list[dict], start_day: dt.date) -> float | None:
    """Price change plus dividends reinvested at the close of each ex-date,
    the idea behind an "adjusted price" (cotação ajustada)."""
    start_close = close_on_or_before(prices, start_day)
    if not start_close:
        return None
    end_day = _date(prices[-1]["date"])
    shares = 1.0
    for event in dividends:
        day = _date(event["date"])
        if start_day < day <= end_day:
            close = close_on_or_before(prices, day)
            if close:
                shares *= 1 + event["amount"] / close
    return prices[-1]["close"] * shares / start_close - 1


def total_returns(prices: list[dict], dividends: list[dict]) -> dict[str, float | None]:
    """Total return over the same periods as the price returns."""
    keys = ("total_return_1m", "total_return_3m", "total_return_6m", "total_return_12m", "total_return_ytd")
    if not prices:
        return dict.fromkeys(keys)
    end = _date(prices[-1]["date"])
    starts = [end - dt.timedelta(days=days) for days in (30, 91, 182, 365)] + [dt.date(end.year - 1, 12, 31)]
    return {key: _total_return_since(prices, dividends, start) for key, start in zip(keys, starts)}


SPARK_BARS = "▁▂▃▄▅▆▇█"


def sparkline(prices: list[dict], width: int = 24) -> str | None:
    """The shape of the last year in one line of text: the last close of each
    of `width` equal slices of the year, scaled from the lowest to the highest."""
    year = last_year(prices)
    if len(year) < width:
        return None
    size = len(year) / width
    closes = [year[min(len(year) - 1, int((index + 1) * size) - 1)]["close"] for index in range(width)]
    low, high = min(closes), max(closes)
    if high == low:
        return SPARK_BARS[3] * width
    top = len(SPARK_BARS) - 1
    return "".join(SPARK_BARS[round((close - low) / (high - low) * top)] for close in closes)


def technical(prices: list[dict], crypto: bool = False) -> dict[str, Any]:
    closes = [point["close"] for point in prices]
    last = closes[-1] if closes else None
    sma50 = simple_moving_average(closes, 50)
    sma200 = simple_moving_average(closes, 200)
    year = last_year(prices)
    return {
        "last_close": last,
        "last_date": prices[-1]["date"] if prices else None,
        "sessions": len(prices),
        "return_1m": period_return(prices, 30),
        "return_3m": period_return(prices, 91),
        "return_6m": period_return(prices, 182),
        "return_12m": period_return(prices, 365),
        "return_ytd": year_to_date_return(prices),
        "sma50": sma50,
        "sma200": sma200,
        "above_sma200": (last > sma200) if (last is not None and sma200) else None,
        "sma50_above_sma200": (sma50 > sma200) if (sma50 and sma200) else None,
        "rsi14": rsi(closes),
        "volatility_annual": annual_volatility(prices, CRYPTO_DAYS if crypto else TRADING_DAYS),
        "max_drawdown_period": max_drawdown(prices),
        "drawdown_from_52w_high": drawdown_from_high(prices),
        "high_52w": max(point["close"] for point in year) if year else None,
        "low_52w": min(point["close"] for point in year) if year else None,
        "avg_daily_traded_value_3m": None if crypto else average_traded_value(prices),
        "sparkline_12m": sparkline(prices),
    }


def dividends(events: list[dict], price: float | None, last_date: str | None) -> dict[str, Any]:
    """Trailing-twelve-month dividends, regularity and growth.

    The dividend yield is computed here, not taken from Yahoo, because Yahoo
    mixes percent and fraction across fields and often reports zero for FIIs.
    """
    if not last_date:
        return {"count_12m": 0}
    end = _date(last_date)
    one_year = end - dt.timedelta(days=365)
    two_years = end - dt.timedelta(days=730)
    trailing = [event for event in events if one_year < _date(event["date"]) <= end]
    previous = [event for event in events if two_years < _date(event["date"]) <= one_year]
    total = sum(event["amount"] for event in trailing)
    previous_total = sum(event["amount"] for event in previous)
    amounts = [event["amount"] for event in trailing]
    months = {event["date"][:7] for event in trailing}
    result: dict[str, Any] = {
        "total_12m": total,
        "count_12m": len(trailing),
        "months_paid_12m": len(months),
        "yield_12m": total / price if price and total else (0.0 if price else None),
        "previous_12m_total": previous_total if previous else None,
        "growth_12m": (total / previous_total - 1) if previous_total else None,
        "last_amount": trailing[-1]["amount"] if trailing else None,
        "last_date": trailing[-1]["date"] if trailing else None,
        "variation_coefficient": (statistics.pstdev(amounts) / statistics.mean(amounts)) if len(amounts) >= 3 else None,
    }
    estimate, basis = monthly_payment_estimate(result)
    result["monthly_payment_estimate"] = estimate
    result["monthly_payment_basis"] = basis
    result["magic_number"] = magic_number(price, estimate) if len(months) >= 10 else None
    return result


REGULAR_VARIATION_MAX = 0.30


def monthly_payment_estimate(summary: dict) -> tuple[float | None, str | None]:
    """Typical monthly income per share.

    The last payment is the best guess only when payments are monthly and
    regular (most FIIs). A bank that pays a small monthly JCP plus large extras
    would look tiny that way, so irregular payers use the 12-month average.
    """
    total = summary.get("total_12m")
    if not total:
        return None, None
    regular = (summary.get("months_paid_12m") or 0) >= 10 and (
        summary.get("variation_coefficient") is not None and summary["variation_coefficient"] <= REGULAR_VARIATION_MAX
    )
    if regular and summary.get("last_amount"):
        return summary["last_amount"], "last monthly payment"
    return total / 12, "12-month average"


def magic_number(price: float | None, monthly_payment: float | None) -> int | None:
    """Shares whose monthly income buys one new share every month."""
    if not price or not monthly_payment or monthly_payment <= 0:
        return None
    return math.ceil(price / monthly_payment)


def shares_for_income(monthly_income: float, last_amount: float) -> int:
    """Shares needed for a target monthly income at the last monthly payment."""
    return math.ceil(monthly_income / last_amount)


# Above this gap between Yahoo's and the B3's 12-month totals the report warns.
B3_CROSS_CHECK_TOLERANCE = 0.05
# Yahoo dates a B3 payment by its ex-date, the trading day after the record
# date (data com); holidays can push it a few days further.
EX_DATE_WINDOW_DAYS = 10


def _share_adjusted(event: dict, share_events: list[dict]) -> float:
    """B3 amount in today's shares: Yahoo divides past payments by later
    bonus shares and splits, so the B3 amounts are divided the same way."""
    amount = event["amount"]
    for share_event in share_events:
        if share_event["record_date"] > event["record_date"]:
            amount /= share_event["multiplier"]
    return amount


def _next_weekday(day: dt.date) -> dt.date:
    day += dt.timedelta(days=1)
    while day.weekday() >= 5:
        day += dt.timedelta(days=1)
    return day


def merge_b3_dividends(yahoo_events: list[dict], b3: dict | None,
                       last_date: str | None) -> tuple[list[dict], list[dict]]:
    """Yahoo's dividend series plus the B3 payments it is missing.

    Yahoo sometimes drops a payment (GARE11 lost December 2025), which lowers
    the 12-month yield and the count of months paid. Each B3 record date is
    matched to a Yahoo payment dated up to EX_DATE_WINDOW_DAYS later; a B3
    payment with no match is added on the estimated ex-date (the next weekday).
    Returns (merged series, payments added). Amortization is not income and
    is never added.
    """
    if not b3 or not last_date:
        return list(yahoo_events), []
    end = _date(last_date)
    share_events = b3.get("share_events") or []
    by_record_date: dict[str, float] = {}
    for event in b3.get("events") or []:
        if event["type"] == "amortization" or _date(event["record_date"]) > end:
            continue
        by_record_date[event["record_date"]] = by_record_date.get(event["record_date"], 0) + _share_adjusted(event, share_events)

    used: set[int] = set()
    added = []
    for record_date, amount in sorted(by_record_date.items()):
        start = _date(record_date)
        match = next((index for index, event in enumerate(yahoo_events) if index not in used
                      and start <= _date(event["date"]) <= start + dt.timedelta(days=EX_DATE_WINDOW_DAYS)), None)
        if match is not None:
            used.add(match)
            continue
        ex_date = _next_weekday(start)
        if ex_date <= end:
            added.append({"date": ex_date.isoformat(), "amount": amount, "record_date": record_date, "source": "B3"})
    merged = sorted(list(yahoo_events) + [{"date": event["date"], "amount": event["amount"]} for event in added],
                    key=lambda event: event["date"])
    return merged, added


def b3_dividends(b3: dict, last_date: str | None, yahoo_total_12m: float | None) -> dict[str, Any]:
    """Payments of the last 12 months by type, payments already announced, and
    a cross-check of Yahoo's 12-month total against the official B3 list.

    B3 amounts are gross and in shares of the time; Yahoo divides past
    payments by later bonus shares and splits, so the B3 amounts are adjusted
    the same way before comparing. Windows use the record date (data com).
    """
    if not last_date:
        return {}
    end = _date(last_date)
    one_year = end - dt.timedelta(days=365)
    share_events = b3.get("share_events") or []

    def adjusted(event: dict) -> float:
        return _share_adjusted(event, share_events)

    events = b3.get("events") or []
    trailing = [event for event in events if one_year < _date(event["record_date"]) <= end
                and event["type"] != "amortization"]
    by_type: dict[str, float] = {}
    for event in trailing:
        by_type[event["type"]] = by_type.get(event["type"], 0) + adjusted(event)
    total = sum(by_type.values())
    announced = [
        {key: event[key] for key in ("record_date", "payment_date", "amount", "type")}
        for event in events
        if event.get("payment_date") and _date(event["payment_date"]) > end
    ]
    result: dict[str, Any] = {
        "total_12m": total,
        "by_type_12m": by_type,
        "jcp_share_12m": by_type.get("jcp", 0) / total if total else None,
        "amortization_12m": sum(event["amount"] for event in events
                                if event["type"] == "amortization" and one_year < _date(event["record_date"]) <= end),
        "announced": announced,
        "announced_total": sum(event["amount"] for event in announced),
        "share_events": share_events,
        "amounts": "gross (before any income tax withheld)",
    }
    if yahoo_total_12m and total:
        gap = yahoo_total_12m / total - 1
        result["yahoo_gap"] = gap
        result["matches_yahoo"] = abs(gap) <= B3_CROSS_CHECK_TOLERANCE
    return result
