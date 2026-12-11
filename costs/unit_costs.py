"""Illustrative 2026 USD unit-cost assumptions, not contractor quotations."""

COST_ITEMS = {
    "road_km": {"label": "Local street construction", "unit": "km", "rate": 4_000_000, "low": 0.72, "high": 1.48, "material": 0.52, "labor": 0.34, "equipment": 0.14, "maintenance": 0.018},
    "sidewalk_km": {"label": "Two-sided sidewalk", "unit": "km", "rate": 1_200_000, "low": 0.72, "high": 1.48, "material": 0.50, "labor": 0.38, "equipment": 0.12, "maintenance": 0.025},
    "cycleway_km": {"label": "Protected or separated cycleway", "unit": "km", "rate": 650_000, "low": 0.65, "high": 1.60, "material": 0.48, "labor": 0.38, "equipment": 0.14, "maintenance": 0.03},
    "drainage_km": {"label": "Stormwater and drainage", "unit": "km", "rate": 500_000, "low": 0.65, "high": 1.65, "material": 0.56, "labor": 0.30, "equipment": 0.14, "maintenance": 0.02},
    "green_ha": {"label": "Park and green-space development", "unit": "ha", "rate": 700_000, "low": 0.65, "high": 1.55, "material": 0.42, "labor": 0.44, "equipment": 0.14, "maintenance": 0.045},
    "transit_stop": {"label": "Transit stop and passenger facilities", "unit": "each", "rate": 180_000, "low": 0.70, "high": 1.50, "material": 0.48, "labor": 0.38, "equipment": 0.14, "maintenance": 0.035},
    "school": {"label": "Public school site and building allowance", "unit": "each", "rate": 28_000_000, "low": 0.72, "high": 1.55, "material": 0.58, "labor": 0.32, "equipment": 0.10, "maintenance": 0.02},
    "community_facility": {"label": "Community facility allowance", "unit": "each", "rate": 12_000_000, "low": 0.70, "high": 1.60, "material": 0.54, "labor": 0.35, "equipment": 0.11, "maintenance": 0.025},
    "apartment_unit": {"label": "Apartment construction", "unit": "home", "rate": 300_000, "low": 0.65, "high": 1.55, "material": 0.55, "labor": 0.35, "equipment": 0.10, "maintenance": 0.015},
    "townhome_unit": {"label": "Townhome construction", "unit": "home", "rate": 400_000, "low": 0.65, "high": 1.55, "material": 0.55, "labor": 0.35, "equipment": 0.10, "maintenance": 0.015},
    "detached_unit": {"label": "Detached home construction", "unit": "home", "rate": 550_000, "low": 0.65, "high": 1.55, "material": 0.55, "labor": 0.35, "equipment": 0.10, "maintenance": 0.015},
    "accessory_unit": {"label": "Accessory dwelling construction", "unit": "home", "rate": 180_000, "low": 0.65, "high": 1.55, "material": 0.55, "labor": 0.35, "equipment": 0.10, "maintenance": 0.015},
    "commercial_ha": {"label": "Commercial building construction", "unit": "ha", "rate": 25_000_000, "low": 0.65, "high": 1.60, "material": 0.55, "labor": 0.34, "equipment": 0.11, "maintenance": 0.025},
    "land_ha": {"label": "Land acquisition allowance", "unit": "ha", "rate": 1_500_000, "low": 0.45, "high": 2.20, "material": 0.0, "labor": 0.0, "equipment": 0.0, "maintenance": 0.0},
}

DEFAULT_LOCATION_FACTOR = 1.0
ENGINEERING_RATE = 0.12
PLANNING_RATE = 0.04
CONTINGENCY_RATE = 0.20


def default_unit_overrides() -> dict[str, float]:
    return {key: float(item["rate"]) for key, item in COST_ITEMS.items()}
