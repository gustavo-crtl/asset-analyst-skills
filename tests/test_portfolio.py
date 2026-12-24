from pathlib import Path

import pytest
from conftest import FakeHttp, make_sources

import aa
from asset_analyst import indicators, service
from asset_analyst.net import SourceError
from asset_analyst.portfolio import PortfolioError, parse_csv

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "portfolio-example.csv"


def test_english_csv():
    holdings = parse_csv("ticker,quantity,average_price\nPETR4,10,30.5\nBTC,0.5,\n")
    assert [(h.ticker, h.quantity, h.average_price) for h in holdings] == [("PETR4", 10, 30.5), ("BTC", 0.5, None)]


def test_brazilian_excel_csv_with_semicolons_and_decimal_comma():
    text = "﻿Ativo;Quantidade;Preço_Médio;Valor;Tipo\nMXRF11;1.200;9,45;;\nCDB;;;5.000,50;fixed_income\n"
    holdings = parse_csv(text)
    assert holdings[0].quantity == 1200 and holdings[0].average_price == 9.45
    assert holdings[1].is_manual and holdings[1].manual_value == 5000.5


def test_same_ticker_twice_is_merged_with_weighted_price():
    holding = parse_csv("ticker,quantity,average_price\nHGLG11,10,100\nhglg11,30,140\n")[0]
    assert holding.quantity == 40
    assert holding.average_price == pytest.approx(130)


@pytest.mark.parametrize(
    "text, message",
    [
        ("name,quantity\nX,1\n", "ticker"),
        ("ticker,quantity\nPETR4,\n", "quantity or a manual value"),
        ("ticker,quantity\nPETR4,abc\n", "line 2"),
        ("ticker,quantity\n", "no holdings"),
    ],
)
def test_invalid_csv(text, message):
    with pytest.raises(PortfolioError, match=message):
        parse_csv(text)


def test_example_portfolio_report(sources):
    report = service.portfolio(str(EXAMPLE), sources, monthly_income_target=1000)
    assert report["errors"] == []
    assert report["total_value_brl"] > 0
    shares = [position["share"] for position in report["positions"]]
    assert sum(shares) == pytest.approx(1)
    types = {item["name"] for item in report["allocation_by_type"]}
    assert {"fii", "br_stock", "us_etf", "crypto", "fixed_income", "cash"} <= types
    assert {item["name"] for item in report["allocation_by_currency"]} == {"BRL", "USD"}
    assert report["income"]["monthly_brl"] > 0
    assert report["concentration"]["positions"] == 10


def test_usd_holdings_are_converted_with_the_central_bank_rate(sources):
    report = service.portfolio(str(EXAMPLE), sources)
    schd = next(position for position in report["positions"] if position["ticker"] == "SCHD")
    assert schd["value_brl"] == pytest.approx(schd["value"] * report["usd_brl"]["value"])
    assert schd["gain"] == pytest.approx(schd["price"] / 27.5 - 1)  # average price is in US$


def test_income_goal_uses_regular_payments_or_the_average(sources):
    goal = service.portfolio(str(EXAMPLE), sources, monthly_income_target=1000)["income_goal"]
    assert goal["gap_monthly_brl"] == pytest.approx(goal["target_monthly_brl"] - goal["current_monthly_brl"])
    bases = {item["ticker"]: item["basis"] for item in goal["by_monthly_payer"]}
    assert bases["MXRF11"] == "last monthly payment"
    assert bases["ITUB4"] == "12-month average"  # small monthly JCP plus large extras


def test_missing_exchange_rate_leaves_usd_unconverted():
    sources = make_sources(FakeHttp({"bcdata.sgs.10813": SourceError("BCB", "HTTP 500", 500)}))
    report = service.portfolio(str(EXAMPLE), sources)
    schd = next(position for position in report["positions"] if position["ticker"] == "SCHD")
    assert schd["value_brl"] is None and "warning" in schd
    assert any("unconverted" in error["message"] for error in report["errors"])


def test_unknown_ticker_is_reported_not_fatal(tmp_path, sources):
    csv_file = tmp_path / "p.csv"
    csv_file.write_text("ticker,quantity\nPETR4,10\nXXXX3,5\n")
    report = service.portfolio(str(csv_file), sources)
    assert [error["ticker"] for error in report["errors"]] == ["XXXX3"]
    assert len(report["positions"]) == 1


def test_cli_portfolio_errors(tmp_path, sources):
    assert aa.run(["portfolio", str(tmp_path / "missing.csv")], sources)[0] == 4
    bad = tmp_path / "bad.csv"
    bad.write_text("nome\nx\n")
    code, payload = aa.run(["portfolio", str(bad)], sources)
    assert code == 4 and payload["error"] == "invalid_portfolio"


def test_dividends_by_month_and_income_math(sources):
    result = service.dividends("MXRF11", sources, shares=300, monthly_income=1000)
    assert len(result["by_month"]) == 24
    assert result["for_shares"]["income_12m"] == pytest.approx(result["summary"]["total_12m"] * 300)
    target = result["income_target"]
    assert target["shares_needed"] == indicators.shares_for_income(1000, target["payment_used"])
    assert target["capital_needed"] == pytest.approx(target["shares_needed"] * result["price"])
    assert all(check["category"] == "income" for check in result["income_checks"])


def test_dividends_without_payments(sources):
    result = service.dividends("BTC", sources, monthly_income=500)
    assert result["income_target"]["error"]


def test_monthly_payment_estimate():
    regular = {"total_12m": 1.2, "months_paid_12m": 12, "variation_coefficient": 0.05, "last_amount": 0.11}
    irregular = {"total_12m": 3.0, "months_paid_12m": 12, "variation_coefficient": 1.4, "last_amount": 0.02}
    assert indicators.monthly_payment_estimate(regular) == (0.11, "last monthly payment")
    assert indicators.monthly_payment_estimate(irregular) == (0.25, "12-month average")
    assert indicators.monthly_payment_estimate({"total_12m": 0}) == (None, None)


def test_manual_types_accept_portuguese_names():
    from asset_analyst.portfolio import parse_csv

    holdings = parse_csv("ativo;valor;tipo\nCDB;5000;Renda fixa\nReserva;1000;caixa\n")
    assert [holding.manual_type for holding in holdings] == ["fixed_income", "cash"]
