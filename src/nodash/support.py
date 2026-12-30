"""Rules for the two household schemes, øre/kWh excluding VAT. Update once a year.

strømstøtte   the state pays 90 % of the spot price above a threshold, hour by hour (since 1 September 2023)
Norgespris    a fixed price instead of spot (since 1 October 2025), chosen per meter for a calendar year
Both cover up to 5,000 kWh a month for a home; a cabin can only choose Norgespris, up to 1,000 kWh a month.
Sources: regjeringen.no "Regjeringens strømtiltak"; Storting budget decision of 14 December 2026 for 2027.
"""
from __future__ import annotations

import pandas as pd

HOURLY_SUPPORT_FROM = "2023-09-01"
SHARE = 0.9
THRESHOLD = [("2023-09-01", 70.0), ("2024-01-01", 73.0), ("2025-01-01", 75.0), ("2026-01-01", 77.0), ("2027-01-01", 79.0)]
NORGESPRIS = [("2025-10-01", 40.0), ("2027-01-01", 45.0)]
RULES = {"share": SHARE, "threshold": THRESHOLD, "norgespris": NORGESPRIS, "vat": 1.25, "capHome": 5000, "capCabin": 1000}


def _step(days: pd.Index, table) -> pd.Series:
    """The value in force on each day ('YYYY-MM-DD'); NaN before the scheme started. Returned without the index."""
    out = pd.Series(float("nan"), index=range(len(days)))
    d = pd.Series(list(days), dtype=object)
    for start, value in table:
        out[d >= start] = value
    return out.to_numpy()


def thresholds(days: pd.Index):
    return _step(days, THRESHOLD)


def norgespris(days: pd.Index):
    return _step(days, NORGESPRIS)
