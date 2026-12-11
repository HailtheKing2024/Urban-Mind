"""Graph-level planning scenarios."""

from copy import deepcopy

from network.routing import _route_between, prepare_travel_times

SCENARIO = "Close one directed road segment and reroute"


def close_route_segment(graph, route: dict, edge_index: int) -> tuple[object, dict, dict]:
    """Remove one directed edge from a copy and recalculate the trip."""
    if not route.get("edge_refs"):
        raise ValueError("The selected route has no road segments to modify.")
    if not 0 <= edge_index < len(route["edge_refs"]):
        raise IndexError("Selected road segment is outside the route.")

    modified = graph.copy()
    u, v, key = route["edge_refs"][edge_index]
    original_edge = deepcopy(modified.edges[u, v, key])
    modified.remove_edge(u, v, key)

    prepared = prepare_travel_times(modified)
    alternate = _route_between(prepared, route["start_node"], route["end_node"])
    change = {
        "scenario": SCENARIO,
        "closed_edge": (u, v, key),
        "closed_edge_data": original_edge,
        "segment_index": edge_index,
        "alternate_exists": True,
    }
    return modified, alternate, change

