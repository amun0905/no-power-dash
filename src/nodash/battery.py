"""Best day-ahead arbitrage for a battery, day by day, with perfect foresight (same method as gb-power-dash).

1 MW in or out. In each step it charges, discharges or rests, starts and ends the day empty, never holds more than
DURATION_H MWh and discharges at most MAX_CYCLES full cycles. Losses are taken on the way out. Solved exactly by dynamic
programming over (energy stored, energy discharged so far), for all days of the same length at once.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DURATION_H = 2
ROUND_TRIP = 0.88
MAX_CYCLES = 2
TZ = "Europe/Oslo"


def optimise(prices: np.ndarray, step_h: float, duration_h: float = DURATION_H, eff: float = ROUND_TRIP, cycles: float = MAX_CYCLES) -> np.ndarray:
    """prices: days x steps (money per MWh, no gaps). Returns the best earnings per MW for each day."""
    n, steps = prices.shape
    S = round(duration_h / step_h)
    O = min(round(duration_h * cycles / step_h), steps // 2)
    best = np.full((n, S + 1, O + 1), -np.inf)
    best[:, 0, 0] = 0.0
    for k in range(steps):
        p = prices[:, k][:, None, None] * step_h
        nxt = best.copy()
        nxt[:, 1:, :] = np.maximum(nxt[:, 1:, :], best[:, :-1, :] - p)
        nxt[:, :-1, 1:] = np.maximum(nxt[:, :-1, 1:], best[:, 1:, :-1] + eff * p)
        best = nxt
    return best[:, 0, :].max(axis=1)


def daily_revenue(w: pd.DataFrame, step_h: float) -> pd.DataFrame:
    """w: UTC time x zone at a fixed step. -> Norwegian day x zone; days with missing prices are left empty."""
    if w.empty:
        return pd.DataFrame()
    day = w.index.tz_convert(TZ).strftime("%Y-%m-%d")
    out = {}
    for z in w.columns:
        s = w[z]
        groups: dict[int, tuple[list, list]] = {}
        for d, x in s.groupby(day):
            v = x.to_numpy(dtype=float)
            t0 = pd.Timestamp(d, tz=TZ)
            expected = round(((t0 + pd.DateOffset(days=1)) - t0) / pd.Timedelta(hours=step_h))
            if len(v) == expected and not np.isnan(v).any():
                ds, vs = groups.setdefault(expected, ([], []))
                ds.append(d); vs.append(v)
        r = {}
        for ds, vs in groups.values():
            r.update(zip(ds, optimise(np.array(vs), step_h)))
        out[z] = pd.Series(r, dtype=float)
    return pd.DataFrame(out).sort_index()
