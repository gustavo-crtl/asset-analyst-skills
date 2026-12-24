"""SEC EDGAR: official filings and reported revenue and income of US-listed companies.

The SEC asks automated clients to identify themselves with a name and a contact
e-mail, so this source works only when the user sets SEC_USER_AGENT. The value
goes to the SEC and nowhere else: it is never logged, cached or put in the output.
"""

from __future__ import annotations

import datetime as dt
import os
import time
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "SEC EDGAR"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
DOCUMENT_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
TICKERS_TTL = 7 * 24 * 3600
FILINGS_TTL = 12 * 3600
MIN_INTERVAL = 0.12  # seconds between requests; the SEC allows 10 per second

ANNUAL_FORMS = ("10-K", "20-F", "40-F")
QUARTERLY_FORMS = ("10-Q",)
# 424B2, B3 and B5 are left out: banks file them daily for structured notes.
FINAL_PROSPECTUS = ("424B4", "424B1")
DRAFT_PROSPECTUS = ("S-1", "S-1/A", "F-1", "F-1/A")

# Total first: Berkshire reports contract revenue as only a part of `Revenues`.
REVENUE_TAGS = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "RevenuesNetOfInterestExpense")
INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
YEAR_DAYS, QUARTER_DAYS = (350, 380), (80, 100)


class SecClient:
    def __init__(self, fetcher: CachedFetcher, user_agent: str | None = None, min_interval: float = MIN_INTERVAL):
        self.fetcher = fetcher
        self.user_agent = (user_agent if user_agent is not None else os.environ.get("SEC_USER_AGENT", "")).strip()
        self.min_interval = min_interval
        self._last_request = 0.0

    def _get(self, url: str, ttl: float) -> dict:
        if not self.user_agent:
            raise SourceError(SOURCE, "official filings skipped; set SEC_USER_AGENT to 'your name your@email' to include them")
        if not (self.user_agent.isascii() and self.user_agent.isprintable()):
            raise SourceError(SOURCE, "SEC_USER_AGENT must be one line of plain ASCII text")
        time.sleep(max(0.0, self._last_request + self.min_interval - time.monotonic()))
        self._last_request = time.monotonic()
        try:
            payload = self.fetcher.get_json(url, SOURCE, ttl, headers={"User-Agent": self.user_agent})
        except SourceError as error:
            if error.status == 403:
                raise SourceError(SOURCE, "access refused (HTTP 403); check that SEC_USER_AGENT has a name and a contact e-mail", 403) from error
            raise
        if not isinstance(payload, dict):
            raise SourceError(SOURCE, "unexpected answer")
        return payload

    def cik(self, ticker: str) -> int | None:
        wanted = ticker.upper().replace(".", "-")  # the SEC writes BRK-B
        for row in self._get(TICKERS_URL, TICKERS_TTL).values():
            if row["ticker"].upper() == wanted:
                return int(row["cik_str"])
        return None

    def company(self, ticker: str) -> dict[str, Any]:
        try:
            cik = self.cik(ticker)
            if cik is None:
                raise SourceError(SOURCE, f"{ticker} is not in the SEC ticker list", 404)
            filings = _filings(self._get(SUBMISSIONS_URL.format(cik=cik), FILINGS_TTL), cik)
            result: dict[str, Any] = {
                "cik": cik, "latest_annual": _latest(filings, ANNUAL_FORMS), "latest_quarterly": _latest(filings, QUARTERLY_FORMS),
                "latest_prospectus": _latest(filings, FINAL_PROSPECTUS) or _latest(filings, DRAFT_PROSPECTUS),
                "revenue": None, "net_income": None, "source": SOURCE,
            }
            dates = [result[key]["filed"] for key in ("latest_annual", "latest_quarterly") if result[key]]
            result["as_of"] = max(dates, default=None)
            try:
                facts = self._get(FACTS_URL.format(cik=cik), FILINGS_TTL).get("facts", {}).get("us-gaap", {})
            except SourceError as error:
                if error.status != 404:
                    raise
                facts = {}  # no structured data yet, common right after an IPO
            result["revenue"] = _reported(facts, REVENUE_TAGS)
            result["net_income"] = _reported(facts, INCOME_TAGS)
            return result
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
            raise SourceError(SOURCE, "unexpected answer") from error


def _filings(submissions: dict, cik: int) -> list[dict[str, Any]]:
    recent = submissions["filings"]["recent"]
    rows = zip(recent["form"], recent["filingDate"], recent["reportDate"], recent["accessionNumber"], recent["primaryDocument"])
    return [{
        "form": form, "filed": filed, "period_end": period or None,
        "url": DOCUMENT_URL.format(cik=cik, accession=accession.replace("-", ""), document=document),
    } for form, filed, period, accession, document in rows]


def _latest(filings: list[dict], forms: tuple[str, ...]) -> dict | None:
    return max((filing for filing in filings if filing["form"] in forms), key=lambda filing: filing["filed"], default=None)


def _days(fact: dict) -> int:
    return (dt.date.fromisoformat(fact["end"]) - dt.date.fromisoformat(fact["start"])).days


def _reported(facts: dict, tags: tuple[str, ...]) -> dict[str, Any] | None:
    """Latest full year (with the year before) and latest quarter of one line item."""
    year = _newest(facts, tags, YEAR_DAYS)
    quarter = _newest(facts, tags, QUARTER_DAYS)
    return {"annual": year, "quarter": quarter} if year or quarter else None


def _newest(facts: dict, tags: tuple[str, ...], days: tuple[int, int]) -> dict[str, Any] | None:
    """Companies change tags over the years: the most recent period wins, and
    on a tie the earlier tag in `tags`."""
    best: tuple[str, str, str, list[dict]] | None = None
    for tag in tags:
        for currency, points in (facts.get(tag, {}).get("units") or {}).items():
            matching = [point for point in points if point.get("start") and days[0] <= _days(point) <= days[1]]
            end = max((point["end"] for point in matching), default=None)
            if end and (best is None or end > best[0]):
                best = (end, tag, currency, matching)
    if best is None:
        return None
    end, tag, currency, points = best
    current = _as_last_filed(points, end)
    answer = {"value": current["val"], "currency": currency, "start": current["start"], "end": end,
              "form": current["form"], "filed": current["filed"], "tag": tag, "change": None}
    # Same period one year earlier; 52/53-week years move the date by some days.
    target = dt.date.fromisoformat(end) - dt.timedelta(days=365)
    ends = {point["end"] for point in points if abs((dt.date.fromisoformat(point["end"]) - target).days) <= 10}
    if ends:
        previous = _as_last_filed(points, max(ends))["val"]
        if previous > 0:  # growth from a loss has no meaning
            answer["change"] = current["val"] / previous - 1
    return answer


def _as_last_filed(points: list[dict], end: str) -> dict:
    """A later filing may restate the same period; the last one counts."""
    return max((point for point in points if point["end"] == end), key=lambda point: point["filed"])
