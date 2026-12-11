"""Road-network attribute helpers."""

DEFAULT_SPEED_KPH = {
    "motorway": 95,
    "motorway_link": 55,
    "trunk": 75,
    "trunk_link": 45,
    "primary": 50,
    "primary_link": 35,
    "secondary": 40,
    "secondary_link": 30,
    "tertiary": 32,
    "tertiary_link": 25,
    "residential": 25,
    "living_street": 10,
    "unclassified": 25,
    "service": 15,
}


def road_class(value) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else "unclassified"
    return str(value or "unclassified")


def speed_kph(edge: dict) -> float:
    posted = edge.get("speed_kph")
    if posted is not None:
        return float(posted)
    raw = edge.get("maxspeed")
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw:
        try:
            import re
            match = re.search(r"\d+(?:\.\d+)?", str(raw))
            if match:
                speed = float(match.group())
                return speed * 1.60934 if "mph" in str(raw).lower() else speed
        except (TypeError, ValueError):
            pass
    return float(DEFAULT_SPEED_KPH.get(road_class(edge.get("highway")), 25))

