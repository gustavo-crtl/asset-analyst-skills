"""Screen a list of assets by the scores the analysis already computes.

The result is a table in alphabetical order plus the assets left out and why.
There is no ranking and no "best" asset: the screen only applies the user's
own criteria, so the same rules as the rest of the plugin hold.

With --all-fiis the list comes from the CVM monthly reports. Those files are
already downloaded for the FII checks, so a first filter (kind, segment,
holders) runs offline, and only the funds that pass are fetched from Yahoo.
"""

from __future__ import annotations

import datetime as dt
import sys
import time
import unicodedata
from typing import Any, Callable

from . import classify as kinds
from .analysis import DISCLAIMER
from .checks.base import CATEGORIES
from .checks.fii import fund_kind
from .classify import UnknownTicker
from .net import SourceError
from .sources.cvm_fii import SOURCE as CVM_SOURCE

MAX_LIST = 30          # tickers given by the user
MAX_ALL_FIIS = 40      # funds analyzed after the CVM pre-filter
HARD_MAX = 60          # Yahoo starts refusing requests around a few hundred a minute
DEFAULT_MIN_HOLDERS = 10_000
# A fund that has not filed for this long is closed, merged or late.
STALE_REPORT_DAYS = 150
FII_KINDS = ("brick", "paper", "fund_of_funds", "hybrid")


class ScreenError(ValueError):
    """Invalid screen request (bad criterion, empty list)."""


def parse_min_scores(items: list[str] | None) -> dict[str, float]:
    """`income=7` -> {"income": 7.0}, checking the category name."""
    result = {}
    for item in items or []:
        category, _, value = item.partition("=")
        category = category.strip().lower()
        if category not in CATEGORIES:
            raise ScreenError(f"unknown category '{category}'; use one of: {', '.join(CATEGORIES)}")
        try:
            result[category] = float(value)
        except ValueError as error:
            raise ScreenError(f"score must be a number from 0 to 10: '{item}'") from error
        if not 0 <= result[category] <= 10:
            raise ScreenError(f"score must be a number from 0 to 10: '{item}'")
    return result


def parse_categories(items: list[str] | None) -> list[str]:
    result = []
    for item in items or []:
        category = item.strip().lower()
        if category not in CATEGORIES:
            raise ScreenError(f"unknown category '{category}'; use one of: {', '.join(CATEGORIES)}")
        result.append(category)
    return result


def _plain(text: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", text or "")
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()


def fii_candidates(sources, kind: str | None, segment: str | None, min_holders: float,
                   limit: int, today: dt.date | None = None) -> tuple[list[str], dict[str, Any]]:
    """Tickers of the FIIs that pass the offline filter, largest funds first.

    Size decides only which funds fit under the limit; the final table is
    alphabetical, so no fund is presented as ahead of another.
    """
    today = today or dt.date.today()
    oldest = (today - dt.timedelta(days=STALE_REPORT_DAYS)).isoformat()[:7]
    funds = [report for report in sources.cvm.catalog() if (report.get("reference_month") or "") >= oldest]
    matched = [
        report for report in funds
        if (report.get("holders") or 0) >= min_holders
        and (kind is None or fund_kind(report.get("composition")) == kind)
        and (segment is None or _plain(segment) in _plain(report.get("segment")))
    ]
    matched.sort(key=lambda report: report.get("net_assets") or 0, reverse=True)
    chosen = matched[:limit]
    info = {
        "source": CVM_SOURCE,
        "funds_in_reports": len(funds),
        "passed_prefilter": len(matched),
        "analyzed": len(chosen),
        "prefilter": {"kind": kind, "segment": segment, "min_holders": min_holders},
        "note": (f"only the {len(chosen)} largest funds by net assets were analyzed; narrow the filter to see others"
                 if len(matched) > len(chosen) else None),
    }
    return [report["ticker"] for report in chosen], info


def _row(result: dict) -> dict[str, Any]:
    profile = result.get("profile") or {}
    checks = {check["criterion"]: check for check in result["checks"]}
    # FIIs use the official NAV from the CVM; stocks use Yahoo's book value.
    valuation = checks.get("price_to_nav") or checks.get("price_to_book") or {}
    return {
        "ticker": result["ticker"],
        "name": result["classification"].get("name"),
        "asset_type": result["classification"]["asset_type"],
        "kind": profile.get("kind"),
        "segment": profile.get("segment"),
        "price": result["price"],
        "currency": result["currency"],
        "price_date": result["price_date"],
        "price_to_book": valuation.get("value"),
        "price_earnings": (checks.get("price_earnings") or {}).get("value"),
        "dividend_yield_12m": result["dividends"].get("yield_12m"),
        "scores": {category: value["score"] for category, value in result["scores"].items()},
        "attention": [check["criterion"] for check in result["checks"] if check["status"] == "attention"],
        # The rule says what "attention" means; a criterion name such as
        # price_above_sma200 alone is easy to read backwards.
        "attention_details": [
            {key: check.get(key) for key in ("criterion", "category", "value", "rule", "note")}
            for check in result["checks"] if check["status"] == "attention"
        ],
    }


def _reasons(row: dict, asset_type: str | None, kind: str | None, min_scores: dict[str, float],
             no_attention: list[str], checks: list[dict]) -> list[str]:
    reasons = []
    if asset_type and row["asset_type"] != asset_type:
        reasons.append(f"type is {row['asset_type']}, not {asset_type}")
    if kind and row["asset_type"] != kinds.FII:
        reasons.append(f"not an FII (type {row['asset_type']}); --kind applies only to FIIs")
    elif kind and row["kind"] != kind:
        reasons.append(f"kind is {row['kind'] or 'unknown'}, not {kind}")
    for category, minimum in min_scores.items():
        score = row["scores"].get(category)
        if score is None:
            reasons.append(f"no {category} score (no rated check in this category)")
        elif score < minimum:
            reasons.append(f"{category} score {score} below {minimum:g}")
    for category in no_attention:
        flagged = [check["criterion"] for check in checks if check["category"] == category and check["status"] == "attention"]
        if flagged:
            reasons.append(f"attention in {category}: {', '.join(flagged)}")
    return reasons


def screen(tickers: list[str], sources, analyze: Callable, *, asset_type: str | None = None,
           kind: str | None = None, min_scores: dict[str, float] | None = None,
           no_attention: list[str] | None = None, all_fiis: bool = False, segment: str | None = None,
           min_holders: float | None = None, limit: int | None = None, pause: float = 0.5,
           progress=sys.stderr) -> dict[str, Any]:
    min_scores = min_scores or {}
    no_attention = no_attention or []
    if kind and kind not in FII_KINDS:
        raise ScreenError(f"unknown FII kind '{kind}'; use one of: {', '.join(FII_KINDS)}")
    if kind and asset_type not in (None, kinds.FII):
        raise ScreenError("--kind applies only to FIIs")
    if segment and not all_fiis:
        raise ScreenError("--segment works only with --all-fiis")

    warnings: list[str] = []
    universe = None
    names = list(dict.fromkeys(ticker.strip().upper() for ticker in tickers if ticker.strip()))
    if all_fiis:
        room = min(limit or MAX_ALL_FIIS, HARD_MAX)
        holders = DEFAULT_MIN_HOLDERS if min_holders is None else min_holders
        found, universe = fii_candidates(sources, kind, segment, holders, room)
        names = list(dict.fromkeys(names + found))
        asset_type = asset_type or kinds.FII
    if not names:
        raise ScreenError("no tickers to screen: give a list or use --all-fiis")
    cap = min(limit or (len(names) if all_fiis else MAX_LIST), HARD_MAX)
    if len(names) > cap:
        warnings.append(f"only the first {cap} of {len(names)} tickers were screened")
        names = names[:cap]

    rows, excluded, errors = [], [], []
    sources_used: dict[str, str] = {}
    for position, ticker in enumerate(names, start=1):
        if progress:
            print(f"[{position}/{len(names)}] {ticker}", file=progress, flush=True)
        try:
            result = analyze(ticker, sources)
        except (UnknownTicker, SourceError) as error:
            errors.append({"ticker": ticker, "message": str(error)})
            continue
        finally:
            if pause and position < len(names):
                time.sleep(pause)  # spread the requests so Yahoo does not throttle
        for item in result.get("sources", []):
            sources_used.setdefault(item["source"], item.get("date") or "")
        row = _row(result)
        reasons = _reasons(row, asset_type, kind, min_scores, no_attention, result["checks"])
        if reasons:
            excluded.append({"ticker": row["ticker"], "reasons": reasons})
        else:
            rows.append(row)

    rows.sort(key=lambda row: row["ticker"])
    excluded.sort(key=lambda item: item["ticker"])
    return {
        "criteria": {
            "asset_type": asset_type,
            "kind": kind,
            "min_scores": min_scores,
            "no_attention": no_attention,
        },
        "universe": universe,
        "screened": len(names),
        "passed": rows,
        "excluded": excluded,
        "errors": errors,
        "order": "alphabetical; the screen does not rank assets",
        "sources": [{"source": source, "date": date} for source, date in sorted(sources_used.items())],
        "warnings": warnings,
        "disclaimer": DISCLAIMER,
    }
