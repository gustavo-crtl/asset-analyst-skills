"""CVM open data: monthly report (informe mensal) of Brazilian REITs (FIIs).

Official numbers filed by each fund's administrator: net asset value per
share, number of holders, monthly dividend yield, fees and what the fund owns.
One ZIP per year (about 1.5 MB). A fund is matched to its B3 ticker through the
ISIN code: MXRF11 trades under ISIN BRMXRFCTF008, so the 4-letter root matches.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import zipfile
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "CVM (informe mensal de FII)"
URL = "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{year}.zip"
CURRENT_YEAR_TTL = 86400
PAST_YEAR_TTL = 30 * 86400

# Columns of the "ativo_passivo" file that tell what the fund holds.
HOLDINGS = {
    "real_estate": ("Direitos_Bens_Imoveis",),
    "cri": ("CRI", "CRI_CRA"),
    "lci": ("LCI", "LCI_LCA"),
    "fii_shares": ("FII",),
    "real_estate_companies": ("Acoes_Sociedades_Atividades_FII", "Cotas_Sociedades_Atividades_FII"),
    "cash_and_fixed_income": ("Total_Necessidades_Liquidez",),
}


def _number(text: str | None) -> float | None:
    if text is None or text.strip() == "":
        return None
    try:
        return float(text.replace(",", "."))
    except ValueError:
        return None


def _read_csv(archive: zipfile.ZipFile, part: str) -> list[dict[str, str]]:
    names = [name for name in archive.namelist() if part in name]
    if not names:
        raise SourceError(SOURCE, f"file '{part}' missing from the ZIP")
    with archive.open(names[0]) as handle:
        reader = csv.DictReader(io.TextIOWrapper(handle, encoding="latin-1"), delimiter=";")
        return list(reader)


def _latest_versions(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    """Keep only the newest filing version for each reference month."""
    best: dict[str, dict[str, str]] = {}
    for row in rows:
        month = row.get("Data_Referencia", "")
        current = best.get(month)
        if current is None or int(row.get("Versao") or 0) > int(current.get("Versao") or 0):
            best[month] = row
    return best


class YearData:
    def __init__(self, archive: zipfile.ZipFile):
        self.general = _read_csv(archive, "geral")
        self.complement = _read_csv(archive, "complemento")
        self.holdings = _read_csv(archive, "ativo_passivo")

    def cnpj_for_root(self, root: str) -> dict[str, str] | None:
        matches = [
            row
            for row in self.general
            if row.get("Codigo_ISIN", "")[2:6] == root and row.get("Codigo_ISIN", "")[6:9] == "CTF"
        ]
        return max(matches, key=lambda row: row.get("Data_Referencia", "")) if matches else None

    def roots(self) -> set[str]:
        return {
            row["Codigo_ISIN"][2:6]
            for row in self.general
            if row.get("Codigo_ISIN", "")[6:9] == "CTF"
        }


class CvmFiiClient:
    def __init__(self, fetcher: CachedFetcher, today: dt.date | None = None):
        self.fetcher = fetcher
        self.today = today or dt.date.today()
        self._years: dict[int, YearData | None] = {}

    def _year(self, year: int) -> YearData | None:
        if year not in self._years:
            ttl = CURRENT_YEAR_TTL if year == self.today.year else PAST_YEAR_TTL
            try:
                data = self.fetcher.get(URL.format(year=year), SOURCE, ttl)
                self._years[year] = YearData(zipfile.ZipFile(io.BytesIO(data)))
            except SourceError as error:
                if error.status == 404:  # the new year's file appears only after the first filings
                    self._years[year] = None
                else:
                    raise
            except zipfile.BadZipFile as error:
                raise SourceError(SOURCE, "corrupted ZIP") from error
        return self._years[year]

    def _recent_years(self) -> list[YearData]:
        years = [self._year(self.today.year), self._year(self.today.year - 1)]
        return [year for year in years if year is not None]

    def is_fii(self, ticker: str) -> bool:
        root = ticker[:4].upper()
        return any(root in year.roots() for year in self._recent_years())

    def report(self, ticker: str) -> dict[str, Any] | None:
        """Latest official data of the FII behind a ticker, or None if unknown."""
        root = ticker[:4].upper()
        years = self._recent_years()
        general = next((row for year in years if (row := year.cnpj_for_root(root))), None)
        if general is None:
            return None
        cnpj = general["CNPJ_Fundo_Classe"]

        complements: dict[str, dict[str, str]] = {}
        holdings: dict[str, dict[str, str]] = {}
        for year in reversed(years):  # older first, so newer filings overwrite
            complements.update(_latest_versions([r for r in year.complement if r["CNPJ_Fundo_Classe"] == cnpj]))
            holdings.update(_latest_versions([r for r in year.holdings if r["CNPJ_Fundo_Classe"] == cnpj]))
        return _build_report(general, complements, holdings)

    def catalog(self) -> list[dict[str, Any]]:
        """The report of every FII with listed shares (ISIN type CTF).

        Reads each file once and groups the rows by fund, instead of calling
        report() hundreds of times. The ticker is the ISIN root plus "11", the
        usual code of FII shares; funds whose shares do not trade on the B3
        also file reports, so a ticker here is not proof of a listing.
        """
        years = self._recent_years()
        general_by_root: dict[str, dict[str, str]] = {}
        complements: dict[str, list[dict[str, str]]] = {}
        holdings: dict[str, list[dict[str, str]]] = {}
        for year in reversed(years):  # older first, so newer rows win
            for row in year.general:
                isin = row.get("Codigo_ISIN", "")
                # B3 codes are four letters; roots such as "0EBI" belong to
                # share classes that never trade.
                if isin[6:9] != "CTF" or not isin[2:6].isalpha():
                    continue
                current = general_by_root.get(isin[2:6])
                if current is None or row.get("Data_Referencia", "") >= current.get("Data_Referencia", ""):
                    general_by_root[isin[2:6]] = row
            for row in year.complement:
                complements.setdefault(row["CNPJ_Fundo_Classe"], []).append(row)
            for row in year.holdings:
                holdings.setdefault(row["CNPJ_Fundo_Classe"], []).append(row)

        reports = []
        for root, general in sorted(general_by_root.items()):
            cnpj = general["CNPJ_Fundo_Classe"]
            report = _build_report(general, _latest_versions(complements.get(cnpj, [])),
                                   _latest_versions(holdings.get(cnpj, [])))
            if report:
                report["ticker"] = f"{root}11"
                reports.append(report)
        return reports


def _build_report(general: dict[str, str], complements: dict[str, dict[str, str]],
                  holdings: dict[str, dict[str, str]]) -> dict[str, Any] | None:
    """One fund's report from its rows, already reduced to one per month."""
    if not complements:
        return None
    months = sorted(complements)
    last = complements[months[-1]]
    last_holdings = holdings.get(months[-1], {})
    composition = {
        name: sum(_number(last_holdings.get(column)) or 0 for column in columns)
        for name, columns in HOLDINGS.items()
    }
    return {
        "name": general.get("Nome_Fundo_Classe"),
        "cnpj": general["CNPJ_Fundo_Classe"],
        "isin": general.get("Codigo_ISIN"),
        "segment": general.get("Segmento_Atuacao") or None,
        "mandate": general.get("Mandato") or None,
        "management": general.get("Tipo_Gestao") or None,
        "administrator": general.get("Nome_Administrador"),
        "reference_month": months[-1],
        "filed_on": general.get("Data_Entrega"),
        "nav_per_share": _number(last.get("Valor_Patrimonial_Cotas")),
        "net_assets": _number(last.get("Patrimonio_Liquido")),
        "total_assets": _number(last.get("Valor_Ativo")),
        "shares": _number(last.get("Cotas_Emitidas")),
        "holders": _number(last.get("Total_Numero_Cotistas")),
        "admin_fee_month": _number(last.get("Percentual_Despesas_Taxa_Administracao")),
        "dividend_yield_month": _number(last.get("Percentual_Dividend_Yield_Mes")),
        "dividend_yield_history": [
            {"month": month, "value": _number(complements[month].get("Percentual_Dividend_Yield_Mes"))}
            for month in months[-12:]
        ],
        "composition": composition,
        "total_invested": _number(last_holdings.get("Total_Investido")),
        "source": SOURCE,
        "as_of": months[-1],
    }
