"""Folium map for the imported road network and route comparison."""

import folium
import osmnx as ox
from shapely.geometry import LineString, MultiLineString


def _edge_coordinates(graph, u, v, key):
    data = graph.edges[u, v, key]
    geometry = data.get("geometry")
    if geometry is not None:
        if isinstance(geometry, MultiLineString):
            return [(lat, lon) for part in geometry.geoms for lon, lat in part.coords]
        if isinstance(geometry, LineString):
            return [(lat, lon) for lon, lat in geometry.coords]
    return [(graph.nodes[node]["y"], graph.nodes[node]["x"]) for node in (u, v)]


def _draw_route(fmap, graph, route, *, color, tooltip, weight=6, dash_array=None):
    if not route:
        return
    for u, v, key in route["edge_refs"]:
        folium.PolyLine(
            _edge_coordinates(graph, u, v, key),
            color=color,
            weight=weight,
            opacity=0.92,
            tooltip=tooltip,
            dash_array=dash_array,
        ).add_to(fmap)


def network_map(graph, route=None, alternate=None, closed_edge=None, origin=None, destination=None):
    """Render a selectable road network and baseline/scenario routes."""
    center = [
        sum(data["y"] for _, data in graph.nodes(data=True)) / graph.number_of_nodes(),
        sum(data["x"] for _, data in graph.nodes(data=True)) / graph.number_of_nodes(),
    ]
    fmap = folium.Map(location=center, zoom_start=14, control_scale=True, tiles="OpenStreetMap")
    road_edges = ox.graph_to_gdfs(graph, nodes=False, edges=True)
    folium.GeoJson(
        road_edges[["geometry"]].to_json(),
        name="OpenStreetMap roads",
        style_function=lambda _: {"color": "#65738a", "weight": 2, "opacity": 0.7},
    ).add_to(fmap)
    _draw_route(fmap, graph, route, color="#64748b", tooltip="Baseline route", weight=5, dash_array="8 7")
    if closed_edge:
        u, v, key = closed_edge
        folium.PolyLine(
            _edge_coordinates(graph, u, v, key),
            color="#d97706",
            weight=7,
            opacity=1,
            tooltip="Segment closed in scenario",
        ).add_to(fmap)
    _draw_route(fmap, graph, alternate, color="#0f766e", tooltip="Rerouted scenario", weight=6)
    if origin:
        folium.Marker(origin, tooltip="Origin", icon=folium.Icon(color="green")).add_to(fmap)
    if destination:
        folium.Marker(destination, tooltip="Destination", icon=folium.Icon(color="red")).add_to(fmap)
    return fmap

