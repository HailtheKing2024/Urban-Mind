"""Google Routes API integration."""

import streamlit as st

from data.google_client import google_api_key, google_post


@st.cache_data(show_spinner=False, ttl="6h", max_entries=30)
def calculate_google_route(origin: tuple[float, float], destination: tuple[float, float]) -> dict:
    key = google_api_key()
    if not key:
        raise RuntimeError("Google Maps API key is not configured")
    data = google_post(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        key=key,
        field_mask="routes.distanceMeters,routes.duration,routes.staticDuration,routes.polyline,routes.travelAdvisory",
        payload={
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"location": {"latLng": {"latitude": destination[0], "longitude": destination[1]}}},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE",
            "computeAlternativeRoutes": False,
        },
    )
    routes = data.get("routes", [])
    if not routes:
        raise ValueError("Google Routes found no route between those locations.")
    route = routes[0]
    duration = route.get("duration") or route.get("staticDuration") or "0s"
    seconds = float(str(duration).removesuffix("s")) if str(duration).endswith("s") else 0.0
    return {
        "distance_m": float(route.get("distanceMeters", 0)),
        "seconds": seconds,
        "polyline": route.get("polyline", {}).get("encodedPolyline", ""),
        "engine": "google_routes",
        "route": route,
    }
