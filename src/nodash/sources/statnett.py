"""Statnett "Driftsdata" REST API (no key): near-real-time production, consumption and cross-zone flows.

Docs: https://driftsdata.statnett.no/restapi/swagger/docs/v1
Both feeds are "everything updated since X", so an update asks for the last few days and gets revisions too.
Flow sign: positive = from `outArea` to `inArea`. Great Britain is called EN in this feed.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Iterator

import pandas as pd

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
BASE = "https://driftsdata.statnett.no/restapi"
KINDS = {
    "production_consumption": "/ProductionConsumption/GetProductionConsumptionUpdatedSince",
    "flows": "/PhysicalFlow/GetTranFlowUpdatedSince",
}


class StatnettClient:
    def __init__(self, session=None, timeout: float = 900):
        self.session = session or make_session()
        self.timeout = timeout

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        kind = spec.options["kind"]
        since = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")   # fractions of a second return nothing
        r = self.session.get(BASE + KINDS[kind], params={"updatedSince": since}, timeout=self.timeout)
        r.raise_for_status()
        rows = r.json()
        log.info("%s since %s: %d rows", spec.name, since, len(rows))
        if not rows:
            yield pd.DataFrame()
            return
        df = pd.DataFrame(rows)
        df["startTime"] = pd.to_datetime(df["MeasureDate"], unit="ms", utc=True)
        df["updated"] = pd.to_datetime(df["TimestampUpdated"], unit="ms", utc=True)
        df = df[df.startTime >= pd.Timestamp(start)]
        if kind == "flows":
            df = df[df.OutAreaElspotId.str.startswith("NO") | df.InAreaElspotId.str.startswith("NO")]
            yield df.rename(columns={"OutAreaElspotId": "outArea", "InAreaElspotId": "inArea", "Value": "mw"})
        else:
            df = df[df.Country == spec.options.get("country", "NO")]
            yield df.rename(columns={"Type": "type", "Value": "mw"})
