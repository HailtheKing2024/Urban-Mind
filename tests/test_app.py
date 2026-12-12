from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from projects import storage
from projects.manager import create_project, update_project
from planning.improvement_planner import generate_improvement_designs
from design.map_editor import validate_boundary
import networkx as nx


class FakeConvexClient:
    def __init__(self):
        self.projects = {}
        self.users = {}

    def query(self, function_name, args):
        if function_name == "projects:list":
            return list(self.projects.values())
        if function_name == "projects:get":
            return self.projects.get(args["projectId"])
        if function_name == "users:getProfile":
            return self.users.get("current")
        raise AssertionError(f"Unexpected Convex query: {function_name}")

    def mutation(self, function_name, args):
        if function_name == "projects:save":
            self.projects[args["projectId"]] = args["project"]
            return args["project"]
        if function_name == "projects:remove":
            return self.projects.pop(args["projectId"], None) is not None
        if function_name == "users:setProfile":
            profile = dict(self.users.get("current") or {})
            if "displayName" in args:
                profile["displayName"] = args["displayName"]
            if "settings" in args:
                profile["settings"] = args["settings"]
            self.users["current"] = profile
            return profile
        raise AssertionError(f"Unexpected Convex mutation: {function_name}")


class AppWorkflowTests(unittest.TestCase):
    @staticmethod
    def _click_button(app, label: str):
        matches = [button for button in app.button if button.label == label]
        assert matches, f"Button {label!r} not found. Visible: {[b.label for b in app.button]}"
        return matches[0].click().run()

    def setUp(self):
        self.secrets_patcher = patch(
            "streamlit.runtime.secrets.Secrets._parse",
            return_value={
                "auth": {
                    "redirect_uri": "http://localhost:8501/oauth2callback",
                    "cookie_secret": "test-cookie-secret",
                    "google": {
                        "client_id": "test-google-client-id",
                        "client_secret": "test-google-client-secret",
                        "server_metadata_url": "https://accounts.example/.well-known/openid-configuration",
                    },
                    "email": {
                        "client_id": "test-auth0-client-id",
                        "client_secret": "test-auth0-client-secret",
                        "server_metadata_url": "https://example.auth0.com/.well-known/openid-configuration",
                    },
                    "emailsignup": {
                        "client_id": "test-auth0-client-id",
                        "client_secret": "test-auth0-client-secret",
                        "server_metadata_url": "https://example.auth0.com/.well-known/openid-configuration",
                        "client_kwargs": {"screen_hint": "signup"},
                    },
                },
                "NVIDIA_API_KEY": "test-nvidia-key",
            },
        )
        self.secrets_patcher.start()
        self.convex_patcher = patch(
            "projects.storage._convex_client",
            return_value=FakeConvexClient(),
        )
        self.convex_patcher.start()

    def tearDown(self):
        self.convex_patcher.stop()
        self.secrets_patcher.stop()

    @staticmethod
    def _app(path, *, logged_in=True):
        app = AppTest.from_file(path, default_timeout=45)
        app.user = {
            "is_logged_in": logged_in,
            "sub": "test-user",
            "name": "Test User",
            "email": "test@example.com",
            "tokens": {"id": "signed-id-token"},
        }
        return app

    def test_unauthenticated_users_cannot_access_projects(self):
        app = self._app(
            str(Path(__file__).resolve().parents[1] / "app.py"),
            logged_in=False,
        ).run()
        self.assertFalse(app.exception)
        self.assertTrue(any(button.label == "Sign in / create account" for button in app.button))
        next(button for button in app.button if button.label == "Sign in / create account").click().run()
        self.assertTrue(any(button.label == "Continue with Google" for button in app.button))
        self.assertTrue(any(button.label == "Continue with email" for button in app.button))
        app.segmented_control[0].set_value("Create account").run()
        self.assertTrue(any(button.label == "Create account with Google" for button in app.button))
        self.assertTrue(any(button.label == "Create account with email" for button in app.button))

    def test_public_landing_renders_without_auth_configuration(self):
        with patch(
            "streamlit.runtime.secrets.Secrets._parse",
            return_value={"NVIDIA_API_KEY": "test-nvidia-key"},
        ):
            app = self._app(
                str(Path(__file__).resolve().parents[1] / "app.py"),
                logged_in=False,
            ).run()
            self.assertFalse(app.exception)
            self.assertTrue(any("Turn local context" in item.value for item in app.html))
            next(button for button in app.button if button.label == "Sign in / create account").click().run()
            self.assertTrue(
                any("Account sign-in is not configured" in item.value for item in app.error)
            )
        self.assertFalse(any("Could not load projects" in item.value for item in app.error))

    def test_workspace_starts_without_network_or_provider_credentials(self):
        original = storage.PROJECTS_DIR
        try:
            with TemporaryDirectory() as temp:
                storage.PROJECTS_DIR = Path(temp)
                app = self._app(str(Path(__file__).resolve().parents[1] / "app.py")).run()
                self.assertFalse(app.exception)
                self.assertTrue(any("Turn local context" in item.value for item in app.html))
                self._click_button(app, "Start planning")
                self.assertTrue(any(button.label == "Create project" for button in app.button))
        finally:
            storage.PROJECTS_DIR = original

    def test_workspace_reports_convex_configuration_errors(self):
        with patch.dict(
            os.environ,
            {},
            clear=False,
        ), patch(
            "projects.storage._convex_client",
            side_effect=storage.StorageConfigurationError("Convex is not configured."),
        ):
            app = self._app(str(Path(__file__).resolve().parents[1] / "app.py")).run()
            self._click_button(app, "Start planning")
        self.assertFalse(app.exception)
        self.assertIn(
            "Could not load projects: Convex is not configured.",
            [item.value for item in app.error],
        )

    def test_create_project_form_saves_and_opens_workspace(self):
        original = storage.PROJECTS_DIR
        try:
            with TemporaryDirectory() as temp:
                storage.PROJECTS_DIR = Path(temp)
                app = self._app(str(Path(__file__).resolve().parents[1] / "app.py")).run()
                self._click_button(app, "Start planning")
                name_inputs = [ti for ti in app.text_input if ti.label == "Project name"]
                assert name_inputs, "Project name input not found"
                name_inputs[0].set_value("Berkeley complete streets")
                self._click_button(app, "Create project")
                self.assertFalse(app.exception)
                self.assertEqual(storage.list_projects()[0]["name"], "Berkeley complete streets")
                self.assertIn("City Explorer", [item.value for item in app.title])
        finally:
            storage.PROJECTS_DIR = original

    def test_all_project_pages_render_without_external_services(self):
        original = storage.PROJECTS_DIR
        try:
            with TemporaryDirectory() as temp:
                storage.PROJECTS_DIR = Path(temp)
                project = create_project(name="Render check", description="", location="Berkeley", project_type="City improvement",
                                         objectives=["walking", "cycling"], budget_usd=5_000_000, problems=["walking", "cycling"])
                network = {"intersection_count": 3, "directed_edge_count": 4, "physical_link_count_estimate": 2,
                           "road_km_estimate": 1.0, "sidewalk_tagged_km": .2, "cycleway_tagged_km": .1,
                           "trail_km_in_drive_extract": 0, "sidewalk_tag_coverage_pct": 20,
                           "cycleway_tag_coverage_pct": 10, "weak_component_count": 1, "road_class_km": {"residential": 1.0}}
                needs = [{"category": "walking", "priority": "Review", "evidence": "Low sidewalk tag coverage."}]
                analysis = {"network": network, "features": None, "features_loaded": False,
                            "access": {"building_count": 0, "transit_stop_count": 0, "school_count": 0,
                                       "health_facility_count": 0, "community_facility_count": 0, "park_count": 0},
                            "environment": {"mapped_green_area_ha": 0}, "transit": {}, "traffic": {}, "needs": needs}
                designs = generate_improvement_designs(network, needs, ["walking", "cycling"])
                project = update_project(project, analysis=analysis, designs=designs)
                graph = nx.MultiDiGraph(crs="EPSG:4326")
                graph.add_node(1, x=-122.272, y=37.871)
                graph.add_node(2, x=-122.271, y=37.871)
                graph.add_node(3, x=-122.271, y=37.872)
                graph.add_edge(1, 2, key=0, length=90, highway="residential")
                graph.add_edge(2, 3, key=0, length=110, highway="residential")
                app_path = str(Path(__file__).resolve().parents[1] / "app.py")
                for page in ["City Explorer", "Analysis", "Design Studio", "Cost Estimator", "Simulation Lab", "AI Planner", "Comparison", "Reports"]:
                    app = self._app(app_path)
                    app.session_state["urbanmind_landing_complete"] = True
                    app.session_state["urbanmind_project_id"] = project["id"]
                    app.session_state["urbanmind_page"] = page
                    app.session_state[f"urbanmind_graph_{project['id']}"] = graph
                    app.run()
                    self.assertFalse(app.exception, f"{page}: {[str(item.value) for item in app.exception]}")
                    self.assertIn(page, [item.value for item in app.title])
                    if page == "Design Studio":
                        next(button for button in app.button if button.label == "Generate three design alternatives").click().run()
                        self.assertFalse(app.exception)
                        self.assertEqual(len(storage.load_project(project["id"])["designs"]), 3)
                    if page == "Cost Estimator":
                        next(button for button in app.button if button.label == "Save cost assumptions").click().run()
                        self.assertFalse(app.exception)
                    if page == "Comparison":
                        next(button for button in app.button if button.label == "Optimize for project objectives and budget").click().run()
                        self.assertFalse(app.exception)
                    if page == "Simulation Lab":
                        app.toggle[0].set_value(True).run()
                        submit = next(button for button in app.button if button.label == "Calculate baseline trip")
                        submit.click().run()
                        self.assertFalse(app.exception, f"Trip stress test: {[str(item.value) for item in app.exception]}")
        finally:
            storage.PROJECTS_DIR = original

    def test_mapped_asset_action_updates_cached_analysis_without_network(self):
        original = storage.PROJECTS_DIR
        try:
            with TemporaryDirectory() as temp:
                storage.PROJECTS_DIR = Path(temp)
                project = create_project(name="Asset query", description="", location="Berkeley", project_type="City improvement",
                                         objectives=["walking"], budget_usd=1_000_000)
                network = {"intersection_count": 2, "directed_edge_count": 2, "physical_link_count_estimate": 1,
                           "road_km_estimate": .2, "sidewalk_tagged_km": 0, "cycleway_tagged_km": 0,
                           "trail_km_in_drive_extract": 0, "sidewalk_tag_coverage_pct": 0,
                           "cycleway_tag_coverage_pct": 0, "weak_component_count": 1, "road_class_km": {}}
                project = update_project(project, analysis={"network": network, "features": None, "features_loaded": False,
                                                            "access": {}, "environment": {}, "needs": []})
                graph = nx.MultiDiGraph(crs="EPSG:4326")
                graph.add_node(1, x=-122.0, y=37.0)
                graph.add_node(2, x=-121.999, y=37.0)
                graph.add_edge(1, 2, length=100, highway="residential")
                fake_features = {"counts": {"buildings": 0, "transit": 2, "schools": 1, "health": 0,
                                             "community": 1, "green": 1, "trails": 2, "cycleways": 1, "footways": 0},
                                 "green_area_m2": 10000, "items": [], "feature_count": 7,
                                 "trail_length_m": 1500, "building_footprints_included": False}
                app = self._app(str(Path(__file__).resolve().parents[1] / "app.py"))
                app.session_state["urbanmind_landing_complete"] = True
                app.session_state["urbanmind_project_id"] = project["id"]
                app.session_state["urbanmind_page"] = "Analysis"
                app.session_state[f"urbanmind_graph_{project['id']}"] = graph
                with patch("data.urban_features.load_supporting_features", return_value=fake_features):
                    app.run()
                    next(button for button in app.button if button.label == "Load mapped city assets · slower").click().run()
                self.assertFalse(app.exception)
                saved = storage.load_project(project["id"])["analysis"]
                self.assertTrue(saved["features_loaded"])
                self.assertEqual(saved["access"]["transit_stop_count"], 2)
                self.assertGreater(saved["environment"]["mapped_green_area_ha"], 0)
        finally:
            storage.PROJECTS_DIR = original

    def test_new_community_design_includes_site_capacity_and_housing_mix(self):
        original = storage.PROJECTS_DIR
        try:
            with TemporaryDirectory() as temp:
                storage.PROJECTS_DIR = Path(temp)
                boundary = validate_boundary({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-122, 37], [-121.999, 37], [-121.999, 37.001], [-122, 37.001], [-122, 37]]]}, "properties": {}})
                community = {"population": 1000, "density_homes_per_ha": 50, "household_size": 2.4,
                             "housing_types": ["Apartments", "Townhomes"], "commercial_share": .06,
                             "green_share": .16, "schools": 1, "community_facilities": 1,
                             "transit_stops": 1, "cycleway_share": .65}
                project = create_project(name="New place", description="", location="Berkeley", project_type="New community",
                                         objectives=["walking"], budget_usd=1_000_000_000, community=community)
                network = {"intersection_count": 0, "directed_edge_count": 0, "road_km_estimate": .2,
                           "sidewalk_tag_coverage_pct": 0, "cycleway_tag_coverage_pct": 0, "weak_component_count": 0}
                project = update_project(project, site_boundary=boundary,
                                         analysis={"network": network, "features": None, "features_loaded": False,
                                                   "access": {}, "environment": {}, "needs": []})
                app = self._app(str(Path(__file__).resolve().parents[1] / "app.py"))
                app.session_state["urbanmind_landing_complete"] = True
                app.session_state["urbanmind_project_id"] = project["id"]
                app.session_state["urbanmind_page"] = "Design Studio"
                app.run()
                next(button for button in app.button if button.label == "Generate three design alternatives").click().run()
                self.assertFalse(app.exception)
                saved = storage.load_project(project["id"])
                self.assertEqual(len(saved["designs"]), 3)
                first = saved["designs"][0]
                housing_keys = {"apartment_unit", "townhome_unit", "detached_unit", "accessory_unit"}
                self.assertGreater(sum(value for key, value in first["quantities"].items() if key in housing_keys), 0)
                self.assertGreater(first["quantities"]["commercial_ha"], 0)
                app.session_state["urbanmind_page"] = "Cost Estimator"
                app.run()
                self.assertFalse(app.exception)
        finally:
            storage.PROJECTS_DIR = original


if __name__ == "__main__":
    unittest.main()
