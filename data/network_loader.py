"""OpenStreetMap street-network import."""

import os
from pathlib import Path

import osmnx as ox
import requests
import streamlit as st
from osmnx._errors import InsufficientResponseError
from data.geographic_data import resolve_location

_CACHE_DIR = Path(__file__).resolve().parents[1] / ".cache" / "osmnx"
_CACHE_DIR.mkdir(parents=True, exist_ok=True)
ox.settings.cache_folder = str(_CACHE_DIR)
ox.settings.requests_timeout = 25
ox.settings.http_user_agent = "UrbanMind local street network planner"
AREA_WIDTHS_M = (800, 1500, 2500)
DEFAULT_OVERPASS_URL = "https://ovp.dresel.systems/api-na"
_overpass_url = os.getenv("URBANMIND_OVERPASS_URL", DEFAULT_OVERPASS_URL).rstrip("/")
ox.settings.overpass_url = _overpass_url
ox.settings.overpass_rate_limit = True


@st.cache_resource(show_spinner=False, ttl="24h", max_entries=5)
def load_drive_network(place: str, area_width_m: int = 800):
    """Download a compact square drive network around a place and cache it."""
    if not place.strip():
        raise ValueError("Enter a city or neighborhood name.")
    if area_width_m not in AREA_WIDTHS_M:
        raise ValueError(f"Area width must be one of: {', '.join(map(str, AREA_WIDTHS_M))} metres.")
    try:
        center = resolve_location(place.strip())
    except requests.exceptions.Timeout as exc:
        raise TimeoutError("OpenStreetMap place search timed out. Check your connection and try again.") from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError("Could not reach OpenStreetMap place search. Check your internet connection.") from exc
    try:
        graph = ox.graph_from_point(
            center,
            dist=area_width_m / 2,
            dist_type="bbox",
            network_type="drive",
            simplify=True,
        )
    except requests.exceptions.Timeout as exc:
        if area_width_m == AREA_WIDTHS_M[0]:
            message = "OpenStreetMap's road server did not return the compact map in 25 seconds. Retry shortly; the public server may be busy."
        else:
            message = "OpenStreetMap's road server timed out. Choose the compact 800 m area or retry shortly."
        raise TimeoutError(message) from exc
    except InsufficientResponseError as exc:
        details = str(exc).lower()
        if "runtime error" in details or "unix_socket" in details:
            message = (
                f"The Overpass server at {ox.settings.overpass_url} returned an internal database error. "
                "The request reached the service, but its map backend failed. Retry later or choose another endpoint."
            )
        else:
            message = f"The Overpass server at {ox.settings.overpass_url} returned an unreadable response. Retry shortly."
        raise RuntimeError(message) from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(
            f"Could not reach the road-data service at {ox.settings.overpass_url}. Check your internet connection and try again."
        ) from exc
    if graph.number_of_nodes() < 2 or graph.number_of_edges() < 1:
        raise ValueError("No drivable streets were found around that place. Try a nearby city or neighborhood name.")
    return ox.project_graph(graph, to_crs="EPSG:4326")

