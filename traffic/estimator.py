"""Consistent entry point for supported traffic modes."""

from traffic.live import estimate as live_estimate
from traffic.typical import estimate as typical_estimate


def estimate(route: dict, mode: str = "typical") -> dict:
    if mode == "live":
        return live_estimate(route)
    return typical_estimate(route)

