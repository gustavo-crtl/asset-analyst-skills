import json

import pytest
from conftest import FakeHttp, make_sources

import mcp_server
from asset_analyst import service
from asset_analyst.cache import Cache, CachedFetcher
from asset_analyst.net import SourceError
from asset_analyst.sources.sec import SecClient

CONTACT = "Test Client test@example.com"
TICKERS = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, "1": {"cik_str": 1067983, "ticker": "BRK-B", "title": "Berkshire"}}


def submissions(*rows):
    form, filed, period = zip(*rows)
    return {"filings": {"recent": {"form": form, "filingDate": filed, "reportDate": period,
                                   "accessionNumber": ["0000320193-26-000026"] * len(rows), "primaryDocument": ["doc.htm"] * len(rows)}}}


FILINGS = submissions(("424B2", "2026-11-20", ""), ("10-K", "2026-11-03", "2026-09-26"), ("10-Q", "2026-07-31", "2026-06-27"),
                      ("10-K", "2025-10-31", "2025-09-27"), ("S-1", "2020-01-02", ""))


def fact(start, end, value, filed="2026-11-03", form="10-K"):
    return {"start": start, "end": end, "val": value, "filed": filed, "form": form}


FACTS = {"facts": {"us-gaap": {
    "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
        fact("2024-09-29", "2025-09-27", 390, "2025-10-31"), fact("2024-09-29", "2025-09-27", 400),  # restated
        fact("2025-09-28", "2026-09-26", 440), fact("2026-03-29", "2026-06-27", 100, "2026-07-31", "10-Q"),
        fact("2025-09-28", "2026-06-27", 330, "2026-07-31", "10-Q"),  # nine months: neither a year nor a quarter
    ]}},
    "Revenues": {"units": {"USD": [fact("2017-10-01", "2018-09-29", 265, "2018-11-05")]}},  # tag no longer used
    "NetIncomeLoss": {"units": {"USD": [fact("2024-09-29", "2025-09-27", -5), fact("2025-09-28", "2026-09-26", 130)]}},
}}}


class HeaderHttp(FakeHttp):
    def __init__(self, overrides):
        super().__init__(overrides)
        self.headers = []

    def get(self, url, source, headers=None):
        self.headers.append((url, headers))
        return super().get(url, source, headers)


def answers(**changes):
    parts = {"company_tickers": TICKERS, "submissions/CIK": FILINGS, "companyfacts/CIK": FACTS, **changes}
    return {key: value if isinstance(value, Exception) else json.dumps(value).encode() for key, value in parts.items()}


def client(http=None, user_agent=CONTACT):
    return SecClient(CachedFetcher(http or FakeHttp(answers()), Cache(enabled=False)), user_agent, min_interval=0)


def test_latest_filings_have_dates_and_links():
    company = client().company("AAPL")
    assert company["latest_annual"] == {
        "form": "10-K", "filed": "2026-11-03", "period_end": "2026-09-26",
        "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/doc.htm"}
    assert company["latest_quarterly"]["filed"] == "2026-07-31"
    assert company["latest_prospectus"]["form"] == "S-1"  # not the 424B2 of a structured note
    assert company["as_of"] == "2026-11-03"


def test_reported_figures():
    company = client().company("AAPL")
    year, quarter = company["revenue"]["annual"], company["revenue"]["quarter"]
    assert (year["value"], year["end"], year["currency"]) == (440, "2026-09-26", "USD")
    assert year["change"] == pytest.approx(0.10)  # against the restated 400
    assert (quarter["value"], quarter["change"]) == (100, None)
    assert company["net_income"]["annual"]["change"] is None  # the year before was a loss


def test_total_revenue_wins_over_contract_revenue_for_the_same_period():
    facts = {"facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [fact("2025-01-01", "2025-12-31", 74)]}},
        "Revenues": {"units": {"USD": [fact("2025-01-01", "2025-12-31", 105)]}}}}}
    assert client(FakeHttp(answers(**{"companyfacts/CIK": facts}))).company("BRK.B")["revenue"]["annual"]["value"] == 105


def test_recent_ipo_without_structured_data():
    http = FakeHttp(answers(**{"companyfacts/CIK": SourceError("SEC EDGAR", "HTTP 404", 404),
                               "submissions/CIK": submissions(("424B4", "2026-11-19", ""), ("S-1/A", "2026-11-20", ""))}))
    company = client(http).company("AAPL")
    assert company["latest_prospectus"]["form"] == "424B4"
    assert company["latest_annual"] is None and company["revenue"] is None and company["as_of"] is None


def test_contact_goes_only_to_the_sec(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", CONTACT)
    http = HeaderHttp(answers())
    result = service.analyze("AAPL", make_sources(http))
    for url, headers in http.headers:
        assert (headers == {"User-Agent": CONTACT}) == ("sec.gov" in url)
    assert result["official_filings"]["cik"] == 320193
    assert {"data": "official_filings", "source": "SEC EDGAR", "date": "2026-11-03"} in result["sources"]
    assert CONTACT not in json.dumps(result)


def test_without_contact_there_is_a_warning_and_no_request(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    http = FakeHttp()
    result = service.analyze("AAPL", make_sources(http))
    assert result["official_filings"] is None
    assert any("SEC_USER_AGENT" in warning for warning in result["warnings"])
    assert not [url for url in http.calls if "sec.gov" in url]


@pytest.mark.parametrize("contact", ["Jane\r\nX-Header: 1", "José jose@example.com"])
def test_invalid_contact_is_refused_without_repeating_it(contact):
    with pytest.raises(SourceError) as error:
        client(user_agent=contact).company("AAPL")
    assert contact not in str(error.value)


@pytest.mark.parametrize("change", [{"company_tickers": [1]}, {"submissions/CIK": {}}, {"company_tickers": {}},
                                    {"submissions/CIK": SourceError("SEC EDGAR", "HTTP 403", 403)}])
def test_bad_answers_are_source_errors(change):
    with pytest.raises(SourceError):
        client(FakeHttp(answers(**change))).company("AAPL")


def test_refused_access_points_to_the_contact():
    http = FakeHttp(answers(company_tickers=SourceError("SEC EDGAR", "HTTP 403", 403)))
    with pytest.raises(SourceError, match="contact e-mail"):
        client(http).company("AAPL")


def test_quick_look_includes_the_filings(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", CONTACT)
    assert mcp_server.quick_look("AAPL", make_sources(FakeHttp(answers())))["official_filings"]["revenue"]
