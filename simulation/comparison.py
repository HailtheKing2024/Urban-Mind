"""Compare design alternatives by scope and transparent cost scenarios."""

from simulation.simulator import simulate_design


def compare_designs(designs: list[dict], budget_usd: float | None = None,
                    unit_overrides: dict | None = None, location_factor: float = 1.0) -> list[dict]:
    rows = []
    for design in designs:
        result = simulate_design(design, budget_usd, unit_overrides, location_factor)
        rows.append({"design_id": design.get("id"), "design": design.get("name"),
                     "expected_cost_usd": result["cost"]["expected_total_usd"],
                     "low_cost_usd": result["cost"]["scenarios"]["low"]["total_usd"],
                     "high_cost_usd": result["cost"]["scenarios"]["high"]["total_usd"],
                     "within_budget": result["within_budget"], **result["metrics"]})
    return rows
