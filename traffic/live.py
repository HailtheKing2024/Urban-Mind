"""Live traffic is intentionally unavailable until a provider is configured."""

from data.traffic_data import traffic_metadata


def estimate(route: dict | None = None) -> dict:
    result = traffic_metadata("live")
    if route:
        result.update({
            "available": True,
            "observed": True,
            "minutes": float(route["seconds"]) / 60,
            "distance_km": float(route["distance_m"]) / 1000,
        })
    return result

