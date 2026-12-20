"""Google Maps JS custom component for UrbanMind."""

from pathlib import Path

import streamlit.components.v1 as components

from data.google_client import google_api_key


_COMPONENT_DIR = Path(__file__).resolve().parent / "_google_map_component"
google_map_component = components.declare_component(
    "urbanmind_google_map_v2",
    path=str(_COMPONENT_DIR),
)


def google_map(
    center: tuple[float, float],
    zoom: int = 15,
    height: int = 520,
    geojson: dict | None = None,
    allow_draw: bool = False,
    allow_pick: bool = False,
    key: str | None = None,
) -> dict:
    api_key = google_api_key()
    if not api_key:
        raise RuntimeError("Google Maps API key is not configured")
    return google_map_component(
        api_key=api_key,
        center={"lat": center[0], "lng": center[1]},
        zoom=zoom,
        height=height,
        geojson=geojson or {"type": "FeatureCollection", "features": []},
        allow_draw=allow_draw,
        allow_pick=allow_pick,
        traffic=True,
        default=None,
        key=key,
    ) or {}
