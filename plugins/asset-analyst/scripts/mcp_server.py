"""Local MCP server: the asset-analyst data layer for Claude Desktop's chat.

Speaks the Model Context Protocol over stdio (one JSON-RPC message per line)
with the standard library only. Every tool is read-only and returns the same
JSON as `aa.py`; the chat writes the text, following INSTRUCTIONS.

Run by the host application, not by hand:  python mcp_server.py
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Callable

# Optional settings left blank in the extension can arrive as the literal
# "${user_config.name}"; drop them before any source reads the environment.
for _name in ("SEC_USER_AGENT", "BRAPI_TOKEN"):
    if os.environ.get(_name, "").startswith("${"):
        del os.environ[_name]

from asset_analyst import __version__, service  # noqa: E402
from asset_analyst.classify import UnknownTicker  # noqa: E402
from asset_analyst.net import SourceError  # noqa: E402
from asset_analyst.portfolio import PortfolioError, build_report, parse_csv  # noqa: E402

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS = -32700, -32600, -32601, -32602

INSTRUCTIONS = """\
Educational research on B3, US and international assets and crypto, from real market data.
Rules for every answer built on these tools:
- Never recommend buying, selling or holding, never set a price target and never say which investor an asset suits. Show strengths, points of attention and what to check next.
- Use only numbers from the tool result; do not compute or recall others. Say "unavailable" when a value is null or a check is n/a.
- Give the source and date of each group of numbers (see `sources` and `price_date`).
- Fractions are percentages: 0.087 means 8.7%. Use the asset's currency.
- Mention `warnings` that affect the analysis. There is no overall score on purpose; do not create one.
- Never put the user's holdings in a web search.
- Answer in the user's language and close with the `disclaimer`, translated."""

TICKER = {"type": "string", "minLength": 1, "maxLength": 20, "description": "Ticker, such as PETR4, MXRF11, AAPL34, AAPL, SAP.DE or BTC"}


def _object(properties: dict, *required: str) -> dict:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def quick_look(ticker: str, sources) -> dict[str, Any]:
    """The analysis without the raw blocks, for a one-screen answer."""
    result = service.analyze(ticker, sources)
    keep = ("ticker", "classification", "currency", "price", "price_date", "price_timezone", "technical",
            "profile", "checks", "scores", "listing", "official_filings", "sources", "warnings", "disclaimer")
    answer = {key: result[key] for key in keep if key in result}
    answer["dividends"] = {key: result["dividends"].get(key) for key in ("yield_12m", "total_12m", "months_paid_12m", "growth_12m")}
    return answer


def _portfolio(args: dict, sources) -> dict[str, Any]:
    path, text = args.get("csv_path"), args.get("csv_text")
    if bool(path) == bool(text):
        raise PortfolioError("send either csv_path or csv_text")
    target = args.get("monthly_income")
    if text:
        return build_report(parse_csv(text), sources, service.analyze, target)
    if not path.lower().endswith(".csv"):
        # The model chooses this path: keep the tool from reading other files.
        raise PortfolioError("csv_path must be a .csv file")
    return service.portfolio(path, sources, target)


TOOLS: dict[str, tuple[str, str, dict, Callable[[dict, Any], dict]]] = {
    "analyze_asset": (
        "Analyze an asset",
        "Full data for one asset: returns, dividends, ratios, rated checks and scores per category, with sources and dates.",
        _object({"ticker": TICKER}, "ticker"),
        lambda args, sources: service.analyze(args["ticker"], sources),
    ),
    "quick_look": (
        "Quick look",
        "Short snapshot of one asset: price, returns, yield, rated checks and warnings. Use it for 'how is X doing?'.",
        _object({"ticker": TICKER}, "ticker"),
        lambda args, sources: quick_look(args["ticker"], sources),
    ),
    "compare_assets": (
        "Compare assets",
        "Two to six assets side by side, criterion by criterion. Do not name a winner.",
        _object({"tickers": {"type": "array", "items": TICKER, "minItems": 2, "maxItems": service.MAX_COMPARE}}, "tickers"),
        lambda args, sources: service.compare(args["tickers"], sources),
    ),
    "dividends": (
        "Dividends",
        "Payment history by month, yield, growth and regularity; optionally the income of a number of shares, or the shares and capital a monthly income needs.",
        _object({
            "ticker": TICKER,
            "shares": {"type": "number", "exclusiveMinimum": 0, "description": "Income of this many shares"},
            "monthly_income": {"type": "number", "exclusiveMinimum": 0, "description": "Target monthly income, in the asset's currency"},
        }, "ticker"),
        lambda args, sources: service.dividends(args["ticker"], sources, args.get("shares"), args.get("monthly_income")),
    ),
    "portfolio": (
        "Portfolio review",
        "Allocation, concentration, projected income and gain of a CSV of holdings. Columns: ticker, quantity, average_price, "
        "manual_value, type (Portuguese names also work). Rows without a ticker, such as a CDB, use manual_value in BRL and the "
        "type fixed_income, cash or other; leave type blank for tickers. Send the file path or the CSV text, not both.",
        _object({
            "csv_path": {"type": "string", "description": "Full path of a .csv file on this computer"},
            "csv_text": {"type": "string", "maxLength": 200000, "description": "The CSV itself, header included"},
            "monthly_income": {"type": "number", "exclusiveMinimum": 0, "description": "Target monthly income in BRL"},
        }),
        _portfolio,
    ),
    "macro": (
        "Brazilian macro data",
        "Selic, CDI, IPCA and USD/BRL from the Banco Central, with the real interest rate and the CDI after income tax.",
        _object({}),
        lambda args, sources: service.macro(sources),
    ),
}


def validate(args: Any, schema: dict) -> str | None:
    """Check arguments against the small part of JSON Schema used in TOOLS."""
    if not isinstance(args, dict):
        return "arguments must be an object"
    for name in schema["required"]:
        if name not in args:
            return f"missing argument: {name}"
    for name, value in args.items():
        rule = schema["properties"].get(name)
        if rule is None:
            return f"unknown argument: {name}"
        problem = _check_value(value, rule)
        if problem:
            return f"{name} {problem}"
    return None


def _check_value(value: Any, rule: dict) -> str | None:
    kind = rule["type"]
    if kind == "string":
        if not isinstance(value, str) or len(value.strip()) < rule.get("minLength", 0):
            return "must be a non-empty text" if rule.get("minLength") else "must be a text"
        if len(value) > rule.get("maxLength", len(value)):
            return f"is longer than {rule['maxLength']} characters"
    elif kind == "number":
        # `not value > 0` also rejects NaN.
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > rule["exclusiveMinimum"]:
            return f"must be a number above {rule['exclusiveMinimum']}"
    elif kind == "array":
        if not isinstance(value, list) or not rule["minItems"] <= len(value) <= rule["maxItems"]:
            return f"must be a list of {rule['minItems']} to {rule['maxItems']} items"
        return next((f"item {problem}" for item in value if (problem := _check_value(item, rule["items"]))), None)
    return None


def _tool_result(payload: dict, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}], "isError": is_error}


class Server:
    def __init__(self, sources=None):
        self.sources = sources or service.build_sources()

    def handle(self, message: Any) -> dict | None:
        """Answer one JSON-RPC message; notifications get None."""
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(None, INVALID_REQUEST, "expected a JSON-RPC 2.0 object")
        if "method" not in message:
            return None  # a response; this server never sends requests
        if "id" not in message:
            return None
        request_id, method = message["id"], message["method"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(request_id, INVALID_PARAMS, "params must be an object")
        if method == "initialize":
            asked = params.get("protocolVersion")
            return _result(request_id, {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "asset-analyst", "version": __version__},
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _result(request_id, {})
        if method == "tools/list":
            return _result(request_id, {"tools": [
                {"name": name, "title": title, "description": description, "inputSchema": schema,
                 "annotations": {"title": title, "readOnlyHint": True, "destructiveHint": False, "openWorldHint": True}}
                for name, (title, description, schema, _) in TOOLS.items()
            ]})
        if method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in TOOLS:
                return _error(request_id, INVALID_PARAMS, f"unknown tool: {name}")
            return _result(request_id, self.call(name, params.get("arguments") or {}))
        return _error(request_id, METHOD_NOT_FOUND, f"unknown method: {method}")

    def call(self, name: str, args: Any) -> dict:
        _, _, schema, run = TOOLS[name]
        problem = validate(args, schema)
        if problem:
            return _tool_result({"error": "invalid_arguments", "message": problem}, True)
        try:
            result = run(args, self.sources)
        except UnknownTicker as error:
            return _tool_result({"error": "unknown_ticker", "message": str(error)}, True)
        except PortfolioError as error:
            return _tool_result({"error": "invalid_portfolio", "message": str(error)}, True)
        except SourceError as error:
            return _tool_result({"error": "source_failed", "source": error.source, "message": str(error)}, True)
        except Exception as error:  # one bad answer must not end the session
            print(f"{name}: {type(error).__name__}: {error}", file=sys.stderr)
            return _tool_result({"error": "internal_error", "message": f"{name} failed ({type(error).__name__})"}, True)
        return _tool_result(result, is_error=name == "compare_assets" and not result["assets"])


def _result(request_id, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(stdin, stdout, server: Server) -> None:
    """Read binary lines until the host closes the pipe."""
    for line in stdin:
        if not line.strip():
            continue
        try:
            answer = server.handle(json.loads(line))
        except ValueError:
            answer = _error(None, PARSE_ERROR, "invalid JSON")
        if answer is not None:
            stdout.write(json.dumps(answer, ensure_ascii=False).encode("utf-8") + b"\n")
            stdout.flush()


def main() -> None:
    output = sys.stdout.buffer
    sys.stdout = sys.stderr  # a stray print must not corrupt the protocol
    # The SDK-free loop reads bytes, so Windows code pages never get in the way.
    serve(sys.stdin.buffer, output, Server())


if __name__ == "__main__":
    main()
