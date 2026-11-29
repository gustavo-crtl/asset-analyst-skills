"""B3 official dividends (type, announced payments, cross-check) and bond ETFs."""

import pytest

from asset_analyst import indicators, service
from asset_analyst.analysis import is_bond_fund
from asset_analyst.net import SourceError
from asset_analyst.sources.b3 import parse_cash, parse_share_events
from conftest import FakeHttp, make_sources


def by_name(checks):
    return {check["criterion"]: check for check in checks}


# ---- parsing ---------------------------------------------------------------------

ROWS = [
    {"isinCode": "BRXXXXACNPR1", "rate": "0,50000000000", "lastDatePrior": "10/03/2026", "paymentDate": "20/03/2026", "label": "DIVIDENDO"},
    {"isinCode": "BRXXXXACNPR1", "rate": "0,20000000000", "lastDatePrior": "10/06/2026", "paymentDate": "20/12/2026", "label": "JRS CAP PROPRIO"},
    {"isinCode": "BRXXXXACNOR4", "rate": "9,00000000000", "lastDatePrior": "10/03/2026", "paymentDate": "20/03/2026", "label": "DIVIDENDO"},
    {"isinCode": "BRXXXXACNPR1", "rate": "", "lastDatePrior": "10/03/2026", "paymentDate": "", "label": "DIVIDENDO"},
]


def test_parse_keeps_only_the_share_class():
    events = parse_cash(ROWS, "BRXXXXACNPR1")
    assert [(event["type"], event["amount"]) for event in events] == [("dividend", 0.5), ("jcp", 0.2)]
    assert events[0]["record_date"] == "2026-03-10"


def test_share_event_factor_is_a_percentage():
    rows = [{"isinCode": "I", "factor": "3,00000000000", "lastDatePrior": "23/12/2025", "label": "BONIFICACAO"},
            {"isinCode": "I", "factor": "900,00000000000", "lastDatePrior": "01/01/2026", "label": "DESDOBRAMENTO"},
            {"isinCode": "I", "factor": "100,0", "lastDatePrior": "01/01/2026", "label": "CIS RED CAP"}]
    assert [event["multiplier"] for event in parse_share_events(rows, "I")] == [pytest.approx(1.03), pytest.approx(10.0)]


# ---- breakdown and cross-check --------------------------------------------------

def b3(events, share_events=()):
    return {"events": events, "share_events": list(share_events)}


def event(date, amount, kind="dividend", payment=None):
    return {"record_date": date, "payment_date": payment or date, "amount": amount, "type": kind}


def test_breakdown_by_type_and_announced():
    data = b3([event("2026-03-10", 0.5), event("2026-06-10", 0.2, "jcp", "2026-12-20"), event("2024-01-10", 9.0)])
    result = indicators.b3_dividends(data, "2026-11-27", 0.7)
    assert result["by_type_12m"] == {"dividend": 0.5, "jcp": 0.2}
    assert result["jcp_share_12m"] == pytest.approx(0.2 / 0.7)
    assert [item["amount"] for item in result["announced"]] == [0.2]
    assert result["matches_yahoo"] is True


def test_bonus_shares_adjust_older_payments():
    # 10% bonus after the first payment: Yahoo shows 1.00 / 1.10.
    data = b3([event("2026-03-10", 1.0)], [{"record_date": "2026-05-01", "multiplier": 1.10, "label": "BONIFICACAO"}])
    result = indicators.b3_dividends(data, "2026-11-27", 1.0 / 1.10)
    assert result["total_12m"] == pytest.approx(1.0 / 1.10)
    assert result["matches_yahoo"] is True


def test_gap_with_yahoo_is_flagged():
    result = indicators.b3_dividends(b3([event("2026-03-10", 1.0)]), "2026-11-27", 0.8)
    assert result["matches_yahoo"] is False
    assert result["yahoo_gap"] == pytest.approx(-0.2)


def test_amortization_is_not_income():
    data = b3([event("2026-03-10", 1.0, "income"), event("2026-04-10", 5.0, "amortization")])
    result = indicators.b3_dividends(data, "2026-11-27", 1.0)
    assert result["total_12m"] == 1.0
    assert result["amortization_12m"] == 5.0


# ---- recorded answers ---------------------------------------------------------------

@pytest.fixture(scope="module")
def petr4():
    return service.analyze("PETR4", make_sources())


def test_petr4_splits_jcp_and_announced(petr4):
    result = petr4["dividends"]["b3"]
    assert result["matches_yahoo"] is True
    assert 0 < result["jcp_share_12m"] < 1
    assert result["announced"], "Petrobras had payments announced for December"
    assert any("JCP" in topic for topic in petr4["context_to_search"])
    assert any(source["data"] == "b3_dividends" for source in petr4["sources"])


def test_itub4_bonus_matches_yahoo(sources):
    result = service.analyze("ITUB4", sources)["dividends"]["b3"]
    assert any(item["label"] == "BONIFICACAO" for item in result["share_events"])
    assert result["matches_yahoo"] is True


def test_fii_uses_fund_endpoint(sources):
    result = service.analyze("MXRF11", sources)["dividends"]["b3"]
    assert set(result["by_type_12m"]) == {"income"}
    assert result["jcp_share_12m"] == 0


def test_b3_failure_is_only_a_warning():
    http = FakeHttp({"sistemaswebb3-listados": SourceError("B3 (empresas listadas)", "HTTP 503", 503)})
    result = service.analyze("PETR4", make_sources(http))
    assert "b3" not in result["dividends"]
    assert result["dividends"]["total_12m"] > 0  # Yahoo still gives the history
    assert any("503" in warning for warning in result["warnings"])


# ---- bond ETFs ------------------------------------------------------------------------

@pytest.mark.parametrize("category, bond", [
    ("Ultrashort Bond", True), ("Long Government", True), ("Muni National Interm", True),
    ("Large Value", False), (None, False),
])
def test_bond_category(category, bond):
    assert is_bond_fund({"category": category}) is bond


def test_tflo_is_a_bond_etf():
    result = service.analyze("TFLO", make_sources())
    assert result["profile"]["fixed_income"] is True
    trend = by_name(result["checks"])["price_above_sma200"]
    assert trend["status"] == "info"
    assert "trend" not in result["scores"]  # the only scored trend check became info
    assert any("duration" in topic for topic in result["context_to_search"])
    assert by_name(result["checks"])["volatility_12m"]["rule"] == "annualized volatility: good <= 6%, neutral <= 12%"


def test_equity_etf_keeps_trend(sources):
    result = service.analyze("SCHD", sources)
    assert by_name(result["checks"])["price_above_sma200"]["status"] != "info"
    assert not result["profile"].get("fixed_income")
