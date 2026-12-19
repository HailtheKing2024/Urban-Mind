"""Place lookup through the Google Geocoding API."""

import streamlit as st

from data.google_client import google_api_key, google_get


@st.cache_data(show_spinner=False, ttl="24h", max_entries=50)
def geocode_google(value: str) -> tuple[float, float]:
    key = google_api_key()
    if not key:
        raise RuntimeError("Google Maps API key is not configured")
    payload = google_get(
        "https://maps.googleapis.com/maps/api/geocode/json",
        params={"address": value.strip(), "key": key},
    )
    if payload.get("status") != "OK" or not payload.get("results"):
        raise ValueError(f"Google could not resolve '{value}'.")
    location = payload["results"][0]["geometry"]["location"]
    return float(location["lat"]), float(location["lng"])
