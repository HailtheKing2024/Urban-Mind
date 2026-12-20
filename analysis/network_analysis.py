"""Street-network measures with explicit coverage definitions."""

import networkx as nx


def _tag(value) -> str:
    return str(value[0] if isinstance(value, list) and value else value or "")


def _physical_edges(graph):
    seen = set()
    for u, v, _, data in graph.edges(keys=True, data=True):
        road_class = _tag(data.get("highway"))
        length = float(data.get("length", 0))
        signature = (min(str(u), str(v)), max(str(u), str(v)), round(length, 1), road_class)
        if signature in seen:
            continue
        seen.add(signature)
        yield road_class, data, length


def analyze_network(graph) -> dict:
    physical = list(_physical_edges(graph))
    road_km = sum(length for _, _, length in physical) / 1000
    sidewalk_km = sum(
        length for _, data, length in physical
        if _tag(data.get("sidewalk")).lower() not in {"", "no", "none"}
        or any(_tag(data.get(key)).lower() not in {"", "no", "none"} for key in ("sidewalk:left", "sidewalk:right"))
    ) / 1000
    cycleway_km = sum(
        length for _, data, length in physical
        if any(_tag(data.get(key)).lower() not in {"", "no", "none"} for key in ("cycleway", "cycleway:left", "cycleway:right", "bicycle"))
    ) / 1000
    class_km: dict[str, float] = {}
    trail_km = 0.0
    for road_class, _, length in physical:
        class_km[road_class] = class_km.get(road_class, 0.0) + length / 1000
        if road_class in {"path", "track", "footway", "bridleway", "steps"}:
            trail_km += length / 1000
    weak_components = nx.number_weakly_connected_components(graph) if graph.number_of_nodes() else 0
    return {
        "intersection_count": graph.number_of_nodes(),
        "directed_edge_count": graph.number_of_edges(),
        "physical_link_count_estimate": len(physical),
        "road_km_estimate": road_km,
        "sidewalk_tagged_km": sidewalk_km,
        "cycleway_tagged_km": cycleway_km,
        "trail_km_in_drive_extract": trail_km,
        "sidewalk_tag_coverage_pct": sidewalk_km / road_km * 100 if road_km else 0,
        "cycleway_tag_coverage_pct": cycleway_km / road_km * 100 if road_km else 0,
        "weak_component_count": weak_components,
        "road_class_km": class_km,
    }


def merge_google_visual_infrastructure(network: dict, visual: dict) -> dict:
    """Merge probabilistic Google visual evidence without erasing OSM tag evidence."""
    merged = dict(network)
    merged["google_visual_infrastructure"] = dict(visual)
    if visual.get("available"):
        merged["google_sidewalk_visual_coverage_pct"] = float(
            visual.get("sidewalk_visual_coverage_pct", 0)
        )
        merged["google_bicycle_visual_coverage_pct"] = float(
            visual.get("bicycle_visual_coverage_pct", 0)
        )
    return merged
