import unittest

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
