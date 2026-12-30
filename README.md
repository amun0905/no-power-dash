# no-power-dash

An open dashboard for the Norwegian power market, built entirely on public data: prices in the five zones and the markets around
them, what a battery could earn, the hydrological balance, and what households pay with strømstøtte or Norgespris.

**Live site: https://amun0905.github.io/no-power-dash/** (set to update every hour; GitHub skips some runs when it is busy)

Sister projects: [GB power](https://github.com/amun0905/gb-power-dash) and [European gas](https://github.com/amun0905/eu-gas-dash).

## What's on it

| tab | what it shows |
|---|---|
| [Overview](https://amun0905.github.io/no-power-dash/) | today's price per zone on a map with live flows, today and tomorrow by quarter, production and consumption, exchange by country |
| [Prices](https://amun0905.github.io/no-power-dash/prices.html) | zones over time, each zone against the markets it is wired to, how often zones have nearly the same price, monthly and hourly heatmaps, yearly statistics |
| [Battery](https://amun0905.github.io/no-power-dash/battery.html) | best day-ahead arbitrage per zone with adjustable battery, schedule for any day, extra value of 15-minute prices |
| [Hydro](https://amun0905.github.io/no-power-dash/hydro.html) | NVE's hydrological balance, reservoirs against 20 years, precipitation, inflow, price against filling |
| [Households](https://amun0905.github.io/no-power-dash/households.html) | spot vs strømstøtte vs Norgespris, monthly bills, uptake, consumption profiles, estimated cost to the state, SSB prices |
| [Supply & demand](https://amun0905.github.io/no-power-dash/supply.html) | metered production and consumption per zone |
| [Guide](https://amun0905.github.io/no-power-dash/guide.html) | concepts, methods, sources and data freshness |

## How it works

Same design as gb-power-dash. GitHub Actions runs `nodash update` and `nodash export` every hour, monthly Parquet files and
ready-made JSON go to a Cloudflare R2 bucket, and a static site on GitHub Pages draws the JSON with ECharts. There is no server.

## Data

| dataset | what | source | key? | from |
|---|---|---|---|---|
| `da_prices` | day-ahead prices for NO1–NO5, SE1–SE4, DK1–DK2, FI, DE-LU, NL | ENTSO-E | yes | 2020 |
| `da_gb` | GB day-ahead (N2EX), hourly | NESO Data Portal | no | Sep 2021 |
| `fx_nok` | NOK per EUR and GBP | Norges Bank | no | 2020 |
| `statnett_system` | production by type and consumption, 15 min, live | Statnett | no | first run |
| `statnett_flows` | flow on every corridor touching Norway, 15 min, live | Statnett | no | 2026 |
| `production`, `consumption` | metered, hourly, per zone and group | Elhub | no | 2021 |
| `norgespris` | meters and hourly use with and without Norgespris, by size | Elhub | no | Oct 2025 |
| `cost_comparison` | monthly cost: spot, strømstøtte, Norgespris | Elhub | no | Oct 2025 |
| `reservoirs` | weekly reservoir filling | NVE | no | 1995 |
| `hydro_balance` | hydrological balance, precipitation, inflow per zone | NVE weekly report (PDF) | no | 2024 |
| `ssb_household`, `ssb_contracts` | quarterly household and contract prices | SSB | no | 2012 |

## Once a year

`src/nodash/support.py` holds the strømstøtte threshold and the Norgespris rate. Add a line to each when the Storting sets the next
year's figures, and update the figures in `site/households.html` and `site/guide.html`.

## Methods and caveats

- **Battery.** Exact optimum per Norwegian day by dynamic programming, with perfect foresight. 1 MW / 2 MWh, 88% round trip, two cycles
  unless changed. No costs, tariffs, wear or reserve markets. The browser reruns the same calculation when settings change.
- **15-minute prices.** Averaged to hours for daily figures, so that days before and after 1 October 2025 are comparable.
- **Hydrological balance.** Read from the tables in *Kraftsituasjonen*. A report is only accepted if, in every zone, the balance equals
  its two parts and the zones add up to Norway; otherwise it is skipped and logged. Later revisions by NVE are not picked up.
- **Cost to the state.** Our own estimate: metered use × price difference, hour by hour, excluding VAT and ignoring the monthly caps.
- **Germany** publishes two day-ahead auctions on ENTSO-E; sequence 1 (the coupled auction, SDAC) is used.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q                          # offline tests
python scripts/demo_data.py        # made-up data in ./demo-data, for working on the site
python -m http.server 8000         # http://localhost:8000/site/?data=/demo-data/web
```

`nodash probe` fetches a few recent days from every source and prints a sample without writing anything (also an Action).

## Deploy

1. **Variable** `NODASH_STORE` = `s3://<bucket>/no-power` (this shares the gb-power-dash bucket).
2. **Secrets** `NODASH_S3_ENDPOINT`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `ENTSOE_API_TOKEN`.
3. **History.** Run *Actions → backfill*. **Pages.** *Settings → Pages → Source: GitHub Actions*.
4. `update-data` then runs at :12 and :42. If a run fails, GitHub emails you; the log's freshness check names the late dataset.

## Data credits

ENTSO-E Transparency Platform · Statnett · Elhub · NVE (NLOD) · Statistics Norway (CC BY 4.0) · Norges Bank · NESO Open Data Licence

## Norwegian and English

The pages are written in English. `site/i18n-no.js` holds the Norwegian text, looked up by the English, and the NO/EN switch in the header picks the language
(kept in the browser and in the address: `?lang=no`). To change a Norwegian wording, edit the right-hand side in that file. After changing English text, run
`python scripts/check_norwegian.py`, which lists anything without a translation.
