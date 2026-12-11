"""Planning-level outcome indicators with explicit evidence labels."""


def design_metrics(design: dict) -> dict:
    quantities = design.get("quantities", {})
    active_km = float(quantities.get("sidewalk_km", 0)) + float(quantities.get("cycleway_km", 0))
    housing_keys = {"apartment_unit", "townhome_unit", "detached_unit", "accessory_unit"}
    return {"road_km_added_or_treated": float(quantities.get("road_km", 0)),
            "sidewalk_km_planned": float(quantities.get("sidewalk_km", 0)),
            "cycleway_km_planned": float(quantities.get("cycleway_km", 0)),
            "green_ha_planned": float(quantities.get("green_ha", 0)),
            "transit_stops_planned": int(round(float(quantities.get("transit_stop", 0)))),
            "housing_units_planned": int(round(sum(float(value) for key, value in quantities.items() if key in housing_keys))),
            "commercial_area_ha_planned": float(quantities.get("commercial_ha", 0)),
            "schools_planned": int(round(float(quantities.get("school", 0)))),
            "community_facilities_planned": int(round(float(quantities.get("community_facility", 0)))),
            "drainage_km_planned": float(quantities.get("drainage_km", 0)),
            "active_mobility_infrastructure_km": active_km,
            "simulation_level": "planning quantities",
            "limitations": ["No traffic counts, transit schedules, intersection queues, mode choice, or calibrated SUMO model are available.",
                            "These measures describe proposed scope; they do not predict travel-time or safety changes."]}
