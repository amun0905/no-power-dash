"""Source clients. Each client exposes `fetch(spec, start, end) -> Iterator[DataFrame]`."""
from __future__ import annotations


class SourceNotConfigured(RuntimeError):
    """Raised when a source needs credentials that aren't set (e.g. ENTSOE_API_TOKEN).
    The CLI treats this as 'skip with a warning', not as a failed run."""


def get_client(source: str):
    if source == "entsoe":
        from .entsoe import EntsoeClient
        return EntsoeClient()
    if source == "neso":
        from .neso import NesoClient
        return NesoClient()
    if source == "norges_bank":
        from .norges_bank import NorgesBankClient
        return NorgesBankClient()
    if source == "statnett":
        from .statnett import StatnettClient
        return StatnettClient()
    if source == "elhub":
        from .elhub import ElhubClient
        return ElhubClient()
    if source == "nve":
        from .nve import NveClient
        return NveClient()
    if source == "nve_reports":
        from .nve_reports import NveReportsClient
        return NveReportsClient()
    if source == "ssb":
        from .ssb import SsbClient
        return SsbClient()
    raise ValueError(f"No client implemented for source '{source}'")


def is_configured(source: str) -> bool:
    if source == "entsoe":
        from .entsoe import token
        return bool(token())
    return True


# name -> (credit line, link)
SOURCES = {
    "entsoe": ("Day-ahead prices: ENTSO-E Transparency Platform", "https://transparency.entsoe.eu/"),
    "neso": ("GB day-ahead (N2EX) price: NESO Data Portal, NESO Open Data Licence", "https://www.neso.energy/data-portal"),
    "norges_bank": ("Exchange rates: Norges Bank", "https://www.norges-bank.no/en/topics/statistics/exchange_rates/"),
    "statnett": ("Live production, consumption and flows: Statnett", "https://www.statnett.no/for-aktorer-i-kraftbransjen/tall-og-data-fra-kraftsystemet/"),
    "elhub": ("Metered production, consumption and Norgespris: Elhub", "https://api.elhub.no/energy-data-api"),
    "nve": ("Reservoir levels: NVE, NLOD", "https://www.nve.no/energi/analyser-og-statistikk/magasinstatistikk/"),
    "nve_reports": ("Hydrological balance: NVE, Kraftsituasjonen (weekly), NLOD", "https://www.nve.no/nytt-fra-nve/rapporter-kraftsituasjonen/"),
    "ssb": ("Household and contract prices: Statistics Norway (SSB), CC BY 4.0", "https://www.ssb.no/en/energi-og-industri/energi/statistikk/elektrisitetspriser"),
}


def attribution(source: str) -> str:
    return SOURCES.get(source, ("", ""))[0]


def credits(*names: str) -> list[dict]:
    return [{"text": SOURCES[n][0], "url": SOURCES[n][1]} for n in names]
