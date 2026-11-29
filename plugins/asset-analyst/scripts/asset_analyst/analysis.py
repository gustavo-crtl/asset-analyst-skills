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
from .checks.funds import etf_checks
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
    kinds.US_ETF: ["benchmark index and top holdings", "dividend withholding for non-US investors"],
    kinds.CRYPTO: ["regulatory and security news", "protocol events (upgrades, unlocks, halvings)"],
}


def _sources(bundle: dict) -> list[dict[str, str]]:
    found = []
    for key in ("market", "fundamentals", "underlying", "fii_report", "fx_usd_brl", "crypto_market", "cdi"):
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
    dividends = indicators.dividends(market.get("dividends") or [], price, technical["last_date"])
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
        checks += price_checks(technical, "etf", price_source)
    elif is_crypto:
        checks += crypto_checks(bundle.get("crypto_market"))
        checks += price_checks(technical, "crypto", price_source)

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
        "profile": profile,
        "checks": [check.to_dict() for check in checks],
        "scores": scores(checks),
        "context_to_search": CONTEXT_TOPICS.get(kind, []),
        "sources": _sources(bundle),
        "warnings": bundle.get("warnings", []),
        "fetched_at": bundle.get("fetched_at"),
        "disclaimer": DISCLAIMER,
    }
