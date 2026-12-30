"""Norges Bank daily exchange rates: NOK per 1 EUR and per 1 GBP (business days)."""
from __future__ import annotations

import io
import logging
from datetime import datetime
from typing import Iterator

import pandas as pd

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
URL = "https://data.norges-bank.no/api/data/EXR/B.EUR+GBP.NOK.SP"


class NorgesBankClient:
    def __init__(self, session=None, timeout: float = 60):
        self.session = session or make_session()
        self.timeout = timeout

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        params = {"format": "csv", "startPeriod": start.date().isoformat(), "endPeriod": end.date().isoformat(), "locale": "en"}
        r = self.session.get(URL, params=params, timeout=self.timeout, headers={"Accept": "text/csv"})
        if r.status_code == 404 or not r.text.strip():      # nothing published in the window (weekend, holiday)
            yield pd.DataFrame()
            return
        r.raise_for_status()
        raw = pd.read_csv(io.StringIO(r.text), sep=";")
        missing = {"BASE_CUR", "TIME_PERIOD", "OBS_VALUE", "UNIT_MULT"} - set(raw.columns)
        if missing:
            raise RuntimeError(f"Norges Bank CSV is missing {missing}; got {list(raw.columns)}")
        yield pd.DataFrame({
            "startTime": pd.to_datetime(raw["TIME_PERIOD"]).dt.tz_localize("UTC"),
            "currency": raw["BASE_CUR"],
            "rate": pd.to_numeric(raw["OBS_VALUE"]) / 10.0 ** pd.to_numeric(raw["UNIT_MULT"]),   # some are quoted per 100
        })
