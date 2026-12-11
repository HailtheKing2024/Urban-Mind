"""Identify candidate needs from mapped evidence without claiming certainty."""


def identify_needs(network: dict, access: dict, environment: dict,
                   supporting_features_available: bool = True) -> list[dict]:
    needs = []
    if network.get("sidewalk_tag_coverage_pct", 0) < 35:
        needs.append({"category": "walking", "priority": "Review", "evidence": f"Only {network.get('sidewalk_tag_coverage_pct', 0):.0f}% of mapped road length carries a sidewalk tag. Missing tags do not prove sidewalks are absent."})
    if network.get("cycleway_tag_coverage_pct", 0) < 20:
        needs.append({"category": "cycling", "priority": "Review", "evidence": f"{network.get('cycleway_tag_coverage_pct', 0):.0f}% of mapped road length carries a cycleway or bicycle tag; dedicated routes may be under-mapped."})
    if supporting_features_available and access.get("trail_feature_count", 0) == 0:
        needs.append({"category": "trails", "priority": "Review", "evidence": "No dedicated path, footway, or trail features were found in the supporting OSM query. Verify locally; mapped coverage may be incomplete."})
    if supporting_features_available and access.get("transit_stop_count", 0) == 0:
        needs.append({"category": "transit", "priority": "Review", "evidence": "No public-transport stops or stations were found in the supporting OSM feature query."})
    if supporting_features_available and environment.get("mapped_green_area_m2", 0) == 0:
        needs.append({"category": "environment", "priority": "Review", "evidence": "No park or green-space polygon was found in the supporting OSM feature query."})
    if network.get("weak_component_count", 0) > 1:
        needs.append({"category": "connectivity", "priority": "Review", "evidence": f"The drive extract has {network['weak_component_count']} weakly connected components."})
    if supporting_features_available and access.get("school_count", 0) + access.get("health_facility_count", 0) + access.get("community_facility_count", 0) == 0:
        needs.append({"category": "community", "priority": "Review", "evidence": "No mapped school, health, or community facilities were found in the supporting OSM feature query."})
    if not needs:
        needs.append({"category": "opportunity", "priority": "Explore", "evidence": "No simple mapping gap threshold was triggered. Confirm priorities with residents and local data."})
    return needs
