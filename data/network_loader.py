"""Street-network import: local OSM extracts with live Overpass fallback."""

import os
import math
from pathlib import Path

import osmnx as ox
import pandas as pd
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


def _extract_path() -> Path | None:
    configured = os.getenv("URBANMIND_OSM_EXTRACT", "").strip()
    if not configured:
        try:
            configured = str(st.secrets.get("osm_extract", {}).get("path", "") or "").strip()
        except (FileNotFoundError, KeyError):
            configured = ""
    if not configured:
        return None
    path = Path(configured).expanduser()
    return path if path.is_file() else None


def _graph_from_extract(extract: Path, center: tuple[float, float],
                        area_width_m: int):
    """Build a directed network from a local Geofabrik/BBBike .osm.pbf extract."""
    try:
        from pyrosm import OSM
    except ImportError as exc:
        raise RuntimeError("pyrosm is required for local OSM extracts") from exc

    half_width_deg_lat = area_width_m / 2 / 111_320
    half_width_deg_lon = area_width_m / 2 / (
        111_320 * max(0.1, abs(math.cos(math.radians(center[0]))))
    )
    source = OSM(str(extract), bounding_box=(
        center[1] - half_width_deg_lon,
        center[0] - half_width_deg_lat,
        center[1] + half_width_deg_lon,
        center[0] + half_width_deg_lat,
    ))
    nodes, edges = source.get_network(network_type="driving", nodes=True)
    if nodes is None or edges is None or len(nodes) < 2 or len(edges) < 1:
        raise ValueError("the extract does not cover this area")

    nodes = nodes.drop_duplicates(subset="id").set_index("id")
    nodes["x"] = nodes["lon"].astype(float)
    nodes["y"] = nodes["lat"].astype(float)

    edges = edges.copy()
    for column in ("u", "v"):
        edges[column] = edges[column].astype(nodes.index.dtype)
    directed = [edges]
    oneway = edges["oneway"].astype(str).str.lower()
    two_way = edges[~oneway.isin(["yes", "true", "1"])].copy()
    if len(two_way):
        two_way["u"], two_way["v"] = two_way["v"], two_way["u"]
        if "geometry" in two_way.columns:
            two_way["geometry"] = [
                line.reverse() if line is not None else line
                for line in two_way["geometry"]
            ]
        directed.append(two_way)
    directed_edges = pd.concat(directed, ignore_index=True)
    directed_edges["key"] = range(len(directed_edges))
    if not {"length", "highway"}.issubset(directed_edges.columns):
        raise ValueError("the extract is missing edge attributes")
    directed_edges = directed_edges.set_index(["u", "v", "key"])
    graph = ox.graph_from_gdfs(nodes, directed_edges)
    if graph.number_of_nodes() < 2 or graph.number_of_edges() < 1:
        raise ValueError("the extract does not cover this area")
    return graph


@st.cache_resource(show_spinner=False, ttl="24h", max_entries=5)
def load_drive_network(place: str, area_width_m: int = 800):
    """Load a compact square drive network from a local extract or Overpass."""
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

    extract = _extract_path()
    if extract is not None:
        try:
            graph = _graph_from_extract(extract, center, area_width_m)
            if graph.number_of_nodes() >= 2 and graph.number_of_edges() >= 1:
                return ox.project_graph(graph, to_crs="EPSG:4326")
        except Exception as exc:
            st.caption(f"Local OSM extract unavailable ({exc}); using the network service instead.")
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

