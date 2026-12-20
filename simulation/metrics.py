"""Planning-level outcome indicators with explicit evidence labels."""

from analysis.traffic_prediction import estimate_trip_generation


def design_metrics(design: dict) -> dict:
    quantities = design.get("quantities", {})
    trip_generation = estimate_trip_generation(design)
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
            "estimated_peak_hour_vehicle_trips": trip_generation["vehicle_peak_hour_trips"],
            "estimated_daily_vehicle_trips": trip_generation["daily_trips"],
            "traffic_prediction_method": "screening trip-generation estimate",
            "simulation_level": "planning quantities",
            "limitations": ["No calibrated intersection model, transit schedule, route-assignment model, or historical count feed is assumed.",
                            "Traffic outlook values are screening estimates, not measured travel-time or safety forecasts.",
                            "Google Routes supplies traffic-aware route time where configured; it does not supply area-wide traffic volume."]}
