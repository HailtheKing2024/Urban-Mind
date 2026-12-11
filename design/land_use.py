"""Simple land-use allocation for early new-community studies."""


def plan_land_use(population: int, density_homes_per_ha: float, site_area_ha: float | None,
                  household_size: float = 2.4, green_share: float = 0.16,
                  commercial_share: float = 0.06, civic_share: float = 0.04,
                  street_share: float = 0.22) -> dict:
    population = max(0, int(population))
    density = max(1.0, float(density_homes_per_ha))
    household_size = max(1.0, float(household_size))
    target_homes = population / household_size
    shares = {"parks_and_green_ha": float(green_share), "commercial_ha": float(commercial_share),
              "civic_ha": float(civic_share), "streets_and_right_of_way_ha": float(street_share)}
    if any(not 0 <= value < 1 for value in shares.values()) or sum(shares.values()) >= 1:
        raise ValueError("Land-use shares must be nonnegative and leave room for residential development.")
    residential_share = 1 - sum(shares.values())
    target_residential_ha = target_homes / density
    target_gross_ha = target_residential_ha / residential_share
    site_ha = max(0.0, float(site_area_ha or 0))
    selected_ha = site_ha or target_gross_ha
    use_factor = min(1.0, selected_ha / target_gross_ha) if target_gross_ha else 1.0
    allocated = {"residential_ha": selected_ha * residential_share,
                 **{key: selected_ha * share for key, share in shares.items()}}
    supported_population = round(population * use_factor)
    planned_homes = round(supported_population / household_size)
    return {"target_population": population, "target_homes": round(target_homes), "planned_homes": planned_homes,
            "density_homes_per_ha": density, "target_gross_area_ha": target_gross_ha,
            "site_area_ha": selected_ha, "area_was_drawn": site_ha > 0,
            "estimated_supported_population": supported_population,
            "target_fits_site": use_factor >= 0.999, "allocation": allocated,
            "assumptions": {"household_size": household_size, "residential_share": residential_share,
                            "street_share": street_share, "green_share": green_share,
                            "commercial_share": commercial_share, "civic_share": civic_share}}
