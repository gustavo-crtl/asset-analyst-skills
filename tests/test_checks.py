import pytest

from asset_analyst.checks import base
from asset_analyst.checks.crypto import crypto_checks
from asset_analyst.checks.fii import BRICK, FUND_OF_FUNDS, HYBRID, PAPER, fii_checks, fund_kind
from asset_analyst.checks.funds import etf_checks
from asset_analyst.checks.price import price_checks
from asset_analyst.checks.stocks import stock_checks


def by_name(checks):
    return {check.criterion: check for check in checks}


def test_rating_helpers():
    assert base.higher_is_better(0.2, 0.15, 0.08) == base.GOOD
    assert base.higher_is_better(0.1, 0.15, 0.08) == base.NEUTRAL
    assert base.higher_is_better(0.01, 0.15, 0.08) == base.ATTENTION
    assert base.lower_is_better(None, 1, 2) == base.NOT_AVAILABLE
    assert base.lower_is_better(1.5, 1, 2) == base.NEUTRAL


def test_scores_ignore_unrated_checks_and_never_give_a_total():
    checks = [
        base.Check(base.VALUATION, "a", 1, base.GOOD, "", ""),
        base.Check(base.VALUATION, "b", 1, base.ATTENTION, "", ""),
        base.Check(base.VALUATION, "c", None, base.NOT_AVAILABLE, "", ""),
        base.Check(base.TREND, "rsi", 50, base.INFO, "", ""),
    ]
    result = base.scores(checks)
    assert result == {"valuation": {"score": 5.0, "good": 1, "neutral": 0, "attention": 1}}


def test_company_with_losses_gets_attention_on_earnings():
    checks = by_name(stock_checks({"trailingEps": -0.5}, {}, "br", "Y", "Y"))
    assert checks["price_earnings"].status == base.ATTENTION
    assert "loss" in checks["price_earnings"].note


def test_banks_skip_debt_ratio():
    fundamentals = {"sector": "Financial Services", "totalDebt": 1e12, "ebitda": None}
    assert by_name(stock_checks(fundamentals, {}, "br", "Y", "Y"))["net_debt_to_ebitda"].status == base.NOT_AVAILABLE


def test_net_cash_is_good():
    fundamentals = {"totalDebt": 10, "totalCash": 50, "ebitda": 20}
    check = by_name(stock_checks(fundamentals, {}, "br", "Y", "Y"))["net_debt_to_ebitda"]
    assert check.value == pytest.approx(-2)
    assert check.status == base.GOOD and "net cash" in check.note


def test_low_dividend_yield_is_never_attention():
    check = by_name(stock_checks({}, {"yield_12m": 0.001}, "us", "Y", "Y"))["dividend_yield_12m"]
    assert check.status == base.NEUTRAL


def test_payout_above_earnings_is_attention():
    assert by_name(stock_checks({"payoutRatio": 1.3}, {}, "br", "Y", "Y"))["payout_ratio"].status == base.ATTENTION


def test_dividend_cut_is_attention():
    check = by_name(stock_checks({}, {"growth_12m": -0.3}, "br", "Y", "Y"))["dividend_growth_12m"]
    assert check.status == base.ATTENTION


@pytest.mark.parametrize(
    "composition, kind",
    [
        ({"cri": 80, "real_estate": 20}, PAPER),
        ({"real_estate": 70, "cri": 10, "cash_and_fixed_income": 20}, BRICK),
        ({"fii_shares": 60, "cash_and_fixed_income": 40}, FUND_OF_FUNDS),
        ({"cri": 45, "real_estate": 45, "cash_and_fixed_income": 10}, HYBRID),
        ({}, None),
    ],
)
def test_fund_kind(composition, kind):
    assert fund_kind(composition) == kind


@pytest.mark.parametrize("price, status", [(7.0, base.ATTENTION), (9.5, base.GOOD), (10.8, base.NEUTRAL), (12.0, base.ATTENTION)])
def test_fii_price_to_nav(price, status):
    checks = by_name(fii_checks({"nav_per_share": 10.0, "source": "CVM"}, {}, price, None, "Y"))
    assert checks["price_to_nav"].status == status


def test_fii_yield_is_compared_with_cdi():
    cdi = 0.14  # good from 11.9%, neutral from 9.1%
    good = by_name(fii_checks(None, {"yield_12m": 0.12}, 10, cdi, "Y"))["dividend_yield_12m"]
    neutral = by_name(fii_checks(None, {"yield_12m": 0.10}, 10, cdi, "Y"))["dividend_yield_12m"]
    assert (good.status, neutral.status) == (base.GOOD, base.NEUTRAL)
    assert "CDI" in good.rule


def test_fii_yield_without_cdi_uses_fixed_ranges():
    check = by_name(fii_checks(None, {"yield_12m": 0.08}, 10, None, "Y"))["dividend_yield_12m"]
    assert check.status == base.NEUTRAL and "unavailable" in check.rule


def test_fii_missing_from_cvm_is_reported():
    assert by_name(fii_checks(None, {}, 10, None, "Y"))["official_report"].status == base.NOT_AVAILABLE


def test_fii_admin_fee_is_annualized():
    checks = by_name(fii_checks({"admin_fee_month": 0.002, "source": "CVM"}, {}, 10, None, "Y"))
    assert checks["admin_fee_annual"].value == pytest.approx(0.024)
    assert checks["admin_fee_annual"].status == base.ATTENTION


def test_rsi_is_informative_only():
    rsi = by_name(price_checks({"rsi14": 80}, "default", "Y"))["rsi14"]
    assert rsi.status == base.INFO and "overbought" in rsi.note


def test_crypto_uses_wider_volatility_range():
    stock = by_name(price_checks({"volatility_annual": 0.55}, "default", "Y"))["volatility_12m"]
    coin = by_name(price_checks({"volatility_annual": 0.55}, "crypto", "Y"))["volatility_12m"]
    assert (stock.status, coin.status) == (base.ATTENTION, base.GOOD)


def test_etf_without_fee_explains_where_to_look():
    check = by_name(etf_checks({}, {}, "Y", "Y"))["expense_ratio"]
    assert check.status == base.NOT_AVAILABLE and "manager" in check.note


def test_crypto_distance_from_all_time_high():
    checks = by_name(crypto_checks({"price": 50, "ath": 100, "market_cap_rank": 80, "source": "CoinGecko"}))
    assert checks["drawdown_from_all_time_high"].value == pytest.approx(-0.5)
    assert checks["market_cap_rank"].status == base.ATTENTION


def test_fii_management_is_a_style_not_a_name():
    from asset_analyst.checks.fii import fii_profile

    assert fii_profile({"management": "Ativa"})["management_style"] == "active"
    assert fii_profile({"management": "Passiva"})["management_style"] == "passive"
