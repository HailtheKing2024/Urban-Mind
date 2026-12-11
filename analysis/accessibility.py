"""Summaries for mapped public transport and community access."""


def summarize_features(features: dict | None) -> dict:
    features = features or {}
    counts = features.get("counts", {})
    return {
        "building_count": int(counts.get("buildings", 0)),
        "transit_stop_count": int(counts.get("transit", 0)),
        "school_count": int(counts.get("schools", 0)),
        "health_facility_count": int(counts.get("health", 0)),
        "community_facility_count": int(counts.get("community", 0)),
        "park_count": int(counts.get("green", 0)),
        "trail_feature_count": int(counts.get("trails", 0)),
        "cycleway_feature_count": int(counts.get("cycleways", 0)),
        "footway_feature_count": int(counts.get("footways", 0)),
        "mapped_trail_km": float((features or {}).get("trail_length_m", 0)) / 1000,
        "mapped_cycleway_km": float((features or {}).get("cycleway_length_m", 0)) / 1000,
        "mapped_footway_km": float((features or {}).get("footway_length_m", 0)) / 1000,
        "mapped_feature_count": int(features.get("feature_count", sum(int(value) for value in counts.values()))),
    }
