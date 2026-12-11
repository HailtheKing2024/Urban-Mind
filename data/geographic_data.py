"""Geographic context helpers for area-based planning and coordinate entry."""

import re

import osmnx as ox

from design.map_editor import validate_boundary

_PAIR = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*[,;\s]\s*([+-]?\d+(?:\.\d+)?)\s*$")


def parse_coordinates(value: str) -> tuple[float, float] | None:
    """Parse a decimal latitude, longitude pair; return None for place names."""
    match = _PAIR.fullmatch(str(value))
    if not match:
        return None
    latitude, longitude = map(float, match.groups())
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordinates must be decimal latitude, longitude within valid ranges.")
    return latitude, longitude


def resolve_location(value: str) -> tuple[float, float]:
    """Resolve either a coordinate pair or a place name to latitude, longitude."""
    coordinates = parse_coordinates(value)
    if coordinates is not None:
        return coordinates
    return ox.geocode(str(value).strip())


__all__ = ["parse_coordinates", "resolve_location", "validate_boundary"]
