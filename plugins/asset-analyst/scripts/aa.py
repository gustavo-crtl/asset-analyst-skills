"""asset-analyst command line. Every command prints JSON to stdout.

Usage:
    python aa.py classify PETR4
    python aa.py fetch MXRF11 [--full]
    python aa.py analyze MXRF11
    python aa.py compare HGLG11 KNRI11 XPML11
    python aa.py dividends MXRF11 [--shares 300] [--income 1000]
    python aa.py portfolio my-portfolio.csv [--income 3000]
    python aa.py macro
    python aa.py chart PETR4 [--vs VALE3] [--lang en] [--out asset-reports/PETR4-chart.html]

Any command accepts --out FILE to save the full JSON and print a short receipt.
For chart, --out is the HTML page; the receipt is always what gets printed.
Errors are JSON too, with an "error" key; the exit code is 2 (unknown ticker),
3 (a required source failed) or 4 (invalid portfolio CSV).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from asset_analyst import service
from asset_analyst.classify import UnknownTicker
from asset_analyst.net import SourceError
from asset_analyst.portfolio import PortfolioError


def _summarize_series(bundle: dict) -> None:
    """Replace the daily price list by its size and ends, to keep output short."""
    market = bundle.get("market") or {}
    prices = market.get("prices") or []
    if prices:
        market["prices"] = {"count": len(prices), "first": prices[0], "last": prices[-1]}


def _save(payload: dict, out: str) -> dict:
    """Write the full JSON to a file and return a short receipt.

    Skills use --out instead of shell redirection: a single plain command is
    easy to allow narrowly in Claude Code, while `>` and `mkdir` are not.
    """
    path = Path(out).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    path.write_text(text, encoding="utf-8")
    return {"saved_to": str(path), "bytes": len(text.encode("utf-8")), "warnings": payload.get("warnings", [])}


def run(argv: list[str], sources=None) -> tuple[int, dict]:
    parser = argparse.ArgumentParser(prog="aa.py", description="Asset data for Claude Code skills")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", help="save the full JSON to this file and print only a receipt")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("classify", parents=[common]).add_argument("ticker")
    fetch = commands.add_parser("fetch", parents=[common])
    fetch.add_argument("ticker")
    fetch.add_argument("--full", action="store_true", help="include every daily price")
    commands.add_parser("analyze", parents=[common]).add_argument("ticker")
    commands.add_parser("compare", parents=[common]).add_argument("tickers", nargs="+")
    dividends = commands.add_parser("dividends", parents=[common])
    dividends.add_argument("ticker")
    dividends.add_argument("--shares", type=float, help="income of this many shares")
    dividends.add_argument("--income", type=float, help="target monthly income, in the asset's currency")
    portfolio = commands.add_parser("portfolio", parents=[common])
    portfolio.add_argument("csv")
    portfolio.add_argument("--income", type=float, help="target monthly income in BRL")
    commands.add_parser("macro", parents=[common])
    chart = commands.add_parser("chart", parents=[common], help="write a self-contained HTML price chart")
    chart.add_argument("ticker")
    chart.add_argument("--vs", help="second ticker, drawn in base 100 against the first")
    chart.add_argument("--lang", choices=("pt", "en"), default="pt", help="language of the page labels")
    args = parser.parse_args(argv)

    code, payload = _dispatch(args, sources or service.build_sources())
    if args.out and code == 0 and args.command != "chart":
        return code, _save(payload, args.out)
    return code, payload


def _dispatch(args, sources) -> tuple[int, dict]:
    try:
        if args.command == "classify":
            from asset_analyst.classify import classify

            return 0, classify(args.ticker, sources.yahoo, sources.cvm).to_dict()
        if args.command == "fetch":
            bundle = service.fetch(args.ticker, sources)
            if not args.full:
                _summarize_series(bundle)
            return 0, bundle
        if args.command == "analyze":
            return 0, service.analyze(args.ticker, sources)
        if args.command == "compare":
            result = service.compare(args.tickers, sources)
            return (0 if result["assets"] else 2), result
        if args.command == "dividends":
            return 0, service.dividends(args.ticker, sources, args.shares, args.income)
        if args.command == "chart":
            from asset_analyst import chart

            return 0, chart.build(args.ticker, sources, args.vs, args.lang, args.out)
        if args.command == "portfolio":
            return 0, service.portfolio(args.csv, sources, args.income)
        return 0, service.macro(sources)
    except PortfolioError as error:
        return 4, {"error": "invalid_portfolio", "message": str(error)}
    except UnknownTicker as error:
        return 2, {"error": "unknown_ticker", "message": str(error)}
    except SourceError as error:
        return 3, {"error": "source_failed", "source": error.source, "message": str(error)}


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    code, payload = run(sys.argv[1:])
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    sys.exit(code)


if __name__ == "__main__":
    main()
