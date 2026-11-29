"""B3 listed-company pages: official cash dividends of stocks and FIIs.

These are the JSON endpoints behind b3.com.br's "empresas listadas" pages.
They are public and need no key, but they are not a documented API.

What they add to Yahoo: the type of each payment (dividend, JCP or FII
income), the record date ("data com"), payments already announced but not yet
paid, and stock events (bonus shares, splits). They cover only about the last
12 months, so Yahoo stays the source of the 24-month history and growth.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "B3 (empresas listadas)"
BASE = "https://sistemaswebb3-listados.b3.com.br"
COMPANY_URL = BASE + "/listedCompaniesProxy/CompanyCall/GetListedSupplementCompany/{query}"
DETAIL_URL = BASE + "/listedCompaniesProxy/CompanyCall/GetDetail/{query}"
FUND_URL = BASE + "/fundsProxy/fundsCall/GetListedSupplementFunds/{query}"
TTL = 12 * 3600
DETAIL_TTL = 30 * 86400  # ticker -> ISIN rarely changes
FII_TYPE = 7  # "typeFund" of real-estate funds in the B3 pages

PAYMENT_TYPES = {
    "DIVIDENDO": "dividend",
    "JRS CAP PROPRIO": "jcp",  # juros sobre capital próprio: income tax is withheld
    "RENDIMENTO": "income",  # FII income; some companies use the label too
    "AMORTIZACAO": "amortization",  # return of capital, not income
}
# Stock events that change the number of shares; Yahoo divides past
# dividends by them, so the B3 amounts must be adjusted the same way.
SHARE_EVENTS = {"BONIFICACAO", "DESDOBRAMENTO"}


def _query(payload: dict) -> str:
    return base64.b64encode(json.dumps(payload).encode()).decode()


def _number(text: str | None) -> float | None:
    if not text:
        return None
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _date(text: str | None) -> str | None:
    if not text:
        return None
    try:
        return dt.datetime.strptime(text, "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def parse_cash(rows: list[dict], isin: str) -> list[dict[str, Any]]:
    events = []
    for row in rows or []:
        if row.get("isinCode") != isin:
            continue
        amount = _number(row.get("rate"))
        record_date = _date(row.get("lastDatePrior"))
        if amount is None or record_date is None:
            continue
        label = (row.get("label") or "").strip().upper()
        events.append({
            "record_date": record_date,
            "payment_date": _date(row.get("paymentDate")),
            "amount": amount,
            "type": PAYMENT_TYPES.get(label, "other"),
            "label": label,
        })
    events.sort(key=lambda event: event["record_date"])
    return events


def parse_share_events(rows: list[dict], isin: str) -> list[dict[str, Any]]:
    """Bonus shares and splits. The factor is a percentage: 3 = 3% bonus,
    900 = a 1:10 split (nine new shares for each one held)."""
    events = []
    for row in rows or []:
        label = (row.get("label") or "").strip().upper()
        if row.get("isinCode") != isin or label not in SHARE_EVENTS:
            continue
        factor = _number(row.get("factor"))
        record_date = _date(row.get("lastDatePrior"))
        if factor and record_date:
            events.append({"record_date": record_date, "label": label, "multiplier": 1 + factor / 100})
    events.sort(key=lambda event: event["record_date"])
    return events


class B3Client:
    def __init__(self, fetcher: CachedFetcher):
        self.fetcher = fetcher

    def _get(self, url_template: str, payload: dict, ttl: float) -> Any:
        return self.fetcher.get_json(url_template.format(query=_query(payload)), SOURCE, ttl)

    def _company_isin(self, ticker: str, code_cvm: str) -> str | None:
        detail = self._get(DETAIL_URL, {"codeCVM": code_cvm, "language": "pt-br"}, DETAIL_TTL)
        for item in (detail or {}).get("otherCodes") or []:
            if item.get("code") == ticker:
                return item.get("isin")
        return None

    def stock_dividends(self, ticker: str) -> dict[str, Any]:
        answer = self._get(COMPANY_URL, {"issuingCompany": ticker[:4], "language": "pt-br"}, TTL)
        company = answer[0] if isinstance(answer, list) and answer else None
        if not company:
            raise SourceError(SOURCE, f"company not found: {ticker[:4]}", 404)
        isin = self._company_isin(ticker, company.get("codeCVM"))
        if not isin:
            raise SourceError(SOURCE, f"ISIN of {ticker} not found", 404)
        return self._result(ticker, isin, company)

    def fii_dividends(self, ticker: str) -> dict[str, Any]:
        fund = self._get(FUND_URL, {"cnpj": "0", "identifierFund": ticker[:4], "typeFund": FII_TYPE}, TTL)
        rows = (fund or {}).get("cashDividends") or []
        # A fund has one ISIN, BR + root + CTF + digits (MXRF11 -> BRMXRFCTF008).
        isins = {row.get("isinCode") for row in rows if (row.get("isinCode") or "").startswith(f"BR{ticker[:4]}CTF")}
        if not isins:
            raise SourceError(SOURCE, f"no payments found for {ticker}", 404)
        return self._result(ticker, sorted(isins)[0], fund)

    def _result(self, ticker: str, isin: str, payload: dict) -> dict[str, Any]:
        return {
            "ticker": ticker,
            "isin": isin,
            "events": parse_cash(payload.get("cashDividends"), isin),
            "share_events": parse_share_events(payload.get("stockDividends"), isin),
            "source": SOURCE,
            "as_of": dt.date.today().isoformat(),
        }
