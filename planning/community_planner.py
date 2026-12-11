"""Generate planning-level new-community alternatives from explicit inputs."""

from copy import deepcopy

from planning.requirements import community_requirements


def generate_community_designs(community: dict, site_area_ha: float | None = None) -> list[dict]:
    base = community_requirements(community, site_area_ha)
    variants = [
        ("Compact transit-oriented", 0.9, 1.15, 1.25, "Concentrates homes and daily services around frequent transit assumptions."),
        ("Balanced neighborhood", 1.0, 1.0, 1.0, "Balances housing, parks, local streets, walking, cycling, and civic uses."),
        ("Green low-impact", 1.1, 0.92, 0.8, "Adds more green space and walking/cycling infrastructure with less road extent."),
    ]
    designs = []
    for idx, (name, road_factor, active_factor, transit_factor, rationale) in enumerate(variants, 1):
        quantities = deepcopy(base["quantities"])
        quantities["road_km"] *= road_factor
        quantities["sidewalk_km"] *= active_factor
        quantities["cycleway_km"] *= active_factor
        quantities["green_ha"] *= 1.0 + (0.18 if idx == 3 else 0)
        quantities["transit_stop"] *= transit_factor
        designs.append({"id": f"community-{idx}", "name": name, "kind": "new_community",
                        "rationale": rationale, "quantities": quantities,
                        "land_use": base["land_use"], "requirements": base,
                        "assumptions": ["Road lengths are derived from gross site area, not surveyed alignments.",
                                        "Housing yield uses the entered household size and residential density.",
                                        "Costs include editable illustrative allowances for housing and commercial buildings as well as public infrastructure."]})
    return designs
