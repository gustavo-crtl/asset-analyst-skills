import io
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from conftest import ROOT

import mcp_server
from asset_analyst import __version__


@pytest.fixture
def server(sources):
    return mcp_server.Server(sources)


def request(server, method, params=None):
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def call(server, name, **args):
    result = request(server, "tools/call", {"name": name, "arguments": args})["result"]
    return result["isError"], json.loads(result["content"][0]["text"])


def test_initialize_accepts_known_versions_and_offers_the_latest(server):
    known = request(server, "initialize", {"protocolVersion": "2024-11-05"})["result"]
    assert known["protocolVersion"] == "2024-11-05"
    assert "Never recommend" in known["instructions"]
    assert known["serverInfo"]["version"] == __version__
    assert request(server, "initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == "2025-11-25"


def test_tools_are_listed_as_read_only(server):
    tools = request(server, "tools/list")["result"]["tools"]
    assert [tool["name"] for tool in tools] == list(mcp_server.TOOLS)
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)


def test_notifications_and_responses_get_no_answer(server):
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert server.handle({"jsonrpc": "2.0", "id": 9, "result": {}}) is None


def test_protocol_errors(server):
    assert request(server, "resources/list")["error"]["code"] == -32601
    assert request(server, "tools/call", {"name": "buy"})["error"]["code"] == -32602
    assert request(server, "tools/call", {"name": ["x"]})["error"]["code"] == -32602
    assert server.handle([1])["error"]["code"] == -32600


def test_analyze_and_quick_look_share_the_numbers(server):
    failed, full = call(server, "analyze_asset", ticker="MXRF11")
    assert not failed
    failed, short = call(server, "quick_look", ticker="MXRF11")
    assert not failed
    assert short["price"] == full["price"] and short["checks"] == full["checks"]
    assert "fundamentals" not in short and short["disclaimer"]


def test_compare_dividends_and_macro(server):
    assert len(call(server, "compare_assets", tickers=["PETR4", "ITUB4"])[1]["assets"]) == 2
    assert call(server, "dividends", ticker="MXRF11", monthly_income=1000)[1]["income_target"]["shares_needed"] > 0
    assert "selic_target" in call(server, "macro")[1]["values"]


def test_compare_with_no_valid_ticker_is_an_error(server):
    failed, answer = call(server, "compare_assets", tickers=["XXXX99", "YYYY99"])
    assert failed and len(answer["errors"]) == 2


def test_portfolio_from_text_and_from_file(server, tmp_path):
    text = "ticker,quantity\nMXRF11,100\n"
    file = tmp_path / "holdings.csv"
    file.write_text(text, encoding="utf-8")
    from_text = call(server, "portfolio", csv_text=text)
    assert not from_text[0]
    assert from_text == call(server, "portfolio", csv_path=str(file))


@pytest.mark.parametrize("args", [{}, {"csv_text": "ticker\nA", "csv_path": "a.csv"}, {"csv_path": "C:/secrets/.env"}])
def test_portfolio_rejects_missing_double_or_non_csv_input(server, args):
    failed, answer = call(server, "portfolio", **args)
    assert failed and answer["error"] == "invalid_portfolio"


@pytest.mark.parametrize("name, args", [
    ("analyze_asset", {}), ("analyze_asset", {"ticker": " "}), ("analyze_asset", {"ticker": 4}),
    ("analyze_asset", {"ticker": "PETR4", "extra": 1}), ("compare_assets", {"tickers": ["PETR4"]}),
    ("compare_assets", {"tickers": ["PETR4", 3]}), ("dividends", {"ticker": "PETR4", "shares": -1}),
    ("dividends", {"ticker": "PETR4", "shares": True}),
])
def test_invalid_arguments_are_explained(server, name, args):
    failed, answer = call(server, name, **args)
    assert failed and answer["error"] == "invalid_arguments"


def test_unknown_ticker_and_unexpected_failure_do_not_end_the_session(server, monkeypatch):
    assert call(server, "quick_look", ticker="XXXX99")[1]["error"] == "unknown_ticker"
    monkeypatch.setattr(mcp_server.service, "macro", lambda sources: 1 / 0)
    failed, answer = call(server, "macro")
    assert failed and answer["error"] == "internal_error"


def test_serve_writes_one_line_per_answer(server):
    lines = [b"not json", b"", b'{"jsonrpc":"2.0","method":"notifications/initialized"}', b'{"jsonrpc":"2.0","id":2,"method":"ping"}']
    output = io.BytesIO()
    mcp_server.serve(io.BytesIO(b"\n".join(lines)), output, server)
    answers = [json.loads(line) for line in output.getvalue().splitlines()]
    assert answers[0]["error"]["code"] == -32700
    assert answers[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}


def test_bundle_runs_on_its_own(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_mcpb import build

    bundle = zipfile.ZipFile(build(tmp_path))
    manifest = json.loads(bundle.read("manifest.json"))
    assert manifest["version"] == __version__
    assert [tool["name"] for tool in manifest["tools"]] == list(mcp_server.TOOLS)
    assert not [name for name in bundle.namelist() if "__pycache__" in name]
    bundle.extractall(tmp_path / "ext")
    messages = b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n'
    done = subprocess.run([sys.executable, str(tmp_path / "ext" / manifest["server"]["entry_point"])], input=messages,
                          capture_output=True, timeout=60, env={**os.environ, "BRAPI_TOKEN": "${user_config.brapi_token}"})
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == 2


def test_versions_match():
    plugin = json.loads((ROOT / "plugins/asset-analyst/.claude-plugin/plugin.json").read_text(encoding="utf-8"))
    project = re.search(r'^version = "(.+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    manifest = json.loads(Path(ROOT / "mcpb/manifest.json").read_text(encoding="utf-8"))
    assert plugin["version"] == project == manifest["version"] == __version__
