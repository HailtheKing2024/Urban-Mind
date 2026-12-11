"""Local, deterministic planning guidance; no external service is required."""


def suggest(route: dict, scenario: dict | None = None) -> str:
    if route["distance_m"] <= 0:
        return "Choose two distinct points connected by the imported street network."
    if scenario is None:
        return "Select a route segment to close, then compare the recalculated trip with this baseline."
    delta = scenario["seconds"] - route["seconds"]
    if delta > 1:
        return (
            f"This closure adds about {delta / 60:.1f} modeled minutes. Review the alternate corridor’s "
            "capacity, access needs, and safety before considering the change."
        )
    if delta < -1:
        return (
            f"The alternate route is about {abs(delta) / 60:.1f} modeled minutes faster, but a closure "
            "can shift traffic onto nearby streets. Check local counts, emergency access, and walking/biking impacts."
        )
    return "The reroute has a similar modeled trip time. Check local traffic counts and neighborhood access before drawing conclusions."
