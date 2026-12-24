"""Portfolio and income: read a CSV of holdings and measure the whole.

CSV columns (English or Portuguese names, comma or semicolon separated):

    ticker / ativo            required; free text for manual rows
    quantity / quantidade     number of shares (fractions allowed for crypto)
    average_price / preco_medio   optional, in the asset's currency
    manual_value / valor      for holdings without a ticker (CDB, cash): value in BRL
    type / tipo               optional for manual rows: fixed_income, cash or other

Holdings with a ticker are priced from the market; manual rows count in the
allocation but have no market data.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import indicators
from .checks import thresholds as limits
from .checks.base import higher_is_better, lower_is_better
from .classify import UnknownTicker
from .net import SourceError

HEADER_ALIASES = {
    "ticker": "ticker", "ativo": "ticker", "codigo": "ticker", "código": "ticker",
    "quantity": "quantity", "quantidade": "quantity", "qtd": "quantity", "cotas": "quantity",
    "average_price": "average_price", "preco_medio": "average_price", "preço_médio": "average_price", "pm": "average_price",
    "manual_value": "manual_value", "valor": "manual_value", "value": "manual_value",
    "type": "type", "tipo": "type",
}
MANUAL_TYPES = frozenset({"fixed_income", "cash", "other"})
TYPE_ALIASES = {"renda fixa": "fixed_income", "renda_fixa": "fixed_income", "caixa": "cash", "outros": "other", "outro": "other"}


class PortfolioError(ValueError):
    pass


@dataclass
class Holding:
    ticker: str
    quantity: float | None = None
    average_price: float | None = None
    manual_value: float | None = None
    manual_type: str | None = None

    @property
    def is_manual(self) -> bool:
        return self.manual_value is not None and not self.quantity


def _number(text: str | None, decimal_comma: bool) -> float | None:
    if text is None or not text.strip():
        return None
    cleaned = text.strip().replace("R$", "").replace("US$", "").replace("$", "").replace(" ", "")
    if decimal_comma:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError as error:
        raise PortfolioError(f"not a number: {text!r}") from error


def _manual_type(text: str | None) -> str | None:
    name = (text or "").strip().lower()
    return TYPE_ALIASES.get(name, name) or None


def parse_csv(text: str) -> list[Holding]:
    text = text.lstrip("﻿")  # Excel adds a byte order mark
    first_line = text.splitlines()[0] if text.strip() else ""
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    decimal_comma = delimiter == ";"  # the Brazilian Excel format
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    columns = {name: HEADER_ALIASES.get((name or "").strip().lower()) for name in reader.fieldnames or []}
    if "ticker" not in columns.values():
        raise PortfolioError("the CSV needs a 'ticker' (or 'ativo') column")

    merged: dict[str, Holding] = {}
    for line_number, row in enumerate(reader, start=2):
        values = {columns[name]: value for name, value in row.items() if columns.get(name)}
        ticker = (values.get("ticker") or "").strip()
        if not ticker:
            continue
        try:
            holding = Holding(
                ticker=ticker,
                quantity=_number(values.get("quantity"), decimal_comma),
                average_price=_number(values.get("average_price"), decimal_comma),
                manual_value=_number(values.get("manual_value"), decimal_comma),
                manual_type=_manual_type(values.get("type")),
            )
        except PortfolioError as error:
            raise PortfolioError(f"line {line_number}: {error}") from None
        if not holding.quantity and holding.manual_value is None:
            raise PortfolioError(f"line {line_number}: {ticker} needs a quantity or a manual value")
        key = ticker.upper()
        if key in merged and not holding.is_manual:
            merged[key] = _merge(merged[key], holding)
        else:
            merged[key] = holding
    if not merged:
        raise PortfolioError("the CSV has no holdings")
    return list(merged.values())


def _merge(first: Holding, second: Holding) -> Holding:
    """Same ticker twice (two brokers): add quantities, weight the average price."""
    quantity = (first.quantity or 0) + (second.quantity or 0)
    average = None
    if first.average_price and second.average_price and quantity:
        average = (first.average_price * first.quantity + second.average_price * second.quantity) / quantity
    return Holding(first.ticker, quantity, average)


def read_portfolio(path: str | Path) -> list[Holding]:
    file = Path(path)
    if not file.is_file():
        raise PortfolioError(f"file not found: {file}")
    raw = file.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")  # older Excel exports
    return parse_csv(text)


def _share(part: float, total: float) -> float:
    return part / total if total else 0.0


def _group(positions: list[dict], key: str, total: float) -> list[dict]:
    groups: dict[str, float] = {}
    for position in positions:
        if position.get("value_brl") is None:
            continue
        name = position.get(key) or "unknown"
        groups[name] = groups.get(name, 0) + position["value_brl"]
    return sorted(
        ({"name": name, "value_brl": value, "share": _share(value, total)} for name, value in groups.items()),
        key=lambda item: -item["value_brl"],
    )


def _sector(analysis: dict) -> str | None:
    kind = analysis["classification"]["asset_type"]
    if kind == "fii":
        profile = analysis.get("profile") or {}
        return f"FII {profile.get('kind') or ''}".strip()
    if kind in ("br_etf", "us_etf"):
        return "ETF"
    if kind == "crypto":
        return "crypto"
    return (analysis.get("fundamentals") or {}).get("sector")


def build_report(holdings: list[Holding], sources, analyze, monthly_income_target: float | None = None) -> dict[str, Any]:
    """`analyze` is service.analyze, injected to avoid a circular import."""
    errors: list[dict] = []
    positions: list[dict] = []
    rates = _RateBook(sources, errors)
    fx = rates.usd

    for holding in holdings:
        if holding.is_manual:
            positions.append({
                "ticker": holding.ticker, "asset_type": holding.manual_type if holding.manual_type in MANUAL_TYPES else "other",
                "manual": True, "value_brl": holding.manual_value, "currency": "BRL", "sector": "manual",
            })
            continue
        try:
            analysis = analyze(holding.ticker, sources)
        except (UnknownTicker, SourceError) as error:
            errors.append({"ticker": holding.ticker, "message": str(error)})
            continue
        positions.append(_position(holding, analysis, rates.to_brl(analysis.get("currency") or "BRL")))

    total = sum(position["value_brl"] for position in positions if position.get("value_brl") is not None)
    for position in positions:
        if position.get("value_brl") is not None:
            position["share"] = _share(position["value_brl"], total)
    positions.sort(key=lambda position: -(position.get("value_brl") or 0))

    income_monthly = sum(position.get("income_monthly_brl") or 0 for position in positions)
    priced_value = sum(position["value_brl"] for position in positions if position.get("income_monthly_brl") is not None)
    report = {
        "total_value_brl": total,
        "positions": positions,
        "allocation_by_type": _group(positions, "asset_type", total),
        "allocation_by_currency": _group(positions, "currency", total),
        "allocation_by_sector": _group(positions, "sector", total),
        "concentration": _concentration(positions),
        "income": {
            "monthly_brl": income_monthly,
            "yearly_brl": income_monthly * 12,
            "yield_on_value": _share(income_monthly * 12, priced_value) if priced_value else None,
            "note": "trailing 12 months of payments per share x quantity; a projection, not a promise",
        },
        "weighted_volatility": _weighted_volatility(positions),
        "points_of_attention": [
            {"ticker": position["ticker"], "criteria": position["attention"], "details": position["attention_details"]}
            for position in positions if position.get("attention")
        ],
        "usd_brl": fx,
        "fx_rates": rates.used,
        "errors": errors,
        "disclaimer": (
            "Educational analysis based on public data. It is not an investment recommendation "
            "and does not replace a licensed professional (in Brazil, CVM Resolution 20)."
        ),
    }
    if monthly_income_target:
        report["income_goal"] = income_goal(monthly_income_target, income_monthly, report["income"]["yield_on_value"], positions)
    return report


class _RateBook:
    """BRL value of each currency in the portfolio, fetched once per currency.

    USD comes from the Banco Central (official PTAX-based series); the others
    (EUR, JPY, GBp...) from Yahoo's currency pairs, as the BCB SGS has no
    simple daily series for each of them.
    """

    def __init__(self, sources, errors: list[dict]):
        self.sources = sources
        self.errors = errors
        self.used: dict[str, dict] = {}
        self._rates: dict[str, float | None] = {"BRL": 1.0}
        self.usd = None
        try:
            self.usd = sources.bcb.latest("usd_brl")
            self._rates["USD"] = self.usd["value"]
            self.used["USD"] = self.usd
        except SourceError as error:
            self._rates["USD"] = None
            errors.append({"ticker": None, "message": f"{error}; US$ holdings stay unconverted"})

    def to_brl(self, currency: str) -> float | None:
        if currency not in self._rates:
            try:
                rate = self.sources.yahoo.fx_rate(currency)
                self._rates[currency] = rate["value"]
                self.used[currency] = rate
            except SourceError as error:
                self._rates[currency] = None
                self.errors.append({"ticker": None, "message": f"{error}; {currency} holdings stay unconverted"})
        return self._rates[currency]


def _position(holding: Holding, analysis: dict, rate: float | None) -> dict:
    currency = analysis.get("currency") or "BRL"
    price = analysis.get("price")
    value = price * holding.quantity if price is not None else None
    dividends = analysis.get("dividends") or {}
    per_share_year = dividends.get("total_12m") or 0
    income_monthly = per_share_year * holding.quantity / 12 * rate if rate is not None else None
    position = {
        "ticker": analysis["ticker"],
        "name": analysis["classification"].get("name"),
        "asset_type": analysis["classification"]["asset_type"],
        "sector": _sector(analysis),
        "currency": currency,
        "quantity": holding.quantity,
        "price": price,
        "price_date": analysis.get("price_date"),
        "price_timezone": analysis.get("price_timezone"),
        "value": value,
        "value_brl": value * rate if value is not None and rate is not None else None,
        "income_monthly_brl": income_monthly,
        "dividend_yield_12m": dividends.get("yield_12m"),
        "volatility_annual": (analysis.get("technical") or {}).get("volatility_annual"),
        "magic_number": dividends.get("magic_number"),
        "monthly_payment_estimate": dividends.get("monthly_payment_estimate"),
        "monthly_payment_basis": dividends.get("monthly_payment_basis"),
        "scores": {name: item["score"] for name, item in (analysis.get("scores") or {}).items()},
        "attention": [check["criterion"] for check in analysis.get("checks") or [] if check["status"] == "attention"],
        # The reason travels with each criterion: "price_earnings" alone could
        # mean a high P/L or a loss, and the answer must not guess which.
        "attention_details": [
            {key: check.get(key) for key in ("criterion", "value", "rule", "note")}
            for check in analysis.get("checks") or [] if check["status"] == "attention"
        ],
        "fx_to_brl": rate,
    }
    if holding.average_price and price:
        position["average_price"] = holding.average_price
        position["gain"] = price / holding.average_price - 1
        position["yield_on_cost"] = per_share_year / holding.average_price
    if rate is None:
        position["warning"] = f"no {currency}/BRL rate; value left in {currency}"
    return position


def _concentration(positions: list[dict]) -> dict:
    priced = [position for position in positions if position.get("share") is not None]
    if not priced:
        return {}
    largest = max(priced, key=lambda position: position["share"])
    good, neutral = limits.PORTFOLIO["single_position_max"]
    top3 = sum(sorted((position["share"] for position in priced), reverse=True)[:3])
    return {
        "largest_position": {"ticker": largest["ticker"], "share": largest["share"],
                             "status": lower_is_better(largest["share"], good, neutral),
                             "rule": f"largest position: good <= {good:.0%}, neutral <= {neutral:.0%}"},
        "top3_share": top3,
        "positions": len(priced),
        "diversification_status": higher_is_better(len(priced), *limits.PORTFOLIO["positions"]),
        "diversification_rule": "number of holdings: good >= {}, neutral >= {}".format(*limits.PORTFOLIO["positions"]),
    }


def _weighted_volatility(positions: list[dict]) -> float | None:
    """Weighted average of each holding's volatility. It ignores correlation,
    so it overstates the real portfolio volatility; it is an upper bound."""
    weighted = [(position["share"], position["volatility_annual"]) for position in positions
                if position.get("share") and position.get("volatility_annual") is not None]
    weight = sum(share for share, _ in weighted)
    return sum(share * volatility for share, volatility in weighted) / weight if weight else None


def income_goal(target: float, current: float, portfolio_yield: float | None, positions: list[dict]) -> dict:
    """How far the portfolio is from a monthly income target, in BRL.

    For each monthly payer the report also gives the shares that alone would pay
    the target: target / last monthly payment, then x price for the capital.
    """
    gap = max(target - current, 0)
    goal: dict[str, Any] = {
        "target_monthly_brl": target,
        "current_monthly_brl": current,
        "progress": _share(current, target),
        "gap_monthly_brl": gap,
        "capital_needed_at_current_yield_brl": gap * 12 / portfolio_yield if portfolio_yield else None,
        "by_monthly_payer": [],
    }
    for position in positions:
        payment = position.get("monthly_payment_estimate")
        rate = position.get("fx_to_brl") if position.get("currency") != "BRL" else 1.0
        # magic_number is set only for assets that paid in 10+ of the last 12 months.
        if position.get("magic_number") and position.get("price") and payment and rate:
            # A US$ payer (TFLO) counts too: its payment is converted to BRL first.
            shares = indicators.shares_for_income(target, payment * rate)
            goal["by_monthly_payer"].append({
                "ticker": position["ticker"], "shares_needed": shares, "capital_brl": shares * position["price"] * rate,
                "monthly_payment_used": payment, "currency": position.get("currency"),
                "monthly_payment_brl": payment * rate, "basis": position.get("monthly_payment_basis"),
            })
    return goal
