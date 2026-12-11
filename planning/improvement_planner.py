"""Generate traceable city-improvement packages from network evidence."""

from copy import deepcopy


def generate_improvement_designs(network: dict, needs: list[dict], categories: list[str] | None = None) -> list[dict]:
    categories = set(categories or [item.get("category", "") for item in needs])
    road_km = max(0.25, float(network.get("road_km_estimate", 0)))
    sidewalk_gap = max(0.0, 1 - min(1.0, float(network.get("sidewalk_tag_coverage_pct", 0)) / 100))
    cycle_gap = max(0.0, 1 - min(1.0, float(network.get("cycleway_tag_coverage_pct", 0)) / 100))
    transit_gap = network.get("transit_stop_count", 0) == 0 or "transit" in categories
    community_gap = network.get("school_count", 0) + network.get("community_facility_count", 0) == 0 or "community" in categories
    travel = "traffic" in categories or "connectivity" in categories or "roads" in categories
    packages = [
        ("Quick-build access", 0.10, 0.15, 0.08, 0.0, 1 if transit_gap else 0, "Targets mapped sidewalk and cycling gaps with a smaller pilot footprint."),
        ("Complete neighborhood network", 0.30, 0.38, 0.28, 0.0, 3 if transit_gap else 1, "Packages walking, cycling, street upgrades, drainage, and transit access."),
        ("Connected green corridors", 0.18, 0.30, 0.35, 0.8, 2 if transit_gap else 1, "Combines active travel routes and green-space investment across corridors."),
    ]
    result = []
    for idx, (name, road_share, walk_share, cycle_share, green_ha, stops, rationale) in enumerate(packages, 1):
        quantities = {"road_km": road_km * road_share if travel else 0.0,
                      "sidewalk_km": road_km * walk_share if "walking" in categories or "connectivity" in categories else 0.0,
                      "cycleway_km": road_km * cycle_share if "cycling" in categories or "connectivity" in categories or "trails" in categories else 0.0,
                      "drainage_km": road_km * road_share if travel else 0.0,
                      "green_ha": green_ha if "environment" in categories or idx == 3 else 0.0,
                      "transit_stop": float(stops if "transit" in categories or transit_gap else 0),
                      "school": 1.0 if community_gap and idx == 2 else 0.0,
                      "community_facility": 1.0 if "community" in categories and idx == 3 else 0.0,
                      "land_ha": 0.0}
        result.append({"id": f"improvement-{idx}", "name": name, "kind": "city_improvement",
                       "rationale": rationale, "quantities": quantities,
                       "evidence_categories": sorted(categories),
                       "assumptions": ["Intervention lengths are shares of mapped network length, not field-surveyed project limits.",
                                       "OSM tags indicate mapped infrastructure; missing tags are not proof of absence."]})
    return result
