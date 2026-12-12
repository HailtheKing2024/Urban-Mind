"""Project persistence for local JSON files or a private Convex deployment."""

from __future__ import annotations

import json
import os
import re
from contextvars import ContextVar
from pathlib import Path

PROJECTS_DIR = Path(
    os.getenv(
        "URBANMIND_PROJECTS_DIR",
        Path(__file__).resolve().parents[1] / ".urbanmind" / "projects",
    )
)
_PROJECT_ID = re.compile(r"^[a-f0-9-]{36}$")
_CONVEX_SAFE_DOCUMENT_BYTES = 900_000
_AUTH_TOKEN: ContextVar[str | None] = ContextVar(
    "urbanmind_convex_auth_token",
    default=None,
)


class StorageError(RuntimeError):
    """A storage backend could not safely complete the requested operation."""


class StorageConfigurationError(StorageError):
    """Storage mode is enabled but its required configuration is missing."""


def _setting(name: str) -> str | None:
    value = os.getenv(name)
    if value and value.strip():
        return value.strip()

    # Streamlit secrets are the normal local configuration source. Environment
    # variables remain available for CI and future hosted deployments.
    try:
        import streamlit as st
    except ImportError:
        return None
    try:
        value = st.secrets.get(name)
    except FileNotFoundError:
        return None
    return str(value).strip() if value and str(value).strip() else None


def storage_backend() -> str:
    """Return the only supported project storage backend."""
    return "convex"


def set_session_auth_token(token: str) -> None:
    """Set the verified identity token for the current Streamlit session."""
    if not token:
        raise StorageConfigurationError("A signed identity token is required.")
    _AUTH_TOKEN.set(token)


def _make_convex_client(url: str, auth_token: str):
    try:
        from convex import ConvexClient
    except ImportError as exc:
        raise StorageConfigurationError(
            "Convex storage requires the 'convex' Python package. Install the project requirements."
        ) from exc

    client = ConvexClient(url)
    client.set_auth(auth_token)
    return client


def _convex_client():
    url = _setting("CONVEX_URL")
    if not url:
        raise StorageConfigurationError(
            "Convex storage is selected, but CONVEX_URL is missing. Add it to the environment or Streamlit secrets."
        )
    auth_token = _AUTH_TOKEN.get()
    if not auth_token:
        raise StorageConfigurationError(
            "A signed identity token is required before Convex project storage can be used."
        )
    return _make_convex_client(url, auth_token)


def _prepare_convex_project(project: dict) -> dict:
    if not isinstance(project, dict):
        raise ValueError("A project must be a JSON object.")
    project_id = str(project.get("id", ""))
    if not _PROJECT_ID.fullmatch(project_id):
        raise ValueError("Invalid project identifier.")
    encoded = json.dumps(project, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > _CONVEX_SAFE_DOCUMENT_BYTES:
        raise StorageError(
            "This project is too large for one Convex document. Keep raw map/network data in the local cache and save summary results."
        )
    return json.loads(encoded)


class ConvexProjectStorage:
    """Small adapter over the private Convex functions in ``convex/projects.ts``."""

    def __init__(self, client=None):
        self._client = client if client is not None else _convex_client()

    def list_projects(self) -> list[dict]:
        projects = self._client.query("projects:list", {})
        return sorted(projects or [], key=lambda item: item.get("updated_at", ""), reverse=True)

    def load_project(self, project_id: str, *, missing_ok: bool = False) -> dict | None:
        if not _PROJECT_ID.fullmatch(project_id):
            raise ValueError("Invalid project identifier.")
        project = self._client.query(
            "projects:get",
            {"projectId": project_id},
        )
        if project is None and not missing_ok:
            raise KeyError("Project not found.")
        return project

    def save_project(self, project: dict) -> dict:
        prepared = _prepare_convex_project(project)
        self._client.mutation(
            "projects:save",
            {
                "projectId": prepared["id"],
                "project": prepared,
            },
        )
        return project

    def delete_project(self, project_id: str) -> bool:
        if not _PROJECT_ID.fullmatch(project_id):
            raise ValueError("Invalid project identifier.")
        return bool(
            self._client.mutation(
                "projects:remove",
                {"projectId": project_id},
            )
        )


def _list_local_projects() -> list[dict]:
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


def list_local_projects() -> list[dict]:
    """List local JSON projects, independent of the configured active backend."""
    return _list_local_projects()


def list_projects() -> list[dict]:
    return ConvexProjectStorage().list_projects()


def load_project(project_id: str) -> dict:
    project = ConvexProjectStorage().load_project(project_id)
    if project is None:
        raise KeyError("Project not found.")
    return project


def save_project(project: dict) -> dict:
    return ConvexProjectStorage().save_project(project)


def delete_project(project_id: str) -> bool:
    """Delete one project; return false when it is absent."""
    return ConvexProjectStorage().delete_project(project_id)


def get_user_profile() -> dict | None:
    """Return the signed-in user's profile, or None before it is created."""
    client = _convex_client()
    profile = client.query("users:getProfile", {})
    if profile is None:
        return None
    return {
        "display_name": profile.get("displayName") or None,
        "settings": profile.get("settings") or {},
    }


def save_user_profile(*, display_name: str | None = None, settings: dict | None = None) -> dict:
    """Create or update the signed-in user's profile. None leaves a field unchanged."""
    if display_name is not None:
        display_name = str(display_name).strip()
        if len(display_name) > 40:
            raise ValueError("Display name must be 40 characters or fewer.")
    client = _convex_client()
    args: dict = {}
    if display_name is not None:
        args["displayName"] = display_name
    if settings is not None:
        args["settings"] = settings
    profile = client.mutation("users:setProfile", args)
    return {
        "display_name": profile.get("displayName") or None,
        "settings": profile.get("settings") or {},
    }


def migrate_local_projects_to_convex(*, dry_run: bool = True, overwrite: bool = False) -> dict[str, int]:
    """Copy local projects to Convex, preserving local files and detecting conflicts."""
    local_projects = _list_local_projects()
    backend = ConvexProjectStorage()
    to_write = []
    conflicts = []
    already_present = 0

    for project in local_projects:
        current = backend.load_project(project["id"], missing_ok=True)
        if current is None:
            to_write.append(project)
        elif current == _prepare_convex_project(project):
            already_present += 1
        elif overwrite:
            to_write.append(project)
        else:
            conflicts.append(project["id"])

    if conflicts:
        raise StorageError(
            "Migration stopped because Convex already has different data for "
            f"{len(conflicts)} project(s). Review them or rerun with --overwrite."
        )

    if not dry_run:
        for project in to_write:
            backend.save_project(project)

    return {
        "local": len(local_projects),
        "already_present": already_present,
        "to_copy": len(to_write),
        "copied": 0 if dry_run else len(to_write),
    }
