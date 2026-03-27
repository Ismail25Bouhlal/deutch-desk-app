"""Location helpers shared across connectors."""

from __future__ import annotations

from typing import Tuple

GERMAN_ZONE_KEYWORDS = {
    "baden-wurttemberg": "Baden-Wuerttemberg",
    "baden-wuerttemberg": "Baden-Wuerttemberg",
    "bayern": "Bayern",
    "bavaria": "Bayern",
    "berlin": "Berlin",
    "brandenburg": "Brandenburg",
    "bremen": "Bremen",
    "hamburg": "Hamburg",
    "hessen": "Hessen",
    "hesse": "Hessen",
    "mecklenburg-vorpommern": "Mecklenburg-Vorpommern",
    "mecklenburg vorpommern": "Mecklenburg-Vorpommern",
    "niedersachsen": "Niedersachsen",
    "lower saxony": "Niedersachsen",
    "nordrhein-westfalen": "Nordrhein-Westfalen",
    "north rhine-westphalia": "Nordrhein-Westfalen",
    "nrw": "Nordrhein-Westfalen",
    "rheinland-pfalz": "Rheinland-Pfalz",
    "rhineland-palatinate": "Rheinland-Pfalz",
    "saarland": "Saarland",
    "sachsen": "Sachsen",
    "saxony": "Sachsen",
    "sachsen-anhalt": "Sachsen-Anhalt",
    "saxony-anhalt": "Sachsen-Anhalt",
    "schleswig-holstein": "Schleswig-Holstein",
    "thuringia": "Thueringen",
    "thueringen": "Thueringen",
}

GERMAN_CITY_TO_ZONE = {
    "munchen": "Bayern",
    "muenchen": "Bayern",
    "munich": "Bayern",
    "nurnberg": "Bayern",
    "nuernberg": "Bayern",
    "nuremberg": "Bayern",
    "stuttgart": "Baden-Wuerttemberg",
    "karlsruhe": "Baden-Wuerttemberg",
    "mannheim": "Baden-Wuerttemberg",
    "frankfurt": "Hessen",
    "wiesbaden": "Hessen",
    "darmstadt": "Hessen",
    "berlin": "Berlin",
    "potsdam": "Brandenburg",
    "essen": "Nordrhein-Westfalen",
    "duesseldorf": "Nordrhein-Westfalen",
    "dusseldorf": "Nordrhein-Westfalen",
    "koln": "Nordrhein-Westfalen",
    "koeln": "Nordrhein-Westfalen",
    "cologne": "Nordrhein-Westfalen",
    "dortmund": "Nordrhein-Westfalen",
    "bochum": "Nordrhein-Westfalen",
    "bielefeld": "Nordrhein-Westfalen",
    "hamburg": "Hamburg",
    "lubeck": "Schleswig-Holstein",
    "luebeck": "Schleswig-Holstein",
    "kiel": "Schleswig-Holstein",
    "rostock": "Mecklenburg-Vorpommern",
    "leipzig": "Sachsen",
    "dresden": "Sachsen",
    "magdeburg": "Sachsen-Anhalt",
    "halle": "Sachsen-Anhalt",
    "erfurt": "Thueringen",
    "jena": "Thueringen",
    "saarbrucken": "Saarland",
    "saarbruecken": "Saarland",
    "kassel": "Hessen",
    "hannover": "Niedersachsen",
    "hanover": "Niedersachsen",
    "osnabruck": "Niedersachsen",
    "osnabrueck": "Niedersachsen",
    "oldenburg": "Niedersachsen",
    "bremen": "Bremen",
    "bremerhaven": "Bremen",
}


def _normalize(text: str | None) -> str:
    if not text:
        return ""
    return (
        text.lower()
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
    )


def infer_german_zone(location: str | None) -> tuple[str | None, bool]:
    if not location:
        return (None, False)
    normalized = _normalize(location)
    if any(token in normalized for token in (", de", " deutschland", " germany")):
        zone = _lookup_zone(normalized)
        return (zone or "Deutschland", True)
    zone = _lookup_zone(normalized)
    if zone:
        return (zone, True)
    return (None, False)


def _lookup_zone(normalized: str) -> str | None:
    for key, zone in GERMAN_ZONE_KEYWORDS.items():
        if key in normalized:
            return zone
    for city, zone in GERMAN_CITY_TO_ZONE.items():
        if city in normalized:
            return zone
    return None


def compose_location(raw_location: str | None, zone: str | None) -> str | None:
    parts: list[str] = []
    normalized_raw = _normalize(raw_location)
    if raw_location:
        parts.append(raw_location.strip())
    if zone and (not raw_location or _normalize(zone) not in normalized_raw):
        parts.append(zone)
    if parts:
        return " · ".join(parts)
    return None
