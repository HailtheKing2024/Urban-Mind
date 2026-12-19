"""City-asset feature layers: fast Google Places lookup, optional OSM detail."""

import osmnx as ox
import streamlit as st
from pyproj import Geod
from shapely.geometry import mapping
from data.geographic_data import resolve_location
from data.google_client import google_engine_enabled
from data.google_places import load_google_features

_GEOD = Geod(ellps="WGS84")
_LANDUSES = ["grass", "forest", "meadow", "recreation_ground"]
_TAGS: dict[str, bool | str | list[str]] = {
    "public_transport": True,
    "highway": ["bus_stop", "footway", "path", "cycleway", "pedestrian", "steps", "bridleway", "track"],
    "railway": ["station", "tram_stop", "halt"],
    "leisure": ["park", "garden", "nature_reserve", "playground"],
    "landuse": _LANDUSES,
    "amenity": ["school", "kindergarten", "college", "university", "hospital", "clinic", "library", "community_centre", "bus_station", "place_of_worship"],
}


def _string(value):
    return value if isinstance(value, str) else ""


def summarize_feature_frame(frame, include_buildings: bool = False) -> dict:
    """Convert an OSMnx feature frame into compact JSON-safe map and count data."""
    counts = {"buildings": 0, "transit": 0, "schools": 0, "health": 0, "community": 0,
              "green": 0, "trails": 0, "cycleways": 0, "footways": 0}
    green_area_m2 = 0.0
    trail_length_m = 0.0
    cycleway_length_m = 0.0
    footway_length_m = 0.0
    items = []
    trail_lines = []
    building_footprints = []
    green_areas = []
    for _, row in frame.iterrows():
        amenity = _string(row.get("amenity"))
        building = _string(row.get("building"))
        highway = _string(row.get("highway"))
        transit = _string(row.get("public_transport")) or _string(row.get("railway")) or (highway if highway == "bus_stop" else "")
        landuse = _string(row.get("landuse"))
        green = _string(row.get("leisure")) or (landuse if landuse in _LANDUSES else "")
        category = ""
        if building and building != "no":
            counts["buildings"] += 1
            category = "building"
            if include_buildings and row.geometry.geom_type in {"Polygon", "MultiPolygon"}:
                simplified = row.geometry.simplify(0.00003, preserve_topology=True)
                if len(building_footprints) < 500:
                    building_footprints.append({
                        "type": "Feature",
                        "properties": {"building": building, "name": _string(row.get("name"))},
                        "geometry": mapping(simplified),
                    })
        if transit:
            counts["transit"] += 1
            category = "transit"
        if highway in {"footway", "path", "bridleway", "steps", "track"}:
            counts["trails"] += 1
            category = "trails"
            if row.geometry.geom_type in {"LineString", "MultiLineString"}:
                trail_length_m += abs(float(_GEOD.geometry_length(row.geometry)))
                if len(trail_lines) < 250:
                    simplified = row.geometry.simplify(0.00003, preserve_topology=True)
                    trail_lines.append({"type": "Feature", "properties": {"highway": highway},
                                        "geometry": mapping(simplified)})
        elif highway == "cycleway":
            counts["cycleways"] += 1
            category = "trails"
            if row.geometry.geom_type in {"LineString", "MultiLineString"}:
                cycleway_length_m += abs(float(_GEOD.geometry_length(row.geometry)))
                if len(trail_lines) < 250:
                    trail_lines.append({"type": "Feature", "properties": {"highway": highway},
                                        "geometry": mapping(row.geometry.simplify(0.00003, preserve_topology=True))})
        elif highway == "pedestrian":
            counts["footways"] += 1
            category = "trails"
            if row.geometry.geom_type in {"LineString", "MultiLineString"}:
                footway_length_m += abs(float(_GEOD.geometry_length(row.geometry)))
                if len(trail_lines) < 250:
                    trail_lines.append({"type": "Feature", "properties": {"highway": highway},
                                        "geometry": mapping(row.geometry.simplify(0.00003, preserve_topology=True))})
        if amenity in {"school", "kindergarten", "college", "university"}:
            counts["schools"] += 1
            category = "community"
        elif amenity in {"hospital", "clinic"}:
            counts["health"] += 1
            category = "community"
        elif amenity in {"library", "community_centre", "bus_station", "place_of_worship"}:
            counts["community"] += 1
            category = "community"
        if green:
            counts["green"] += 1
            category = "green"
            geometry = row.geometry
            if geometry.geom_type in {"Polygon", "MultiPolygon"}:
                area, _ = _GEOD.geometry_area_perimeter(geometry)
                green_area_m2 += abs(area)
                if len(green_areas) < 250:
                    green_areas.append({
                        "type": "Feature",
                        "properties": {"green": green, "name": _string(row.get("name"))},
                        "geometry": mapping(geometry.simplify(0.00003, preserve_topology=True)),
                    })
        if category and len(items) < 250 and not (category == "trails" and row.geometry.geom_type in {"LineString", "MultiLineString"}):
            point = row.geometry.representative_point()
            items.append({"category": category, "type": amenity or green or transit or building, "name": _string(row.get("name")), "lat": float(point.y), "lon": float(point.x)})
    return {"counts": counts, "green_area_m2": green_area_m2, "items": items,
            "feature_count": len(frame), "trail_length_m": trail_length_m,
            "cycleway_length_m": cycleway_length_m, "footway_length_m": footway_length_m,
            "trail_lines": trail_lines,
            "building_footprints": building_footprints,
            "green_areas": green_areas,
            "building_footprints_included": bool(include_buildings)}


@st.cache_data(show_spinner=False, ttl="24h", max_entries=12)
def load_supporting_features(place: str, area_width_m: int, include_buildings: bool = False) -> dict:
    """Load fast Google public facilities, with optional OSM detail."""
    if google_engine_enabled() and not include_buildings:
        features = load_google_features(place, area_width_m)
        features["engine"] = "google_places"
        features["detailed_osm_available"] = True
        return features

    """Fetch OSM tags for the optional detailed and fallback paths."""
    center = resolve_location(place)
    tags: dict[str, bool | str | list[str]] = {**_TAGS}
    if include_buildings:
        tags["building"] = True
    frame = ox.features_from_point(center, tags=tags, dist=area_width_m / 2**0.5)
    features = summarize_feature_frame(frame, include_buildings)
    features["engine"] = "osm"
    features["detailed_osm_available"] = True
    return features
