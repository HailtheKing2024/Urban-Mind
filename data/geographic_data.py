"""Geographic context helpers for area-based planning and coordinate entry."""

import re

import osmnx as ox

from data.google_client import google_engine_enabled

from design.map_editor import validate_boundary

_PAIR = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[,;\s]\s*([+-]?\d+(?:\.\d+)?)\s*$")
_DMS_COMPONENT = re.compile(
    r"(?<!\d)"
    r"([+-]?\d{1,3})\s*°"
    r"(?:\s*(\d{1,2})\s*[\'\u2019\u2032])?"
    r"(?:\s*(\d{1,2}(?:\.\d+)?)\s*[\"\u201d\u2033])?"
    r"\s*([NSEW])?",
    re.IGNORECASE,
)


def _parse_dms_component(match: re.Match) -> float:
    degrees = float(match.group(1))
    minutes = float(match.group(2) or 0)
    seconds = float(match.group(3) or 0)
    hemisphere = (match.group(4) or "").upper()

    if minutes >= 60 or seconds >= 60:
        raise ValueError("Coordinates contain invalid degrees, minutes, or seconds.")
    value = abs(degrees) + minutes / 60.0 + seconds / 3600.0
    if degrees < 0 or hemisphere in {"S", "W"}:
        value = -value
    return value


def parse_coordinates(value: str) -> tuple[float, float] | None:
    """Parse decimal or DMS coordinates; return None for place names."""
    text = str(value).strip()

    decimal_match = _PAIR.fullmatch(text)
    if decimal_match:
        latitude, longitude = map(float, decimal_match.groups())
    else:
        dms_matches = list(_DMS_COMPONENT.finditer(text))
        if len(dms_matches) != 2:
            return None
        latitude, longitude = (
            _parse_dms_component(dms_matches[0]),
            _parse_dms_component(dms_matches[1]),
        )

        non_coordinate_text = _DMS_COMPONENT.sub("", text)
        if non_coordinate_text.strip(" ,;"):
            return None

    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordinates must be decimal latitude, longitude within valid ranges.")
    return latitude, longitude


def resolve_location(value: str) -> tuple[float, float]:
    """Resolve either a coordinate pair or a place name to latitude, longitude."""
    coordinates = parse_coordinates(value)
    if coordinates is not None:
        return coordinates
    if google_engine_enabled():
        from data.google_geocode import geocode_google
        return geocode_google(value.strip())
    return ox.geocode(str(value).strip())


__all__ = ["parse_coordinates", "resolve_location", "validate_boundary"]
