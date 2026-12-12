"""Project persistence for local JSON files or a private Convex deployment."""

from __future__ import annotations

import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

PROJECTS_DIR = Path(
    os.getenv(
        "URBANMIND_PROJECTS_DIR",
        Path(__file__).resolve().parents[1] / ".urbanmind" / "projects",
    )
)
_PROJECT_ID = re.compile(r"^[a-f0-9-]{36}$")
_CONVEX_SAFE_DOCUMENT_BYTES = 900_000
_LOCAL_CONVEX_OWNER_KEY = "urbanmind-local-workspace-key-v1"


class StorageError(RuntimeError):
    """A storage backend could not safely complete the requested operation."""


class StorageConfigurationError(StorageError):
    """Storage mode is enabled but its required configuration is missing."""


def _path(project_id: str) -> Path:
    if not _PROJECT_ID.fullmatch(project_id):
        raise ValueError("Invalid project identifier.")
    return PROJECTS_DIR / f"{project_id}.json"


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
    value = st.secrets.get(name)
    return str(value).strip() if value and str(value).strip() else None


def storage_backend() -> str:
    """Return the selected backend; local JSON remains the safe default."""
    backend = (_setting("URBANMIND_STORAGE_BACKEND") or "local").lower()
    if backend not in {"local", "convex"}:
        raise StorageConfigurationError(
            "URBANMIND_STORAGE_BACKEND must be either 'local' or 'convex'."
        )
    return backend


@lru_cache(maxsize=2)
def _make_convex_client(url: str):
    try:
        from convex import ConvexClient
    except ImportError as exc:
        raise StorageConfigurationError(
            "Convex storage requires the 'convex' Python package. Install the project requirements."
        ) from exc

    return ConvexClient(url)


def _convex_client():
    url = _setting("CONVEX_URL")
    if not url:
        raise StorageConfigurationError(
            "Convex storage is selected, but CONVEX_URL is missing. Add it to the environment or Streamlit secrets."
        )
    return _make_convex_client(url)


def _convex_owner_key() -> str:
    owner_key = _setting("CONVEX_OWNER_KEY")
    if owner_key:
        if len(owner_key) < 32:
            raise StorageConfigurationError(
                "CONVEX_OWNER_KEY must contain at least 32 characters."
            )
        return owner_key

    url = _setting("CONVEX_URL") or ""
    if urlparse(url).hostname in {"localhost", "127.0.0.1", "::1"}:
        return _LOCAL_CONVEX_OWNER_KEY
    raise StorageConfigurationError(
        "Remote Convex storage requires CONVEX_OWNER_KEY. Set a random secret of at least 32 characters, and keep the app private."
    )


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

    def __init__(self, client=None, owner_key: str | None = None):
        self._client = client if client is not None else _convex_client()
        self._owner_key = owner_key if owner_key is not None else _convex_owner_key()
        if not self._owner_key or len(self._owner_key) < 32:
            raise StorageConfigurationError(
                "Convex storage is selected, but CONVEX_OWNER_KEY is missing or too short. Set a random secret of at least 32 characters."
            )

    def list_projects(self) -> list[dict]:
        projects = self._client.query("projects:list", {"ownerKey": self._owner_key})
        return sorted(projects or [], key=lambda item: item.get("updated_at", ""), reverse=True)

    def load_project(self, project_id: str, *, missing_ok: bool = False) -> dict | None:
        if not _PROJECT_ID.fullmatch(project_id):
            raise ValueError("Invalid project identifier.")
        project = self._client.query(
            "projects:get",
            {"ownerKey": self._owner_key, "projectId": project_id},
        )
        if project is None and not missing_ok:
            raise KeyError("Project not found.")
        return project

    def save_project(self, project: dict) -> dict:
        prepared = _prepare_convex_project(project)
        self._client.mutation(
            "projects:save",
            {
                "ownerKey": self._owner_key,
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
                {"ownerKey": self._owner_key, "projectId": project_id},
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
    if storage_backend() == "convex":
        return ConvexProjectStorage().list_projects()
    return _list_local_projects()


def _load_local_project(project_id: str) -> dict:
    path = _path(project_id)
    try:
        project = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise KeyError("Project not found.") from exc
    if project.get("id") != project_id:
        raise ValueError("Project file does not match its identifier.")
    return project


def load_project(project_id: str) -> dict:
    if storage_backend() == "convex":
        project = ConvexProjectStorage().load_project(project_id)
        if project is None:
            raise KeyError("Project not found.")
        return project
    return _load_local_project(project_id)


def _save_local_project(project: dict) -> dict:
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


def save_project(project: dict) -> dict:
    if storage_backend() == "convex":
        return ConvexProjectStorage().save_project(project)
    return _save_local_project(project)


def delete_project(project_id: str) -> bool:
    """Delete one project from the active backend; return false when it is absent."""
    if storage_backend() == "convex":
        return ConvexProjectStorage().delete_project(project_id)
    path = _path(project_id)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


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
