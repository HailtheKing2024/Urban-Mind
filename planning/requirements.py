"""Transparent quantity requirements and planning assumptions."""

from design.land_use import plan_land_use

_HOUSING_KEYS = {"Apartments": "apartment_unit", "Townhomes": "townhome_unit",
                 "Detached": "detached_unit", "Accessory units": "accessory_unit"}


def community_requirements(community: dict, site_area_ha: float | None = None) -> dict:
    population = int(community.get("population", 0))
    density = float(community.get("density_homes_per_ha", 30))
    uses = plan_land_use(population, density, site_area_ha,
                         float(community.get("household_size", 2.4)),
                         green_share=float(community.get("green_share", 0.16)),
                         commercial_share=float(community.get("commercial_share", 0.06)))
    area = uses["site_area_ha"]
    roadway_km = max(0.5, area * 0.075)
    housing_types = [name for name in community.get("housing_types", []) if name in _HOUSING_KEYS] or ["Apartments"]
    housing_counts = {key: uses["planned_homes"] // len(housing_types) for key in (_HOUSING_KEYS[name] for name in housing_types)}
    remainder = uses["planned_homes"] - sum(housing_counts.values())
    if remainder:
        first_key = _HOUSING_KEYS[housing_types[0]]
        housing_counts[first_key] += remainder
    quantities = {"road_km": roadway_km, "sidewalk_km": roadway_km * 2,
                  "cycleway_km": roadway_km * float(community.get("cycleway_share", 0.65)),
                  "drainage_km": roadway_km, "green_ha": area * float(community.get("green_share", 0.16)),
                  **{key: float(value) for key, value in housing_counts.items()},
                  "commercial_ha": float(uses["allocation"]["commercial_ha"]),
                  "transit_stop": float(community.get("transit_stops", max(1, round(population / 5000)))),
                  "school": float(community.get("schools", max(1, round(population / 8000)))),
                  "community_facility": float(community.get("community_facilities", 1)),
                  "land_ha": area}
    return {"land_use": uses,
            "quantities": quantities,
            "housing_types": housing_types,
            "commercial_area_ha": area * float(community.get("commercial_share", 0.06)),
            "public_facilities": community.get("public_facilities", ["School", "Community center"])}
