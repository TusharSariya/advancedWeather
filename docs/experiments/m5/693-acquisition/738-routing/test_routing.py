"""Offline tests with invented metrics and graph files."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import routing


def records():
    version = "synthetic"
    points = [
        {"location": [1, 2], "distance": 10},
        {"location": [3, 4], "distance": 20},
    ]
    table = {"code": "Ok", "data_version": version, "sources": points,
             "destinations": points, "distances": [[0, 25000], [26000, 0]],
             "durations": [[0, 2400], [3300, 0]]}
    routes = [
        {"code": "Ok", "data_version": version, "waypoints": [points[i], points[j]],
         "routes": [{"distance": table["distances"][i][j],
                     "duration": table["durations"][i][j]}]}
        for i, j in routing.PAIRS
    ]
    return deepcopy((table, *routes))


class RoutingTest(unittest.TestCase):
    def test_rejects_missing_and_corrupt_source(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / routing.NAME
            with self.assertRaisesRegex(ValueError, "Missing source"):
                routing.verify_source(source)
            source.write_bytes(b"wrong")
            with patch.object(routing, "SOURCE_BYTES", source.stat().st_size):
                with self.assertRaisesRegex(ValueError, "pinned edition"):
                    routing.verify_source(source)

    def test_rejects_missing_changed_and_unsupported_graph(self):
        with tempfile.TemporaryDirectory() as folder:
            graph = Path(folder)
            file = graph / "region.osrm.cells"
            file.write_bytes(b"original")
            manifest = {"engine": routing.IMAGE, "source_sha256": routing.SOURCE_SHA256,
                        "algorithm": "MLD", "car_sha256": routing.CAR_SHA256,
                        "files": routing.graph_files(graph)}
            manifest_path = graph / routing.MANIFEST
            with self.assertRaisesRegex(ValueError, "Missing graph manifest"):
                routing.verify_graph(graph)
            manifest_path.write_text(json.dumps(manifest))
            routing.verify_graph(graph)
            file.write_bytes(b"modified")
            with self.assertRaisesRegex(ValueError, "changed graph"):
                routing.verify_graph(graph)
            file.unlink()
            with self.assertRaisesRegex(ValueError, "Missing graph files"):
                routing.verify_graph(graph)
            manifest["algorithm"] = "CH"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "Unsupported graph provenance"):
                routing.verify_graph(graph)

    def test_directed_routes_and_table_legs(self):
        legs = routing.summarize(*records())["legs"]
        self.assertEqual([leg["origin"] for leg in legs], list(routing.SITES))
        self.assertEqual([leg["destination"] for leg in legs], list(reversed(routing.SITES)))
        self.assertEqual([leg["route_duration_s"] for leg in legs], [2400, 3300])
        self.assertEqual([leg["table_duration_s"] for leg in legs], [2400, 3300])

    def test_unreachable_or_mismatched_legs_stop_comparison(self):
        table, outbound, inbound = records()
        table["durations"][1][0] = None
        with self.assertRaisesRegex(ValueError, "unreachable"):
            routing.summarize(table, outbound, inbound)
        table, outbound, inbound = records()
        inbound["data_version"] = "changed"
        with self.assertRaisesRegex(ValueError, "different source versions"):
            routing.summarize(table, outbound, inbound)


if __name__ == "__main__":
    unittest.main()
