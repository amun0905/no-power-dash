"""NVE reservoir statistics (no key): weekly filling per price zone and for Norway, since 1995.
Docs: https://biapi.nve.no/magasinstatistikk/swagger/index.html . One call returns the whole history."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Iterator

import pandas as pd

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
URL = "https://biapi.nve.no/magasinstatistikk/api/Magasinstatistikk/HentOffentligData"


class NveClient:
    def __init__(self, session=None, timeout: float = 120):
        self.session = session or make_session()
        self.timeout = timeout

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        r = self.session.get(URL, timeout=self.timeout)
        r.raise_for_status()
        df = pd.DataFrame(r.json())
        df = df[df.omrType.isin(["NO", "EL"])].copy()
        df["zone"] = ["NO" if t == "NO" else f"NO{n}" for t, n in zip(df.omrType, df.omrnr)]
        df["startTime"] = pd.to_datetime(df["dato_Id"]).dt.tz_localize("UTC")      # Sunday that ends the week
        df = df.rename(columns={"iso_aar": "isoYear", "iso_uke": "isoWeek", "fyllingsgrad": "fill",
                                "kapasitet_TWh": "capacityTWh", "fylling_TWh": "storedTWh"})
        df = df[(df.startTime >= pd.Timestamp(start)) & (df.startTime < pd.Timestamp(end))]
        log.info("%s: %d rows", spec.name, len(df))
        yield df
