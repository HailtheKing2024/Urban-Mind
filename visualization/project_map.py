"""Interactive project map with an optional drawable development boundary."""

import math

import folium
import osmnx as ox
from folium.plugins import Draw
from shapely.affinity import rotate
from shapely.geometry import LineString, Point, box, mapping, shape

from design.map_editor import boundary_geojson


def _conceptual_grid(boundary: dict, variant: str, layout: dict | None = None) -> dict:
    geometry = shape(boundary["geometry"])
    minx, miny, maxx, maxy = geometry.bounds
    center_lat = (miny + maxy) / 2

    spacing_m = float((layout or {}).get("block_spacing_m", 140 if "Compact" in variant else 220 if "Green" in variant else 180))
    lat_step = spacing_m / 111_320
    lon_step = spacing_m / (111_320 * max(0.1, math.cos(math.radians(center_lat))))

    lat = miny - 2 * lat_step
    lines = []
    while lat <= maxy + 2 * lat_step:
        line = LineString([(minx - 2 * lon_step, lat), (maxx + 2 * lon_step, lat)])
        if not line.is_empty:
            lines.append({"type": "Feature", "properties": {"road_type": "proposed grid street"}, "geometry": mapping(line)})
        lat += lat_step

    lon = minx - 2 * lon_step
    while lon <= maxx + 2 * lon_step:
        line = LineString([(lon, miny - 2 * lat_step), (lon, maxy + 2 * lat_step)])
        if not line.is_empty:
            lines.append({"type": "Feature", "properties": {"road_type": "proposed grid street"}, "geometry": mapping(line)})
        lon += lon_step

    rotation = float((layout or {}).get("grid_rotation_deg", 0))
    if rotation:
        center = geometry.centroid
        lines = [
            {"type": "Feature", "properties": item["properties"],
             "geometry": mapping(rotate(shape(item["geometry"]), rotation, origin=(center.x, center.y)))}
            for item in lines
        ]
    return {"type": "FeatureCollection", "features": lines}


def _point_in_layout_zone(rn: float, cn: float, zone: str) -> bool:
    if zone == "north":
        return rn < 0.33
    if zone == "south":
        return rn > 0.67
    if zone == "east":
        return cn > 0.67
    if zone == "west":
        return cn < 0.33
    if zone == "center":
        return 0.33 <= rn <= 0.67 and 0.33 <= cn <= 0.67
    return False


def _building_footprints(boundary: dict, design: dict) -> dict:
    """Create illustrative building footprints sized and placed within the proposed street blocks."""
    geometry = shape(boundary["geometry"])
    minx, miny, maxx, maxy = geometry.bounds
    center_lat = (miny + maxy) / 2
    layout = design.get("layout") or {}
    spacing_m = float(layout.get("block_spacing_m", 140 if "Compact" in design.get("name", "") else 220 if "Green" in design.get("name", "") else 180))
    lat_step = spacing_m / 111_320
    lon_step = spacing_m / (111_320 * max(0.1, math.cos(math.radians(center_lat))))
    housing_types = design.get("requirements", {}).get("housing_types", []) or ["Homes"]

    inset_lat = 24 / 111_320
    inset_lon = 24 / (111_320 * max(0.1, math.cos(math.radians(center_lat))))
    features = []
    row = 0
    lat = miny
    while lat + lat_step <= maxy:
        col = 0
        lon = minx
        while lon + lon_step <= maxx:
            block = geometry.intersection(box(lon + inset_lon, lat + inset_lat,
                                               lon + lon_step - inset_lon,
                                               lat + lat_step - inset_lat))
            if not block.is_empty and block.area > 0:
                rn = (lat - miny) / max(lat_step, maxy - miny)
                cn = (lon - minx) / max(lon_step, maxx - minx)
                zones = layout.get("zones") or {}
                if _point_in_layout_zone(rn, cn, zones.get("commercial", "south")):
                    use = "Commercial"
                    color = "#d97706"
                    depth = 0.55
                    count = 2
                elif _point_in_layout_zone(rn, cn, zones.get("civic", "center")):
                    use = "School / civic"
                    color = "#dc2626"
                    depth = 0.7
                    count = 1
                elif _point_in_layout_zone(rn, cn, zones.get("green", "east")) or (row + col * 2) % 11 == 0:
                    use = "Park / green space"
                    color = "#16a34a"
                    depth = 0
                    count = 0
                else:
                    use = housing_types[(row * 3 + col) % len(housing_types)]
                    color = {"Apartments": "#5b4bdb", "Townhomes": "#2563eb",
                             "Detached": "#64748b", "Accessory units": "#ea580c"}.get(use, "#64748b")
                    depth = 0.25 if use == "Apartments" else 0.42
                    count = 1 if use == "Apartments" else 3

                if count:
                    bounds = block.bounds
                    bx1, by1, bx2, by2 = bounds
                    if count == 1:
                        candidates = [box(bx1, by1, bx2, by2)]
                    else:
                        width = (bx2 - bx1) / count
                        candidates = [box(bx1 + i * width + inset_lon * 0.35,
                                          by1 + inset_lat,
                                          bx1 + (i + 1) * width - inset_lon * 0.35,
                                          by1 + (by2 - by1) * depth)
                                      for i in range(count)]
                    for candidate in candidates:
                        footprint = block.intersection(candidate)
                        if not footprint.is_empty:
                            features.append({"type": "Feature",
                                             "properties": {"use": use, "color": color},
                                             "geometry": mapping(footprint)})
                elif geometry:
                    features.append({"type": "Feature",
                                     "properties": {"use": "Park / green space", "color": "#22c55e"},
                                     "geometry": mapping(block)})
            col += 1
            lon += lon_step
        row += 1
        lat += lat_step

    return {"type": "FeatureCollection", "features": features}


def _road_kind(value) -> str:
    """Normalize OSM highway tags for map styling."""
    if isinstance(value, list):
        value = value[0] if value else ""
    value = str(value or "")
    if value in {"motorway", "motorway_link", "trunk", "trunk_link"}:
        return "major"
    if value in {"primary", "primary_link", "secondary", "secondary_link"}:
        return "primary"
    if value in {"tertiary", "tertiary_link"}:
        return "secondary"
    if value in {"residential", "living_street", "unclassified", "service"}:
        return "local"
    return "path"


def _network_connections(boundary: dict, graph) -> dict:
    """Join boundary entrances to the nearest mapped road nodes."""
    if graph is None or not graph.number_of_nodes():
        return {"type": "FeatureCollection", "features": []}
    geometry = shape(boundary["geometry"])
    centroid = geometry.centroid
    candidates = [centroid.coords[0]]
    envelope = geometry.bounds
    minx, miny, maxx, maxy = envelope
    candidates.extend([((minx + maxx) / 2, miny), ((minx + maxx) / 2, maxy),
                       (minx, (miny + maxy) / 2), (maxx, (miny + maxy) / 2)])

    features = []
    seen_nodes = set()
    for lon, lat in candidates:
        nearest = min(graph.nodes(data=True),
                      key=lambda item: ((float(item[1].get("x", lon)) - lon) ** 2
                                        + (float(item[1].get("y", lat)) - lat) ** 2))
        node_id, node_data = nearest
        if node_id in seen_nodes:
            continue
        seen_nodes.add(node_id)
        rx, ry = float(node_data["x"]), float(node_data["y"])
        line = LineString([(lon, lat), (rx, ry)])
        features.append({"type": "Feature", "properties": {"use": "New network connection"},
                         "geometry": mapping(line)})
    return {"type": "FeatureCollection", "features": features}


def project_map(graph, features: dict | None = None, boundary: dict | None = None,
                *, allow_draw: bool = False, allow_site_boundary: bool = False,
                conceptual_grid: str | None = None,
                conceptual_layout: dict | None = None,
                proposed_network: dict | None = None):
    geojson = boundary_geojson(boundary)
    if graph is not None and graph.number_of_nodes():
        nodes = list(graph.nodes(data=True))
        center = [sum(data["y"] for _, data in nodes) / len(nodes),
                  sum(data["x"] for _, data in nodes) / len(nodes)]
    elif geojson and boundary is not None:
        bounds = shape(boundary["geometry"]).bounds
        center = [(bounds[1] + bounds[3]) / 2, (bounds[0] + bounds[2]) / 2]
    else:
        center = [37.871, -122.272]

    fmap = folium.Map(location=center, zoom_start=16, control_scale=True,
                      tiles="OpenStreetMap", prefer_canvas=True)
    if graph is not None:
        edges = ox.graph_to_gdfs(graph, nodes=False, edges=True)
        if "highway" in edges.columns:
            kinds = edges["highway"].apply(_road_kind)
        else:
            kinds = ["local"] * len(edges)

        road_styles = {
            "major": ("Highways and major roads", "#6d4d32", "#f5e7cf", 7.5),
            "primary": ("Primary roads", "#56616d", "#f6f1df", 5.2),
            "secondary": ("Secondary roads", "#69737b", "#ede8d9", 4.0),
            "local": ("Local streets", "#737b82", "#f7f5ed", 2.8),
            "path": ("Paths and access roads", "#7a8790", "#dce4dc", 1.8),
        }
        for kind, (name, casing, fill, weight) in road_styles.items():
            subset = edges[kinds == kind] if hasattr(kinds, "__getitem__") and hasattr(kinds, "index") else edges.iloc[[]]
            if len(subset) == 0:
                continue
            folium.GeoJson(
                subset[["geometry"]].to_json(),
                name=f"{name} casing",
                style_function=lambda _, c=casing, w=weight: {
                    "color": c, "weight": w + 1.8, "opacity": 0.96,
                },
            ).add_to(fmap)
            folium.GeoJson(
                subset[["geometry"]].to_json(),
                name=name,
                style_function=lambda _, f=fill, w=weight: {
                    "color": f, "weight": w, "opacity": 1.0,
                },
            ).add_to(fmap)

        node_features = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {},
                    "geometry": {"type": "Point", "coordinates": [data["x"], data["y"]]},
                }
                for _, data in list(graph.nodes(data=True))[:1500]
            ],
        }
        folium.GeoJson(
            node_features,
            name="Existing intersections",
            marker=folium.CircleMarker(radius=2.1, color="#fffdf7", fill=True, fill_color="#2f3f46", fill_opacity=0.9),
        ).add_to(fmap)

        interchange_features = []
        for node_id, data in graph.nodes(data=True):
            incident_kinds = set()
            for u, v, edge_data in list(graph.in_edges(node_id, data=True)):
                incident_kinds.add(_road_kind(edge_data.get("highway")))
            for u, v, edge_data in list(graph.out_edges(node_id, data=True)):
                incident_kinds.add(_road_kind(edge_data.get("highway")))
            if "major" in incident_kinds and len(incident_kinds) > 1:
                interchange_features.append({
                    "type": "Feature",
                    "properties": {"name": "Major-road junction"},
                    "geometry": {"type": "Point", "coordinates": [data["x"], data["y"]]},
                })
        if interchange_features:
            folium.GeoJson(
                {"type": "FeatureCollection", "features": interchange_features},
                name="Existing highway interchanges",
                marker=folium.CircleMarker(radius=5, color="#fffaf0", fill=True, fill_color="#8b5e34", fill_opacity=1),
                tooltip=folium.GeoJsonTooltip(fields=["name"], aliases=["Junction"]),
            ).add_to(fmap)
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
        if features.get("building_footprints"):
            folium.GeoJson(
                {"type": "FeatureCollection", "features": features["building_footprints"]},
                name="Existing buildings and houses",
                style_function=lambda feature: {
                    "color": "#574f48",
                    "weight": 0.7,
                    "fillColor": "#8d8176",
                    "fillOpacity": 0.72,
                },
                tooltip=folium.GeoJsonTooltip(
                    fields=["building", "name"],
                    aliases=["Building", "Name"],
                    labels=True,
                ),
            ).add_to(fmap)
            building_markers = folium.FeatureGroup(name="Building markers", show=True)
            for feature in features["building_footprints"][:300]:
                try:
                    point = shape(feature["geometry"]).representative_point()
                    folium.CircleMarker(
                        [point.y, point.x], radius=2.7,
                        color="#fffaf2", weight=1,
                        fill=True, fill_color="#7d7180", fill_opacity=0.95,
                        tooltip=feature["properties"].get("name") or "Mapped building / house",
                    ).add_to(building_markers)
                except Exception:
                    continue
            building_markers.add_to(fmap)
        if features.get("green_areas"):
            folium.GeoJson(
                {"type": "FeatureCollection", "features": features["green_areas"]},
                name="Mapped green areas",
                style_function=lambda _: {
                    "color": "#2f6f46",
                    "weight": 1,
                    "fillColor": "#7eb88c",
                    "fillOpacity": 0.38,
                },
            ).add_to(fmap)
    if proposed_network and proposed_network.get("features"):
        folium.GeoJson(
            proposed_network,
            name="Proposed road additions",
            style_function=lambda _: {"color": "#fff8ed", "weight": 9, "opacity": 0.95},
        ).add_to(fmap)
        folium.GeoJson(
            proposed_network,
            name="Proposed road centerlines",
            style_function=lambda _: {"color": "#a93f24", "weight": 4, "opacity": 1.0},
        ).add_to(fmap)
        for feature in proposed_network["features"]:
            geometry = feature.get("geometry") or {}
            coordinates = geometry.get("coordinates")
            if geometry.get("type") == "LineString" and coordinates:
                for longitude, latitude in (coordinates[0], coordinates[-1]):
                    folium.RegularPolygonMarker(
                        location=[latitude, longitude],
                        number_of_sides=4,
                        radius=7,
                        rotation=45,
                        color="#fff8ed",
                        fill=True,
                        fill_color="#a93f24",
                        fill_opacity=1,
                        tooltip="Proposed intersection / interchange",
                    ).add_to(fmap)
    if geojson and boundary is not None:
        bounds = shape(boundary["geometry"]).bounds
        west, south, east, north = bounds
        if graph is not None and graph.number_of_nodes():
            xs = [float(data["x"]) for _, data in graph.nodes(data=True)]
            ys = [float(data["y"]) for _, data in graph.nodes(data=True)]
            west = min(west, min(xs))
            east = max(east, max(xs))
            south = min(south, min(ys))
            north = max(north, max(ys))
        fmap.fit_bounds([[south, west], [north, east]], padding=(24, 24))
        if conceptual_layout:
            buildings = _building_footprints(boundary, conceptual_layout)
            building_layer = folium.GeoJson(
                buildings,
                name="Proposed development - planning layer",
                style_function=lambda feature: {
                    "color": "#334155",
                    "weight": 0.8,
                    "fillColor": feature["properties"]["color"],
                    "fillOpacity": 0.92,
                },
            )
            if buildings["features"]:
                building_layer.add_child(folium.GeoJsonTooltip(
                    fields=["use"],
                    aliases=["Building use"],
                ))
            building_layer.add_to(fmap)
        folium.GeoJson(geojson, name="Development site",
                       style_function=lambda _: {"color": "#ea580c", "weight": 3,
                                                  "fillColor": "#f59e0b", "fillOpacity": 0.08}).add_to(fmap)
        if conceptual_grid:
            roads = _conceptual_grid(boundary, conceptual_grid, conceptual_layout)
            folium.GeoJson(roads, name="Proposed street casing",
                           style_function=lambda _: {"color": "#e5e7eb", "weight": 8, "opacity": 1.0}).add_to(fmap)
            folium.GeoJson(roads, name="Proposed street centerlines",
                           style_function=lambda _: {"color": "#475569", "weight": 4, "opacity": 1.0}).add_to(fmap)

            geometry = shape(boundary["geometry"])
            minx, miny, maxx, maxy = geometry.bounds
            center_lat = (miny + maxy) / 2
            layout = (conceptual_layout or {}).get("layout") or {}
            spacing_m = float(layout.get("block_spacing_m", 140 if "Compact" in conceptual_grid else 220 if "Green" in conceptual_grid else 180))
            lat_step = spacing_m / 111_320
            lon_step = spacing_m / (111_320 * max(0.1, math.cos(math.radians(center_lat))))
            lat = miny
            while lat <= maxy:
                lon = minx
                while lon <= maxx:
                    if geometry.covers(Point(lon, lat)):
                        point = Point(lon, lat)
                        rotation = float(layout.get("grid_rotation_deg", 0))
                        if rotation:
                            point = rotate(point, rotation, origin=(geometry.centroid.x, geometry.centroid.y))
                        folium.CircleMarker([point.y, point.x], radius=3, color="#f8fafc",
                                            fill=True, fill_color="#475569", fill_opacity=1,
                                            tooltip="New street intersection").add_to(fmap)
                    lon += lon_step
                lat += lat_step

            connections = _network_connections(boundary, graph)
            folium.GeoJson(connections, name="Road connections to existing network",
                           style_function=lambda _: {"color": "#0f766e", "weight": 7, "opacity": 1.0}).add_to(fmap)
            folium.GeoJson(connections, name="Connection centerlines",
                           style_function=lambda _: {"color": "#fef3c7", "weight": 2.5, "opacity": 1.0}).add_to(fmap)
            for connection in connections["features"]:
                endpoint = LineString(connection["geometry"]["coordinates"]).coords[-1]
                folium.RegularPolygonMarker(
                    location=[endpoint[1], endpoint[0]], number_of_sides=4, radius=7,
                    rotation=45, color="#164e63", fill=True, fill_color="#22d3ee", fill_opacity=1,
                    tooltip="Proposed interchange / connection",
                ).add_to(fmap)
    if allow_draw:
        Draw(export=False, draw_options={"polyline": True, "polygon": allow_site_boundary,
                                         "rectangle": allow_site_boundary,
                                         "circle": False, "marker": False, "circlemarker": False},
             edit_options={"edit": True, "remove": True}).add_to(fmap)
    folium.LayerControl(collapsed=True).add_to(fmap)
    return fmap
