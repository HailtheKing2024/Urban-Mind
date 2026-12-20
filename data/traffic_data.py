"""Traffic source labels shared by the UI and estimator."""

TYPICAL_SOURCE = "Modeled from OSM road class and posted speed limits"
LIVE_SOURCE = "Google Routes traffic-aware route time where an API key is configured"


def traffic_metadata(mode: str) -> dict:
    if mode == "live":
        return {
            "mode": "live",
            "source": LIVE_SOURCE,
            "retrieved_at": None,
            "observed": False,
            "available": False,
        }
    return {
        "mode": "typical",
        "source": TYPICAL_SOURCE,
        "retrieved_at": None,
        "observed": False,
        "available": True,
    }

