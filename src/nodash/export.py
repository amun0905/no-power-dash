"""Build web/*.json, the ready-made chart data the website reads.

  overview.json        prices (15-minute today and tomorrow, hourly for 30 days), live system and flows
  prices.json          daily prices since 2020, yearly statistics, how often zones share a price
  hourly/<ZONE>.json   hourly prices per Norwegian day since 2024 (battery settings, heatmap)
  battery.json         best day-ahead arbitrage per zone and day
  hydro.json           reservoirs, hydrological balance, inflow
  retail.json          spot vs strømstøtte vs Norgespris, uptake, consumption profiles, SSB prices
  supply.json          metered production and consumption per zone
  status.json          data freshness and credits

Prices are stored in EUR/MWh, the currency of the auction, next to the NOK-per-EUR rate, so the site can show either
EUR/MWh or øre/kWh (1 øre/kWh = 10 NOK/MWh). Days are Norwegian calendar days.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import support
from .battery import DURATION_H, MAX_CYCLES, ROUND_TRIP, daily_revenue
from .pipeline import freshness
from .registry import DatasetSpec
from .sources import SOURCES, credits, is_configured
from .storage import Store

log = logging.getLogger(__name__)

TZ = "Europe/Oslo"
NO = ["NO1", "NO2", "NO3", "NO4", "NO5"]
NEIGHBOURS = ["SE1", "SE2", "SE3", "SE4", "DK1", "DK2", "FI", "DE_LU", "NL", "GB"]
ALL = NO + NEIGHBOURS
QUARTER_START = "2025-10-01"          # first delivery day of 15-minute day-ahead prices
HOURLY_START = "2024-01-01"
SAME_PRICE = 1.0 + 1e-9               # EUR/MWh: closer than this counts as "nearly the same price"
EXTERNAL = {"EN": "GB", "DE": "DE_LU"}  # Statnett's names -> ours


# ---------------------------------------------------------------- helpers

def num(v, nd=2):
    if v is None or v is pd.NA or (isinstance(v, (float, np.floating)) and not math.isfinite(v)):
        return None
    r = round(float(v), nd)
    return int(r) if nd == 0 else r


def col(s, nd=2) -> list:
    return [num(v, nd) for v in s]


def ms(index) -> list[int]:
    return [int(t.timestamp() * 1000) for t in index]


def utcnow() -> pd.Timestamp:
    return pd.Timestamp(datetime.now(timezone.utc))


def day_of(ts: pd.Series) -> pd.Series:
    return ts.dt.tz_convert(TZ).dt.strftime("%Y-%m-%d")


def write(store: Store, name: str, body: dict, *sources: str) -> dict:
    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **body, "sources": credits(*sources)}
    store.write_json(f"{store.root}/web/{name}.json", out, compact=True)
    log.info("wrote web/%s.json", name)
    return out


def fx_daily(store, reg, code="EUR") -> pd.Series:
    """NOK per unit of currency for every calendar day (last published rate carried forward), indexed 'YYYY-MM-DD'."""
    d = store.read(reg["fx_nok"])
    d = d[d.currency == code].sort_values("startTime")
    if d.empty:
        return pd.Series(dtype=float)
    s = d.set_index(d.startTime.dt.strftime("%Y-%m-%d")).rate
    idx = pd.date_range(s.index[0], (utcnow() + pd.Timedelta(days=3)).strftime("%Y-%m-%d")).strftime("%Y-%m-%d")
    return s.reindex(idx).ffill()


def prices_wide(store, reg, start=None, end=None) -> pd.DataFrame:
    """startTime x zone in EUR/MWh at the published resolution. Hourly zones are repeated over the quarters of the hour
    from the first 15-minute day. GB is converted from GBP with the day's NOK cross rate."""
    d = store.read(reg["da_prices"], start, end)
    w = d.pivot_table(index="startTime", columns="zone", values="price", aggfunc="last") if len(d) else pd.DataFrame()
    gb = store.read(reg["da_gb"], start, end)
    if len(gb):
        eur, gbp = fx_daily(store, reg, "EUR"), fx_daily(store, reg, "GBP")
        cross = day_of(gb.startTime).map(gbp / eur)
        g = pd.Series((gb.price * cross).to_numpy(), index=pd.DatetimeIndex(gb.startTime)).dropna()
        w = w.join(g[~g.index.duplicated(keep="last")].rename("GB"), how="outer") if len(w) else g.to_frame("GB")
    if w.empty:
        return w
    w = w.sort_index()
    q0 = pd.Timestamp(QUARTER_START, tz=TZ).tz_convert("UTC")
    old, new = w[w.index < q0], w[w.index >= q0]
    old = old[old.index.minute == 0]
    if len(new):
        grid = pd.date_range(new.index[0].floor("h"), new.index[-1].floor("h") + pd.Timedelta(minutes=45), freq="15min")
        new = new.reindex(grid)
        # a price given on the hour only holds for the whole hour (GB); true 15-minute series have no holes to fill
        new = new.groupby(new.index.floor("h")).ffill(limit=3)
    out = pd.concat([old, new])
    out.index.name = "startTime"
    return out.reindex(columns=[z for z in ALL if z in out.columns])


def hourly(w: pd.DataFrame) -> pd.DataFrame:
    return w.groupby(w.index.floor("h")).mean()


# ---------------------------------------------------------------- overview

def export_overview(store, reg, now=None):
    now = pd.Timestamp(now) if now is not None else utcnow()
    today = now.tz_convert(TZ).normalize()
    w = prices_wide(store, reg, now - pd.Timedelta(days=31), now + pd.Timedelta(days=3))
    h = hourly(w)
    h = h[h.index >= (today - pd.Timedelta(days=30)).tz_convert("UTC")]
    q = w[w.index >= today.tz_convert("UTC")]
    fx = fx_daily(store, reg)
    fx_of = lambda idx: [num(fx.get(d), 4) for d in idx.tz_convert(TZ).strftime("%Y-%m-%d")]

    sysd = store.read(reg["statnett_system"], now - pd.Timedelta(days=15))
    system = {}
    if len(sysd):
        s = sysd.pivot_table(index="startTime", columns="type", values="mw", aggfunc="last").sort_index()
        # the newest quarters can lack one of the types for a while: only show quarters where hydro and consumption are both in
        need = [c for c in ("ProductionHydro", "ConsumptionTotal") if c in s]
        s = s.dropna(subset=need)
        system = {"t": ms(s.index), "series": {c: col(s[c], 0) for c in s.columns}}

    fl = store.read(reg["statnett_flows"], now - pd.Timedelta(days=31))
    flows = {"latest": None, "t": [], "external": {}}
    if len(fl):
        fl = fl.dropna(subset=["mw"]).replace({"outArea": EXTERNAL, "inArea": EXTERNAL})
        f = fl.assign(link=fl.outArea + ">" + fl.inArea).pivot_table(index="startTime", columns="link", values="mw", aggfunc="last").sort_index()
        full = f.dropna()
        if len(full):
            flows["latest"] = {"t": int(full.index[-1].timestamp() * 1000), "mw": {k: num(v, 0) for k, v in full.iloc[-1].items()}}
        ext = {}
        for link in f.columns:
            a, b = link.split(">")
            if a in NO and b in NO:
                continue
            other, sign = (b, 1) if a in NO else (a, -1)
            ext[other] = ext.get(other, 0) + sign * f[link]
        e = hourly(pd.DataFrame(ext))
        flows["t"], flows["external"] = ms(e.index), {k: col(e[k], 0) for k in e.columns}

    return write(store, "overview", {
        "now": int(now.timestamp() * 1000), "today": today.strftime("%Y-%m-%d"),
        "quarters": {"t": ms(q.index), "fx": fx_of(q.index), "prices": {z: col(q[z]) for z in q.columns}},
        "hours": {"t": ms(h.index), "fx": fx_of(h.index), "prices": {z: col(h[z]) for z in h.columns}},
        "system": system, "flows": flows,
    }, "entsoe", "neso", "statnett", "norges_bank")


# ---------------------------------------------------------------- prices

def _coupling(w: pd.DataFrame, zones: list[str]) -> list[list]:
    """Share of time (%) that two zones had nearly the same day-ahead price. Rows weigh their own length.
    Exact matches are rare since the Nordics went flow-based (30 October 2024), hence the tolerance."""
    q0 = pd.Timestamp(QUARTER_START, tz=TZ).tz_convert("UTC")
    weight = np.where(w.index < q0, 1.0, 0.25)
    out = []
    for a in zones:
        row = []
        for b in zones:
            if a not in w or b not in w:
                row.append(None); continue
            ok = (w[a].notna() & w[b].notna()).to_numpy()
            tot = weight[ok].sum()
            row.append(num(100 * weight[ok & ((w[a] - w[b]).abs() < SAME_PRICE).to_numpy()].sum() / tot, 1) if tot else None)
        out.append(row)
    return out


def export_prices(store, reg, now=None):
    now = pd.Timestamp(now) if now is not None else utcnow()
    w = prices_wide(store, reg)
    if w.empty:
        raise RuntimeError("no prices stored yet")
    h = hourly(w)
    day = h.index.tz_convert(TZ).strftime("%Y-%m-%d")
    g = h.groupby(day)
    n = g.count()
    avg, lo, hi = (x.where(n >= 20) for x in (g.mean(), g.min(), g.max()))
    fx = fx_daily(store, reg)
    stats = {}
    local_year = h.index.tz_convert(TZ).year
    for z in h.columns:
        rows = []
        for y in sorted(set(local_year)):
            s = h.loc[local_year == y, z].dropna()
            if len(s) < 24 * 25:
                continue
            days = [d for d in avg.index if d.startswith(str(y))]
            rows.append({"year": int(y), "hours": len(s), "avg": num(s.mean()), "median": num(s.median()), "min": num(s.min()), "max": num(s.max()),
                         "spread": num((hi.loc[days, z] - lo.loc[days, z]).mean()), "negative": int((s < 0).sum()), "above200": int((s > 200).sum()),
                         "avgNok": num((s * fx.reindex(h.index[(local_year == y)].tz_convert(TZ).strftime("%Y-%m-%d")).set_axis(h.index[local_year == y]).reindex(s.index)).mean() / 10)})
        stats[z] = rows
    past = w[w.index < now]
    periods = {"30 days": past[past.index >= now - pd.Timedelta(days=30)], "12 months": past[past.index >= now - pd.Timedelta(days=365)]}
    ly = past.index.tz_convert(TZ).year
    for y in sorted(set(ly), reverse=True):
        periods[f"y{y}"] = past[ly == y]          # not plain digits: browsers would sort those keys first
    out = write(store, "prices", {
        "days": list(avg.index), "fx": [num(fx.get(d), 4) for d in avg.index],
        "zones": {z: {"avg": col(avg[z]), "min": col(lo[z]), "max": col(hi[z])} for z in h.columns},
        "stats": stats, "coupling": {"zones": [z for z in ALL if z in w.columns], "periods": {k: _coupling(v, [z for z in ALL if z in w.columns]) for k, v in periods.items() if len(v)}},
    }, "entsoe", "neso", "norges_bank")

    h2 = h[h.index >= pd.Timestamp(HOURLY_START, tz=TZ)]
    d2 = h2.index.tz_convert(TZ).strftime("%Y-%m-%d")
    for z in h2.columns:
        days, rows = [], []
        for d, x in h2[z].groupby(d2):
            if x.notna().sum() >= 20:
                days.append(d); rows.append(col(x, 1))
        write(store, f"hourly/{z}", {"zone": z, "days": days, "fx": [num(fx.get(d), 4) for d in days], "prices": rows}, "entsoe" if z != "GB" else "neso", "norges_bank")
    return out


# ---------------------------------------------------------------- battery

def export_battery(store, reg, now=None):
    w = prices_wide(store, reg)
    h = hourly(w)
    hr = daily_revenue(h, 1.0)
    q0 = pd.Timestamp(QUARTER_START, tz=TZ).tz_convert("UTC")
    zones_q = [z for z in w.columns if z != "GB"]                 # GB's auction is hourly
    qr = daily_revenue(w.loc[w.index >= q0, zones_q], 0.25)
    fx = fx_daily(store, reg)
    days = list(hr.index)
    return write(store, "battery", {
        "assumptions": {"durationHours": DURATION_H, "roundTrip": ROUND_TRIP, "maxCycles": MAX_CYCLES},
        "days": days, "fx": [num(fx.get(d), 4) for d in days],
        "hourly": {z: col(hr[z], 1) for z in hr.columns},
        "quarterly": {"days": list(qr.index), "zones": {z: col(qr[z], 1) for z in qr.columns}},
    }, "entsoe", "neso", "norges_bank")


# ---------------------------------------------------------------- hydro

def export_hydro(store, reg, now=None):
    r = store.read(reg["reservoirs"])
    if r.empty:
        raise RuntimeError("no reservoir data stored yet")
    r = r.sort_values("startTime")
    year = int(r.isoYear.max())
    zones = {}
    for z, d in r.groupby("zone"):
        p = d.pivot_table(index="isoWeek", columns="isoYear", values="fill", aggfunc="last").reindex(range(1, 54)) * 100
        ref = p[[y for y in p.columns if year - 20 <= y < year]]
        full = ref.loc[:, ref.notna().sum() >= 50]
        med, mn, mx = full.median(axis=1), full.min(axis=1), full.max(axis=1)
        last = d.iloc[-1]
        m = float(med.get(int(last.isoWeek), np.nan))
        zones[z] = {
            "capacity": num(last.capacityTWh, 1), "stored": num(last.storedTWh, 1), "fill": num(last.fill * 100, 1), "week": int(last.isoWeek),
            "date": last.startTime.strftime("%Y-%m-%d"), "median": num(m, 1), "devTWh": num((last.fill * 100 - m) / 100 * last.capacityTWh, 1),
            "min": col(mn, 1), "max": col(mx, 1), "med": col(med, 1),
            "years": {str(y): col(p[y], 1) for y in p.columns if y >= year - 6}, "refYears": [int(full.columns.min()), int(full.columns.max())],
        }
        s = d[d.isoYear >= 2015]
        zones[z]["series"] = {"t": list(s.startTime.dt.strftime("%Y-%m-%d")), "fill": col(s.fill * 100, 1),
                              "dev": [num(f * 100 - float(med.get(int(k), np.nan)), 1) for f, k in zip(s.fill, s.isoWeek)]}

    b = store.read(reg["hydro_balance"])
    balance = {}
    for z, d in b.sort_values("startTime").groupby("zone"):
        balance[z] = {"t": list(d.startTime.dt.strftime("%Y-%m-%d")), **{c: col(d[c], 1) for c in
                      ("balance", "reservoirDev", "snowSoilDev", "precip", "precipPct", "inflow", "inflowPct", "ytdPrecip", "ytdPrecipDev", "ytdInflow", "ytdInflowDev")}}

    # weekly hydro output, change in storage and price per zone, on NVE's weeks (Monday to Sunday, Norwegian time)
    prod = store.read(reg["production"])
    weekly = {}
    if len(prod):
        prod = prod[prod.productionGroup == "hydro"]
        sunday = lambda t: (t.dt.tz_convert(TZ).dt.tz_localize(None).dt.normalize() + pd.to_timedelta(6 - t.dt.tz_convert(TZ).dt.weekday, unit="D")).dt.strftime("%Y-%m-%d")
        ph = prod.assign(week=sunday(prod.startTime)).groupby(["week", "zone"]).quantityKwh.agg(["sum", "count"])
        gen = (ph["sum"] / 1e9).where(ph["count"] >= 167).unstack("zone")
        st = r.assign(week=r.startTime.dt.strftime("%Y-%m-%d")).pivot_table(index="week", columns="zone", values="storedTWh", aggfunc="last")
        h = hourly(prices_wide(store, reg, gen.index.min()))
        wk = pd.DataFrame({"startTime": h.index})
        price = h.groupby(sunday(wk.startTime).to_numpy()).mean()
        gen["NO"] = gen[[z for z in NO if z in gen]].sum(axis=1, min_count=5)
        fx = fx_daily(store, reg)
        for z in ["NO"] + NO:
            if z not in gen or z not in st:
                continue
            delta = st[z].diff().reindex(gen.index)
            weekly[z] = {"t": list(gen.index), "hydro": col(gen[z], 3), "inflow": col(gen[z] + delta, 3),
                         "price": col(price[z].reindex(gen.index), 1) if z in price else None}
        weekly["fx"] = [num(fx.get(d), 4) for d in gen.index]
    return write(store, "hydro", {"year": year, "zones": zones, "balance": balance, "weekly": weekly},
                 "nve", "nve_reports", "elhub", "entsoe", "norges_bank")


# ---------------------------------------------------------------- retail

BANDS = {8000: "Under 8,000 kWh", 16000: "8,000–16,000 kWh", 999999999999: "Over 16,000 kWh"}


def export_retail(store, reg, now=None):
    now = pd.Timestamp(now) if now is not None else utcnow()
    fx = fx_daily(store, reg)
    h = hourly(prices_wide(store, reg, support.HOURLY_SUPPORT_FROM))
    h = h[[z for z in NO if z in h]]
    day = pd.Index(h.index.tz_convert(TZ).strftime("%Y-%m-%d"))
    ore = h.mul(day.map(fx).to_numpy(dtype=float), axis=0) / 10                          # øre/kWh excl. VAT
    thr, npris = support.thresholds(day), support.norgespris(day)
    after = ore.apply(lambda s: s - support.SHARE * (s - thr).clip(lower=0))
    n = ore.groupby(day).count()
    d_spot, d_after = ore.groupby(day).mean().where(n >= 20), after.groupby(day).mean().where(n >= 20)
    days = list(d_spot.index)
    daily = {"days": days, "spot": {z: col(d_spot[z], 1) for z in d_spot}, "support": {z: col(d_after[z], 1) for z in d_after},
             "norgespris": [num(v, 2) for v in support.norgespris(pd.Index(days))], "threshold": [num(v, 0) for v in support.thresholds(pd.Index(days))]}

    c = store.read(reg["cost_comparison"]).sort_values("startTime")
    cost = {}
    for (z, grp, eac), d in c.groupby(["zone", "consumptionGroup", "eac"]):
        cost.setdefault(f"{grp}|{int(eac)}", {})[z] = {
            "month": list(d.startTime.dt.tz_convert(TZ).dt.strftime("%Y-%m")), "kwh": col(d.quantityKwh, 0), "spot": col(d.costSpotPrice, 0),
            "support": col(d.costSupportPrice, 0), "norgespris": col(d.costNorwayPrice, 0)}

    e = store.read(reg["norgespris"])
    uptake, bands, profile, capture, state = {}, {}, {}, {}, {}
    if len(e):
        e = e[e.eacTo > 0].copy()                                       # the 0-0 band is meters without an annual estimate
        # small groups are withheld: both counts are 0 although there are meters
        hidden = (e.metersNorgespris == 0) & (e.metersOther == 0) & (e.metersTotal > 0)
        e.loc[hidden, ["metersNorgespris", "metersOther", "kwhNorgespris", "kwhOther"]] = np.nan
        e["day"] = day_of(e.startTime)
        x = e.dropna(subset=["metersNorgespris"])
        # one reading per day (its first hour) is enough for meter counts
        first = x[x.startTime.dt.tz_convert(TZ).dt.hour == 0]
        u = first.groupby(["consumptionGroup", "zone", "day"])[["metersNorgespris", "metersOther", "eacTo"]].agg({"metersNorgespris": "sum", "metersOther": "sum", "eacTo": "nunique"})
        u = u[u.eacTo == 3]
        for grp in ("household", "cabin"):
            if grp not in u.index.get_level_values(0):
                continue
            g = u.loc[grp]
            udays = sorted(set(g.index.get_level_values("day")))
            share = (100 * g.metersNorgespris / (g.metersNorgespris + g.metersOther)).unstack("zone").reindex(udays)
            tot = g[["metersNorgespris", "metersOther"]].groupby("day").sum()
            zcount = g.groupby("day").size()
            nat = (100 * tot.metersNorgespris / tot.sum(axis=1)).where(zcount == 5).reindex(udays)
            uptake[grp] = {"days": udays, "share": {z: col(share[z], 1) for z in NO if z in share}, "NO": col(nat, 1),
                           "meters": {z: num(g.metersNorgespris.unstack("zone")[z].dropna().iloc[-1], 0) for z in NO if z in share}}
        lastday = first.day.max()
        hh = first[(first.day == lastday) & (first.consumptionGroup == "household")]
        bands = {"day": lastday, "labels": list(BANDS.values()), "share": {z: [num(100 * r.metersNorgespris / (r.metersNorgespris + r.metersOther), 1) if r is not None else None
                 for r in (next(iter(d[d.eacTo == b].itertuples()), None) for b in BANDS)] for z, d in hh.groupby("zone")}}

        # average hourly use per home, with and without Norgespris, in the middle size band, by month
        m = x[(x.consumptionGroup == "household") & (x.eacTo == 16000) & (x.metersNorgespris > 0) & (x.metersOther > 0)].copy()
        loc = m.startTime.dt.tz_convert(TZ)
        m["month"], m["hour"] = loc.dt.strftime("%Y-%m"), loc.dt.hour
        m["np"], m["ot"] = m.kwhNorgespris / m.metersNorgespris, m.kwhOther / m.metersOther
        months = sorted(m.month.unique())
        for z, d in m.groupby("zone"):
            p = d.groupby(["month", "hour"])[["np", "ot"]].mean()
            profile[z] = {k: {"norgespris": col(p.loc[k].np.reindex(range(24)), 3), "other": col(p.loc[k].ot.reindex(range(24)), 3)} for k in months if k in p.index}
        # does use avoid the dear hours? consumption-weighted price / plain average price of the same day, averaged by month
        spot = ore.stack().rename("ore")
        spot.index.names = ["startTime", "zone"]
        j = m.merge(spot.reset_index(), on=["startTime", "zone"])
        if len(j):
            j["a"], j["b"] = j.np * j.ore, j.ot * j.ore
            k = j.groupby(["zone", "month"])[["a", "b", "np", "ot"]].sum()
            base = j.groupby(["zone", "month"]).ore.mean()
            for z in k.index.get_level_values(0).unique():
                kk = k.loc[z]
                capture[z] = {"month": list(kk.index), "norgespris": col(kk.a / kk.np / base.loc[z], 4), "other": col(kk.b / kk.ot / base.loc[z], 4)}

        # what the two schemes pay out, excl. VAT: every metered kWh x (spot - Norgespris), or x 90 % of spot above the threshold
        s = x.groupby(["startTime", "zone", "consumptionGroup"])[["kwhNorgespris", "kwhOther"]].sum().reset_index().merge(spot.reset_index(), on=["startTime", "zone"])
        if len(s):
            sd = pd.Index(day_of(s.startTime))
            s["npay"] = s.kwhNorgespris * (s.ore - support.norgespris(sd)) / 100
            s["spay"] = np.where(s.consumptionGroup == "household", s.kwhOther * support.SHARE * (s.ore - support.thresholds(sd)).clip(lower=0) / 100, 0.0)
            s["month"] = sd.str[:7]
            pay = s.groupby(["month", "zone"])[["npay", "spay"]].sum() / 1e6
            months_p = sorted(set(pay.index.get_level_values(0)))
            state = {"month": months_p, "norgespris": {z: col(pay.npay.unstack("zone").reindex(months_p)[z], 1) for z in NO if z in pay.index.get_level_values(1)},
                     "support": {z: col(pay.spay.unstack("zone").reindex(months_p)[z], 1) for z in NO if z in pay.index.get_level_values(1)}, "through": max(sd)}

    sh = store.read(reg["ssb_household"])
    ssb = {}
    if len(sh):
        p = sh.pivot_table(index="quarter", columns="series", values="value", aggfunc="last").sort_index()
        ssb = {"quarter": list(p.index), **{k: col(p[k], 1) for k in p.columns}}
    sc = store.read(reg["ssb_contracts"])
    contracts = {}
    if len(sc):
        p = sc[sc.series == "KraftprisEA"].pivot_table(index="quarter", columns="item", values="value", aggfunc="last").sort_index()
        f = sc[sc.series == "Fordeling"].pivot_table(index="quarter", columns="item", values="value", aggfunc="last").sort_index()
        contracts = {"quarter": list(p.index), "price": {k: col(p[k], 1) for k in p.columns}, "share": {k: col(f[k].reindex(p.index), 1) for k in f.columns}}
    return write(store, "retail", {
        "daily": daily, "cost": cost, "uptake": uptake, "bands": bands, "profile": profile, "capture": capture, "state": state,
        "ssb": ssb, "contracts": contracts, "rules": support.RULES,
    }, "entsoe", "elhub", "ssb", "norges_bank")


# ---------------------------------------------------------------- supply

def export_supply(store, reg, now=None):
    p, c = store.read(reg["production"]), store.read(reg["consumption"])
    if p.empty or c.empty:
        raise RuntimeError("no Elhub data stored yet")
    out = {}
    for name, d, key in (("production", p, "productionGroup"), ("consumption", c, "consumptionGroup")):
        d = d[d[key] != "*"].assign(day=day_of(d.startTime))                  # "*" marks withheld groups (no volume)
        g = d.groupby(["zone", key, "day"]).quantityKwh.agg(["sum", "count"])
        gwh = (g["sum"] / 1e6).where(g["count"] >= 23)
        days = sorted(set(gwh.index.get_level_values("day")))
        if name == "production":           # a technology that a zone doesn't have yet is absent, not unknown
            w = gwh.unstack(key)
            gwh = w.apply(lambda c: c.where(c.notna() | w["hydro"].isna(), 0.0)).stack(future_stack=True).reorder_levels(["zone", key, "day"]).sort_index()
        out[name] = {"days": days, "zones": {z: {k: col(gwh.loc[z].loc[k].reindex(days), 2) for k in gwh.loc[z].index.get_level_values(0).unique()} for z in NO if z in gwh.index.get_level_values(0)}}
    return write(store, "supply", out, "elhub")


# ---------------------------------------------------------------- status

def export_status(store, reg, now=None):
    rows = []
    for spec in reg.values():
        m = store.manifest(spec) or {}
        f = freshness(spec, store) if is_configured(spec.source) else {"stale": False, "latest": None}
        text, url = SOURCES[spec.source]
        rows.append({"name": spec.name, "description": spec.description, "source": text, "url": url, "from": m.get("min_time"), "latest": f["latest"],
                     "rows": m.get("rows"), "updated": m.get("updated_at"), "stale": bool(f["stale"])})
    return write(store, "status", {"datasets": rows}, *SOURCES)


EXPORTS = {"overview": export_overview, "prices": export_prices, "battery": export_battery, "hydro": export_hydro,
           "retail": export_retail, "supply": export_supply, "status": export_status}
