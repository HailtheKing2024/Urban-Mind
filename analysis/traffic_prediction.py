"""Screening-level prediction of traffic added by a proposed community."""

from __future__ import annotations

import math


def estimate_trip_generation(design: dict) -> dict:
    quantities = design.get("quantities", {}) or {}

    housing_units = sum(
        float(quantities.get(key, 0) or 0)
        for key in ("apartment_unit", "townhome_unit", "detached_unit", "accessory_unit")
    )
    commercial_ha = float(quantities.get("commercial_ha", 0) or 0)
    schools = float(quantities.get("school", 0) or 0)
    community_facilities = float(quantities.get("community_facility", 0) or 0)
    transit_stops = float(quantities.get("transit_stop", 0) or 0)
    road_km = float(quantities.get("road_km", 0) or 0)
    sidewalk_km = float(quantities.get("sidewalk_km", 0) or 0)
    cycleway_km = float(quantities.get("cycleway_km", 0) or 0)

    daily_housing_trips = housing_units * 7.0
    daily_commercial_trips = commercial_ha * 520.0
    daily_school_trips = schools * 280.0
    daily_facility_trips = community_facilities * 180.0
    daily_transit_support = transit_stops * 250.0
    daily_trips = (
        daily_housing_trips
        + daily_commercial_trips
        + daily_school_trips
        + daily_facility_trips
        + daily_transit_support
    )

    active_mobility_reduction = min(
        0.25,
        (sidewalk_km + cycleway_km) / max(housing_units / 100.0, 1.0) * 0.015,
    )
    transit_reduction = min(0.20, transit_stops * 0.012)
    mode_shift_reduction = active_mobility_reduction + transit_reduction

    peak_hour_trips = daily_trips * (0.10 - mode_shift_reduction * 0.10)
    peak_hour_trips = max(0.0, peak_hour_trips)
    vehicle_peak_hour_trips = peak_hour_trips * (1.0 - mode_shift_reduction)

    capacity_added = road_km * 1800.0
    capacity_share = min(0.35, capacity_added / max(vehicle_peak_hour_trips * 4.0, 1.0))

    return {
        "housing_units": housing_units,
        "commercial_ha": commercial_ha,
        "daily_trips": daily_trips,
        "peak_hour_trips": peak_hour_trips,
        "vehicle_peak_hour_trips": vehicle_peak_hour_trips,
        "mode_shift_reduction": mode_shift_reduction,
        "road_capacity_proxy_vph": capacity_added,
        "capacity_share": capacity_share,
    }


def predict_future_traffic(
    design: dict,
    baseline_peak_vph: float,
    baseline_route_seconds: float | None = None,
) -> dict:
    baseline_peak_vph = max(0.0, float(baseline_peak_vph))
    generation = estimate_trip_generation(design)
    new_vehicle_trips = generation["vehicle_peak_hour_trips"]

    if baseline_peak_vph > 0:
        net_added = max(0.0, new_vehicle_trips * (1.0 - generation["capacity_share"]))
        scenarios = {}
        for name, factor in (("low", 0.65), ("expected", 1.0), ("high", 1.45)):
            future_peak = baseline_peak_vph + net_added * factor
            demand_ratio = future_peak / baseline_peak_vph
            congestion_factor = 1.0 + max(0.0, demand_ratio - 1.0) * 0.85
            future_minutes = None
            if baseline_route_seconds is not None and baseline_route_seconds > 0:
                future_minutes = (
                    baseline_route_seconds * congestion_factor / 60.0
                )
            scenarios[name] = {
                "future_peak_vph": future_peak,
                "increase_vph": future_peak - baseline_peak_vph,
                "increase_percent": (demand_ratio - 1.0) * 100.0,
                "future_route_minutes": future_minutes,
            }
    else:
        net_added = new_vehicle_trips
        scenarios = {}
        for name, factor in (("low", 0.65), ("expected", 1.0), ("high", 1.45)):
            future_peak = net_added * factor
            scenarios[name] = {
                "future_peak_vph": future_peak,
                "increase_vph": future_peak,
                "increase_percent": None,
                "future_route_minutes": None,
            }

    return {
        "generation": generation,
        "baseline_peak_vph": baseline_peak_vph,
        "net_added_vehicle_trips_per_hour": net_added,
        "scenarios": scenarios,
    }


def summarize_traffic_csv(frame) -> dict:
    """Extract a baseline peak volume from a pandas-compatible traffic CSV."""
    if frame is None or getattr(frame, "empty", True):
        return {"available": False, "peak_vph": None, "aadt": None, "rows": 0}

    volume_names = ("volume", "traffic_volume", "vehicles", "vehicle_count", "flow", "count", "aadt")
    volume_column = next(
        (name for name in frame.columns if str(name).strip().lower() in volume_names),
        None,
    )
    if volume_column is None:
        numeric = frame.select_dtypes(include="number")
        if numeric.shape[1] == 0:
            raise ValueError("The CSV needs a numeric traffic column such as volume, count, flow, or AADT.")
        volume_column = numeric.columns[0]

    try:
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("pandas is required to read traffic CSV files") from exc

    numeric_series = pd.to_numeric(frame[volume_column], errors="coerce").dropna()
    numeric_volumes = [float(value) for value in numeric_series]
    if not numeric_volumes:
        raise ValueError("The traffic CSV has no usable numeric volume values.")

    peak = max(numeric_volumes)
    mean = sum(numeric_volumes) / len(numeric_volumes)
    is_aadt = str(volume_column).strip().lower() == "aadt"
    return {
        "available": True,
        "peak_vph": peak if not is_aadt else peak / 24.0,
        "aadt": peak if is_aadt else mean * 24.0,
        "rows": len(numeric_volumes),
        "volume_column": str(volume_column),
    }
