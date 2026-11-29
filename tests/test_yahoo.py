import json

import pytest
from conftest import FakeHttp, make_sources

from asset_analyst.net import SourceError
from asset_analyst.sources.yahoo import flatten_summary, parse_chart


def test_chart_has_a_year_of_prices_and_sorted_dividends(sources):
    chart = sources.yahoo.chart("PETR4.SA")
    assert chart["currency"] == "BRL"
    assert len(chart["prices"]) > 200
    dates = [event["date"] for event in chart["dividends"]]
    assert dates == sorted(dates) and dates
    assert chart["source"] == "Yahoo Finance"


def test_chart_skips_days_without_close():
    payload = {"chart": {"result": [{
        "meta": {"symbol": "X", "currency": "BRL", "gmtoffset": -10800},
        "timestamp": [1764590400, 1764676800],
        "indicators": {"quote": [{"close": [None, 10.5], "volume": [None, 100]}]},
    }]}}
    chart = parse_chart(payload)
    assert chart["prices"] == [{"date": "2025-12-02", "close": 10.5, "volume": 100}]


def test_chart_error_payload_raises():
    with pytest.raises(SourceError, match="No data found"):
        parse_chart({"chart": {"result": None, "error": {"description": "No data found"}}})


def test_summary_is_flat_with_raw_numbers(sources):
    summary = sources.yahoo.summary("PETR4.SA")
    assert isinstance(summary["trailingPE"], float)
    assert summary["currency"] == "BRL"
    assert summary["sector"] == "Energy"


def test_etf_expense_ratio_comes_from_fund_profile(sources):
    assert sources.yahoo.summary("SCHD")["expenseRatio"] == pytest.approx(0.0006, abs=1e-4)


def test_flatten_ignores_nested_and_empty_values():
    flat = flatten_summary({"summaryDetail": {"trailingPE": {"raw": 9.5, "fmt": "9.50"}, "x": {}, "y": []}})
    assert flat == {"trailingPE": 9.5}


def test_expired_crumb_is_refreshed_once():
    class ExpiringCrumbHttp(FakeHttp):
        failed = False

        def get(self, url, source, headers=None):
            if "quoteSummary" in url and not self.failed:
                self.failed = True
                raise SourceError(source, "HTTP 401", 401)
            return super().get(url, source, headers)

    http = ExpiringCrumbHttp()
    assert make_sources(http).yahoo.summary("PETR4.SA")["trailingPE"]
    assert sum("getcrumb" in url for url in http.calls) == 2


def test_unknown_symbol_is_404(sources):
    with pytest.raises(SourceError) as error:
        sources.yahoo.summary("XXXX3.SA")
    assert error.value.status == 404


def test_bdr_maps_to_us_listing(sources):
    assert sources.yahoo.find_us_listing("Apple Inc.") == "AAPL"


def test_us_listing_ignores_futures_and_foreign_exchanges():
    answer = {"quotes": [
        {"symbol": "SAAPL=F", "exchange": "CME", "quoteType": "FUTURE"},
        {"symbol": "AAPL.TO", "exchange": "TOR", "quoteType": "EQUITY"},
    ]}
    sources = make_sources(FakeHttp({"/v1/finance/search": json.dumps(answer).encode()}))
    assert sources.yahoo.find_us_listing("Apple Inc.") is None
