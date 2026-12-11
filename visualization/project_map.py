"""Interactive project map with an optional drawable development boundary."""

import folium
import osmnx as ox
from folium.plugins import Draw

from design.map_editor import boundary_geojson


def project_map(graph, features: dict | None = None, boundary: dict | None = None,
                *, allow_draw: bool = False):
    nodes = list(graph.nodes(data=True))
    center = [sum(data["y"] for _, data in nodes) / len(nodes),
              sum(data["x"] for _, data in nodes) / len(nodes)]
    fmap = folium.Map(location=center, zoom_start=15, control_scale=True,
                      tiles="OpenStreetMap", prefer_canvas=True)
    edges = ox.graph_to_gdfs(graph, nodes=False, edges=True)
    folium.GeoJson(edges[["geometry"]].to_json(), name="Mapped street network",
                   style_function=lambda _: {"color": "#526d82", "weight": 2, "opacity": 0.75}).add_to(fmap)
    if features:
        colors = {"building": "#75889b", "transit": "#0f766e", "community": "#bd6b3c", "green": "#458560"}
        groups = {}
        for item in features.get("items", []):
            group = groups.setdefault(item.get("category", "building"), folium.FeatureGroup(name=item.get("category", "Mapped feature").title(), show=True))
            folium.CircleMarker([item["lat"], item["lon"]], radius=3, color=colors.get(item.get("category"), "#75889b"),
                                fill=True, fill_opacity=0.8, tooltip=item.get("name") or item.get("type") or "Mapped feature").add_to(group)
        for group in groups.values():
            group.add_to(fmap)
        if features.get("trail_lines"):
            folium.GeoJson({"type": "FeatureCollection", "features": features["trail_lines"]},
                           name="Mapped active-travel paths",
                           style_function=lambda _: {"color": "#168b9a", "weight": 3, "opacity": 0.85}).add_to(fmap)
    geojson = boundary_geojson(boundary)
    if geojson:
        folium.GeoJson(geojson, name="Proposed site boundary",
                       style_function=lambda _: {"color": "#e67e22", "weight": 3, "fillColor": "#f59e0b", "fillOpacity": 0.12}).add_to(fmap)
    if allow_draw:
        Draw(export=False, draw_options={"polyline": False, "polygon": True, "rectangle": True,
                                         "circle": False, "marker": False, "circlemarker": False},
             edit_options={"edit": True, "remove": True}).add_to(fmap)
    folium.LayerControl(collapsed=True).add_to(fmap)
    return fmap
