import json

from conftest import FakeHttp, make_sources


def test_macro_snapshot_has_every_series(sources):
    snapshot = sources.bcb.snapshot()
    assert snapshot["errors"] == []
    assert set(snapshot["values"]) == {"selic_target", "cdi_annual", "ipca_month", "ipca_12m", "usd_brl"}
    assert 0 < snapshot["values"]["selic_target"]["value"] < 30
    assert snapshot["values"]["usd_brl"]["unit"] == "R$ por US$"


def test_future_dates_are_dropped():
    answer = json.dumps([
        {"data": "27/11/2026", "valor": "13.75"},
        {"data": "09/12/2026", "valor": "14.00"},
    ]).encode()
    sources = make_sources(FakeHttp({"bcdata.sgs.432": answer}))
    latest = sources.bcb.latest("selic_target")
    assert latest["date"] == "2026-11-27" and latest["value"] == 13.75


def test_failed_series_becomes_an_error_entry():
    from asset_analyst.net import SourceError

    sources = make_sources(FakeHttp({"bcdata.sgs.433": SourceError("BCB", "HTTP 500", 500)}))
    snapshot = sources.bcb.snapshot()
    assert "ipca_month" not in snapshot["values"]
    assert len(snapshot["errors"]) == 1


def test_coin_id_prefers_best_ranked_exact_symbol():
    answer = json.dumps({"coins": [
        {"id": "sol-fake", "symbol": "SOL", "market_cap_rank": 3000},
        {"id": "solana", "symbol": "SOL", "market_cap_rank": 7},
        {"id": "solana-name-service", "symbol": "SNS", "market_cap_rank": 900},
    ]}).encode()
    sources = make_sources(FakeHttp({"/search?query=SOL": answer}))
    assert sources.coingecko.coin_id("SOL") == "solana"


def test_bitcoin_market_in_brl(sources):
    market = sources.coingecko.market(sources.coingecko.coin_id("BTC"))
    assert market["id"] == "bitcoin"
    assert market["currency"] == "BRL"
    assert market["price"] > 0
