"""Validation and area calculation for a user-drawn GeoJSON project boundary."""

from pyproj import Geod
from shapely.geometry import shape, mapping

_GEOD = Geod(ellps="WGS84")


def validate_boundary(feature_or_geometry: dict) -> dict:
    geometry_data = feature_or_geometry.get("geometry", feature_or_geometry)
    geometry = shape(geometry_data)
    if geometry.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("Draw a polygon to define the proposed site boundary.")
    if geometry.is_empty or not geometry.is_valid:
        raise ValueError("The drawn site boundary is empty or self-intersecting. Redraw it as one closed area.")
    area_m2, _ = _GEOD.geometry_area_perimeter(geometry)
    area_m2 = abs(float(area_m2))
    if not 100 <= area_m2 <= 500_000_000:
        raise ValueError("The site boundary must be between 100 m² and 500 km².")
    return {"type": "Feature", "properties": {}, "geometry": mapping(geometry),
            "area_m2": area_m2, "area_ha": area_m2 / 10_000}


def boundary_geojson(boundary: dict | None) -> dict | None:
    if not boundary:
        return None
    return {"type": "Feature", "properties": {}, "geometry": boundary["geometry"]}
