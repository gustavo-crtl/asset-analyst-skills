"""US Treasury: daily par yield curve, the reference for US bond ETFs."""

from __future__ import annotations

import csv
import datetime as dt
import io
from typing import Any

from ..cache import CachedFetcher
from ..net import SourceError

SOURCE = "US Treasury (daily par yield curve)"
URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
       "{year}/all?type=daily_treasury_yield_curve&field_tdr_date_value={year}&_format=csv")
TTL = 6 * 3600
# Column in the CSV -> name in the output.
TENORS = {"3 Mo": "3m", "2 Yr": "2y", "5 Yr": "5y", "10 Yr": "10y", "20 Yr": "20y", "30 Yr": "30y"}


class TreasuryClient:
    def __init__(self, fetcher: CachedFetcher, today: dt.date | None = None):
        self.fetcher = fetcher
        self.today = today or dt.date.today()

    def _year(self, year: int) -> list[dict[str, str]]:
        text = self.fetcher.get(URL.format(year=year), SOURCE, TTL).decode("utf-8-sig", "replace")
        rows = list(csv.DictReader(io.StringIO(text)))
        if rows and "Date" not in rows[0]:
            raise SourceError(SOURCE, f"unexpected answer for {year}")
        return rows

    def curve(self) -> dict[str, Any]:
        """Latest published curve, as fractions (0.045 = 4.5% a year)."""
        try:
            latest = self._latest(self.today.year)
        except SourceError:
            # The file of a new year does not exist until its first business day.
            if self.today.month > 1:
                raise
            latest = None
        latest = latest or self._latest(self.today.year - 1)
        if latest is None:
            raise SourceError(SOURCE, "no yield curve published")
        day, row = latest
        try:
            yields = {name: round(float(row[column]) / 100, 6) for column, name in TENORS.items() if row.get(column)}
        except ValueError as error:
            raise SourceError(SOURCE, "unexpected value in the yield curve") from error
        return {"date": day.isoformat(), "yields": yields, "source": SOURCE}

    def _latest(self, year: int) -> tuple[dt.date, dict[str, str]] | None:
        try:
            dated = [(dt.datetime.strptime(row["Date"], "%m/%d/%Y").date(), row) for row in self._year(year)]
        except ValueError as error:
            raise SourceError(SOURCE, "unexpected date in the yield curve") from error
        return max((item for item in dated if item[0] <= self.today), key=lambda item: item[0], default=None)
