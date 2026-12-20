import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import networkx as nx
import geopandas as gpd
from shapely.geometry import LineString, Point, Polygon

from agent.nvidia_nim import generate_design_proposals, rank_designs
from agent.optimizer import optimize_designs
from analysis.network_analysis import analyze_network, merge_google_visual_infrastructure
from data.google_infrastructure import _label_score
from costs.estimator import estimate_design_cost
from costs.unit_costs import default_unit_overrides
from design.map_editor import validate_boundary
from data.urban_features import summarize_feature_frame
from data.geographic_data import parse_coordinates, resolve_location
from planning.community_planner import generate_community_designs
from planning.improvement_planner import generate_improvement_designs
from projects import storage
from projects.manager import create_project, load_project, update_project
from reports.generator import report_json, report_markdown
from simulation.comparison import compare_designs
from simulation.simulator import simulate_design
from visualization.project_map import _road_kind, project_map


class FakeConvexClient:
    def __init__(self):
        self.projects = {}

    def query(self, function_name, args):
        if function_name == "projects:list":
            return list(self.projects.values())
        if function_name == "projects:get":
            return self.projects.get(args["projectId"])
        raise AssertionError(f"Unexpected Convex query: {function_name}")

    def mutation(self, function_name, args):
        if function_name == "projects:save":
            self.projects[args["projectId"]] = args["project"]
            return args["project"]
        raise AssertionError(f"Unexpected Convex mutation: {function_name}")


class PlanningSystemTests(unittest.TestCase):
    def test_google_visual_evidence_is_merged_without_replacing_osm_tags(self):
        network = {
            "sidewalk_tagged_km": 1.2,
            "cycleway_tagged_km": 0.4,
            "road_km_estimate": 10.0,
        }
        visual = {
            "available": True,
            "inspected_count": 8,
            "sidewalk_visual_coverage_pct": 75.0,
            "bicycle_visual_coverage_pct": 25.0,
        }
        merged = merge_google_visual_infrastructure(network, visual)
        self.assertEqual(merged["sidewalk_tagged_km"], 1.2)
        self.assertEqual(merged["google_sidewalk_visual_coverage_pct"], 75.0)
        self.assertEqual(merged["google_bicycle_visual_coverage_pct"], 25.0)

    def test_google_vision_labels_require_relevant_terms_and_confidence(self):
        labels = [
            {"name": "Pavement", "score": 0.82},
            {"name": "Bicycle lane", "score": 0.71},
            {"name": "Building", "score": 0.99},
        ]
        sidewalk, sidewalk_evidence = _label_score(labels, ("sidewalk", "pavement", "walkway"))
        bicycle, bicycle_evidence = _label_score(labels, ("bicycle", "bike lane", "cycle lane"))
        self.assertTrue(sidewalk)
        self.assertTrue(bicycle)
        self.assertEqual(len(sidewalk_evidence), 1)
        self.assertEqual(len(bicycle_evidence), 1)

    def test_decimal_coordinates_resolve_without_geocoding(self):
        self.assertEqual(parse_coordinates("37.8708, -122.2729"), (37.8708, -122.2729))
        self.assertEqual(parse_coordinates("37.8708 -122.2729"), (37.8708, -122.2729))
        latitude, longitude = parse_coordinates('38°38\'10.6"N 121°06\'57.2"W')
        self.assertAlmostEqual(latitude, 38.6362777778)
        self.assertAlmostEqual(longitude, -121.1158888889)
        self.assertIsNone(parse_coordinates("Berkeley, California, USA"))
        with patch("data.geographic_data.ox.geocode") as geocode:
            self.assertEqual(resolve_location("37.8708, -122.2729"), (37.8708, -122.2729))
            geocode.assert_not_called()
        with self.assertRaises(ValueError):
            parse_coordinates("91, -122")

    def test_project_lifecycle_is_persisted_and_validated(self):
        original = storage.PROJECTS_DIR
        try:
            with patch.dict(os.environ, {}, clear=False), patch(
                "projects.storage._convex_client",
                return_value=FakeConvexClient(),
            ):
                with TemporaryDirectory() as temp:
                    storage.PROJECTS_DIR = Path(temp)
                    project = create_project(name="Convex study", description="", location="Berkeley", project_type="City improvement",
                                             objectives=["walking"], budget_usd=1_000_000)
                    update_project(project, location_cost_factor=1.1, budget_usd=2_000_000)
                    loaded = load_project(project["id"])
                    self.assertEqual(loaded["budget_usd"], 2_000_000)
                    self.assertEqual(loaded["location_cost_factor"], 1.1)
                    with self.assertRaises(ValueError):
                        update_project(loaded, name=" ")
        finally:
            storage.PROJECTS_DIR = original

    def test_boundary_requires_valid_polygon_and_measures_area(self):
        feature = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[[-122, 37], [-121.999, 37], [-121.999, 37.001], [-122, 37.001], [-122, 37]]]}, "properties": {}}
        boundary = validate_boundary(feature)
        self.assertGreater(boundary["area_ha"], 0)
        self.assertLess(boundary["area_ha"], 2)
        with self.assertRaises(ValueError):
            validate_boundary({"type": "Point", "coordinates": [-122, 37]})

    def test_feature_summary_counts_facilities_and_keeps_path_geometry(self):
        frame = gpd.GeoDataFrame([
            {"highway": "footway", "name": None, "geometry": LineString([(-122, 37), (-121.999, 37)])},
            {"highway": "cycleway", "name": None, "geometry": LineString([(-122, 37.001), (-121.999, 37.001)])},
            {"highway": "bus_stop", "name": "Stop", "geometry": Point(-122, 37)},
            {"amenity": "school", "name": "School", "geometry": Point(-121.999, 37)},
            {"leisure": "park", "name": "Park", "geometry": Polygon([(-122, 37), (-121.999, 37), (-121.999, 37.001), (-122, 37.001)])},
            {"building": "apartments", "name": "Existing apartments", "geometry": Polygon([(-121.9988, 37.0002), (-121.9986, 37.0002), (-121.9986, 37.0004), (-121.9988, 37.0004)])},
        ], crs="EPSG:4326")
        summary = summarize_feature_frame(frame, include_buildings=True)
        self.assertEqual(summary["counts"]["transit"], 1)
        self.assertEqual(summary["counts"]["schools"], 1)
        self.assertEqual(summary["counts"]["trails"], 1)
        self.assertEqual(summary["counts"]["cycleways"], 1)
        self.assertEqual(len(summary["trail_lines"]), 2)
        self.assertGreater(summary["cycleway_length_m"], 0)
        self.assertGreater(summary["green_area_m2"], 0)
        self.assertEqual(summary["counts"]["buildings"], 1)
        self.assertEqual(len(summary["building_footprints"]), 1)
        self.assertEqual(len(summary["green_areas"]), 1)
        json.dumps(summary, allow_nan=False)

    def test_project_map_renders_real_and_proposed_layers(self):
        proposed_network = {
            "type": "FeatureCollection",
            "features": [{
                "type": "Feature",
                "properties": {},
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-122.0, 37.0], [-121.999, 37.001]],
                },
            }],
        }
        rendered = project_map(None, proposed_network=proposed_network).get_root().render()
        self.assertIn("Proposed road additions", rendered)
        self.assertIn("Proposed road centerlines", rendered)

    def test_project_map_renders_ai_spatial_layout(self):
        boundary = validate_boundary({
            "type": "Polygon",
            "coordinates": [[[-122.274, 37.869], [-122.270, 37.869],
                             [-122.270, 37.873], [-122.274, 37.873], [-122.274, 37.869]]],
        })
        design = {
            "id": "ai-layout-test",
            "name": "AI grid",
            "layout": {
                "grid_rotation_deg": 12,
                "block_spacing_m": 120,
                "street_width_m": 18,
                "main_street_interval": 3,
                "entrance_side": "south",
                "zones": {"residential": "center", "civic": "north", "commercial": "south", "green": "east"},
            },
            "requirements": {"housing_types": ["Apartments", "Townhomes"]},
        }
        rendered = project_map(None, boundary=boundary, conceptual_grid="AI grid",
                               conceptual_layout=design).get_root().render()
        self.assertIn("Proposed street centerlines", rendered)
        self.assertIn("Proposed development - planning layer", rendered)

    def test_cost_scenarios_and_editable_assumptions(self):
        cost = estimate_design_cost({"road_km": 1, "sidewalk_km": 1}, default_unit_overrides(), 1.0)
        self.assertLess(cost["scenarios"]["low"]["total_usd"], cost["expected_total_usd"])
        self.assertGreater(cost["scenarios"]["high"]["total_usd"], cost["expected_total_usd"])
        self.assertGreater(cost["breakdown"]["engineering"], 0)
        self.assertGreater(cost["breakdown"]["maintenance_annual"], 0)
        adjusted = estimate_design_cost({"road_km": 1}, {"road_km": 8_000_000})
        self.assertGreater(adjusted["expected_total_usd"], 4_000_000)

    def test_planners_generate_three_traceable_alternatives(self):
        community = generate_community_designs({"population": 12000, "density_homes_per_ha": 30}, 30)
        self.assertEqual(len(community), 3)
        self.assertTrue(all(item["quantities"]["land_ha"] == 30 for item in community))
        city = generate_improvement_designs({"road_km_estimate": 10, "sidewalk_tag_coverage_pct": 20,
                                             "cycleway_tag_coverage_pct": 5},
                                            [{"category": "walking"}], ["walking", "cycling"])
        self.assertEqual(len(city), 3)
        self.assertGreater(city[0]["quantities"]["sidewalk_km"], 0)
        self.assertGreater(city[0]["quantities"]["cycleway_km"], 0)

    def test_analysis_simulation_comparison_optimizer_and_report(self):
        graph = nx.MultiDiGraph()
        graph.add_node(1, x=-122.0, y=37.0)
        graph.add_node(2, x=-121.999, y=37.0)
        graph.add_edge(1, 2, length=100, highway="residential", sidewalk="both")
        network = analyze_network(graph)
        self.assertEqual(network["intersection_count"], 2)
        designs = generate_improvement_designs({**network, "transit_stop_count": 0}, [{"category": "walking"}], ["walking"])
        sim = simulate_design(designs[0], 100_000_000)
        self.assertTrue(sim["within_budget"])
        self.assertEqual(len(compare_designs(designs)), 3)
        result = optimize_designs(designs, ["walking"], 100_000_000)
        self.assertIn(result["recommended_design_id"], {item["id"] for item in designs})
        project = {"id": "abc", "name": "Sample", "description": "", "location": "Berkeley", "project_type": "City improvement",
                   "objectives": ["walking"], "budget_usd": 100_000_000, "designs": designs, "analysis": {"network": network},
                   "optimization": result}
        self.assertIn("illustrative", report_markdown(project).lower())
        self.assertEqual(json.loads(report_json(project))["project"]["name"], "Sample")

    def test_nim_ranking_is_validated_against_candidate_ids(self):
        design = {"id": "a", "name": "Test", "rationale": "A small package", "quantities": {"road_km": 1},
                  "cost": {"expected_total_usd": 100}}
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"choices": [{"message": {"content": '{"ranked_ids":["a"],"rationale":"Uses the supplied quantities."}'}}]}
        with patch("agent.nvidia_nim.api_key", return_value="test-key"), patch("agent.nvidia_nim.requests.post", return_value=response) as post:
            result = rank_designs(model="test/model", designs=[design], objectives=["walking"])
        self.assertEqual(result["ranked_ids"], ["a"])
        self.assertNotIn("location", str(post.call_args.kwargs["json"]).lower())
        response.json.return_value = {"choices": [{"message": {"content": '{"ranked_ids":["unknown"],"rationale":"x"}'}}]}
        with patch("agent.nvidia_nim.api_key", return_value="test-key"), patch("agent.nvidia_nim.requests.post", return_value=response):
            with self.assertRaises(RuntimeError):
                rank_designs(model="test/model", designs=[design], objectives=[])

    def test_nim_proposals_are_bounded_to_local_candidate_quantities(self):
        candidates = [
            {"id": "a", "name": "A", "quantities": {"road_km": 1, "sidewalk_km": 2}, "cost": {"expected_total_usd": 100}},
            {"id": "b", "name": "B", "quantities": {"road_km": 2, "sidewalk_km": 3}, "cost": {"expected_total_usd": 200}},
        ]
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"choices": [{"message": {"content": json.dumps({"designs": [
            {"source_id": "a", "name": "Safer links", "rationale": "Add more walk space.", "quantities": {"road_km": 1, "sidewalk_km": 3}},
            {"source_id": "b", "name": "Green streets", "rationale": "Add a smaller street package.", "quantities": {"road_km": 2, "sidewalk_km": 2}},
        ]})}}]}
        with patch("agent.nvidia_nim.api_key", return_value="test-key"), patch("agent.nvidia_nim.requests.post", return_value=response) as post:
            proposals = generate_design_proposals(model="test/model", candidates=candidates,
                                                  objectives=["walking"], project_type="City improvement", budget_usd=500000)
        self.assertEqual(len(proposals), 2)
        self.assertTrue(all(item["ai_generated"] for item in proposals))
        self.assertNotIn("Berkeley", str(post.call_args.kwargs["json"]))
        response.json.return_value = {"choices": [{"message": {"content": json.dumps({"designs": [
            {"source_id": "a", "name": "Invalid", "rationale": "x", "quantities": {"road_km": 99}},
            {"source_id": "b", "name": "Valid", "rationale": "y", "quantities": {"road_km": 1}},
        ]})}}]}
        with patch("agent.nvidia_nim.api_key", return_value="test-key"), patch("agent.nvidia_nim.requests.post", return_value=response):
            with self.assertRaises(RuntimeError):
                generate_design_proposals(model="test/model", candidates=candidates, objectives=[],
                                          project_type="City improvement", budget_usd=500000)

    def test_project_map_styles_real_road_hierarchy_and_interchanges(self):
        self.assertEqual(_road_kind("motorway"), "major")
        self.assertEqual(_road_kind(["residential"]), "local")

        graph = nx.MultiDiGraph(crs="EPSG:4326")
        graph.add_node(1, x=-122.272, y=37.871)
        graph.add_node(2, x=-122.271, y=37.871)
        graph.add_node(3, x=-122.271, y=37.872)
        graph.add_edge(1, 2, key=0, length=90, highway="motorway")
        graph.add_edge(2, 3, key=0, length=110, highway="primary")

        rendered = project_map(graph).get_root().render()
        self.assertIn("Highways and major roads", rendered)
        self.assertIn("Primary roads", rendered)
        self.assertIn("Existing highway interchanges", rendered)


if __name__ == "__main__":
    unittest.main()
