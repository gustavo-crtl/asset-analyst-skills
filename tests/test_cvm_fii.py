import pytest
from conftest import FakeHttp, make_sources

from asset_analyst.net import SourceError
from asset_analyst.sources.cvm_fii import _latest_versions


def test_report_has_official_nav_holders_and_yield(sources):
    report = sources.cvm.report("MXRF11")
    assert report["isin"] == "BRMXRFCTF008"
    assert report["nav_per_share"] == pytest.approx(9.16, abs=0.05)
    assert report["holders"] > 1_000_000
    assert 0 < report["dividend_yield_month"] < 0.05
    assert len(report["dividend_yield_history"]) == 12
    assert report["source"].startswith("CVM")


def test_composition_separates_paper_and_brick_funds(sources):
    paper = sources.cvm.report("MXRF11")["composition"]
    brick = sources.cvm.report("HGLG11")["composition"]
    assert paper["cri"] > paper["real_estate"]
    assert brick["real_estate"] > brick["cri"]


def test_unknown_fund_returns_none(sources):
    assert sources.cvm.report("PETR11") is None
    assert not sources.cvm.is_fii("PETR11")
    assert sources.cvm.is_fii("hglg11")


def test_newest_filing_version_wins():
    rows = [
        {"Data_Referencia": "2026-10-01", "Versao": "1", "v": "old"},
        {"Data_Referencia": "2026-10-01", "Versao": "2", "v": "new"},
        {"Data_Referencia": "2026-09-01", "Versao": "1", "v": "sep"},
    ]
    best = _latest_versions(rows)
    assert best["2026-10-01"]["v"] == "new"
    assert best["2026-09-01"]["v"] == "sep"


def test_missing_current_year_falls_back_to_previous_year():
    http = FakeHttp({"inf_mensal_fii_2026.zip": SourceError("CVM", "HTTP 404", 404)})
    report = make_sources(http).cvm.report("MXRF11")
    assert report["reference_month"].startswith("2025-12")


def test_other_failures_are_raised():
    http = FakeHttp({"inf_mensal_fii_2026.zip": SourceError("CVM", "HTTP 500", 500)})
    with pytest.raises(SourceError):
        make_sources(http).cvm.report("MXRF11")
