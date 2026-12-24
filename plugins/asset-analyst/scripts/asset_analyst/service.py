"""Collect the raw data of one asset from every source that applies to it.

A failing secondary source becomes a warning, not an error: the analysis can
still run without, say, the exchange rate. Only the price data is required.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any

from . import classify as kinds
from .cache import Cache, CachedFetcher
from .net import HttpClient, SourceError
from .sources.b3 import B3Client
from .sources.bcb import BcbClient
from .sources.brapi import BrapiClient
from .sources.coingecko import CoinGeckoClient
from .sources.cvm_fii import CvmFiiClient
from .sources.sec import SecClient
from .sources.treasury import TreasuryClient
from .sources.yahoo import YahooClient

# Fields kept from Yahoo's quoteSummary; the rest is noise for the analysis.
SUMMARY_FIELDS = (
    "longName", "shortName", "quoteType", "exchange", "currency", "financialCurrency", "sector", "industry", "country", "website",
    "regularMarketPrice", "marketCap", "enterpriseValue", "sharesOutstanding", "floatShares",
    "trailingPE", "forwardPE", "priceToBook", "bookValue", "trailingEps", "forwardEps",
    "enterpriseToEbitda", "returnOnEquity", "returnOnAssets", "profitMargins", "operatingMargins",
    "grossMargins", "ebitdaMargins", "ebitda", "totalDebt", "totalCash", "debtToEquity",
    "currentRatio", "freeCashflow", "operatingCashflow", "totalRevenue", "revenueGrowth",
    "earningsGrowth", "payoutRatio", "beta", "averageVolume", "averageDailyVolume10Day",
    "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "expenseRatio", "totalAssets", "yield", "category",
    "fundFamily", "legalType", "heldPercentInsiders", "heldPercentInstitutions",
    "recommendationKey", "numberOfAnalystOpinions", "targetMeanPrice", "lastFiscalYearEnd",
    "mostRecentQuarter", "source", "as_of",
)


@dataclass
class Sources:
    yahoo: YahooClient
    cvm: CvmFiiClient
    bcb: BcbClient
    coingecko: CoinGeckoClient
    brapi: BrapiClient
    b3: B3Client
    treasury: TreasuryClient
    sec: SecClient


def build_sources(http=None, cache: Cache | None = None, today: dt.date | None = None) -> Sources:
    fetcher = CachedFetcher(http or HttpClient(), cache or Cache())
    return Sources(
        yahoo=YahooClient(fetcher),
        cvm=CvmFiiClient(fetcher, today),
        bcb=BcbClient(fetcher, today),
        coingecko=CoinGeckoClient(fetcher),
        brapi=BrapiClient(fetcher),
        b3=B3Client(fetcher),
        treasury=TreasuryClient(fetcher, today),
        sec=SecClient(fetcher),
    )


def _pick(summary: dict, fields=SUMMARY_FIELDS) -> dict:
    return {field: summary[field] for field in fields if summary.get(field) is not None}


def _market(sources: Sources, symbol: str, ticker: str, warnings: list[str]) -> dict[str, Any]:
    try:
        return sources.yahoo.chart(symbol)
    except SourceError as error:
        if not sources.brapi.available(ticker):
            raise
        warnings.append(f"{error}; using brapi.dev for prices")
        return sources.brapi.quote(ticker)


def fetch(ticker: str, sources: Sources) -> dict[str, Any]:
    warnings: list[str] = []
    found = kinds.classify(ticker, sources.yahoo, sources.cvm)
    bundle: dict[str, Any] = {
        "ticker": found.ticker,
        "classification": found.to_dict(),
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "warnings": warnings,
    }
    bundle["market"] = _market(sources, found.yahoo_symbol, found.ticker, warnings)

    def optional(key: str, call) -> None:
        try:
            bundle[key] = call()
        except SourceError as error:
            warnings.append(str(error))

    if found.asset_type != kinds.CRYPTO:
        optional("fundamentals", lambda: _pick(sources.yahoo.summary(found.yahoo_symbol)))

    if found.asset_type == kinds.BR_STOCK:
        optional("b3_dividends", lambda: sources.b3.stock_dividends(found.ticker))
    if found.asset_type == kinds.FII:
        optional("fii_report", lambda: sources.cvm.report(found.ticker))
        optional("b3_dividends", lambda: sources.b3.fii_dividends(found.ticker))
        # Yahoo has no name for most FIIs; the CVM filing does.
        if not found.name and bundle.get("fii_report"):
            bundle["classification"]["name"] = bundle["fii_report"]["name"]
    elif found.asset_type == kinds.BDR:
        if found.underlying:
            optional("underlying", lambda: _pick(sources.yahoo.summary(found.underlying)))
        else:
            warnings.append("origin ticker of the BDR not found; fundamentals are the BDR's own")
        optional("fx_usd_brl", lambda: sources.bcb.latest("usd_brl"))
    elif found.asset_type in (kinds.US_STOCK, kinds.US_ETF):
        optional("fx_usd_brl", lambda: sources.bcb.latest("usd_brl"))
    elif found.asset_type == kinds.INTL_STOCK:
        currency = bundle["market"].get("currency") or found.currency
        # The local rate converts values to BRL; with the USD rate it also gives
        # local -> USD, used to rate liquidity on the same scale as US stocks.
        optional("fx_local_brl", lambda: sources.yahoo.fx_rate(currency))
        optional("fx_usd_brl", lambda: sources.bcb.latest("usd_brl"))

    if found.asset_type in (kinds.US_STOCK, kinds.INTL_STOCK):
        _foreign_company_notes(bundle, found, sources, optional)
    elif found.asset_type == kinds.CRYPTO:
        def crypto_market():
            coin_id = sources.coingecko.coin_id(found.ticker)
            if coin_id is None:
                raise SourceError("CoinGecko", f"coin not found: {found.ticker}", 404)
            return sources.coingecko.market(coin_id)

        optional("crypto_market", crypto_market)
    return bundle


def _foreign_company_notes(bundle: dict, found, sources: Sources, optional) -> None:
    """Warnings for ADRs and for statements kept in another currency."""
    fundamentals = bundle.get("fundamentals") or {}
    price_currency = bundle["market"].get("currency") or found.currency
    statements_currency = fundamentals.get("financialCurrency")
    if statements_currency and price_currency and statements_currency != price_currency:
        bundle["warnings"].append(
            f"price in {price_currency}, financial statements in {statements_currency}: "
            "Yahoo's per-share figures (EPS, book value) may mix the two currencies"
        )
    if found.asset_type == kinds.US_STOCK and fundamentals.get("country") == "Brazil":
        # An ADR of a Brazilian company: the B3 listing has the full dividend
        # history, while Yahoo's ADR history misses or nets some payments.
        optional("adr", lambda: {
            "country": "Brazil",
            "b3_ticker": sources.yahoo.find_b3_listing(found.ticker, fundamentals.get("longName"), fundamentals.get("shortName")),
            "source": "Yahoo Finance",
        })
        b3_ticker = (bundle.get("adr") or {}).get("b3_ticker")
        pointer = f"; for the full analysis use the B3 ticker {b3_ticker}" if b3_ticker else ""
        bundle["warnings"].append(
            "ADR of a Brazilian company: dividends on Yahoo can differ from the B3 listing "
            f"(ADR fees, different share ratio){pointer}"
        )


def analyze(ticker: str, sources: Sources) -> dict[str, Any]:
    from .analysis import analyze as run_analysis
    from .analysis import is_bond_fund

    bundle = fetch(ticker, sources)
    if bundle["classification"]["asset_type"] == kinds.FII:
        # FII yields are judged against the CDI, Brazil's risk-free benchmark.
        try:
            bundle["cdi"] = sources.bcb.latest("cdi_annual")
        except SourceError as error:
            bundle["warnings"].append(str(error))
    elif bundle["classification"]["asset_type"] == kinds.US_ETF and is_bond_fund(bundle.get("fundamentals") or {}):
        # Treasury yields play the same role for US bond ETFs, as information only.
        try:
            bundle["treasury"] = sources.treasury.curve()
        except SourceError as error:
            bundle["warnings"].append(str(error))
    elif bundle["classification"]["asset_type"] == kinds.US_STOCK:
        try:
            bundle["official_filings"] = sources.sec.company(bundle["ticker"])
        except SourceError as error:
            bundle["warnings"].append(str(error))
    return run_analysis(bundle)


def dividends(ticker: str, sources: Sources, shares: float | None = None,
              monthly_income: float | None = None) -> dict[str, Any]:
    """Dividend history by month plus income math for one asset."""
    from . import indicators

    result = analyze(ticker, sources)
    # The chart answer is cached, so asking again for the raw events is cheap.
    bundle_events = sources.yahoo.chart(result["classification"]["yahoo_symbol"]).get("dividends") or []
    # Payments Yahoo is missing, taken from the B3 list by the analysis.
    bundle_events = bundle_events + (result["dividends"].get("added_from_b3") or [])
    by_month: dict[str, float] = {}
    for event in bundle_events:
        by_month[event["date"][:7]] = by_month.get(event["date"][:7], 0) + event["amount"]
    summary = result["dividends"]
    price = result["price"]
    answer: dict[str, Any] = {
        "ticker": result["ticker"],
        "classification": result["classification"],
        "currency": result["currency"],
        "price": price,
        "price_date": result["price_date"],
        "summary": summary,
        "by_month": [{"month": month, "amount": amount} for month, amount in sorted(by_month.items())],
        "income_checks": [check for check in result["checks"] if check["category"] == "income"],
        "fii_yield_on_nav_12m": (result.get("profile") or {}).get("yield_on_nav_12m"),
        "sources": result["sources"],
        "warnings": result["warnings"],
        "disclaimer": result["disclaimer"],
    }
    if shares and summary.get("total_12m"):
        answer["for_shares"] = {
            "shares": shares,
            "income_12m": summary["total_12m"] * shares,
            "income_monthly_average": summary["total_12m"] * shares / 12,
            "position_value": price * shares if price else None,
        }
    if monthly_income:
        # Same reasoning as the "magic number": shares = target / monthly payment,
        # capital = shares x price.
        monthly_payment = summary.get("monthly_payment_estimate")
        if monthly_payment:
            needed = indicators.shares_for_income(monthly_income, monthly_payment)
            answer["income_target"] = {
                "monthly_income": monthly_income,
                "payment_used": monthly_payment,
                "payment_basis": summary.get("monthly_payment_basis"),
                "shares_needed": needed,
                "capital_needed": needed * price if price else None,
            }
        else:
            answer["income_target"] = {"monthly_income": monthly_income, "error": "no dividends in the last 12 months"}
    return answer


def portfolio(path: str, sources: Sources, monthly_income_target: float | None = None) -> dict[str, Any]:
    from .portfolio import build_report, read_portfolio

    return build_report(read_portfolio(path), sources, analyze, monthly_income_target)


MAX_COMPARE = 6


def compare(tickers: list[str], sources: Sources) -> dict[str, Any]:
    """Analyze several assets; one bad ticker does not stop the others."""
    from .classify import UnknownTicker

    assets, errors = [], []
    for ticker in tickers[:MAX_COMPARE]:
        try:
            assets.append(analyze(ticker, sources))
        except (UnknownTicker, SourceError) as error:
            errors.append({"ticker": ticker, "message": str(error)})
    types = sorted({asset["classification"]["asset_type"] for asset in assets})
    if len(tickers) > MAX_COMPARE:
        errors.append({"ticker": None, "message": f"only the first {MAX_COMPARE} tickers were compared"})
    return {"assets": assets, "asset_types": types, "same_type": len(types) == 1, "errors": errors}


# Income tax on Brazilian fixed income falls from 22.5% (up to 180 days) to 15% (over 720 days).
FIXED_INCOME_TAX = {"up_to_180_days": 0.225, "over_720_days": 0.15}


def macro(sources: Sources) -> dict[str, Any]:
    snapshot = sources.bcb.snapshot()
    values = snapshot["values"]
    derived: dict[str, Any] = {}
    if "selic_target" in values and "ipca_12m" in values:
        selic, ipca = values["selic_target"]["value"] / 100, values["ipca_12m"]["value"] / 100
        # Ex-post real rate: today's Selic deflated by the inflation of the last 12 months.
        derived["real_rate_ex_post"] = (1 + selic) / (1 + ipca) - 1
    if "cdi_annual" in values:
        cdi = values["cdi_annual"]["value"] / 100
        derived["cdi_net_of_tax"] = {term: cdi * (1 - rate) for term, rate in FIXED_INCOME_TAX.items()}
        derived["fii_break_even_yield"] = cdi * (1 - FIXED_INCOME_TAX["over_720_days"])
    snapshot["derived"] = derived
    return snapshot
