"""Run transparent first-pass project scenario calculations."""

from costs.estimator import estimate_design_cost
from simulation.metrics import design_metrics


def simulate_design(design: dict, budget_usd: float | None = None, unit_overrides: dict | None = None,
                    location_factor: float = 1.0) -> dict:
    cost = estimate_design_cost(design.get("quantities", {}), unit_overrides, location_factor)
    metrics = design_metrics(design)
    return {"design_id": design.get("id"), "design_name": design.get("name", "Alternative"),
            "cost": cost, "metrics": metrics,
            "within_budget": budget_usd is None or cost["expected_total_usd"] <= float(budget_usd),
            "method": "quantity and cost scenario calculation; no traffic microsimulation"}
