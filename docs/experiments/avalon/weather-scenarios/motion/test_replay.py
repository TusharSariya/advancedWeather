import json
from pathlib import Path
import unittest

from replay import replay


class MotionReplayTest(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(Path(__file__).with_name("fixture.json").read_text())
        self.first, self.second = self.fixture["scans"]

    def test_fixed_cells_and_time(self):
        result = replay(self.fixture, [self.first, self.second])
        self.assertIsNone(result["gap"])
        self.assertEqual(result["displacement_cells"], {
            "dx": 1, "dy": 0, "interval_seconds": 600, "support_cells": 16,
        })
        self.assertEqual(result["valid_at"], "2026-12-22T22:20:00Z")
        self.assertEqual(result["cells"], [[2, 3], [3, 3], [4, 3]])
        for name, expected in {
            "motion": [False, False, True],
            "persistence": [False, True, False],
            "unchanged": [True, False, False],
        }.items():
            self.assertEqual([cell["upper_cloud"] for cell in result["branches"][name]], expected)
        destination = result["branches"]["motion"][2]
        self.assertEqual(destination["lower_update_gap"], "upper_cloud_occlusion")
        self.assertIsNone(destination["lower_observation"])
        for branch in result["branches"].values():
            self.assertEqual(branch[2]["lower_forecast"], "fog_possible")

    def test_duplicate_does_not_add_evidence_or_change_weight(self):
        result = replay(self.fixture, [self.first, self.second])
        duplicate = replay(self.fixture, [self.first, self.second, dict(self.second)])
        self.assertEqual(result, duplicate)
        self.assertEqual(len(result["observations"]), 2)
        self.assertEqual(result["observations"]["synthetic-b"]["used_by"], ["motion", "persistence"])
        self.assertEqual(result["effective_weights"], result["assumed_weights"])

    def assert_fallback(self, result, reason):
        self.assertEqual(result["gap"], reason)
        self.assertEqual(result["effective_weights"], {"motion": 0, "persistence": 0, "unchanged": 1})
        self.assertEqual(result["observations"], {})
        for branch in result["branches"].values():
            self.assertEqual(branch, self.fixture["unchanged"])

    def test_missing_scan_even_if_the_other_is_duplicated(self):
        self.assert_fallback(replay(self.fixture, [self.second, self.second]), "missing_scan")

    def test_valid_time_at_expiration(self):
        result = replay(self.fixture, [self.first, self.second], expires_at=self.fixture["valid_at"])
        self.assert_fallback(result, "expired_update")

    def test_late_receipt_leaves_historical_forecast_unchanged(self):
        late = dict(self.second, received_at="2026-12-22T22:12:00.000001Z")
        self.assert_fallback(replay(self.fixture, [self.first, late]), "not_yet_available")

    def test_conflicting_duplicate_and_masked_scan(self):
        conflict = dict(self.second, unusable_acm_cells=[[3, 3]])
        masked = dict(self.second, unusable_acm_cells=[[x, y] for x in range(8) for y in range(8)])
        self.assert_fallback(replay(self.fixture, [self.first, self.second, conflict]),
                             "conflicting_scene_identity")
        self.assert_fallback(replay(self.fixture, [self.first, masked]), "insufficient_valid_pixels")


if __name__ == "__main__":
    unittest.main()
