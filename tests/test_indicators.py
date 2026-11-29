import datetime as dt
import math

import pytest

from asset_analyst import indicators


def daily_series(closes, start=dt.date(2025, 1, 1), volume=1000):
    return [
        {"date": (start + dt.timedelta(days=index)).isoformat(), "close": close, "volume": volume}
        for index, close in enumerate(closes)
    ]


def test_period_return_uses_close_on_or_before_the_start_date():
    prices = daily_series([100 + index for index in range(400)])
    # last close 499; 365 days before is index 34 -> 134
    assert indicators.period_return(prices, 365) == pytest.approx(499 / 134 - 1)


def test_period_return_is_none_when_history_is_too_short():
    assert indicators.period_return(daily_series([10, 11, 12]), 365) is None


def test_year_to_date_return():
    prices = daily_series([100.0] * 365 + [110.0])  # 2025-12-31 = 100, 2026-01-01 = 110
    assert indicators.year_to_date_return(prices) == pytest.approx(0.10)


def test_moving_average_needs_a_full_window():
    assert indicators.simple_moving_average([1, 2, 3], 3) == 2
    assert indicators.simple_moving_average([1, 2], 3) is None


def test_rsi_extremes():
    assert indicators.rsi(list(range(1, 40))) == 100.0
    assert indicators.rsi(list(range(40, 1, -1))) == pytest.approx(0.0)
    assert indicators.rsi([1, 2, 3]) is None


def test_rsi_of_alternating_moves_is_balanced():
    closes = [10 + (index % 2) for index in range(60)]
    assert indicators.rsi(closes) == pytest.approx(50, abs=5)


def test_volatility_of_a_flat_series_is_zero_and_needs_data():
    assert indicators.annual_volatility(daily_series([10.0] * 100)) == 0
    assert indicators.annual_volatility(daily_series([10.0] * 5)) is None


def test_volatility_is_annualized_with_the_square_root_of_time():
    closes = [100 * math.exp(0.01 * (1 if index % 2 else -1)) for index in range(300)]
    daily = indicators.annual_volatility(daily_series(closes), periods_per_year=1)
    yearly = indicators.annual_volatility(daily_series(closes), periods_per_year=252)
    assert yearly == pytest.approx(daily * math.sqrt(252))


def test_max_drawdown_and_distance_from_high():
    prices = daily_series([100, 120, 60, 90])
    assert indicators.max_drawdown(prices) == pytest.approx(-0.5)
    assert indicators.drawdown_from_high(prices) == pytest.approx(90 / 120 - 1)


def test_average_traded_value():
    prices = daily_series([10.0] * 70, volume=500)
    assert indicators.average_traded_value(prices) == 5000
    assert indicators.average_traded_value(daily_series([10.0] * 5)) is None


def monthly_dividends(amounts, start=dt.date(2024, 12, 15)):
    events = []
    year, month = start.year, start.month
    for amount in amounts:
        events.append({"date": dt.date(year, month, 15).isoformat(), "amount": amount})
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return events


def test_dividends_trailing_yield_growth_and_magic_number():
    events = monthly_dividends([0.08] * 12 + [0.10] * 12)  # Dec/2024 .. Nov/2026
    result = indicators.dividends(events, price=10.0, last_date="2026-11-27")
    assert result["count_12m"] == 12
    assert result["months_paid_12m"] == 12
    assert result["yield_12m"] == pytest.approx(1.2 / 10)
    assert result["growth_12m"] == pytest.approx(0.25)
    assert result["magic_number"] == 100  # 10 / 0.10
    assert result["variation_coefficient"] == pytest.approx(0)


def test_dividends_without_payments():
    result = indicators.dividends([], price=50.0, last_date="2026-11-27")
    assert result["yield_12m"] == 0.0
    assert result["growth_12m"] is None
    assert result["magic_number"] is None


def test_magic_number_is_only_for_monthly_payers():
    events = [{"date": "2026-06-01", "amount": 1.0}, {"date": "2026-11-01", "amount": 1.0}]
    assert indicators.dividends(events, 20.0, "2026-11-27")["magic_number"] is None


def test_shares_for_income_rounds_up():
    assert indicators.shares_for_income(1000, 0.09) == 11112
