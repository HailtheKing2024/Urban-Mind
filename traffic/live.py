"""Live traffic is intentionally unavailable until a provider is configured."""

from data.traffic_data import traffic_metadata


def estimate() -> dict:
    return traffic_metadata("live")

