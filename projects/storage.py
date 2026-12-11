"""Atomic JSON storage for local UrbanMind projects."""

import json
import os
import re
import tempfile
from pathlib import Path

PROJECTS_DIR = Path(os.getenv("URBANMIND_PROJECTS_DIR", Path(__file__).resolve().parents[1] / ".urbanmind" / "projects"))
_PROJECT_ID = re.compile(r"^[a-f0-9-]{36}$")


def _path(project_id: str) -> Path:
    if not _PROJECT_ID.fullmatch(project_id):
        raise ValueError("Invalid project identifier.")
    return PROJECTS_DIR / f"{project_id}.json"


def list_projects() -> list[dict]:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    projects = []
    for path in PROJECTS_DIR.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("id") == path.stem and _PROJECT_ID.fullmatch(path.stem):
                projects.append(data)
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(projects, key=lambda item: item.get("updated_at", ""), reverse=True)


def load_project(project_id: str) -> dict:
    path = _path(project_id)
    try:
        project = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise KeyError("Project not found.") from exc
    if project.get("id") != project_id:
        raise ValueError("Project file does not match its identifier.")
    return project


def save_project(project: dict) -> dict:
    project_id = str(project.get("id", ""))
    path = _path(project_id)
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(project, ensure_ascii=False, indent=2, allow_nan=False)
    handle, temp_name = tempfile.mkstemp(prefix=f".{project_id}.", suffix=".tmp", dir=PROJECTS_DIR)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return project
