"""Statistics Norway (SSB) PxWeb API (no key): quarterly electricity prices. Returns long rows: series, item, value."""
from __future__ import annotations

import itertools
import logging
from datetime import datetime
from typing import Iterator

import pandas as pd

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
URL = "https://data.ssb.no/api/v0/en/table/{table}"


def parse_jsonstat(doc: dict) -> pd.DataFrame:
    dims = doc["id"]
    codes = []
    for d in dims:
        idx = doc["dimension"][d]["category"]["index"]
        codes.append(sorted(idx, key=idx.get) if isinstance(idx, dict) else list(idx))
    rows = [dict(zip(dims, c)) for c in itertools.product(*codes)]
    df = pd.DataFrame(rows)
    df["value"] = [doc["value"].get(str(i)) for i in range(len(df))] if isinstance(doc["value"], dict) else doc["value"]
    return df


class SsbClient:
    def __init__(self, session=None, timeout: float = 90):
        self.session = session or make_session()
        self.timeout = timeout

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        o = spec.options
        r = self.session.post(URL.format(table=o["table"]), timeout=self.timeout,
                              json={"query": [], "response": {"format": "json-stat2"}})
        r.raise_for_status()
        df = parse_jsonstat(r.json())
        q = df.Tid.str.extract(r"(\d{4})K(\d)").astype(int)
        df["startTime"] = pd.to_datetime(dict(year=q[0], month=q[1] * 3 - 2, day=1), utc=True)
        df["quarter"] = df.Tid.str.replace("K", " Q")
        df["series"] = df["ContentsCode"]
        df["item"] = df[o["item"]] if o.get("item") else "all"
        df = df.dropna(subset=["value"])
        df = df[(df.startTime >= pd.Timestamp(start)) & (df.startTime < pd.Timestamp(end))]
        log.info("%s: %d rows", spec.name, len(df))
        yield df
