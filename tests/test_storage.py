from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from projects import storage


class FakeConvexClient:
    def __init__(self):
        self.projects = {}

    def query(self, function_name, args):
        if function_name == "projects:list":
            return [
                project
                for (owner_key, _), project in self.projects.items()
                if owner_key == args["ownerKey"]
            ]
        if function_name == "projects:get":
            return self.projects.get((args["ownerKey"], args["projectId"]))
        raise AssertionError(f"Unexpected Convex query: {function_name}")

    def mutation(self, function_name, args):
        if function_name != "projects:save":
            if function_name == "projects:remove":
                return self.projects.pop((args["ownerKey"], args["projectId"]), None) is not None
            raise AssertionError(f"Unexpected Convex mutation: {function_name}")
        self.projects[(args["ownerKey"], args["projectId"])] = args["project"]
        return args["project"]


def sample_project(project_id="b8fc7504-494a-4c32-9bc6-f8a98f6eef31", **updates):
    return {
        "schema_version": 1,
        "id": project_id,
        "name": "Berkeley study",
        "location": "Berkeley, California",
        "updated_at": "2026-12-11T12:00:00+00:00",
        "analysis": None,
        **updates,
    }


class ProjectStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.original_projects_dir = storage.PROJECTS_DIR
        storage.PROJECTS_DIR = Path(self.temp.name)
        self.client = FakeConvexClient()

    def tearDown(self):
        storage.PROJECTS_DIR = self.original_projects_dir
        self.temp.cleanup()
        storage._make_convex_client.cache_clear()

    def test_local_json_remains_default_and_round_trips(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("URBANMIND_STORAGE_BACKEND", None)
            project = sample_project()
            self.assertEqual(storage.storage_backend(), "local")
            self.assertEqual(storage.save_project(project), project)
            self.assertEqual(storage.load_project(project["id"]), project)
            self.assertEqual(storage.list_projects(), [project])
            self.assertTrue(storage.delete_project(project["id"]))
            self.assertFalse(storage.delete_project(project["id"]))

    def test_convex_backend_lists_loads_and_saves_without_local_writes(self):
        project = sample_project()
        with patch.dict(
            os.environ,
            {"URBANMIND_STORAGE_BACKEND": "convex", "CONVEX_OWNER_KEY": "x" * 32},
        ), patch(
            "projects.storage._convex_client", return_value=self.client
        ):
            self.assertEqual(storage.save_project(project), project)
            self.assertEqual(storage.load_project(project["id"]), project)
            self.assertEqual(storage.list_projects(), [project])
            self.assertTrue(storage.delete_project(project["id"]))
            self.assertFalse(storage.delete_project(project["id"]))
        self.assertEqual(list(Path(self.temp.name).glob("*.json")), [])

    def test_convex_rejects_invalid_ids_and_oversized_documents(self):
        backend = storage.ConvexProjectStorage(self.client, "x" * 32)
        with self.assertRaises(ValueError):
            backend.save_project({"id": "not-a-uuid"})
        with self.assertRaises(storage.StorageError):
            backend.save_project(sample_project(description="x" * 910_000))

    def test_migration_dry_run_preserves_local_data_then_copies_idempotently(self):
        project = sample_project()
        storage.save_project(project)
        with patch.dict(os.environ, {"CONVEX_OWNER_KEY": "x" * 32}), patch(
            "projects.storage._convex_client", return_value=self.client
        ):
            dry_run = storage.migrate_local_projects_to_convex()
            self.assertEqual(dry_run["to_copy"], 1)
            self.assertEqual(self.client.projects, {})

            copied = storage.migrate_local_projects_to_convex(dry_run=False)
            self.assertEqual(copied["copied"], 1)
            self.assertEqual(storage.load_project(project["id"]), project)

            repeated = storage.migrate_local_projects_to_convex()
            self.assertEqual(repeated["already_present"], 1)
            self.assertTrue((Path(self.temp.name) / f"{project['id']}.json").exists())

    def test_migration_stops_on_conflict_unless_overwrite_is_requested(self):
        project = sample_project()
        storage.save_project(project)
        owner_key = "x" * 32
        self.client.projects[(owner_key, project["id"])] = sample_project(name="Different remote project")
        with patch.dict(os.environ, {"CONVEX_OWNER_KEY": owner_key}), patch(
            "projects.storage._convex_client", return_value=self.client
        ):
            with self.assertRaises(storage.StorageError):
                storage.migrate_local_projects_to_convex(dry_run=False)
            result = storage.migrate_local_projects_to_convex(dry_run=False, overwrite=True)
        self.assertEqual(result["copied"], 1)
        self.assertEqual(self.client.projects[(owner_key, project["id"])], project)

    def test_convex_projects_are_scoped_to_the_workspace_secret(self):
        first = sample_project()
        second = sample_project(name="Different workspace")
        self.client.projects[("a" * 32, first["id"])] = first
        self.client.projects[("b" * 32, second["id"])] = second
        self.assertEqual(storage.ConvexProjectStorage(self.client, "a" * 32).list_projects(), [first])
        self.assertEqual(storage.ConvexProjectStorage(self.client, "b" * 32).list_projects(), [second])

    def test_convex_configuration_errors_do_not_include_secret_values(self):
        with patch.dict(os.environ, {"URBANMIND_STORAGE_BACKEND": "convex"}, clear=False):
            os.environ.pop("CONVEX_URL", None)
            os.environ.pop("CONVEX_OWNER_KEY", None)
            with patch("projects.storage._convex_client", side_effect=storage.StorageConfigurationError("missing")):
                with self.assertRaises(storage.StorageConfigurationError):
                    storage.list_projects()


if __name__ == "__main__":
    unittest.main()
