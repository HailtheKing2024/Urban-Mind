"""Modeled typical-traffic estimates."""

from data.traffic_data import traffic_metadata


def estimate(route: dict) -> dict:
    return {
        **route,
        **traffic_metadata("typical"),
        "minutes": route["seconds"] / 60,
    }

