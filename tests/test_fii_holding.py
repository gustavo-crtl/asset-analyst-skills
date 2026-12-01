"""v0.3.2: FIIs that hold many FII shares may be holding structures (GARE11)."""

from asset_analyst.analysis import FII_HOLDING_TOPIC, analyze
from asset_analyst.checks.fii import FUND_OF_FUNDS, fii_profile
from conftest import make_sources

# GARE11 in the CVM report of October 2026: shares of FIIs it controls own most buildings.
GARE11_COMPOSITION = {
    "real_estate": 429_100_000.0,
    "cri": 198_272_156.61,
    "lci": 0,
    "fii_shares": 1_707_083_589.55,
    "real_estate_companies": 0,
    "cash_and_fixed_income": 88_571_872.09,
}


def test_many_fii_shares_add_a_note_to_the_kind():
    profile = fii_profile({"composition": GARE11_COMPOSITION})
    assert profile["kind"] == FUND_OF_FUNDS  # the 50% rule stays
    assert "70%" in profile["kind_note"] and "management report" in profile["kind_note"]


def test_few_fii_shares_have_no_note():
    profile = fii_profile({"composition": {"real_estate": 80, "fii_shares": 20}})
    assert profile["kind_note"] is None


def test_note_starts_at_30_percent():
    assert fii_profile({"composition": {"real_estate": 70, "fii_shares": 30}})["kind_note"]


def test_without_composition_there_is_no_note():
    assert fii_profile({"management": "Ativa"})["kind_note"] is None


def test_context_agent_is_asked_to_check_the_structure():
    sources = make_sources()
    bundle = {
        "ticker": "GARE11",
        "classification": {"ticker": "GARE11", "asset_type": "fii", "yahoo_symbol": "GARE11.SA"},
        "market": sources.yahoo.chart("GARE11.SA"),
        "fii_report": {"composition": GARE11_COMPOSITION, "source": "CVM"},
        "warnings": [],
    }
    result = analyze(bundle)
    assert result["profile"]["kind_note"]
    assert FII_HOLDING_TOPIC in result["context_to_search"]
