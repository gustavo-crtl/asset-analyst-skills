"""Turn a raw data bundle into indicators, rated checks and category scores.

The output is what the skills and agents read. It carries no buy or sell
signal: only measured facts, the rule each one was rated against, and the
topics that still need a web search (things no free API publishes).
"""

from __future__ import annotations

from typing import Any

from . import classify as kinds
from . import indicators
from .checks import thresholds as limits
from .checks.base import scores
from .checks.crypto import crypto_checks
from .checks.fii import fii_checks, fii_profile
from .checks.funds import etf_checks, treasury_check, treasury_reference
from .checks.price import liquidity_check, price_checks
from .checks.stocks import stock_checks

DISCLAIMER = (
    "Educational analysis based on public data. It is not an investment recommendation "
    "and does not replace a licensed professional (in Brazil, CVM Resolution 20)."
)

# What the context agent must look up on the web, by asset type.
CONTEXT_TOPICS = {
    kinds.BR_STOCK: [
        "latest quarterly results and material facts (fatos relevantes) on the company's IR site or CVM",
        "B3 listing segment (Novo Mercado, Nível 1, Nível 2 or traditional)",
        "news from the last 3 months",
    ],
    kinds.FII: [
        "physical and financial vacancy in the latest management report (relatório gerencial)",
        "main tenants or debtors, defaults and concentration",
        "recent or planned share issuances (emissões de cotas)",
        "news from the last 3 months",
    ],
    kinds.BR_ETF: ["benchmark index and administration fee on the manager's site", "tracking difference against the index"],
    kinds.BDR: [
        "news and latest results of the origin company",
        "whether the BDR is sponsored (patrocinado) and how dividends reach BDR holders",
    ],
    kinds.US_STOCK: ["latest earnings and guidance", "news from the last 3 months"],
    kinds.INTL_STOCK: [
        "latest earnings and guidance",
        "news from the last 3 months",
        "dividend withholding tax of the company's country and how a Brazilian investor can buy it (BDR, ADR or foreign broker)",
    ],
    kinds.US_ETF: ["benchmark index and top holdings", "dividend withholding for non-US investors"],
    # Replaces the US_ETF list when the ETF holds bonds (TFLO, BND, TLT).
    "bond_etf": [
        "duration (sensitivity to interest rates) and credit quality of the holdings",
        "dividend withholding for non-US investors",
    ],
    kinds.CRYPTO: ["regulatory and security news", "protocol events (upgrades, unlocks, halvings)"],
}
# Added for FIIs with many FII shares: the CVM data cannot tell the two cases apart.
FII_HOLDING_TOPIC = (
    "whether the FII shares the fund holds are FIIs it controls to own buildings (holding structure) "
    "or listed FIIs bought on the exchange, and the real split by segment, in the latest management report"
)


# Extra topics when the asset started trading less than about a year ago.
RECENT_LISTING_TOPICS = [
    "IPO date, offer price and lock-up expiry (when early holders may start selling)",
    "first quarterly results as a listed company",
]
STOCK_KINDS = (kinds.BR_STOCK, kinds.US_STOCK, kinds.INTL_STOCK, kinds.BDR)


def _sources(bundle: dict) -> list[dict[str, str]]:
    found = []
    for key in ("market", "fundamentals", "underlying", "fii_report", "b3_dividends", "fx_usd_brl", "fx_local_brl", "adr", "crypto_market", "cdi", "treasury", "official_filings"):
        part = bundle.get(key)
        if isinstance(part, dict) and part.get("source"):
            date = part.get("as_of") or part.get("price_time") or part.get("date")
            found.append({"data": key, "source": part["source"], "date": date})
    return found


def analyze(bundle: dict[str, Any]) -> dict[str, Any]:
    kind = bundle["classification"]["asset_type"]
    market = bundle.get("market") or {}
    prices = market.get("prices") or []
    price_source = market.get("source", "Yahoo Finance")
    is_crypto = kind == kinds.CRYPTO
    technical = indicators.technical(prices, crypto=is_crypto)
    price = technical["last_close"]
    # Yahoo can miss a B3 payment; the official list fills the gap before any
    # dividend figure or total return is computed.
    dividend_events, added_from_b3 = indicators.merge_b3_dividends(
        market.get("dividends") or [], bundle.get("b3_dividends"), technical["last_date"])
    if not is_crypto:
        technical.update(indicators.total_returns(prices, dividend_events))
    dividends = indicators.dividends(dividend_events, price, technical["last_date"])
    dividends["added_from_b3"] = added_from_b3
    fundamentals = bundle.get("fundamentals") or {}
    fundamentals_source = fundamentals.get("source", price_source)
    cdi = (bundle.get("cdi") or {}).get("value")
    cdi = cdi / 100 if cdi else None

    checks = []
    profile: dict[str, Any] = {}
    if kind == kinds.BR_STOCK:
        checks += stock_checks(fundamentals, dividends, "br", fundamentals_source, price_source)
        checks.append(liquidity_check(technical, *limits.STOCK["br"]["avg_traded_value"], "R$", price_source))
        checks += price_checks(technical, "default", price_source)
    elif kind == kinds.US_STOCK:
        checks += stock_checks(fundamentals, dividends, "us", fundamentals_source, price_source)
        checks.append(liquidity_check(technical, *limits.STOCK["us"]["avg_traded_value"], market.get("currency") or "US$", price_source))
        checks += price_checks(technical, "default", price_source)
    elif kind == kinds.INTL_STOCK:
        checks += stock_checks(fundamentals, dividends, "intl", fundamentals_source, price_source)
        conversion, note = _to_usd(bundle, market.get("currency"))
        checks.append(liquidity_check(technical, *limits.STOCK["intl"]["avg_traded_value"], "US$", price_source, conversion, note))
        checks += price_checks(technical, "default", price_source)
        profile = {"exchange": (fundamentals.get("exchange") or market.get("exchange")), "fx_to_brl": bundle.get("fx_local_brl")}
    elif kind == kinds.BDR:
        origin = bundle.get("underlying") or fundamentals
        checks += stock_checks(origin, dividends, "us", origin.get("source", fundamentals_source), price_source)
        checks.append(liquidity_check(technical, *limits.BDR_AVG_TRADED_VALUE, "R$", price_source))
        checks += price_checks(technical, "default", price_source)
        profile = {"origin_ticker": bundle["classification"].get("underlying"), "usd_brl": bundle.get("fx_usd_brl")}
    elif kind == kinds.FII:
        report = bundle.get("fii_report")
        checks += fii_checks(report, dividends, price, cdi, price_source)
        checks.append(liquidity_check(technical, *limits.FII["avg_traded_value"], "R$", price_source))
        checks += price_checks(technical, "fii", price_source)
        profile = fii_profile(report)
    elif kind in (kinds.BR_ETF, kinds.US_ETF):
        checks += etf_checks(fundamentals, dividends, fundamentals_source, price_source)
        key = "br_avg_traded_value" if kind == kinds.BR_ETF else "us_avg_traded_value"
        currency = "R$" if kind == kinds.BR_ETF else (market.get("currency") or "US$")
        checks.append(liquidity_check(technical, *limits.ETF[key], currency, price_source))
        bond = is_bond_fund(fundamentals)
        checks += price_checks(technical, "bond_etf" if bond else "etf", price_source)
        if bond:
            profile = {"fixed_income": True, "category": fundamentals.get("category")}
            _bond_trend_is_info(checks)
            if bundle.get("treasury"):
                profile["treasury"] = treasury_reference(fundamentals.get("category"), dividends, bundle["treasury"])
                checks.append(treasury_check(profile["treasury"]))
    elif is_crypto:
        checks += crypto_checks(bundle.get("crypto_market"))
        checks += price_checks(technical, "crypto", price_source)

    if kind == kinds.US_STOCK and bundle.get("adr"):
        profile = {"adr_of": "Brazil", "b3_ticker": bundle["adr"].get("b3_ticker")}

    warnings = list(bundle.get("warnings", []))
    topics = list(CONTEXT_TOPICS["bond_etf"] if profile.get("fixed_income") else CONTEXT_TOPICS.get(kind, []))
    if profile.get("kind_note"):
        topics.append(FII_HOLDING_TOPIC)
    if bundle.get("b3_dividends"):
        dividends["b3"] = indicators.b3_dividends(bundle["b3_dividends"], technical["last_date"], dividends.get("total_12m"))
        warnings += _b3_warnings(dividends["b3"], added_from_b3)
        if dividends["b3"].get("jcp_share_12m"):
            topics.append("current income tax withheld on JCP (juros sobre capital próprio)")
    listing = _listing(prices)
    if listing["recent"]:
        warnings.append(
            f"recent listing: {listing['sessions']} sessions of price history since {listing['first_date']}; "
            "price checks need more history and growth rates right after an IPO can be distorted"
        )
        if kind in STOCK_KINDS:
            topics += RECENT_LISTING_TOPICS
        for check in checks:
            if check.category == "growth" and check.value is not None:
                # The year-ago quarter may predate the IPO money or be unaudited.
                check.note = "recent listing: compare with the IPO prospectus and the first filings"

    return {
        "ticker": bundle["ticker"],
        "classification": bundle["classification"],
        "currency": market.get("currency"),
        "price": price,
        "price_date": technical["last_date"],
        "price_timezone": market.get("timezone"),
        "technical": technical,
        "dividends": dividends,
        "fundamentals": fundamentals if kind != kinds.BDR else (bundle.get("underlying") or fundamentals),
        "official_filings": bundle.get("official_filings"),
        "profile": profile,
        "checks": [check.to_dict() for check in checks],
        "scores": scores(checks),
        "listing": listing,
        "context_to_search": topics,
        "sources": _sources(bundle),
        "warnings": warnings,
        "fetched_at": bundle.get("fetched_at"),
        "disclaimer": DISCLAIMER,
    }


def _listing(prices: list[dict]) -> dict[str, Any]:
    """How long the asset has traded. The chart asks for 2 years, so fewer
    sessions than about one year means the asset is new on the exchange."""
    sessions = len(prices)
    return {
        "first_date": prices[0]["date"] if prices else None,
        "sessions": sessions,
        "recent": 0 < sessions < limits.RISK["recent_listing_sessions"],
    }


def _to_usd(bundle: dict, currency: str | None) -> tuple[float | None, str]:
    """Factor from the local currency to USD, through BRL (local/BRL / USD/BRL)."""
    local, usd = bundle.get("fx_local_brl"), bundle.get("fx_usd_brl")
    if not local or not usd or not usd.get("value"):
        return None, ""
    factor = local["value"] / usd["value"]
    return factor, f"converted from {currency} to US$ at {factor:.4g}"


# Yahoo fund categories of bond ETFs ("Ultrashort Bond", "Long Government"...).
BOND_CATEGORY_WORDS = ("bond", "government", "treasury", "muni", "bank loan", "inflation", "money market")


def is_bond_fund(fundamentals: dict) -> bool:
    category = (fundamentals.get("category") or "").lower()
    return any(word in category for word in BOND_CATEGORY_WORDS)


def _bond_trend_is_info(checks: list) -> None:
    """A bond ETF's price rises between payouts and drops on each one, so the
    200-day average says little; it stays as information, without a score."""
    for check in checks:
        if check.criterion == "price_above_sma200" and check.value is not None:
            check.status = "info"
            check.note = "bond fund: the price moves with interest rates and payouts, not a trend"


def _b3_warnings(b3: dict, added_from_b3: list[dict]) -> list[str]:
    warnings = []
    if added_from_b3:
        dates = ", ".join(event["record_date"] for event in added_from_b3)
        warnings.append(
            f"Yahoo is missing {len(added_from_b3)} payment(s) listed by the B3 (record dates {dates}); "
            "they were added to the dividend series, so yield, months paid and total return include them"
        )
    if b3.get("matches_yahoo") is False:
        warnings.append(
            f"12-month dividends differ by {b3['yahoo_gap']:+.1%} between the dividend series and the B3 list "
            "(the series dates payments by ex-date and the B3 by record date, so a payment near the edge "
            "of the window can fall on different sides)"
        )
    if b3.get("amortization_12m"):
        warnings.append("the fund paid amortization (return of capital) in the last 12 months; it is not counted as income")
    return warnings

