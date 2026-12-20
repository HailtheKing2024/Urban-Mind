import unittest
from unittest.mock import Mock, patch

from analysis.traffic_prediction import predict_future_traffic, summarize_traffic_csv
import pandas as pd

import networkx as nx

from network.modifications import close_route_segment
from network.routing import calculate_route


def diamond_graph():
    graph = nx.MultiDiGraph()
    graph.add_node(1, x=-122.0, y=37.0)
    graph.add_node(2, x=-121.998, y=37.0)
    graph.add_node(3, x=-121.999, y=37.001)
    graph.add_edge(1, 2, key=0, length=100, highway="residential", maxspeed="50 km/h")
    graph.add_edge(1, 3, key=0, length=120, highway="residential", maxspeed="50 km/h")
    graph.add_edge(3, 2, key=0, length=120, highway="residential", maxspeed="50 km/h")
    return graph


class RoutingTests(unittest.TestCase):
    def test_ai_traffic_impact_is_structured_and_validated(self):
        from agent.nvidia_nim import predict_traffic_impacts

        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "choices": [{"message": {"content": """{
                "affected_areas":[{"area":"North approach","impact":"high","added_peak_vehicles_per_hour":120,"reason":"New homes concentrate trips."}],
                "total_added_peak_vehicles_per_hour":120,
                "additional_designs_needed":["Add a traffic signal and protected crossings"],
                "confidence":"medium",
                "assumptions":["Screening trip rates only"],
                "summary":"The north approach may see the largest increase."
            }"""}}]
        }
        outlook = {
            "generation": {"vehicle_peak_hour_trips": 120},
            "scenarios": {"expected": {"future_peak_vph": 620}},
            "baseline_peak_vph": 500,
        }
        with patch("agent.nvidia_nim.api_key", return_value="test-key"), patch(
            "agent.nvidia_nim.requests.post", return_value=response
        ):
            review = predict_traffic_impacts(
                model="test/model",
                outlook=outlook,
                design={"name": "New community", "quantities": {"apartment_unit": 100}},
                corridor_snapshots=[{"direction": "north approach", "distance_m": 1000, "seconds": 180, "source": "Google"}],
            )
        self.assertEqual(review["affected_areas"][0]["area"], "North approach")
        self.assertEqual(review["affected_areas"][0]["impact"], "high")
        self.assertIn("traffic signal", review["additional_designs_needed"][0])

    def test_traffic_prediction_uses_proposed_land_uses(self):
        design = {
            "quantities": {
                "apartment_unit": 100,
                "townhome_unit": 50,
                "commercial_ha": 2,
                "school": 1,
                "road_km": 2,
                "sidewalk_km": 1,
                "cycleway_km": 1,
            }
        }
        result = predict_future_traffic(design, 500, baseline_route_seconds=600)
        self.assertGreater(result["net_added_vehicle_trips_per_hour"], 0)
        self.assertGreater(result["scenarios"]["expected"]["future_peak_vph"], 500)
        self.assertGreater(
            result["scenarios"]["expected"]["future_route_minutes"],
            10,
        )

    def test_traffic_csv_peak_is_read_from_volume_column(self):
        frame = pd.DataFrame({
            "hour": [7, 8, 9],
            "vehicle_count": [120, 480, 310],
        })
        result = summarize_traffic_csv(frame)
        self.assertTrue(result["available"])
        self.assertEqual(result["peak_vph"], 480)
        self.assertEqual(result["volume_column"], "vehicle_count")

    def test_shortest_time_route_contains_directed_edge_reference(self):
        route = calculate_route(diamond_graph(), (37.0, -122.0), (37.0, -121.998))
        self.assertEqual(route["nodes"], [1, 2])
        self.assertEqual(route["edge_refs"], [(1, 2, 0)])
        self.assertEqual(route["distance_m"], 100)
        self.assertAlmostEqual(route["seconds"], 7.2)

    def test_closure_recalculates_without_mutating_source_graph(self):
        graph = diamond_graph()
        baseline = calculate_route(graph, (37.0, -122.0), (37.0, -121.998))
        _, alternate, change = close_route_segment(graph, baseline, 0)
        self.assertEqual(alternate["nodes"], [1, 3, 2])
        self.assertEqual(alternate["distance_m"], 240)
        self.assertEqual(change["closed_edge"], (1, 2, 0))
        self.assertTrue(graph.has_edge(1, 2, 0))

    def test_closing_only_connection_reports_no_path(self):
        graph = nx.MultiDiGraph()
        graph.add_node(1, x=0, y=0)
        graph.add_node(2, x=0.01, y=0)
        graph.add_edge(1, 2, key=0, length=100, highway="residential", maxspeed="30 km/h")
        baseline = calculate_route(graph, (0, 0), (0, 0.01))
        with self.assertRaises(nx.NetworkXNoPath):
            close_route_segment(graph, baseline, 0)


if __name__ == "__main__":
    unittest.main()
