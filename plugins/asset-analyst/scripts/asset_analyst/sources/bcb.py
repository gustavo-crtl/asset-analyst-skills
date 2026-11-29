"""Banco Central do Brasil, SGS time series: Selic, CDI, IPCA and USD/BRL."""

from __future__ import annotations

import datetime as dt
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "Banco Central do Brasil (SGS)"
# A date window instead of "ultimos/N": SGS caps N at 20, and the Selic target
# series carries future dates, so "last N" could return only future points.
URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?formato=json&dataInicial={start}&dataFinal={end}"
TTL = 6 * 3600
WINDOW_DAYS = 120  # IPCA is monthly and published about 40 days after the month ends

# code, unit
SERIES = {
    "selic_target": (432, "% a.a."),
    "cdi_annual": (4389, "% a.a."),
    "ipca_month": (433, "% a.m."),
    "ipca_12m": (13522, "% em 12 meses"),
    "usd_brl": (10813, "R$ por US$"),
}


class BcbClient:
    def __init__(self, fetcher: CachedFetcher, today: dt.date | None = None):
        self.fetcher = fetcher
        self.today = today or dt.date.today()

    def series(self, code: int, days: int = WINDOW_DAYS) -> list[dict[str, Any]]:
        start = (self.today - dt.timedelta(days=days)).strftime("%d/%m/%Y")
        end = self.today.strftime("%d/%m/%Y")
        payload = self.fetcher.get_json(URL.format(code=code, start=start, end=end), SOURCE, TTL)
        if not isinstance(payload, list):
            raise SourceError(SOURCE, f"unexpected answer for series {code}")
        points = []
        for item in payload:
            day = dt.datetime.strptime(item["data"], "%d/%m/%Y").date()
            # The Selic target series is published ahead, up to the next Copom meeting.
            if day > self.today:
                continue
            points.append({"date": day.isoformat(), "value": float(item["valor"])})
        points.sort(key=lambda point: point["date"])
        return points

    def latest(self, name: str) -> dict[str, Any]:
        code, unit = SERIES[name]
        points = self.series(code)
        if not points:
            raise SourceError(SOURCE, f"no data for series {code}")
        return {**points[-1], "unit": unit, "series": code, "source": SOURCE}

    def snapshot(self) -> dict[str, Any]:
        values: dict[str, Any] = {}
        errors = []
        for name in SERIES:
            try:
                values[name] = self.latest(name)
            except SourceError as error:
                errors.append(str(error))
        return {"values": values, "errors": errors}
