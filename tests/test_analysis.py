"""End-to-end analysis over recorded data of real assets."""

import pytest

import aa
from asset_analyst import service


def statuses(result):
    return {check["criterion"]: check["status"] for check in result["checks"]}


@pytest.mark.parametrize("ticker", ["PETR4", "ITUB4", "MGLU3", "MXRF11", "HGLG11", "BOVA11", "AAPL34", "AAPL", "SCHD", "BTC"])
def test_every_type_produces_checks_scores_and_sources(sources, ticker):
    result = service.analyze(ticker, sources)
    assert result["checks"] and result["scores"]
    assert result["price"] > 0 and result["price_date"]
    assert result["sources"] and all(item["source"] for item in result["sources"])
    assert result["context_to_search"]
    assert "not an investment recommendation" in result["disclaimer"]
    for check in result["checks"]:
        assert check["rule"] and check["source"]


def test_no_buy_or_sell_signal_anywhere(sources):
    result = service.analyze("PETR4", sources)
    assert "signal" not in result and "recommendation" not in result
    assert "total" not in result["scores"]


def test_fii_uses_official_nav_and_cdi(sources):
    result = service.analyze("MXRF11", sources)
    assert result["profile"]["kind"] == "paper"
    assert result["profile"]["nav_per_share"] == pytest.approx(9.16, abs=0.05)
    pvp = next(check for check in result["checks"] if check["criterion"] == "price_to_nav")
    assert pvp["value"] == pytest.approx(result["price"] / result["profile"]["nav_per_share"])
    assert any(item["data"] == "cdi" for item in result["sources"])
    assert result["dividends"]["magic_number"] > 0


def test_brick_fund(sources):
    assert service.analyze("HGLG11", sources)["profile"]["kind"] == "brick"


def test_company_with_losses(sources):
    checks = statuses(service.analyze("MGLU3", sources))
    assert checks["price_earnings"] == "attention"
    assert checks["return_on_equity"] == "attention"


def test_bank_has_no_debt_rating(sources):
    assert statuses(service.analyze("ITUB4", sources))["net_debt_to_ebitda"] == "n/a"


def test_bdr_is_rated_on_its_origin_company(sources):
    result = service.analyze("AAPL34", sources)
    assert result["profile"]["origin_ticker"] == "AAPL"
    assert result["fundamentals"]["currency"] == "USD"
    assert result["currency"] == "BRL"


def test_crypto_has_no_company_checks(sources):
    checks = statuses(service.analyze("BTC", sources))
    assert "price_earnings" not in checks
    assert "market_cap_rank" in checks


def test_cli_analyze(sources):
    code, payload = aa.run(["analyze", "SCHD"], sources)
    assert code == 0 and payload["classification"]["asset_type"] == "us_etf"


def test_compare_same_type(sources):
    result = service.compare(["PETR4", "ITUB4"], sources)
    assert result["same_type"] and result["asset_types"] == ["br_stock"]
    assert [asset["ticker"] for asset in result["assets"]] == ["PETR4", "ITUB4"]


def test_compare_keeps_going_after_a_bad_ticker(sources):
    result = service.compare(["MXRF11", "XXXX3", "PETR4"], sources)
    assert not result["same_type"]
    assert [error["ticker"] for error in result["errors"]] == ["XXXX3"]
    assert len(result["assets"]) == 2


def test_compare_limit(sources):
    result = service.compare(["PETR4"] * 8, sources)
    assert len(result["assets"]) == service.MAX_COMPARE
    assert "only the first" in result["errors"][-1]["message"]


def test_cli_compare_fails_when_nothing_works(sources):
    code, _ = aa.run(["compare", "XXXX3", "YYYY3"], sources)
    assert code == 2


def test_macro_derived_values(sources):
    result = service.macro(sources)
    values, derived = result["values"], result["derived"]
    selic, ipca = values["selic_target"]["value"] / 100, values["ipca_12m"]["value"] / 100
    assert derived["real_rate_ex_post"] == pytest.approx((1 + selic) / (1 + ipca) - 1)
    cdi = values["cdi_annual"]["value"] / 100
    assert derived["cdi_net_of_tax"]["over_720_days"] == pytest.approx(cdi * 0.85)
    assert derived["fii_break_even_yield"] == pytest.approx(cdi * 0.85)


def test_fii_name_comes_from_cvm_and_crypto_date_has_a_timezone(sources):
    assert service.analyze("MXRF11", sources)["classification"]["name"] == "FII MAXI RENDA RL"
    assert service.analyze("BTC", sources)["price_timezone"] == "UTC"
