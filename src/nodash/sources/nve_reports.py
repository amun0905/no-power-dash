"""NVE's hydrological balance per price zone, read from the tables in the weekly report "Kraftsituasjonen" (PDF).

NVE shows the same numbers in an interactive report on its website, but the PDFs are the only version published as
plain files. Page 7 or so has four tables with one row for Norway and one per price zone, always in this order:
  2 precipitation     TWh, % of normal, forecast TWh, % of normal
  3 useful inflow     TWh, % of normal, forecast TWh, % of normal
  4 year to date      precipitation TWh, difference, inflow TWh, difference
  5 balance           balance, reservoir deviation, snow/ground/soil water deviation[, change since last week]
"Normal" is the average of the last 20 years. A report is only accepted if, for every zone, the balance equals its two
parts (rounding aside); otherwise it is skipped with a warning, so a layout change can't put wrong numbers on the site.
"""
from __future__ import annotations

import io
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Iterator

import pandas as pd
from pypdf import PdfReader

from ..http import make_session
from ..registry import DatasetSpec

log = logging.getLogger(__name__)
SITE = "https://www.nve.no"
INDEX = SITE + "/nytt-fra-nve/rapporter-kraftsituasjonen/"
ZONES = ["NO", "NO1", "NO2", "NO3", "NO4", "NO5"]
_NUM = re.compile(r"-?\d+(?:,\d+)?|-(?=\s|$)")


def _numbers(text: str) -> list[float | None]:
    text = text.replace("\u2212", "-").replace("\u2013", "-")
    text = re.sub(r"-\s+(?=\d)", "-", text)                # "- 6,0" is minus six
    return [None if m == "-" else float(m.replace(",", ".")) for m in _NUM.findall(text)]


def _rows(text: str) -> dict[str, list[list[float | None]]]:
    """zone -> its number rows, in page order. Rows look like 'Søraust-Noreg, NO1 0,2 51 0,6 183' or 'Noreg 2,4 66 4,0 105'."""
    out: dict[str, list] = {z: [] for z in ZONES}
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    pattern = re.compile(r"(?:(?:Noreg|Norge)\s*,\s*(NO\s?[1-5])|(?<![-\w] )(?<![-\w])(?:Noreg|Norge))\s*((?:[-\u2212\u2013]?\s?\d+(?:,\d+)?\s*|[-\u2212\u2013]\s+){3,4})")
    for m in pattern.finditer(text):
        zone = (m.group(1) or "NO").replace(" ", "")
        nums = _numbers(m.group(2) + " ")
        if len(nums) >= 3:
            out[zone].append(nums[:4])
    return out


def _pct(v):
    """The report prints "-" for a percentage that makes no sense (e.g. net evaporation); that dash can stick to the next
    number, which then isn't a whole, positive percentage."""
    return v if v is not None and v >= 0 and v == int(v) else None


def parse_report(text: str) -> pd.DataFrame:
    """The report's text -> one row per zone. Raises ValueError when the tables can't be trusted."""
    rows = _rows(text)
    recs, total = [], 0.0
    for z in ZONES[1:] + ZONES[:1]:                       # Norway last: its row must also match the sum of the zones
        good = [r for r in rows[z] if None not in r[:3] and abs(r[0] - r[1] - r[2]) <= 0.21]
        if not good or len(rows[z]) < 4:
            raise ValueError(f"{z}: found {len(rows[z])} table rows, none of them a balance that adds up")
        bal = min(good, key=lambda r: abs(r[0] - total)) if z == "NO" else good[-1]
        total += bal[0]
        i = len(rows[z]) - 1 - rows[z][::-1].index(bal)
        if i < 3:
            raise ValueError(f"{z}: balance found before the other tables")
        prec, infl, ytd = rows[z][i - 3], rows[z][i - 2], rows[z][i - 1]
        recs.append({"zone": z, "balance": bal[0], "reservoirDev": bal[1], "snowSoilDev": bal[2],
                     "precip": prec[0], "precipPct": _pct(prec[1]), "inflow": infl[0], "inflowPct": _pct(infl[1]),
                     "ytdPrecip": ytd[0], "ytdPrecipDev": ytd[1], "ytdInflow": ytd[2],
                     "ytdInflowDev": ytd[3] if len(ytd) > 3 else None})
    df = pd.DataFrame(recs[-1:] + recs[:-1])
    if abs(df.balance[0] - df.balance[1:].sum()) > 0.5:
        raise ValueError(f"zones add up to {df.balance[1:].sum():.1f}, Norway says {df.balance[0]:.1f}")
    return df


def table_pages(pages: list[str]) -> str:
    """Only the page(s) with the hydrology tables: other pages have rows that start with a zone name too."""
    squeezed = [re.sub(r"\s+", "", p).lower() for p in pages]
    return "\n".join(p for p, q in zip(pages, squeezed) if "markvann" in q and "no5" in q and "balanse" in q)


def week_end(year: int, week: int) -> pd.Timestamp:
    return pd.Timestamp(datetime.fromisocalendar(year, week, 7), tz="UTC")


class NveReportsClient:
    def __init__(self, session=None, timeout: float = 90):
        self.session = session or make_session()
        self.timeout = timeout

    def _reports(self, start) -> list[tuple[pd.Timestamp, str]]:
        """[(Sunday that ends the week, page address)], newest first. Slugs: kraftsituasjonen-veke-50-2026, -veke-51-og-52-2025."""
        found = {}
        for page in range(1, 6):
            r = self.session.get(INDEX, params={"page": page} if page > 1 else None, timeout=self.timeout, headers={"Accept": "text/html"})
            if r.status_code >= 400:
                break
            before = len(found)
            for m in re.finditer(r'href="(/nytt-fra-nve/rapporter-kraftsituasjonen/[^"/]*?(?:veker?|uker?)-(\d+)(?:-(?:og|til)-(\d+))?-(20\d\d)[^"/]*/)"', r.text):
                url, w1, w2, year = m.groups()
                try:
                    found[week_end(int(year), int(w2 or w1))] = url
                except ValueError:
                    continue
            if len(found) == before or min(found) < start:
                break
        return sorted(found.items(), reverse=True)

    def fetch(self, spec: DatasetSpec, start: datetime, end: datetime) -> Iterator[pd.DataFrame]:
        lo, hi = pd.Timestamp(start), pd.Timestamp(end)
        todo = [(d, u) for d, u in self._reports(lo) if lo <= d < hi]
        ok = 0
        for day, url in sorted(todo):
            try:
                page = self.session.get(SITE + url, timeout=self.timeout, headers={"Accept": "text/html"}).text
                pdf = re.search(r'href="([^"]*/media/[^"]*\.pdf)', page)
                if not pdf:
                    log.warning("%s: no PDF on %s", spec.name, url)
                    continue
                href = pdf.group(1)
                r = self.session.get(href if href.startswith("http") else SITE + href, timeout=self.timeout, headers={"Accept": "application/pdf"})
                r.raise_for_status()
                df = parse_report(table_pages([p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages]))
            except Exception as exc:                       # one odd report must not stop the others
                log.warning("%s: skipped week ending %s (%s)", spec.name, day.date(), exc)
                continue
            ok += 1
            yield df.assign(startTime=day)
        log.info("%s: %d of %d reports read", spec.name, ok, len(todo))
        if todo and not ok and len(todo) >= 2:
            raise RuntimeError(f"none of {len(todo)} NVE reports could be read; has the layout changed?")
