"""Fast public-facility lookup through Google Places."""

import streamlit as st

from data.geographic_data import resolve_location
from data.google_client import google_api_key, google_post


_CATEGORIES = (
    ("transit", ("bus_station", "train_station", "subway_station")),
    ("schools", ("school", "primary_school", "secondary_school", "university")),
    ("health", ("hospital", "doctor")),
    ("community", ("library", "community_center", "place_of_worship")),
    ("green", ("park",)),
)


@st.cache_data(show_spinner=False, ttl="24h", max_entries=20)
def load_google_features(place: str, area_width_m: int) -> dict:
    key = google_api_key()
    if not key:
        raise RuntimeError("Google Maps API key is not configured")
    lat, lon = resolve_location(place)
    counts = {"buildings": 0, "transit": 0, "schools": 0, "health": 0,
              "community": 0, "green": 0, "trails": 0, "cycleways": 0, "footways": 0}
    items = []

    for output_key, types in _CATEGORIES:
        data = google_post(
            "https://places.googleapis.com/v1/places:searchNearby",
            key=key,
            field_mask="places.displayName,places.location",
            payload={
                "includedTypes": list(types),
                "maxResultCount": 20,
                "locationRestriction": {
                    "circle": {
                        "center": {"latitude": lat, "longitude": lon},
                        "radius": float(min(50_000, max(250, area_width_m / 2))),
                    }
                },
            },
        )
        for place_data in data.get("places", []):
            location = place_data.get("location") or {}
            point_lat = location.get("latitude")
            point_lon = location.get("longitude")
            if point_lat is None or point_lon is None:
                continue
            counts[output_key] += 1
            if len(items) < 250:
                items.append({
                    "category": "green" if output_key == "green" else "community",
                    "type": output_key,
                    "name": place_data.get("displayName", {}).get("text", ""),
                    "lat": float(point_lat),
                    "lon": float(point_lon),
                })

    return {
        "counts": counts,
        "green_area_m2": 0.0,
        "items": items,
        "feature_count": len(items),
        "trail_length_m": 0.0,
        "cycleway_length_m": 0.0,
        "footway_length_m": 0.0,
        "trail_lines": [],
        "building_footprints": [],
        "green_areas": [],
        "building_footprints_included": False,
        "engine": "google_places",
    }
