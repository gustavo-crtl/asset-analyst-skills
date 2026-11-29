"""Stocks outside the B3: recent IPOs, other exchanges, ADRs and share classes."""

import json

import pytest

from asset_analyst import classify as kinds
from asset_analyst import service
from asset_analyst.checks import base
from asset_analyst.checks.price import liquidity_check, price_checks
from asset_analyst.checks.stocks import stock_checks
from asset_analyst.classify import UnknownTicker, classify
from asset_analyst.net import SourceError
from asset_analyst.portfolio import build_report, parse_csv
from conftest import FakeHttp, make_sources


def by_name(checks):
    return {check["criterion"] if isinstance(check, dict) else check.criterion: check for check in checks}


# ---- recent listing (ANT started trading on 2026-11-19) -------------------------

@pytest.fixture(scope="module")
def ant():
    return service.analyze("ANT", make_sources())


def test_recent_listing_is_flagged(ant):
    assert ant["listing"]["recent"] is True
    assert ant["listing"]["sessions"] < 60
    assert any("recent listing" in warning for warning in ant["warnings"])
    assert any("lock-up" in topic for topic in ant["context_to_search"])


def test_recent_listing_price_checks_are_not_rated(ant):
    checks = by_name(ant["checks"])
    for criterion in ("drawdown_from_52w_high", "volatility_12m"):
        assert checks[criterion]["status"] == base.NOT_AVAILABLE
        assert "recent listing" in checks[criterion]["note"]
    assert "price_risk" not in ant["scores"]  # no score from 6 days of data


def test_recent_listing_growth_gets_a_note(ant):
    growth = by_name(ant["checks"])["revenue_growth"]
    assert "IPO" in growth["note"]


def test_loss_still_flags_price_earnings(ant):
    assert by_name(ant["checks"])["price_earnings"]["status"] == base.ATTENTION


def test_long_history_is_not_recent(sources):
    result = service.analyze("AAPL", sources)
    assert result["listing"]["recent"] is False
    assert not any("recent listing" in warning for warning in result["warnings"])


def test_short_history_unit():
    checks = by_name(price_checks({"sessions": 59, "drawdown_from_52w_high": -0.01, "volatility_annual": 0.1}, "default", "Y"))
    assert checks["drawdown_from_52w_high"].status == base.NOT_AVAILABLE
    checks = by_name(price_checks({"sessions": 60, "drawdown_from_52w_high": -0.01, "volatility_annual": 0.1}, "default", "Y"))
    assert checks["drawdown_from_52w_high"].status == base.GOOD


# ---- values Yahoo fills with placeholders --------------------------------------

def test_exact_zero_margin_is_missing():
    checks = by_name(stock_checks({"profitMargins": 0.0, "returnOnEquity": 0.0}, {}, "us", "Y", "Y"))
    for criterion in ("net_margin", "return_on_equity"):
        assert checks[criterion].status == base.NOT_AVAILABLE
        assert checks[criterion].value is None


def test_small_real_margin_is_rated():
    checks = by_name(stock_checks({"profitMargins": 0.001}, {}, "us", "Y", "Y"))
    assert checks["net_margin"].status == base.ATTENTION


def test_implausible_price_to_book_is_not_rated():
    checks = by_name(stock_checks({"priceToBook": 1138.4}, {}, "us", "Y", "Y"))
    assert checks["price_to_book"].status == base.NOT_AVAILABLE
    assert "currencies" in checks["price_to_book"].note


# ---- share classes --------------------------------------------------------------

def test_dotted_share_class_becomes_dash(sources):
    found = classify("BRK.B", sources.yahoo, sources.cvm)
    assert (found.ticker, found.yahoo_symbol, found.asset_type) == ("BRK-B", "BRK-B", kinds.US_STOCK)


def test_unknown_dotted_ticker():
    with pytest.raises(UnknownTicker):
        classify("ZZZZ.Q", make_sources().yahoo, make_sources().cvm)


# ---- exchanges outside the US ---------------------------------------------------

@pytest.fixture(scope="module")
def sap():
    return service.analyze("SAP.DE", make_sources())


def test_foreign_exchange_is_intl_stock(sap):
    assert sap["classification"]["asset_type"] == kinds.INTL_STOCK
    assert sap["currency"] == "EUR"
    assert sap["profile"]["fx_to_brl"]["pair"] == "EURBRL=X"


def test_intl_liquidity_is_converted_to_usd(sap):
    liquidity = by_name(sap["checks"])["avg_daily_traded_value_3m"]
    assert "US$" in liquidity["rule"]
    assert "converted from EUR" in liquidity["note"]
    assert liquidity["status"] != base.NOT_AVAILABLE


def test_intl_uses_its_own_pe_range(sap):
    assert "good <= 15" in by_name(sap["checks"])["price_earnings"]["rule"]


def test_liquidity_without_rate_is_not_rated():
    check = liquidity_check({"avg_daily_traded_value_3m": 1e9}, 20e6, 1e6, "US$", "Y", conversion=None)
    assert check.status == base.NOT_AVAILABLE
    assert "exchange rate" in check.note


def test_pence_rate_is_scaled():
    answer = {"chart": {"result": [{"meta": {"currency": "BRL"}, "timestamp": [1764288000],
                                    "indicators": {"quote": [{"close": [7.4], "volume": [0]}]}}]}}
    http = FakeHttp({"GBPBRL%3DX": json.dumps(answer).encode()})
    rate = make_sources(http).yahoo.fx_rate("GBp")
    assert rate["value"] == pytest.approx(0.074)


# ---- ADRs of Brazilian companies --------------------------------------------------

def test_brazilian_adr_points_to_b3(sources):
    result = service.analyze("PBR", sources)
    assert result["classification"]["asset_type"] == kinds.US_STOCK
    assert result["profile"] == {"adr_of": "Brazil", "b3_ticker": "PETR4"}
    assert any("PETR4" in warning for warning in result["warnings"])
    assert any("financial statements in BRL" in warning for warning in result["warnings"])


def test_us_company_has_no_adr_note(sources):
    result = service.analyze("AAPL", sources)
    assert "b3_ticker" not in result["profile"]


# ---- portfolio in several currencies ----------------------------------------------

def test_portfolio_converts_euro(sources):
    report = build_report(parse_csv("ticker,quantity\nSAP.DE,10\nAAPL,5\nPETR4,100\n"), sources, service.analyze)
    sap = next(position for position in report["positions"] if position["ticker"] == "SAP.DE")
    rate = report["fx_rates"]["EUR"]["value"]
    assert sap["value_brl"] == pytest.approx(sap["value"] * rate)
    assert "warning" not in sap
    assert set(report["fx_rates"]) == {"USD", "EUR"}


def test_portfolio_without_rate_keeps_local_value():
    http = FakeHttp({"EURBRL%3DX": SourceError("Yahoo Finance", "HTTP 500", 500)})
    report = build_report(parse_csv("ticker,quantity\nSAP.DE,10\n"), make_sources(http), service.analyze)
    position = report["positions"][0]
    assert position["value_brl"] is None
    assert "EUR" in position["warning"]
    assert any("EUR holdings stay unconverted" in error["message"] for error in report["errors"])


def test_portfolio_attention_carries_the_reason(sources):
    report = build_report(parse_csv("ticker,quantity\nANT,3\n"), sources, service.analyze)
    point = report["points_of_attention"][0]
    detail = next(item for item in point["details"] if item["criterion"] == "price_earnings")
    assert "loss" in detail["note"]


def test_income_goal_converts_foreign_monthly_payer():
    from asset_analyst.portfolio import income_goal
    position = {"ticker": "TFLO", "magic_number": 295, "price": 50.0, "currency": "USD",
                "monthly_payment_estimate": 0.17, "fx_to_brl": 5.5, "monthly_payment_basis": "last monthly payment"}
    payer = income_goal(1000, 0, None, [position])["by_monthly_payer"][0]
    assert payer["shares_needed"] == 1070  # 1000 / (0.17 x 5.5), rounded up
    assert payer["capital_brl"] == pytest.approx(1070 * 50.0 * 5.5)


def test_negative_book_value_note(ant):
    assert "negative book value" in by_name(ant["checks"])["price_to_book"]["note"]
