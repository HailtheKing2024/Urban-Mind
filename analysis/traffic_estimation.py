"""Traffic indicators available from modeled road-network data."""


def summarize_traffic(route: dict | None = None) -> dict:
    if not route:
        return {
            "mode": "typical modeled",
            "available": False,
            "note": "Set trip endpoints to estimate route time. No measured traffic feed is connected.",
        }
    return {
        "mode": "typical modeled",
        "available": True,
        "distance_km": float(route["distance_m"]) / 1000,
        "travel_minutes": float(route["seconds"]) / 60,
        "source": "OSM posted speeds where available; otherwise road-class defaults.",
        "observed": False,
    }
