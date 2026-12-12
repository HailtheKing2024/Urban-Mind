"""Interactive project map with an optional drawable development boundary."""

import math

import folium
import osmnx as ox
from folium.plugins import Draw
from shapely.geometry import LineString, box, mapping, shape

from design.map_editor import boundary_geojson


def _conceptual_grid(boundary: dict, variant: str) -> dict:
    geometry = shape(boundary["geometry"])
    minx, miny, maxx, maxy = geometry.bounds
    center_lat = (miny + maxy) / 2

    spacing_m = 140 if "Compact" in variant else 220 if "Green" in variant else 180
    lat_step = spacing_m / 111_320
    lon_step = spacing_m / (111_320 * max(0.1, math.cos(math.radians(center_lat))))

    lat = miny - lat_step
    lines = []
    while lat <= maxy + lat_step:
        line = geometry.intersection(LineString([(minx - lon_step, lat), (maxx + lon_step, lat)]))
        if not line.is_empty:
            lines.append({"type": "Feature", "properties": {}, "geometry": mapping(line)})
        lat += lat_step

    lon = minx - lon_step
    while lon <= maxx + lon_step:
        line = geometry.intersection(LineString([(lon, miny - lat_step), (lon, maxy + lat_step)]))
        if not line.is_empty:
            lines.append({"type": "Feature", "properties": {}, "geometry": mapping(line)})
        lon += lon_step

    return {"type": "FeatureCollection", "features": lines}


def _conceptual_layout(boundary: dict, design: dict) -> dict:
    geometry = shape(boundary["geometry"])
    minx, miny, maxx, maxy = geometry.bounds
    center_lat = (miny + maxy) / 2

    spacing_m = 140 if "Compact" in design.get("name", "") else 220 if "Green" in design.get("name", "") else 180
    lat_step = spacing_m / 111_320
    lon_step = spacing_m / (111_320 * max(0.1, math.cos(math.radians(center_lat))))
    housing_types = design.get("requirements", {}).get("housing_types", []) or ["Homes"]

    features = []
    rows = max(1, int(math.ceil((maxy - miny) / lat_step)))
    cols = max(1, int(math.ceil((maxx - minx) / lon_step)))
    row = 0
    lat = miny
    while lat < maxy:
        col = 0
        lon = minx
        while lon < maxx:
            cell = geometry.intersection(box(lon, lat, lon + lon_step, lat + lat_step))
            if not cell.is_empty:
                rn = row / rows
                cn = col / cols
                if cn < 0.16:
                    use = "Commercial"
                    color = "#f59e0b"
                elif abs(rn - 0.5) < 0.16 and abs(cn - 0.5) < 0.18:
                    use = "Civic / school"
                    color = "#ef4444"
                elif (row + col * 2) % 7 == 0:
                    use = "Parks / green space"
                    color = "#22c55e"
                else:
                    housing = housing_types[(row * 3 + col) % len(housing_types)]
                    use = housing
                    color = {"Apartments": "#7c3aed", "Townhomes": "#3b82f6",
                             "Detached": "#16a34a", "Accessory units": "#f97316"}.get(housing, "#60a5fa")
                features.append({"type": "Feature", "properties": {"use": use, "color": color},
                                 "geometry": mapping(cell)})
            col += 1
            lon += lon_step
        row += 1
        lat += lat_step

    return {"type": "FeatureCollection", "features": features}


def project_map(graph, features: dict | None = None, boundary: dict | None = None,
                *, allow_draw: bool = False, conceptual_grid: str | None = None,
                conceptual_layout: dict | None = None):
    geojson = boundary_geojson(boundary)
    if graph is not None and graph.number_of_nodes():
        nodes = list(graph.nodes(data=True))
        center = [sum(data["y"] for _, data in nodes) / len(nodes),
                  sum(data["x"] for _, data in nodes) / len(nodes)]
    elif geojson:
        bounds = shape(boundary["geometry"]).bounds
        center = [(bounds[1] + bounds[3]) / 2, (bounds[0] + bounds[2]) / 2]
    else:
        center = [37.871, -122.272]

    fmap = folium.Map(location=center, zoom_start=15, control_scale=True,
                      tiles="OpenStreetMap", prefer_canvas=True)
    if graph is not None:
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
    if geojson:
        if conceptual_layout:
            zones = _conceptual_layout(boundary, conceptual_layout)
            folium.GeoJson(
                zones,
                name="Conceptual land use",
                style_function=lambda feature: {
                    "color": "#ffffff",
                    "weight": 1,
                    "fillColor": feature["properties"]["color"],
                    "fillOpacity": 0.78,
                },
                tooltip=folium.GeoJsonTooltip(fields=["use"], aliases=["Land use"]),
            ).add_to(fmap)
        folium.GeoJson(geojson, name="Proposed site boundary",
                       style_function=lambda _: {"color": "#e67e22", "weight": 3, "fillColor": "#f59e0b", "fillOpacity": 0.12}).add_to(fmap)
        if conceptual_grid:
            folium.GeoJson(_conceptual_grid(boundary, conceptual_grid), name="Conceptual street grid",
                           style_function=lambda _: {"color": "#2563eb", "weight": 3, "opacity": 0.9}).add_to(fmap)
    if allow_draw:
        Draw(export=False, draw_options={"polyline": False, "polygon": True, "rectangle": True,
                                         "circle": False, "marker": False, "circlemarker": False},
             edit_options={"edit": True, "remove": True}).add_to(fmap)
    folium.LayerControl(collapsed=True).add_to(fmap)
    return fmap
