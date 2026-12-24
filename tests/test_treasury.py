import datetime as dt

import pytest
from conftest import FakeHttp, make_sources

from asset_analyst import service
from asset_analyst.analysis import analyze
from asset_analyst.cache import Cache, CachedFetcher
from asset_analyst.checks.funds import treasury_reference
from asset_analyst.net import SourceError
from asset_analyst.sources.treasury import TreasuryClient

HEADER = 'Date,"1 Mo","3 Mo","2 Yr","5 Yr","10 Yr","20 Yr","30 Yr"\n'
CSV = (HEADER + "12/01/2026,9,9,9,9,9,9,9\n11/27/2026,4.30,4.40,4.70,4.80,5.00,5.40,5.35\n"
       "11/25/2026,1,1,1,1,1,1,1\n").encode()
CURVE = {"date": "2026-11-27", "yields": {"3m": 0.044, "2y": 0.047, "5y": 0.048, "20y": 0.054}, "source": "US Treasury"}


def client(overrides, today=dt.date(2026, 11, 28)):
    return TreasuryClient(CachedFetcher(FakeHttp(overrides), Cache(enabled=False)), today)


def test_curve_uses_the_latest_day_up_to_today():
    curve = client({"daily-treasury-rates": CSV}).curve()
    assert curve["date"] == "2026-11-27"
    assert curve["yields"]["3m"] == pytest.approx(0.044) and curve["yields"]["20y"] == pytest.approx(0.054)


@pytest.mark.parametrize("new_year", [SourceError("US Treasury", "HTTP 404", 404), HEADER.encode()])
def test_first_days_of_january_use_the_previous_year(new_year):
    curve = client({"csv/2027/": new_year, "csv/2026/": CSV}, dt.date(2027, 1, 1)).curve()
    assert curve["date"] == "2026-12-01"


@pytest.mark.parametrize("answer", [b"<!doctype html>\n<html></html>", b"Date,3 Mo\nyesterday,4\n", b"Date,3 Mo\n11/27/2026,n/a\n"])
def test_unexpected_answers_are_source_errors(answer):
    with pytest.raises(SourceError):
        client({"daily-treasury-rates": answer}).curve()


@pytest.mark.parametrize("category, tenor", [
    ("Ultrashort Bond", "3m"), ("Short-Term Bond", "2y"), ("Intermediate Core Bond", "5y"),
    ("Long Government", "20y"), ("High Yield Bond", "5y"), (None, "5y"),
])
def test_tenor_follows_the_category(category, tenor):
    assert treasury_reference(category, {"yield_12m": 0.05}, CURVE)["tenor"] == tenor


def test_gap_and_notes():
    muni = treasury_reference("Muni National Interm", {"yield_12m": 0.033}, CURVE)
    assert muni["fund_yield_minus_treasury"] == pytest.approx(-0.015)
    assert "municipal" in muni["note"]
    assert treasury_reference("Ultrashort Bond", {}, CURVE)["fund_yield_minus_treasury"] is None


def _bond_bundle(http):
    """SCHD's recorded answers with a bond category."""
    bundle = service.fetch("SCHD", make_sources(http))
    bundle["fundamentals"]["category"] = "Long Government"
    return bundle


def test_bond_etf_gets_an_unscored_check(monkeypatch):
    bundle = _bond_bundle(FakeHttp())
    without = analyze(bundle)
    monkeypatch.setattr(service, "fetch", lambda ticker, sources: bundle)
    result = service.analyze("SCHD", make_sources(FakeHttp({"daily-treasury-rates": CSV})))
    check = next(check for check in result["checks"] if check["criterion"] == "yield_minus_treasury")
    assert check["status"] == "info" and result["scores"] == without["scores"]
    assert result["profile"]["treasury"]["tenor"] == "20y"
    assert any(source["data"] == "treasury" and source["date"] == "2026-11-27" for source in result["sources"])


def test_treasury_failure_is_a_warning(monkeypatch):
    bundle = _bond_bundle(FakeHttp())
    monkeypatch.setattr(service, "fetch", lambda ticker, sources: bundle)
    result = service.analyze("SCHD", make_sources(FakeHttp({"daily-treasury-rates": SourceError("US Treasury", "HTTP 500", 500)})))
    assert "US Treasury: HTTP 500" in result["warnings"] and "treasury" not in result["profile"]


def test_stock_etf_does_not_ask_the_treasury():
    http = FakeHttp()
    service.analyze("SCHD", make_sources(http))
    assert not [url for url in http.calls if "treasury" in url]
