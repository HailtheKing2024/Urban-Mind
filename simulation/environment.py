"""Rough vehicle tailpipe emissions estimate."""

CAR_TAILPIPE_G_CO2_PER_KM = 192


def estimate_emissions(distance_m: float) -> float:
    return distance_m / 1000 * CAR_TAILPIPE_G_CO2_PER_KM

