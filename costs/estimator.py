"""Estimate costs with a traceable quantity and unit-price breakdown."""

from math import isfinite

from costs.scenarios import SCENARIO_FACTORS
from costs.unit_costs import (CONTINGENCY_RATE, COST_ITEMS, DEFAULT_LOCATION_FACTOR,
                              ENGINEERING_RATE, PLANNING_RATE)


def estimate_design_cost(quantities: dict, unit_overrides: dict | None = None,
                         location_factor: float = DEFAULT_LOCATION_FACTOR) -> dict:
    """Return expected costs and scenario totals; all values are illustrative USD."""
    if not isfinite(float(location_factor)) or not 0.5 <= float(location_factor) <= 3.0:
        raise ValueError("Location adjustment must be between 0.5 and 3.0.")
    overrides = unit_overrides or {}
    lines, direct = [], 0.0
    scenario_direct = {key: 0.0 for key in SCENARIO_FACTORS}
    component_totals = {"materials": 0.0, "labor_installation": 0.0, "equipment": 0.0, "land": 0.0, "maintenance_annual": 0.0}
    for key, spec in COST_ITEMS.items():
        quantity = float(quantities.get(key, 0) or 0)
        if not isfinite(quantity):
            raise ValueError(f"Quantity for {spec['label']} must be a finite number.")
        quantity = max(0.0, quantity)
        if quantity == 0:
            continue
        rate = float(overrides.get(key, spec["rate"]))
        if not isfinite(rate) or rate < 0 or rate > 10_000_000_000:
            raise ValueError(f"Unit price for {spec['label']} must be a nonnegative USD value.")
        base = quantity * rate * float(location_factor)
        direct += base
        line = {"key": key, "item": spec["label"], "quantity": quantity, "unit": spec["unit"],
                "unit_cost_usd": rate, "expected_usd": base}
        lines.append(line)
        if key == "land_ha":
            component_totals["land"] += base
        else:
            component_totals["materials"] += base * spec["material"]
            component_totals["labor_installation"] += base * spec["labor"]
            component_totals["equipment"] += base * spec["equipment"]
            component_totals["maintenance_annual"] += base * spec["maintenance"]
        for scenario, factor in SCENARIO_FACTORS.items():
            unit_factor = spec[scenario] if scenario in spec else 1.0
            scenario_direct[scenario] += base * unit_factor

    scenarios = {}
    for key, gross in scenario_direct.items():
        engineering = gross * ENGINEERING_RATE
        planning = gross * PLANNING_RATE
        contingency = (gross + engineering + planning) * CONTINGENCY_RATE
        total = gross + engineering + planning + contingency
        scenarios[key] = {"direct_cost_usd": gross, "engineering_usd": engineering,
                          "planning_usd": planning, "contingency_usd": contingency, "total_usd": total}
    expected = scenarios["expected"]
    breakdown = {**component_totals, "engineering": expected["engineering_usd"],
                 "planning": expected["planning_usd"], "contingency": expected["contingency_usd"]}
    return {"currency": "USD", "illustrative": True, "location_factor": float(location_factor),
            "lines": lines, "breakdown": breakdown, "scenarios": scenarios,
            "expected_total_usd": expected["total_usd"],
            "assumptions": {"engineering_rate": ENGINEERING_RATE, "planning_rate": PLANNING_RATE,
                            "contingency_rate": CONTINGENCY_RATE,
                            "scenario_factors": SCENARIO_FACTORS.copy()}}
