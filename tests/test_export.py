"""Export maths on a small store."""
import numpy as np
import pandas as pd

from nodash import support
from nodash.battery import daily_revenue, optimise
from nodash.export import _coupling, hourly, prices_wide
from nodash.registry import load_registry
from nodash.storage import Store
from nodash.transform import normalise

REG = load_registry()


def test_battery_by_hand():
    p = np.array([[10.0, 10, 100, 100, 10, 10, 100, 100] + [50] * 16])
    # two cycles: buy 4 MWh at 10, sell 4 x 0.88 at 100
    assert abs(optimise(p, 1.0)[0] - (4 * 88 - 40)) < 1e-9
    assert optimise(np.full((1, 24), 50.0), 1.0)[0] == 0                         # flat prices: stay idle
    assert abs(optimise(p, 1.0, cycles=1)[0] - (2 * 88 - 20)) < 1e-9


def test_quarters_never_earn_less_than_their_hourly_average():
    q = np.random.default_rng(0).normal(50, 40, (30, 96))
    assert (optimise(q, .25) >= optimise(q.reshape(30, 24, 4).mean(axis=2), 1.0) - 1e-9).all()


def test_clock_change_days_and_gaps():
    t = pd.date_range("2026-03-27T23:00Z", "2026-03-30T22:00Z", freq="h", inclusive="left")
    w = pd.DataFrame({"NO1": np.arange(len(t), dtype=float)}, index=t)
    w.iloc[5] = np.nan
    r = daily_revenue(w, 1.0).NO1
    assert list(r.dropna().index) == ["2026-03-29", "2026-03-30"]                 # 23-hour day kept, day with a gap left out


def test_support_rules_change_with_the_year():
    d = pd.Index(["2023-08-31", "2025-09-30", "2025-10-01", "2026-12-31", "2027-01-01"])
    assert np.array_equal(support.thresholds(d), [np.nan, 75, 75, 77, 79], equal_nan=True)
    assert np.array_equal(support.norgespris(d), [np.nan, np.nan, 40, 40, 45], equal_nan=True)


def test_gb_is_converted_and_hourly_zones_fill_the_hour(tmp_path):
    s = Store(str(tmp_path))
    q = pd.date_range("2026-01-05T00:00Z", periods=8, freq="15min")
    put = lambda n, d: s.upsert(REG[n], normalise(pd.DataFrame(d), REG[n]))
    put("da_prices", {"startTime": q, "zone": "NO2", "price": range(8), "currency": "EUR", "resolution_min": 15})
    put("da_gb", {"startTime": q[::4], "price": [80.0, 100.0]})
    put("fx_nok", {"startTime": pd.to_datetime(["2026-01-02", "2026-01-02"], utc=True), "currency": ["EUR", "GBP"], "rate": [10.0, 12.5]})
    w = prices_wide(s, REG)
    assert list(w.GB) == [100.0] * 4 + [125.0] * 4 and list(w.NO2) == list(range(8))
    assert list(hourly(w).NO2) == [1.5, 5.5]


def test_same_price_share_counts_quarters_as_quarters():
    old, new = pd.date_range("2025-09-01", periods=1, freq="h", tz="UTC"), pd.date_range("2025-12-01", periods=4, freq="15min", tz="UTC")
    w = pd.DataFrame({"NO1": [1.0, 5, 5, 5, 5], "NO2": [1.0, 5, 5, 9, 9]}, index=old.append(new))
    assert _coupling(w, ["NO1", "NO2"])[0][1] == 75.0


def test_endpoint_slips_are_tolerated():
    import pytest
    from nodash.storage import clean_endpoint
    want = "https://abc123.r2.cloudflarestorage.com"
    for v in (want, "abc123.r2.cloudflarestorage.com", f" {want}/ \n", f'"{want}/gb-power-data"'):
        assert clean_endpoint(v) == want
    with pytest.raises(ValueError) as e:
        clean_endpoint("s3cr3tvaluewithoutdots")
    assert "s3cr3t" not in str(e.value)
