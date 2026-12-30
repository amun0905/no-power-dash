"""Elhub Energy Data API (no key): metered production and consumption, and how homes use Norgespris.

Docs: https://api.elhub.no/energy-data-api
JSON:API: data[] has one entry per price area and the rows sit in the one list-valued attribute.
Dates are Norwegian calendar days; windows are capped at a month and may not end in the future.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Iterator
from zoneinfo import ZoneInfo

import pandas as pd

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
URL = "https://api.elhub.no/energy-data/v0/price-areas"
OSLO = ZoneInfo("Europe/Oslo")

RENAME = {
    "estimatedAnnualConsumptionFrom": "eacFrom", "estimatedAnnualConsumptionTo": "eacTo",
    "estimatedAnnualConsumption": "eac", "quantityKwhNorwayPrice": "kwhNorgespris",
    "quantityKwhNotNorwayPrice": "kwhOther", "meteringPointCountNorwayPrice": "metersNorgespris",
    "meteringPointCountNotNorwayPrice": "metersOther", "totalQuantityKwh": "kwhTotal", "totalMeteringPointCount": "metersTotal",
}


def parse(doc: dict) -> pd.DataFrame:
    frames = []
    for area in doc.get("data", []):
        for value in area["attributes"].values():
            if isinstance(value, list) and value:
                f = pd.DataFrame(value)
                f["zone"] = area["id"]
                frames.append(f)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True).rename(columns=RENAME)


class ElhubClient:
    def __init__(self, session=None, timeout: float = 180, today=None):
        self.session = session or make_session()
        self.timeout = timeout
        self.today = today or datetime.now(OSLO).date()

    def _get(self, params: dict) -> pd.DataFrame:
        r = self.session.get(URL, params=params, timeout=self.timeout)
        if r.status_code >= 400:
            raise RuntimeError(f"Elhub {r.url} -> {r.status_code}: {r.text[:300]}")
        return parse(r.json())

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        o = spec.options
        first = start.astimezone(OSLO).date()
        if o.get("monthly"):
            first = first.replace(day=1)
        last = min(end.astimezone(OSLO).date() + timedelta(days=1), self.today)
        cur = first
        while cur < last:
            nxt = min(cur + timedelta(days=spec.chunk_days), last)
            if not o.get("monthly"):                          # "one month" means a calendar month: 28 days from 1 February
                nxt = min(nxt, (pd.Timestamp(cur) + pd.DateOffset(months=1)).date())
            base = {"dataset": o["dataset"], "startDate": cur.isoformat(), "endDate": nxt.isoformat(), **o.get("params", {})}
            if o.get("monthly"):
                base["contractYear"] = max(2026, cur.year)       # a Norgespris agreement runs for a calendar year
                nxt = min(nxt, cur.replace(month=12, day=31) + timedelta(days=1))
                base["endDate"] = min(nxt, self.today).isoformat()
            for extra in o.get("cases") or [{}]:
                df = self._get({**base, **extra})
                log.info("%s %s..%s %s: %d rows", spec.name, cur, nxt, extra or "", len(df))
                yield df
            cur = nxt
