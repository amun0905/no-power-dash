"""Parsers and clients, offline. Fixtures copy the sources' real field names and values (30 Dec 2026)."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest
import responses

from nodash.registry import load_registry
from nodash.sources.elhub import ElhubClient, parse
from nodash.sources.entsoe import parse_a44
from nodash.sources.norges_bank import NorgesBankClient
from nodash.sources.nve import URL as NVE_URL, NveClient
from nodash.sources.nve_reports import INDEX, NveReportsClient, parse_report, table_pages, week_end
from nodash.sources.ssb import parse_jsonstat
from nodash.sources.statnett import StatnettClient
from nodash.transform import normalise

UTC = timezone.utc
REG = load_registry()

# text of page 7, week 50 of 2026 (Norway: balance -20.3 = reservoirs -11.1 + snow and soil -9.2)
REPORT_2026 = """Kraftsituasjonen veke 50 Noregs vassdrags- og energidirektorat, 2026 7
Tabell 5 Hydrologisk balanse for Noreg for førre veke, TWh. Kjelde: NVE 1
Veke 50 2026, TWh Prosent av gjennomsnitt Prognose, veke 51 2026, TWh Prosent av gjennomsnitt
Noreg 2,4 66 4,0 105
Søraust-Noreg, NO1 0,2 51 0,6 183
Sørvest-Noreg, NO2 0,5 39 1,5 113
Midt-Noreg, NO3 0,8 123 0,6 89
Nord-Noreg, NO4 0,5 89 0,4 61
Vest-Noreg, NO5 0,5 55 0,9 106
Noreg 1,0 69 1,1 79
Søraust-Noreg, NO1 0,1 67 0,1 93
Sørvest-Noreg, NO2 0,2 40 0,4 63
Midt-Noreg, NO3 0,2 100 0,2 110
Nord-Noreg, NO4 0,3 151 0,2 103
Vest-Noreg, NO5 0,1 51 0,2 62
Noreg 103,7 -22,7 114,2 -21,6
Søraust-Noreg, NO1 11,7 -3,2 14,6 -1,0
Sørvest-Noreg, NO2 29,1 -11,0 35,5 -6,5
Midt-Noreg, NO3 17,0 -4,6 15,0 -8,2
Nord-Noreg, NO4 20,7 -0,5 22,9 -0,5
Vest-Noreg, NO5 25,2 -3,4 26,3 -5,3
Hydrologisk balanse Avvik magasin Avvik i snø, grunn- og markvann Hydrologisk balanse, endring frå sist veke
Noreg -20,3 -11,1 -9,2 -0,9
Søraust-Noreg, NO1 -1,9 -0,7 -1,3 -0,2
Sørvest-Noreg, NO2 -13,3 -9,8 -3,4 -0,4
Midt-Noreg, NO3 -2,2 -0,7 -1,5 0,1
Nord-Noreg, NO4 2,6 3,3 -0,6 -0,1
Vest-Noreg, NO5 -5,3 -2,9 -2,4 -0,3
"""
# week 30 of 2025: loose minus signs, "-" where a percentage makes no sense, and no fourth column in table 5
REPORT_2025 = """Noreg 0,8 25 3,1 100
Søraust - Noreg, NO1 0,4 128 0,8 232
Sørvest - Noreg, NO2 - 0,1 - 0,4 73
Midt - Noreg, NO3 0,1 23 0,3 86
Nord - Noreg, NO4 0,2 64 0,2 96
Vest - Noreg, NO5 - 0,2 - 0,9 198
Noreg 2,4 65 2,4 72
Søraust - Noreg, NO1 0,3 68 0,4 119
Sørvest - Noreg, NO2 0,3 38 0,2 31
Midt - Noreg, NO3 0,3 48 0,4 68
Nord - Noreg, NO4 0,7 100 0,8 119
Vest - Noreg, NO5 0,7 76 0,5 56
Nedbør, TWh Tilsig, TWh Veke 1 - 30 2025 Differanse frå gjennomsnitt
Noreg 64,7 - 4,2 79,0 - 6,3
Søraust - Noreg, NO1 6,1 - 1,4 9,7 - 0,2
Sørvest - Noreg, NO2 14,8 - 6,2 22,7 - 3,6
Midt - Noreg, NO3 13,0 0,8 13,3 - 1,6
Nord - Noreg, NO4 15,7 3,1 15,2 0,2
Vest - Noreg, NO5 15,4 - 0,3 18,3 - 0,9
F or fleire detaljar når det gjeld vassføring i Noreg sjå: https://sildre.nve.no/
Noreg - 6,0 - 2,6 - 3,4
Søraust - Noreg, NO1 - 1,0 - 0,9 - 0,1
Sørvest - Noreg, NO2 - 7,3 - 5,7 - 1,6
Midt - Noreg, NO3 0,2 0,9 - 0,7
Nord - Noreg, NO4 3,9 3,4 0,5
Vest - Noreg, NO5 - 1,6 - 0,1 - 1,5
"""


def test_report_tables():
    d = parse_report(REPORT_2026).set_index("zone")
    assert list(d.loc["NO", ["balance", "reservoirDev", "snowSoilDev"]]) == [-20.3, -11.1, -9.2]
    assert d.loc["NO4", "balance"] == 2.6 and d.loc["NO2", "precipPct"] == 39 and d.loc["NO4", "inflowPct"] == 151
    assert d.loc["NO", "ytdPrecipDev"] == -22.7 and d.loc["NO3", "ytdInflowDev"] == -8.2


def test_older_report_with_loose_minus_signs():
    d = parse_report(REPORT_2025).set_index("zone")
    assert list(d.loc["NO2", ["balance", "reservoirDev", "snowSoilDev"]]) == [-7.3, -5.7, -1.6]
    assert d.loc["NO2", "precip"] == -0.1 and pd.isna(d.loc["NO2", "precipPct"])
    assert d.loc["NO5", "inflow"] == 0.7


def test_report_that_does_not_add_up_is_refused():
    with pytest.raises(ValueError):
        parse_report(REPORT_2026.replace("-13,3 -9,8 -3,4", "-3,3 -9,8 -3,4"))


def test_rows_from_other_tables_are_ignored():
    other = "Tabell 7 Noreg 481 300 181 NO5"
    assert table_pages([other, REPORT_2026]) == REPORT_2026
    d = parse_report(REPORT_2026 + "\nNoreg 481 300 181\n").set_index("zone")
    assert d.loc["NO", "balance"] == -20.3


def test_report_weeks_from_addresses():
    base = "/nytt-fra-nve/rapporter-kraftsituasjonen/"
    html = "".join(f'<a href="{base}{s}/">x</a>' for s in ("kraftsituasjonen-veke-50-2026", "kraftsituasjonen-veke-51-og-52-2025"))
    with responses.RequestsMock() as m:
        m.get(INDEX, body=html)
        m.get(INDEX, body=html)
        got = NveReportsClient()._reports(pd.Timestamp("2020-01-01", tz="UTC"))
    assert [d.date().isoformat() for d, _ in got] == ["2026-12-13", "2025-12-28"]
    assert week_end(2026, 51).date() == date(2026, 12, 20)


def _a44(series):
    return "<Publication_MarketDocument xmlns='urn:x'>" + "".join(
        f"<TimeSeries>{f'<classificationSequence_AttributeInstanceComponent.position>{seq}</classificationSequence_AttributeInstanceComponent.position>' if seq else ''}"
        f"<currency_Unit.name>EUR</currency_Unit.name><Period><timeInterval><start>2025-06-01T22:00Z</start><end>2025-06-01T23:00Z</end></timeInterval>"
        f"<resolution>{res}</resolution>" + "".join(f"<Point><position>{i}</position><price.amount>{p}</price.amount></Point>" for i, p in pts) +
        "</Period></TimeSeries>" for seq, res, pts in series) + "</Publication_MarketDocument>"


def test_sdac_wins_over_the_local_german_auction():
    d = parse_a44(_a44([(2, "PT15M", [(1, 10), (2, 20), (3, 30), (4, 40)]), (1, "PT60M", [(1, 99)])]), "DE_LU")
    assert list(d.price) == [99] and "seq" not in d


def test_omitted_points_repeat_the_previous_price():
    d = parse_a44(_a44([(None, "PT15M", [(1, 5), (3, 7)])]), "NO1")
    assert list(d.price) == [5, 5, 7, 7]


def test_elhub_rows_and_no_future_dates():
    doc = {"data": [{"id": "NO1", "attributes": {"name": "NO1", "eic": "x", "norgesprisConsumptionPerGroupEacMba": [
        {"startTime": "2026-12-20T00:00:00+01:00", "consumptionGroup": "household", "estimatedAnnualConsumptionFrom": 0,
         "estimatedAnnualConsumptionTo": 8000, "quantityKwhNorwayPrice": 130111.375, "quantityKwhNotNorwayPrice": 90438.17,
         "totalQuantityKwh": 220549.55, "meteringPointCountNorwayPrice": 215815, "meteringPointCountNotNorwayPrice": 190487,
         "totalMeteringPointCount": 406302}]}}, {"id": "NO2", "attributes": {"name": "NO2", "x": []}}]}
    d = normalise(parse(doc), REG["norgespris"])
    assert d.zone[0] == "NO1" and d.metersNorgespris[0] == 215815 and d.startTime[0] == pd.Timestamp("2026-12-19T23:00Z")
    with responses.RequestsMock() as m:
        m.get("https://api.elhub.no/energy-data/v0/price-areas", json=doc)
        list(ElhubClient(today=date(2026, 12, 30)).fetch(REG["norgespris"], datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 1, 5, tzinfo=UTC)))
        assert "endDate=2026-12-30" in m.calls[0].request.url


def test_elhub_windows_never_exceed_a_calendar_month():
    from urllib.parse import parse_qs, urlparse
    with responses.RequestsMock() as m:
        m.get("https://api.elhub.no/energy-data/v0/price-areas", json={"data": []})
        list(ElhubClient(today=date(2026, 12, 30)).fetch(REG["production"], datetime(2021, 1, 31, tzinfo=UTC), datetime(2021, 4, 1, tzinfo=UTC)))
        w = [parse_qs(urlparse(c.request.url).query) for c in m.calls]
    ends = [(q["startDate"][0], q["endDate"][0]) for q in w]
    assert ends == [("2021-01-31", "2021-02-28"), ("2021-02-28", "2021-03-28"), ("2021-03-28", "2021-04-02")]


def test_cost_comparison_asks_per_contract_year():
    with responses.RequestsMock() as m:
        m.get("https://api.elhub.no/energy-data/v0/price-areas", json={"data": []})
        list(ElhubClient(today=date(2027, 2, 10)).fetch(REG["cost_comparison"], datetime(2026, 12, 20, tzinfo=UTC), datetime(2027, 2, 10, tzinfo=UTC)))
        urls = [c.request.url for c in m.calls]
    assert len(urls) == 8
    assert "contractYear=2026" in urls[0] and "startDate=2026-12-01" in urls[0] and "endDate=2027-01-01" in urls[0]
    assert "contractYear=2027" in urls[-1] and "endDate=2027-02-10" in urls[-1]


def test_statnett_keeps_norwegian_corridors():
    rows = [{"OutAreaElspotId": "NO2", "InAreaElspotId": "EN", "Value": -1197.2, "MeasureDate": 1798623900000, "TimestampUpdated": 1798624000000},
            {"OutAreaElspotId": "DK1", "InAreaElspotId": "DE", "Value": 1, "MeasureDate": 1798623900000, "TimestampUpdated": 1798624000000}]
    with responses.RequestsMock() as m:
        m.get("https://driftsdata.statnett.no/restapi/PhysicalFlow/GetTranFlowUpdatedSince", json=rows)
        d = normalise(pd.concat(StatnettClient().fetch(REG["statnett_flows"], datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC))), REG["statnett_flows"])
    assert len(d) == 1 and d.mw[0] == -1197.2 and d.startTime[0] == pd.Timestamp(1798623900, unit="s", tz="UTC")


def test_norges_bank_units():
    csv = "FREQ;BASE_CUR;UNIT_MULT;TIME_PERIOD;OBS_VALUE\nB;EUR;0;2026-12-29;10.65\nB;DKK;2;2026-12-29;142.37\n"
    with responses.RequestsMock() as m:
        m.get("https://data.norges-bank.no/api/data/EXR/B.EUR+GBP.NOK.SP", body=csv)
        d = next(NorgesBankClient().fetch(REG["fx_nok"], datetime(2026, 12, 20, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC)))
    assert list(d.rate) == [10.65, 1.4237]


def test_nve_reservoirs():
    row = {"dato_Id": "2026-12-20", "omrType": "EL", "omrnr": 5, "iso_aar": 2026, "iso_uke": 51, "fyllingsgrad": 0.5286468,
           "kapasitet_TWh": 17.390587, "fylling_TWh": 9.193479}
    with responses.RequestsMock() as m:
        m.get(NVE_URL, json=[row, {**row, "omrType": "NO", "omrnr": 0}, {**row, "omrType": "VASS", "omrnr": 1}])
        d = next(NveClient().fetch(REG["reservoirs"], datetime(1995, 1, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC)))
    assert sorted(d.zone) == ["NO", "NO5"]


def test_ssb_jsonstat_order():
    doc = {"id": ["ContentsCode", "Tid"], "size": [2, 2], "value": [1, 2, 3, None],
           "dimension": {"ContentsCode": {"category": {"index": {"A": 0, "B": 1}}}, "Tid": {"category": {"index": {"2026K2": 0, "2026K3": 1}}}}}
    d = parse_jsonstat(doc)
    assert d[(d.ContentsCode == "B") & (d.Tid == "2026K2")].value.iloc[0] == 3
