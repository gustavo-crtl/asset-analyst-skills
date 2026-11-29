import json

import pytest
from conftest import FakeHttp, make_sources

import aa
from asset_analyst import service
from asset_analyst.net import SourceError


def test_fii_bundle_has_official_report(sources):
    bundle = service.fetch("MXRF11", sources)
    assert bundle["warnings"] == []
    assert bundle["classification"]["asset_type"] == "fii"
    assert bundle["fii_report"]["nav_per_share"] > 0
    assert len(bundle["market"]["dividends"]) == 24  # two years of monthly income


def test_bdr_bundle_has_origin_fundamentals_and_fx(sources):
    bundle = service.fetch("AAPL34", sources)
    assert bundle["underlying"]["currency"] == "USD"
    assert bundle["fx_usd_brl"]["value"] > 0


def test_crypto_bundle_has_coingecko_market(sources):
    bundle = service.fetch("BTC", sources)
    assert "fundamentals" not in bundle
    assert bundle["crypto_market"]["id"] == "bitcoin"


def test_secondary_failure_becomes_a_warning():
    sources = make_sources(FakeHttp({"bcdata.sgs.10813": SourceError("BCB", "HTTP 500", 500)}))
    bundle = service.fetch("AAPL", sources)
    assert "fx_usd_brl" not in bundle
    assert bundle["warnings"] == ["BCB: HTTP 500"]


def test_brapi_replaces_yahoo_prices_when_token_is_set():
    brapi_answer = json.dumps({"results": [{
        "symbol": "PETR4", "currency": "BRL", "regularMarketPrice": 42.0,
        "historicalDataPrice": [{"date": 1764590400, "close": 42.0, "volume": 10}],
    }]}).encode()
    http = FakeHttp({"/v8/finance/chart/PETR4.SA": SourceError("Yahoo Finance", "HTTP 500", 500), "brapi.dev": brapi_answer})
    sources = make_sources(http)
    sources.brapi.token = "secret-token"
    bundle = service.fetch("PETR4", sources)
    assert bundle["market"]["source"] == "brapi.dev"
    assert "brapi.dev" in bundle["warnings"][0]


def test_brapi_errors_never_show_the_token():
    http = FakeHttp({"brapi.dev": SourceError("brapi.dev", "HTTP 401 for https://brapi.dev/?token=secret-token", 401)})
    sources = make_sources(http)
    sources.brapi.token = "secret-token"
    with pytest.raises(SourceError) as error:
        sources.brapi.quote("WEGE3")
    assert "secret-token" not in str(error.value)
    assert error.value.status == 401


def test_cli_fetch_summarizes_prices(sources):
    code, payload = aa.run(["fetch", "PETR4"], sources)
    assert code == 0
    assert payload["market"]["prices"]["count"] > 200


def test_cli_full_keeps_every_price(sources):
    code, payload = aa.run(["fetch", "PETR4", "--full"], sources)
    assert isinstance(payload["market"]["prices"], list)


def test_cli_unknown_ticker_exit_code(sources):
    code, payload = aa.run(["fetch", "XXXX3"], sources)
    assert code == 2 and payload["error"] == "unknown_ticker"


def test_cli_source_failure_exit_code():
    sources = make_sources(FakeHttp({"quoteSummary": SourceError("Yahoo Finance", "HTTP 500", 500)}))
    code, payload = aa.run(["classify", "PETR4"], sources)
    assert code == 3 and payload["source"] == "Yahoo Finance"


def test_cli_macro(sources):
    code, payload = aa.run(["macro"], sources)
    assert code == 0 and payload["values"]["cdi_annual"]["value"] > 0


def test_cli_out_saves_full_json_and_prints_a_receipt(sources, tmp_path):
    target = tmp_path / "reports" / "data" / "PETR4.json"
    code, receipt = aa.run(["analyze", "PETR4", "--out", str(target)], sources)
    assert code == 0 and receipt["saved_to"] == str(target.resolve())
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["ticker"] == "PETR4" and saved["checks"]


def test_cli_out_is_not_written_on_error(sources, tmp_path):
    target = tmp_path / "x.json"
    code, payload = aa.run(["analyze", "XXXX3", "--out", str(target)], sources)
    assert code == 2 and payload["error"] == "unknown_ticker"
    assert not target.exists()
