"""Record real API answers into tests/fixtures so the test suite runs offline.

Run from the repository root:  python scripts/record_fixtures.py
Add tickers without touching what is recorded:  python scripts/record_fixtures.py --add ANT SAP.DE
Network access is required. The CVM ZIPs are trimmed to a few funds to keep the
repository small. Yahoo's session crumb is replaced by a fixed placeholder.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins" / "asset-analyst" / "scripts"))

from asset_analyst import service  # noqa: E402
from asset_analyst.cache import Cache  # noqa: E402
from asset_analyst.net import HttpClient, SourceError  # noqa: E402
from asset_analyst.sources import yahoo  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
TODAY = dt.date(2026, 11, 28)  # must match tests/conftest.py
TICKERS = [
    "PETR4", "ITUB4", "MGLU3", "MXRF11", "HGLG11", "BOVA11", "TAEE11", "AAPL34", "AAPL", "SCHD", "BTC",
    "ANT", "SAP.DE", "PBR", "BRK.B",  # recent IPO, exchange outside the US, Brazilian ADR, share class with a dot
]
KEEP_FII_ROOTS = {"MXRF", "HGLG", "KNRI"}
FAKE_CRUMB = "testcrumb"


def fixture_key(url: str) -> str:
    return re.sub(r"crumb=[^&]+", f"crumb={FAKE_CRUMB}", url)


def trim_cvm_zip(data: bytes) -> bytes:
    source = zipfile.ZipFile(io.BytesIO(data))
    general_name = next(name for name in source.namelist() if "geral" in name)
    with source.open(general_name) as handle:
        rows = list(csv.reader(io.TextIOWrapper(handle, encoding="latin-1"), delimiter=";"))
    isin_column = rows[0].index("Codigo_ISIN")
    cnpj_column = rows[0].index("CNPJ_Fundo_Classe")
    keep = {row[cnpj_column] for row in rows[1:] if row[isin_column][2:6] in KEEP_FII_ROOTS}

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for name in source.namelist():
            with source.open(name) as handle:
                lines = io.TextIOWrapper(handle, encoding="latin-1").read().splitlines()
            header = lines[0].split(";")
            column = header.index("CNPJ_Fundo_Classe")
            kept = [lines[0]] + [line for line in lines[1:] if line.split(";")[column] in keep]
            target.writestr(name, ("\n".join(kept) + "\n").encode("latin-1"))
    return output.getvalue()


class RecordingHttp:
    """`keep` = answers already recorded; they are served from disk, not fetched
    again, so adding a ticker never changes the data other tests rely on."""

    def __init__(self, keep: dict[str, str] | None = None):
        self.real = HttpClient()
        self.index: dict[str, str] = dict(keep or {})
        self.keep = set(self.index)

    def get(self, url: str, source: str, headers=None) -> bytes:
        if url in (yahoo.COOKIE_URL, yahoo.CRUMB_URL):
            return self.real.get(url, source, headers)  # session setup, not recorded
        key = fixture_key(url)
        if key in self.keep:
            return (FIXTURES / self.index[key]).read_bytes()
        data = self.real.get(url, source, headers)
        if "dados.cvm.gov.br" in url:
            data = trim_cvm_zip(data)
        name = hashlib.sha256(key.encode()).hexdigest()[:16] + (".zip" if url.endswith(".zip") else ".json")
        (FIXTURES / name).write_bytes(data)
        self.index[key] = name
        return data


def main(argv: list[str]) -> None:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    index_file = FIXTURES / "index.json"
    adding = argv[:1] == ["--add"]
    tickers = argv[1:] if adding else TICKERS
    recorder = RecordingHttp(json.loads(index_file.read_text()) if adding and index_file.exists() else None)
    sources = service.build_sources(http=recorder, cache=Cache(enabled=False), today=TODAY)
    for ticker in tickers:
        try:
            service.analyze(ticker, sources)
            print("recorded", ticker)
        except SourceError as error:
            print("failed", ticker, error)
    service.macro(sources)
    index_file.write_text(json.dumps(recorder.index, indent=1, sort_keys=True))
    print(len(recorder.index), "answers recorded in", FIXTURES)


if __name__ == "__main__":
    main(sys.argv[1:])
