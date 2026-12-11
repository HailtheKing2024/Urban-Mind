"""Self-contained project report generation."""

import json
from datetime import datetime, timezone

from costs.estimator import estimate_design_cost
from simulation.metrics import design_metrics


def project_report(project: dict) -> dict:
    designs = []
    for design in project.get("designs", []):
        cost = estimate_design_cost(design.get("quantities", {}), project.get("unit_cost_overrides"),
                                    float(project.get("location_cost_factor", 1.0)))
        designs.append({"id": design.get("id"), "name": design.get("name"),
                        "rationale": design.get("rationale"), "quantities": design.get("quantities", {}),
                        "cost": cost, "metrics": design_metrics(design),
                        "assumptions": design.get("assumptions", [])})
    return {"report_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "project": {key: project.get(key) for key in ("id", "name", "description", "location", "project_type", "objectives", "budget_usd", "area_width_m", "problems", "community", "site_boundary")},
            "analysis": project.get("analysis"), "designs": designs,
            "optimization": project.get("optimization"),
            "limitations": ["OpenStreetMap features may be incomplete or stale.",
                            "Traffic and transit effects are not measured or microsimulated.",
                            "All prices are editable illustrative planning assumptions, not bids or contractor quotes.",
                            "Validate quantities, land conditions, environmental constraints, and prices with local professionals."]}


def report_json(project: dict) -> str:
    return json.dumps(project_report(project), ensure_ascii=False, indent=2, allow_nan=False)


def report_markdown(project: dict) -> str:
    report = project_report(project)
    meta = report["project"]
    lines = [f"# {meta['name']}", "", f"**Project type:** {meta['project_type']}",
             f"**Location:** {meta['location']}", f"**Budget:** ${float(meta.get('budget_usd', 0)):,.0f} USD",
             f"**Generated:** {report['generated_at']}", "", meta.get("description", ""), "",
             "## Objectives", ""]
    lines.extend(f"- {item}" for item in (meta.get("objectives") or ["No objectives selected"]))
    analysis = report.get("analysis") or {}
    lines.extend(["", "## Mapped analysis", "", f"- Intersections: {analysis.get('network', {}).get('intersection_count', 'not analyzed')}",
                  f"- Directed road links: {analysis.get('network', {}).get('directed_edge_count', 'not analyzed')}",
                  f"- Estimated mapped road length: {analysis.get('network', {}).get('road_km_estimate', 0):.2f} km"])
    if analysis.get("needs"):
        lines.extend(["", "### Needs for review", ""])
        lines.extend(f"- **{item.get('category', 'Need')}** — {item.get('evidence', '')}" for item in analysis["needs"])
    lines.extend(["", "## Alternatives", ""])
    for design in report["designs"]:
        cost = design["cost"]
        scenarios = cost["scenarios"]
        lines.extend([f"### {design['name']}", "", design.get("rationale", ""), "",
                      f"**Cost range:** ${scenarios['low']['total_usd']:,.0f} low · ${scenarios['expected']['total_usd']:,.0f} expected · ${scenarios['high']['total_usd']:,.0f} high",
                      "", "| Quantity | Amount |", "|---|---:|"])
        for line in cost["lines"]:
            lines.append(f"| {line['item']} | {line['quantity']:.2f} {line['unit']} |")
        lines.append("")
    lines.extend(["## Interpretation limits", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    return "\n".join(lines) + "\n"
