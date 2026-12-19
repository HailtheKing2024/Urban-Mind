"""Travel-time routing on an OSMnx NetworkX graph."""

from math import asin, cos, radians, sin, sqrt

import networkx as nx

from network.road_network import speed_kph


def prepare_travel_times(graph):
    """Return a copy with explicit modeled travel times on each directed edge."""
    prepared = graph.copy()
    for _, _, _, edge in prepared.edges(keys=True, data=True):
        length_m = float(edge.get("length", 0))
        speed = speed_kph(edge)
        edge["modeled_speed_kph"] = speed
        edge["travel_time"] = length_m / (speed * 1000 / 3600)
    return prepared


def _nearest_node(graph, point: tuple[float, float]):
    latitude, longitude = point

    def angular_distance(node_data):
        node_latitude, node_longitude = node_data[1]["y"], node_data[1]["x"]
        lat1, lat2 = radians(latitude), radians(node_latitude)
        dlat = lat2 - lat1
        dlon = radians(node_longitude - longitude)
        haversine = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
        return asin(sqrt(min(1, haversine)))

    return min(graph.nodes(data=True), key=angular_distance)[0]


def _route_between(prepared, start, end):
    nodes = nx.shortest_path(prepared, start, end, weight="travel_time")
    edge_refs, edge_data = [], []
    distance_m = seconds = 0.0
    for u, v in zip(nodes, nodes[1:]):
        options = prepared.get_edge_data(u, v)
        key, edge = min(options.items(), key=lambda item: item[1]["travel_time"])
        edge_refs.append((u, v, key))
        edge_data.append(edge)
        distance_m += float(edge.get("length", 0))
        seconds += float(edge["travel_time"])
    return {
        "nodes": nodes,
        "edge_refs": edge_refs,
        "edges": [(u, v) for u, v, _ in edge_refs],
        "distance_m": distance_m,
        "seconds": seconds,
        "start_node": start,
        "end_node": end,
        "edge_data": edge_data,
    }


def calculate_route(graph, origin: tuple[float, float], destination: tuple[float, float]):
    """Return a modeled shortest-time route snapped to the nearest network nodes."""
    prepared = prepare_travel_times(graph)
    start = _nearest_node(prepared, origin)
    end = _nearest_node(prepared, destination)
    route = _route_between(prepared, start, end)

    from data.google_client import google_engine_enabled
    if google_engine_enabled():
        from data.google_routes import calculate_google_route
        try:
            google_route = calculate_google_route(origin, destination)
            route["distance_m"] = google_route["distance_m"] or route["distance_m"]
            route["seconds"] = google_route["seconds"] or route["seconds"]
            route["polyline"] = google_route["polyline"]
            route["engine"] = "google_routes"
        except Exception:
            route["engine"] = "osmnx"
    else:
        route["engine"] = "osmnx"
    return route

