"""Project validation and lifecycle operations."""

from datetime import datetime, timezone
from math import isfinite
from uuid import uuid4

from projects.storage import list_projects, load_project, save_project

PROJECT_TYPES = {"City improvement", "New community"}
OBJECTIVES = {
    "Traffic and connectivity": "traffic",
    "Walking access": "walking",
    "Cycling access": "cycling",
    "Public transport": "transit",
    "Green space": "environment",
    "Community facilities": "community",
    "Cost control": "cost",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_project(
    *, name: str, description: str, location: str, project_type: str,
    objectives: list[str], budget_usd: float, area_width_m: int = 800,
    community: dict | None = None, problems: list[str] | None = None,
) -> dict:
    name, location = name.strip(), location.strip()
    if not name or len(name) > 100:
        raise ValueError("Enter a project name of 1–100 characters.")
    if not location:
        raise ValueError("Enter a city or geographic location.")
    if project_type not in PROJECT_TYPES:
        raise ValueError("Choose City improvement or New community.")
    if not isfinite(float(budget_usd)) or budget_usd < 0:
        raise ValueError("Budget must be a finite, nonnegative USD amount.")
    if int(area_width_m) not in {800, 1500, 2500}:
        raise ValueError("Choose a supported 800 m, 1.5 km, or 2.5 km study area.")
    now = _now()
    project = {
        "schema_version": 1,
        "id": str(uuid4()),
        "name": name,
        "description": description.strip(),
        "location": location,
        "project_type": project_type,
        "objectives": list(dict.fromkeys(objectives)),
        "budget_usd": float(budget_usd),
        "area_width_m": int(area_width_m),
        "problems": list(problems or []),
        "community": community or {},
        "site_boundary": None,
        "proposed_network": None,
        "analysis": None,
        "designs": [],
        "unit_cost_overrides": {},
        "location_cost_factor": 1.0,
        "created_at": now,
        "updated_at": now,
    }
    save_project(project)
    return project


def update_project(project: dict, **fields) -> dict:
    allowed = {
        "name", "description", "location", "project_type", "objectives", "budget_usd",
        "area_width_m", "problems", "community", "site_boundary", "analysis", "designs",
        "unit_cost_overrides", "location_cost_factor", "optimization", "proposed_network",
    }
    changes = {key: value for key, value in fields.items() if key in allowed}
    if "name" in changes:
        changes["name"] = str(changes["name"]).strip()
        if not changes["name"] or len(changes["name"]) > 100:
            raise ValueError("Enter a project name of 1–100 characters.")
    if "location" in changes:
        changes["location"] = str(changes["location"]).strip()
        if not changes["location"]:
            raise ValueError("Enter a city or geographic location.")
    if "budget_usd" in changes and (not isfinite(float(changes["budget_usd"])) or float(changes["budget_usd"]) < 0):
        raise ValueError("Budget must be a finite, nonnegative USD amount.")
    if "location_cost_factor" in changes and (not isfinite(float(changes["location_cost_factor"])) or not 0.5 <= float(changes["location_cost_factor"]) <= 3.0):
        raise ValueError("Location price factor must be between 0.5 and 3.0.")
    if "area_width_m" in changes and int(changes["area_width_m"]) not in {800, 1500, 2500}:
        raise ValueError("Choose a supported 800 m, 1.5 km, or 2.5 km study area.")
    project.update(changes)
    project["updated_at"] = _now()
    return save_project(project)


__all__ = ["create_project", "list_projects", "load_project", "save_project", "update_project", "OBJECTIVES", "PROJECT_TYPES"]
