"""Checks for FIIs (Brazilian REITs), based on the CVM monthly report."""

from __future__ import annotations

from . import thresholds as limits
from .base import (
    ATTENTION, COSTS, GOOD, INCOME, NEUTRAL, NOT_AVAILABLE, SIZE, VALUATION,
    Check, dividend_growth_check, higher_is_better, lower_is_better, money, percent,
)

PAPER = "paper"            # papel: lends through CRIs
BRICK = "brick"            # tijolo: owns buildings
FUND_OF_FUNDS = "fund_of_funds"
HYBRID = "hybrid"
MANAGEMENT_STYLE = {"ativa": "active", "passiva": "passive"}
# From this share of FII shares on, the kind may hide a holding structure.
FII_SHARES_NOTE_MIN = 0.3
FII_SHARES_NOTE = (
    "{share:.0%} of the holdings are shares of other FIIs. The CVM report does not tell listed FIIs "
    "bought on the exchange from FIIs the fund controls to own buildings (a holding structure, as in "
    "GARE11); in the second case the fund is brick in practice. Check the latest management report."
)


def _shares(composition: dict | None) -> dict | None:
    """Each holding as a fraction of the total, or None without data."""
    if not composition:
        return None
    total = sum(value for value in composition.values() if value and value > 0)
    if not total:
        return None
    return {key: (value or 0) / total for key, value in composition.items()}


def fund_kind(composition: dict | None) -> str | None:
    """Brick, paper, fund of funds or hybrid, from what the fund holds."""
    share = _shares(composition)
    if share is None:
        return None
    if share.get("cri", 0) + share.get("lci", 0) >= 0.6:
        return PAPER
    if share.get("real_estate", 0) + share.get("real_estate_companies", 0) >= 0.6:
        return BRICK
    if share.get("fii_shares", 0) >= 0.5:
        return FUND_OF_FUNDS
    return HYBRID


def _pvp_check(price: float | None, nav: float | None, source: str) -> Check:
    low, good_max = limits.FII["pvp_good"]
    neutral_max = limits.FII["pvp_neutral_max"]
    rule = f"price / official NAV per share: good {low}-{good_max}, neutral up to {neutral_max}, attention below {low}"
    if not price or not nav:
        return Check(VALUATION, "price_to_nav", None, NOT_AVAILABLE, rule, source)
    ratio = price / nav
    if ratio < low:
        return Check(VALUATION, "price_to_nav", ratio, ATTENTION, rule, source,
                     "deep discount: find out why the market distrusts the NAV (vacancy, defaults, debt)")
    if ratio <= good_max:
        status = GOOD
    elif ratio <= neutral_max:
        status = NEUTRAL
    else:
        status = ATTENTION
    return Check(VALUATION, "price_to_nav", ratio, status, rule, source)


def _yield_check(dividend_yield: float | None, cdi: float | None, price_source: str) -> Check:
    if cdi:
        good_factor, neutral_factor = limits.FII["yield_vs_cdi"]
        good, neutral = cdi * good_factor, cdi * neutral_factor
        rule = (f"12-month yield vs CDI {percent(cdi)}: good >= {good_factor} x CDI ({percent(good)}), "
                f"neutral >= {neutral_factor} x CDI; 0.85 x CDI is the break-even after CDI's 15% income tax")
    else:
        good, neutral = limits.FII["yield_fixed"]
        rule = f"12-month yield: good >= {percent(good)}, neutral >= {percent(neutral)} (CDI unavailable)"
    return Check(INCOME, "dividend_yield_12m", dividend_yield, higher_is_better(dividend_yield, good, neutral), rule,
                 price_source, "computed from the dividend history")


def fii_checks(report: dict | None, dividends: dict, price: float | None, cdi: float | None, price_source: str) -> list[Check]:
    cvm = (report or {}).get("source", "CVM")
    checks = [_pvp_check(price, (report or {}).get("nav_per_share"), cvm)]
    checks.append(_yield_check(dividends.get("yield_12m"), cdi, price_source))
    checks.append(dividend_growth_check(dividends, price_source))

    months = dividends.get("months_paid_12m")
    good, neutral = limits.FII["months_paid"]
    checks.append(Check(INCOME, "months_paid_12m", months, higher_is_better(months, good, neutral),
                        f"months with income in the last 12: good = {good}, neutral >= {neutral}", price_source))

    variation = dividends.get("variation_coefficient")
    good, neutral = limits.FII["variation_coefficient_max"]
    checks.append(Check(INCOME, "income_stability", variation, lower_is_better(variation, good, neutral),
                        f"variation of the monthly payments (std / mean): good <= {percent(good)}, neutral <= {percent(neutral)}",
                        price_source, "paper funds vary with inflation and interest rates"))

    if report is None:
        checks.append(Check(SIZE, "official_report", None, NOT_AVAILABLE, "fund not found in the CVM monthly reports", cvm))
        return checks

    holders = report.get("holders")
    good, neutral = limits.FII["holders"]
    checks.append(Check(SIZE, "holders", holders, higher_is_better(holders, good, neutral),
                        f"number of holders: good >= {good:,}, neutral >= {neutral:,}".replace(",", "."), cvm))

    net_assets = report.get("net_assets")
    good, neutral = limits.FII["net_assets"]
    checks.append(Check(SIZE, "net_assets", net_assets, higher_is_better(net_assets, good, neutral),
                        f"net assets: good >= R$ {money(good)}, neutral >= R$ {money(neutral)}", cvm))

    monthly_fee = report.get("admin_fee_month")
    annual_fee = monthly_fee * 12 if monthly_fee is not None else None
    good, neutral = limits.FII["admin_fee_annual_max"]
    checks.append(Check(COSTS, "admin_fee_annual", annual_fee, lower_is_better(annual_fee, good, neutral),
                        f"administration fee (last month x 12, over net assets): good <= {percent(good)}, neutral <= {percent(neutral)}",
                        cvm))
    return checks


def fii_profile(report: dict | None) -> dict:
    """Descriptive data the agents use in the text; not rated."""
    if not report:
        return {}
    history = [item["value"] for item in report.get("dividend_yield_history") or [] if item["value"] is not None]
    fii_share = (_shares(report.get("composition")) or {}).get("fii_shares", 0)
    return {
        "kind": fund_kind(report.get("composition")),
        "kind_note": FII_SHARES_NOTE.format(share=fii_share) if fii_share >= FII_SHARES_NOTE_MIN else None,
        "segment": report.get("segment"),
        # CVM's Tipo_Gestao is the style (Ativa/Passiva), not the manager's name.
        "management_style": MANAGEMENT_STYLE.get((report.get("management") or "").strip().lower(), report.get("management")),
        "administrator": report.get("administrator"),
        "nav_per_share": report.get("nav_per_share"),
        "reference_month": report.get("reference_month"),
        # Sum of the monthly yields filed with the CVM; measured on NAV, not on the market price.
        "yield_on_nav_12m": sum(history) if len(history) >= 12 else None,
        "composition": report.get("composition"),
    }
