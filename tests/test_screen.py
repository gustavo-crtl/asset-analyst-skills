import pytest
from conftest import TODAY, make_sources

import aa
from asset_analyst import screen


def run_screen(*args):
    return aa.run(["screen", *args, "--pause", "0"], make_sources())


def fake_result(ticker, asset_type="fii", kind="brick", scores=None, attention=()):
    checks = [{"criterion": "price_to_nav", "category": "valuation", "value": 0.95,
               "status": "attention" if "price_to_nav" in attention else "good"}]
    return {
        "ticker": ticker, "classification": {"asset_type": asset_type, "name": ticker},
        "profile": {"kind": kind, "segment": None}, "checks": checks,
        "scores": {category: {"score": value} for category, value in (scores or {}).items()},
        "price": 10.0, "currency": "BRL", "price_date": "2026-11-27",
        "dividends": {"yield_12m": 0.12}, "sources": [{"source": "Yahoo Finance", "date": "2026-11-27"}],
    }


def test_list_is_filtered_by_fii_kind():
    code, result = run_screen("MXRF11", "HGLG11", "--kind", "brick")
    assert code == 0
    assert [row["ticker"] for row in result["passed"]] == ["HGLG11"]
    assert result["excluded"] == [{"ticker": "MXRF11", "reasons": ["kind is paper, not brick"]}]
    assert result["passed"][0]["price_to_book"] > 0  # price over the official NAV
    for detail in result["passed"][0]["attention_details"]:
        assert detail["rule"]  # each attention item carries the rule that explains it


def test_result_is_alphabetical_whatever_the_input_order():
    result = screen.screen(["ZZZ11", "AAA11", "MMM11"], None, lambda ticker, sources: fake_result(ticker),
                           pause=0, progress=None)
    assert [row["ticker"] for row in result["passed"]] == ["AAA11", "MMM11", "ZZZ11"]


def test_min_score_and_no_attention_give_the_reason_for_each_exclusion():
    results = {
        "AAA11": fake_result("AAA11", scores={"income": 9.0}),
        "BBB11": fake_result("BBB11", scores={"income": 4.0}),
        "CCC11": fake_result("CCC11", scores={"income": 9.0}, attention=("price_to_nav",)),
        "DDD11": fake_result("DDD11", scores={}),
    }
    result = screen.screen(list(results), None, lambda ticker, sources: results[ticker],
                           min_scores={"income": 7}, no_attention=["valuation"], pause=0, progress=None)
    assert [row["ticker"] for row in result["passed"]] == ["AAA11"]
    reasons = {item["ticker"]: item["reasons"] for item in result["excluded"]}
    assert reasons["BBB11"] == ["income score 4.0 below 7"]
    assert reasons["CCC11"] == ["attention in valuation: price_to_nav"]
    assert reasons["DDD11"] == ["no income score (no rated check in this category)"]


def test_kind_on_a_stock_says_it_is_not_an_fii():
    result = screen.screen(["PETR4"], None, lambda ticker, sources: fake_result(ticker, "br_stock", None),
                           kind="brick", pause=0, progress=None)
    assert result["excluded"][0]["reasons"] == ["not an FII (type br_stock); --kind applies only to FIIs"]


def test_unknown_ticker_goes_to_errors_without_stopping_the_screen():
    code, result = run_screen("HGLG11", "ZZZZ9")
    assert code == 0
    assert [row["ticker"] for row in result["passed"]] == ["HGLG11"]
    assert result["errors"][0]["ticker"] == "ZZZZ9"


def test_list_above_the_limit_is_cut_with_a_warning():
    tickers = [f"T{index:03d}" for index in range(screen.MAX_LIST + 5)]
    result = screen.screen(tickers, None, lambda ticker, sources: fake_result(ticker), pause=0, progress=None)
    assert result["screened"] == screen.MAX_LIST
    assert "only the first 30 of 35" in result["warnings"][0]


def test_fii_prefilter_runs_offline_on_the_cvm_reports():
    sources = make_sources()
    tickers, info = screen.fii_candidates(sources, "paper", "logistica", 10_000, 40, TODAY)
    assert tickers == ["MXRF11"]  # the segment match ignores accents ("Logística")
    tickers, info = screen.fii_candidates(sources, None, None, 10_000, 2, TODAY)
    assert tickers == ["HGLG11", "MXRF11"]  # largest net assets fill the limit
    assert info["passed_prefilter"] == 3 and info["note"]


def test_prefilter_drops_funds_without_recent_reports():
    late = TODAY.replace(year=TODAY.year + 1)
    tickers, info = screen.fii_candidates(make_sources(), None, None, 0, 40, late)
    assert tickers == [] and info["funds_in_reports"] == 0


def test_all_fiis_through_the_command_line():
    code, result = run_screen("--all-fiis", "--kind", "brick", "--min-holders", "400000")
    assert code == 0
    assert result["universe"]["analyzed"] == 1
    assert [row["ticker"] for row in result["passed"]] == ["HGLG11"]
    assert result["criteria"]["asset_type"] == "fii"


@pytest.mark.parametrize("args, message", [
    (["HGLG11", "--min-score", "yield=7"], "unknown category 'yield'"),
    (["HGLG11", "--min-score", "income=eleven"], "score must be a number"),
    (["HGLG11", "--kind", "tower"], "unknown FII kind"),
    (["HGLG11", "--segment", "Shoppings"], "--segment works only with --all-fiis"),
    ([], "no tickers to screen"),
])
def test_invalid_requests_return_exit_code_5(args, message):
    code, result = run_screen(*args)
    assert code == 5
    assert message in result["message"]


def test_tickers_can_come_from_a_file(tmp_path):
    path = tmp_path / "lista.txt"
    path.write_text("# my list\nHGLG11, MXRF11\nKNRI11\n", encoding="utf-8")
    code, result = run_screen("--file", str(path), "--kind", "brick")
    assert code == 0
    assert result["screened"] == 3
