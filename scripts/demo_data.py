"""Write a made-up store to ./demo-data and export it, for working on the website offline. NOT real data.
Then: python -m http.server 8000  ->  http://localhost:8000/site/?data=/demo-data/web"""
import numpy as np
import pandas as pd

from nodash.export import EXPORTS, NO
from nodash.registry import load_registry
from nodash.storage import Store
from nodash.transform import normalise

rng = np.random.default_rng(7)
reg, store = load_registry(), Store("demo-data")
now = pd.Timestamp.now(tz="UTC").floor("15min")
put = lambda n, d: (store.upsert(reg[n], normalise(d, reg[n])), store.write_manifest(reg[n], ""))

days = pd.date_range(pd.Timestamp("2023-01-01", tz="UTC"), now, freq="D")
put("fx_nok", pd.concat([pd.DataFrame({"startTime": days, "currency": c, "rate": r + rng.normal(0, .02, len(days)).cumsum() * .1}) for c, r in (("EUR", 11.3), ("GBP", 13.2))]))

q0, end = pd.Timestamp("2025-09-30T22:00Z"), (now.tz_convert("Europe/Oslo").normalize() + pd.DateOffset(days=2)).tz_convert("UTC")
levels = dict(NO1=70, NO2=78, NO3=35, NO4=18, NO5=66, SE1=25, SE2=26, SE3=48, SE4=62, DK1=80, DK2=82, FI=50, DE_LU=88, NL=86)
for a, b, f, m in ((pd.Timestamp("2022-12-31T23:00Z"), q0, "h", 60), (q0, end, "15min", 15)):
    t = pd.date_range(a, end if b == end else b, freq=f, inclusive="left")
    h = t.tz_convert("Europe/Oslo").hour + t.minute / 60
    shape = np.sin((h - 5) / 24 * 4 * np.pi) * .22 + np.cos(t.dayofyear / 365 * 2 * np.pi) * .35
    base = np.repeat(rng.normal(0, .25, len(t) // 24 + 1).cumsum() * .3, 24)[: len(t)]
    put("da_prices", pd.concat([pd.DataFrame({"startTime": t, "zone": z, "price": np.round(l * np.exp(shape * (l / 80) + np.tanh(base) * .5) + rng.normal(0, 2, len(t)), 2), "currency": "EUR", "resolution_min": m}) for z, l in levels.items()]))
t = pd.date_range(pd.Timestamp("2023-01-01", tz="UTC"), end, freq="h", inclusive="left")
put("da_gb", pd.DataFrame({"startTime": t, "price": 80 + 25 * np.sin((t.hour - 6) / 24 * 4 * np.pi) + rng.normal(0, 5, len(t))}))

t = pd.date_range(now - pd.Timedelta(days=14), now, freq="15min")
put("statnett_system", pd.concat([pd.DataFrame({"startTime": t, "type": k, "mw": v + a * np.sin(t.hour / 24 * 2 * np.pi) + rng.normal(0, a / 8, len(t)), "updated": now}) for k, v, a in (("ProductionHydro", 14000, 3000), ("ProductionWind", 1800, 700), ("ProductionThermal", 220, 10), ("ProductionNotSpecified", 80, 5), ("ConsumptionTotal", 19000, 1800))]))
links = dict([("NO1>NO2", -600), ("NO1>NO3", -370), ("NO1>NO5", -1400), ("NO1>SE3", -1500), ("NO2>DE", -1200), ("NO2>DK1", -590), ("NO2>EN", -1190), ("NO2>NL", 530), ("NO2>NO5", -130), ("NO3>NO4", -1140), ("NO3>NO5", 660), ("NO3>SE2", -290), ("NO4>FI", 38), ("NO4>SE1", 110), ("NO4>SE2", 30)])
t = pd.date_range(now - pd.Timedelta(days=30), now, freq="15min")
put("statnett_flows", pd.concat([pd.DataFrame({"startTime": t, "outArea": k.split(">")[0], "inArea": k.split(">")[1], "mw": v + rng.normal(0, 150, len(t)) + 500 * np.sin(t.hour / 4), "updated": now}) for k, v in links.items()]))

t = pd.date_range(pd.Timestamp("2025-01-01", tz="UTC"), now - pd.Timedelta(days=2), freq="h")
seas = 1 + .3 * np.cos(t.dayofyear / 365 * 2 * np.pi)
P = dict(NO1=2.2, NO2=5.5, NO3=2.2, NO4=3.6, NO5=3.8); C = dict(NO1=4.2, NO2=4.3, NO3=3.4, NO4=2.3, NO5=2.0)
put("production", pd.concat([pd.DataFrame({"startTime": t, "zone": z, "productionGroup": g, "quantityKwh": P[z] * 1e6 * w * seas * rng.uniform(.9, 1.1, len(t))}) for z in NO for g, w in (("hydro", .88), ("wind", .1), ("thermal", .01), ("solar", .005), ("other", .002))]))
put("consumption", pd.concat([pd.DataFrame({"startTime": t, "zone": z, "consumptionGroup": g, "quantityKwh": C[z] * 1e6 * w * seas * rng.uniform(.9, 1.1, len(t)), "meteringPointCount": 1000}) for z in NO for g, w in (("household", .3), ("cabin", .03), ("primary", .03), ("secondary", .42), ("tertiary", .22))]))
t = pd.date_range("2025-09-30T22:00Z", now - pd.Timedelta(days=2), freq="h")
u = np.linspace(.3, .72, len(t)); hr = t.tz_convert("Europe/Oslo").hour
rows = []
for z, s in zip(NO, (1, 1.15, .9, .06, 1.05)):
    for g, to, m, k in (("household", 8000, 200e3, .6), ("household", 16000, 200e3, 1.3), ("household", 999999999999, 250e3, 2.6), ("cabin", 3000, 1e4, .2), ("cabin", 7000, 2e4, .5), ("cabin", 999999999999, 3e4, 1.2)):
        n = np.clip(u * s * (.7 + .3 * k / 2), 0, .97) * m; use = k * (1 + .25 * np.sin((hr - 6) / 24 * 4 * np.pi))
        rows.append(pd.DataFrame({"startTime": t, "zone": z, "consumptionGroup": g, "eacFrom": 0, "eacTo": to, "metersNorgespris": n.round(), "metersOther": (m - n).round(), "metersTotal": m, "kwhNorgespris": n * use * 1.06, "kwhOther": (m - n) * use, "kwhTotal": m * use}))
put("norgespris", pd.concat(rows))
mth = pd.date_range("2025-10-01", now.tz_localize(None), freq="MS").tz_localize("Europe/Oslo").tz_convert("UTC")
put("cost_comparison", pd.concat([pd.DataFrame({"startTime": mth, "zone": z, "consumptionGroup": g, "eac": e, "quantityKwh": e / 12, "costSpotPrice": e / 12 * l / 100 * rng.uniform(.7, 1.6, len(mth)), "costNorwayPrice": e / 12 * .4, "costSupportPrice": e / 12 * min(l, 82) / 100}) for z, l in zip(NO, (90, 100, 45, 25, 88)) for g, e in (("household", 8000), ("household", 16000), ("household", 25000), ("cabin", 5000))]))

w = pd.date_range(pd.Timestamp("2000-01-02", tz="UTC"), now, freq="W-SUN"); iso = w.isocalendar()
f = .62 + .27 * np.cos((iso.week.to_numpy().astype(float) - 41) / 52 * 2 * np.pi)
put("reservoirs", pd.concat([pd.DataFrame({"startTime": w, "zone": z, "isoYear": iso.year.to_numpy(), "isoWeek": iso.week.to_numpy(), "fill": np.clip(f + rng.normal(0, .012, len(w)).cumsum() * .3 % .2 - .1, .1, 1), "capacityTWh": c, "storedTWh": f * c}) for z, c in (("NO", 87.4), ("NO1", 6), ("NO2", 34), ("NO3", 8.9), ("NO4", 21.1), ("NO5", 17.4))]))
w = w[w >= pd.Timestamp("2025-01-01", tz="UTC")]
put("hydro_balance", pd.concat([pd.DataFrame({"startTime": w, "zone": z, "reservoirDev": (r := rng.normal(0, .6 * s, len(w)).cumsum()), "snowSoilDev": (n := rng.normal(0, .4 * s, len(w)).cumsum()), "balance": r + n, "precip": 2.4 * s, "precipPct": rng.integers(20, 200, len(w)), "inflow": 2 * s, "inflowPct": rng.integers(40, 170, len(w)), "ytdPrecip": 100 * s, "ytdPrecipDev": -20 * s, "ytdInflow": 110 * s, "ytdInflowDev": -18 * s}) for z, s in (("NO", 1), ("NO1", .15), ("NO2", .4), ("NO3", .15), ("NO4", .2), ("NO5", .25))]))
qs = pd.date_range(pd.Timestamp("2012-01-01", tz="UTC"), now - pd.Timedelta(days=100), freq="QS"); lab = [f"{x.year} Q{x.quarter}" for x in qs]
put("ssb_household", pd.concat([pd.DataFrame({"startTime": qs, "quarter": lab, "series": k, "value": v * rng.uniform(.8, 1.3, len(qs))}) for k, v in dict(KraftprisUA=60, KraftprisIA=75, NettleieUA=33, NettleieIA=55, KraftOgNettUA=93, KraftOgNettIA=130, KraftOgNettIUStrSt=115, ForbrAvgKraft=15, MvaProsent=25, StoetteMyndighet=10, StroemStoette=10, NorgesPris=20).items()]))
put("ssb_contracts", pd.concat([pd.DataFrame({"startTime": qs, "quarter": lab, "series": s, "item": i, "value": v * rng.uniform(.8, 1.3, len(qs))}) for s in ("KraftprisEA", "Fordeling") for i, v in {"1": 60, "1.1": 50, "1.2": 60, "1.3": 75, "2": 60, "3": 55, "4": 40}.items()]))
for name, fn in EXPORTS.items():
    fn(store, reg); print("exported", name)
