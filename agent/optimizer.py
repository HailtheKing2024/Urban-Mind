"""Deterministic, explainable design scoring and budget-aware selection."""

from costs.estimator import estimate_design_cost
from simulation.metrics import design_metrics


def score_design(design: dict, objectives: list[str], budget_usd: float,
                 unit_overrides: dict | None = None, location_factor: float = 1.0) -> dict:
    cost = estimate_design_cost(design.get("quantities", {}), unit_overrides, location_factor)
    metrics = design_metrics(design)
    q = design.get("quantities", {})
    requested = set(objectives)
    components = {
        "walking": min(1.0, float(q.get("sidewalk_km", 0)) / 5),
        "cycling": min(1.0, float(q.get("cycleway_km", 0)) / 4),
        "transit": min(1.0, float(q.get("transit_stop", 0)) / 4),
        "environment": min(1.0, float(q.get("green_ha", 0)) / 2),
        "community": min(1.0, (float(q.get("school", 0)) + float(q.get("community_facility", 0))) / 2),
        "traffic": min(1.0, float(q.get("road_km", 0)) / 3),
        "connectivity": min(1.0, (float(q.get("sidewalk_km", 0)) + float(q.get("cycleway_km", 0))) / 8),
        "roads": min(1.0, float(q.get("road_km", 0)) / 3),
        "cost": max(0.0, 1 - cost["expected_total_usd"] / max(1.0, budget_usd)) if budget_usd > 0 else 0.0,
    }
    selected = [components[key] for key in requested if key in components]
    objective_score = sum(selected) / len(selected) if selected else sum(components.values()) / len(components)
    within = cost["expected_total_usd"] <= budget_usd if budget_usd > 0 else True
    score = objective_score * (1.0 if within else 0.45)
    return {"design_id": design.get("id"), "design": design.get("name"), "score": round(score, 3),
            "objective_score": round(objective_score, 3), "within_budget": within,
            "expected_cost_usd": cost["expected_total_usd"], "components": components,
            "metrics": metrics,
            "explanation": "Score combines normalized proposed quantities for selected objectives; it is a screening aid, not a forecast of traffic, safety, or health outcomes."}


def optimize_designs(designs: list[dict], objectives: list[str], budget_usd: float,
                    unit_overrides: dict | None = None, location_factor: float = 1.0) -> dict:
    if not designs:
        raise ValueError("Generate at least one design before optimization.")
    results = [score_design(item, objectives, budget_usd, unit_overrides, location_factor) for item in designs]
    results.sort(key=lambda item: (item["within_budget"], item["score"], -item["expected_cost_usd"]), reverse=True)
    winner = next((item for item in results if item["within_budget"]), results[0])
    return {"recommended_design_id": winner["design_id"], "rankings": results,
            "budget_feasible_option_found": any(item["within_budget"] for item in results),
            "method": "deterministic objective coverage and budget screen"}
