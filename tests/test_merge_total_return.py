"""v0.3.1: B3 payments missing from Yahoo, total return and the text sparkline."""

import datetime as dt

import pytest

from asset_analyst import indicators
from asset_analyst.analysis import analyze
from conftest import make_sources


def b3_event(record_date, amount, kind="income"):
    return {"record_date": record_date, "payment_date": None, "amount": amount, "type": kind, "label": ""}


def daily_series(closes, start=dt.date(2025, 1, 1)):
    return [{"date": (start + dt.timedelta(days=index)).isoformat(), "close": close} for index, close in enumerate(closes)]


# ---- merge_b3_dividends ---------------------------------------------------------

def test_payment_missing_from_yahoo_is_added_on_the_next_weekday():
    yahoo = [{"date": "2026-01-02", "amount": 0.1}]
    b3 = {"events": [b3_event("2025-11-28", 0.1), b3_event("2025-12-30", 0.1)]}  # 28/11 is a Friday
    merged, added = indicators.merge_b3_dividends(yahoo, b3, "2026-02-01")
    assert added == [{"date": "2025-12-01", "amount": 0.1, "record_date": "2025-11-28", "source": "B3"}]
    assert [event["date"] for event in merged] == ["2025-12-01", "2026-01-02"]


def test_matched_payments_keep_yahoo_and_add_nothing():
    yahoo = [{"date": "2026-03-11", "amount": 0.5}]
    merged, added = indicators.merge_b3_dividends(yahoo, {"events": [b3_event("2026-03-10", 0.5, "dividend")]}, "2026-04-01")
    assert added == [] and merged == yahoo


def test_amortization_and_future_record_dates_are_never_added():
    b3 = {"events": [b3_event("2026-03-10", 1.0, "amortization"), b3_event("2026-05-10", 0.2)]}
    assert indicators.merge_b3_dividends([], b3, "2026-04-01") == ([], [])


def test_added_amount_is_adjusted_by_a_later_bonus():
    b3 = {"events": [b3_event("2026-01-10", 1.1, "dividend")],
          "share_events": [{"record_date": "2026-02-01", "label": "BONIFICACAO", "multiplier": 1.1}]}
    _, added = indicators.merge_b3_dividends([], b3, "2026-03-01")
    assert added[0]["amount"] == pytest.approx(1.0)


def test_one_yahoo_payment_matches_only_one_record_date():
    # Dividend and JCP with record dates two days apart, Yahoo has only one of them.
    b3 = {"events": [b3_event("2026-03-10", 0.5, "dividend"), b3_event("2026-03-12", 0.2, "jcp")]}
    _, added = indicators.merge_b3_dividends([{"date": "2026-03-11", "amount": 0.5}], b3, "2026-04-01")
    assert [event["record_date"] for event in added] == ["2026-03-12"]


def test_without_b3_the_series_is_yahoo_only():
    yahoo = [{"date": "2026-01-02", "amount": 0.1}]
    assert indicators.merge_b3_dividends(yahoo, None, "2026-02-01") == (yahoo, [])


# ---- GARE11, recorded on 2026-11-30 ---------------------------------------------

@pytest.fixture(scope="module")
def gare11():
    sources = make_sources()
    market = sources.yahoo.chart("GARE11.SA")
    bundle = {
        "ticker": "GARE11",
        "classification": {"ticker": "GARE11", "asset_type": "fii", "yahoo_symbol": "GARE11.SA"},
        "market": market,
        "b3_dividends": sources.b3.fii_dividends("GARE11"),
        "cdi": {"value": 13.65, "source": "Banco Central (SGS)", "date": "2026-11-27"},
        "warnings": [],
    }
    return analyze(bundle)


def test_gare11_december_payment_comes_from_the_b3(gare11):
    dividends = gare11["dividends"]
    assert [event["record_date"] for event in dividends["added_from_b3"]] == ["2025-11-28"]
    assert dividends["months_paid_12m"] == 12
    assert dividends["yield_12m"] == pytest.approx(12 * 0.083 / gare11["price"])
    assert any("Yahoo is missing 1 payment" in warning for warning in gare11["warnings"])


def test_gare11_income_checks_use_the_full_series(gare11):
    checks = {check["criterion"]: check for check in gare11["checks"]}
    assert checks["months_paid_12m"]["status"] == "good"
    assert checks["dividend_yield_12m"]["status"] == "good"  # 12.1% >= 0.85 x 13.65% CDI


def test_gare11_total_return_offsets_the_price_fall(gare11):
    technical = gare11["technical"]
    assert technical["return_12m"] < -0.10
    assert technical["total_return_12m"] == pytest.approx(0.0, abs=0.01)


# ---- total return and sparkline -------------------------------------------------

def test_total_return_reinvests_each_dividend_at_the_ex_date_close():
    prices = daily_series([100.0] * 400)
    dividends = [{"date": "2025-12-01", "amount": 1.0}, {"date": "2026-01-01", "amount": 1.0}]
    returns = indicators.total_returns(prices, dividends)
    assert returns["total_return_12m"] == pytest.approx(1.01 * 1.01 - 1)
    assert returns["total_return_1m"] == pytest.approx(0.0)  # no payment in the last 30 days


def test_total_return_without_dividends_equals_the_price_return():
    prices = daily_series([100 + index for index in range(400)])
    assert indicators.total_returns(prices, [])["total_return_12m"] == pytest.approx(indicators.period_return(prices, 365))


def test_total_returns_of_an_empty_series_are_none():
    assert set(indicators.total_returns([], []).values()) == {None}


def test_sparkline_follows_the_shape_of_the_year():
    line = indicators.sparkline(daily_series([float(index) for index in range(400)]))
    assert len(line) == 24 and line[0] == "▁" and line[-1] == "█"
    assert list(line) == sorted(line)


def test_sparkline_of_a_flat_or_short_series():
    assert indicators.sparkline(daily_series([5.0] * 400)) == "▄" * 24
    assert indicators.sparkline(daily_series([1.0, 2.0])) is None


def test_crypto_has_no_total_return(sources):
    from asset_analyst import service

    assert "total_return_12m" not in service.analyze("BTC", sources)["technical"]
