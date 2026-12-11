import json
import re

from conftest import FIXTURES, FakeHttp, make_sources

import aa
from asset_analyst import chart, indicators

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=2y&interval=1d&events=div"


def five_year_http(*symbols: str) -> FakeHttp:
    """Serve the 5-year chart request from the recorded 2-year answer."""
    index = json.loads((FIXTURES / "index.json").read_text())
    overrides = {
        f"chart/{symbol}?range=5y": (FIXTURES / index[CHART_URL.format(symbol=symbol)]).read_bytes()
        for symbol in symbols
    }
    return FakeHttp(overrides)


def days(*closes):
    return [{"date": f"2026-01-{day:02d}", "close": close, "volume": 1} for day, close in enumerate(closes, start=1)]


def test_adjusted_closes_end_at_the_last_price_and_match_total_return():
    prices = days(10.0, 10.0, 9.0, 9.0, 9.5)
    dividends = [{"date": "2026-01-03", "amount": 1.0}]
    adjusted = chart.adjusted_closes(prices, dividends)
    assert adjusted[-1] == prices[-1]["close"]
    start = indicators._date(prices[0]["date"])
    assert adjusted[-1] / adjusted[0] - 1 == indicators._total_return_since(prices, dividends, start)


def test_dividend_on_a_day_without_trading_counts_from_the_next_session():
    prices = [{"date": "2026-01-02", "close": 10.0}, {"date": "2026-01-05", "close": 9.0}]
    adjusted = chart.adjusted_closes(prices, [{"date": "2026-01-03", "amount": 1.0}])
    assert adjusted[1] == 9.0
    assert adjusted[0] < 10.0  # the earlier close is scaled down by the payout


def test_dividend_before_the_first_session_is_ignored():
    prices = days(10.0, 11.0)
    adjusted = chart.adjusted_closes(prices, [{"date": "2025-12-15", "amount": 5.0}])
    assert adjusted == [10.0, 11.0]


def test_period_longer_than_the_history_has_no_return():
    returns = chart.period_returns(days(10.0, 11.0, 12.0), None)
    assert returns["1y"] == {"price": None, "with_dividends": None}


def test_five_year_period_accepts_a_history_that_starts_a_day_late():
    prices = [{"date": "2021-12-10", "close": 10.0}, {"date": "2026-12-09", "close": 20.0}]
    returns = chart.period_returns(prices, [5.0, 20.0])
    assert returns["5y"]["price"] == 1.0
    assert returns["5y"]["with_dividends"] == 3.0


def test_cli_writes_a_self_contained_page(tmp_path):
    out = tmp_path / "mxrf.html"
    code, receipt = aa.run(["chart", "MXRF11", "--out", str(out)], make_sources(five_year_http("MXRF11.SA")))
    assert code == 0
    assert receipt["saved_to"] == str(out.resolve())
    asset = receipt["asset"]
    assert asset["asset_type"] == "fii" and asset["dividends_in_chart"] > 0
    assert asset["returns"]["1y"]["with_dividends"] > asset["returns"]["1y"]["price"]
    page = out.read_text(encoding="utf-8")
    # Nothing is loaded from the network: no src or href attributes, no URLs
    # besides the SVG namespace.
    assert not re.search(r"\b(src|href)=", page)
    assert set(re.findall(r"https?://[^\s\"']+", page)) == {"http://www.w3.org/2000/svg"}
    assert "Com dividendos" in page


def test_cli_compares_two_assets_in_english(tmp_path):
    out = tmp_path / "vs.html"
    sources = make_sources(five_year_http("MXRF11.SA", "HGLG11.SA"))
    code, receipt = aa.run(["chart", "MXRF11", "--vs", "HGLG11", "--lang", "en", "--out", str(out)], sources)
    assert code == 0
    assert receipt["vs"]["ticker"] == "HGLG11"
    page = out.read_text(encoding="utf-8")
    assert "With dividends" in page and '<html lang="en">' in page


def test_crypto_chart_has_no_dividend_line(tmp_path):
    code, receipt = aa.run(["chart", "BTC", "--out", str(tmp_path / "btc.html")], make_sources(five_year_http("BTC-USD")))
    assert code == 0
    assert receipt["asset"]["returns"]["1y"]["with_dividends"] is None
    assert '"adj":null' in (tmp_path / "btc.html").read_text(encoding="utf-8")


def test_names_cannot_close_the_data_script():
    series = {"ticker": "X", "name": "</script><script>alert(1)</script>", "currency": "BRL",
              "prices": days(1.0, 2.0), "adjusted": None, "dividends": [], "sources": []}
    page = chart.render_html(series, None)
    assert page.count("</script>") == 2  # only the page's own two script tags


def test_unknown_ticker_returns_exit_code_2(tmp_path):
    code, payload = aa.run(["chart", "ZZZZ9", "--out", str(tmp_path / "x.html")], make_sources())
    assert code == 2
    assert payload["error"] == "unknown_ticker"
