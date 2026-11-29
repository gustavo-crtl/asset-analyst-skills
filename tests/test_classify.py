import pytest

from asset_analyst import classify as kinds
from asset_analyst.classify import UnknownTicker, classify, normalize


@pytest.mark.parametrize(
    "ticker, expected",
    [
        ("PETR4", kinds.BR_STOCK),
        ("TAEE11", kinds.BR_STOCK),  # unit: ends in 11 but is a company
        ("MXRF11", kinds.FII),
        ("HGLG11", kinds.FII),
        ("BOVA11", kinds.BR_ETF),  # Yahoo calls it EQUITY
        ("AAPL34", kinds.BDR),
        ("AAPL", kinds.US_STOCK),
        ("SCHD", kinds.US_ETF),
        ("BTC", kinds.CRYPTO),
    ],
)
def test_asset_types(sources, ticker, expected):
    assert classify(ticker, sources.yahoo, sources.cvm).asset_type == expected


def test_bdr_knows_its_origin(sources):
    found = classify("AAPL34", sources.yahoo, sources.cvm)
    assert found.underlying == "AAPL"
    assert found.yahoo_symbol == "AAPL34.SA"


@pytest.mark.parametrize(
    "raw, clean",
    [("petr4", "PETR4"), ("PETR4F", "PETR4"), ("MXRF11.SA", "MXRF11"), ("btc-usd", "BTC"), (" aapl ", "AAPL")],
)
def test_normalize(raw, clean):
    assert normalize(raw) == clean


def test_unknown_b3_ticker(sources):
    with pytest.raises(UnknownTicker, match="XXXX3"):
        classify("XXXX3", sources.yahoo, sources.cvm)


def test_empty_ticker(sources):
    with pytest.raises(UnknownTicker):
        classify("  ", sources.yahoo, sources.cvm)
