"""Reproduce the synthetic spherical cloud-cell experiment offline."""

from dataclasses import replace
import json
import math
from pathlib import Path
from unittest import TestCase

from .ray_geometry import Cell, Layer, trace_ray


FIXTURE = (Path(__file__).resolve().parents[4]
           / 'docs/experiments/directional-visibility/rays/synthetic-grid.json')


def fixture_grid():
    with FIXTURE.open() as source:
        fixture = json.load(source)

    axis = math.radians(fixture['grid_bearing_deg'])
    radius = fixture['radius_m']
    low_bearing, _ = fixture['rays']['low']
    projection = math.cos(axis - math.radians(low_bearing))

    def corner(along_m, across_m):
        # Inverse gnomonic projection around the synthetic equator/meridian origin.
        x = math.tan(along_m / radius) * projection
        y = across_m / radius
        east = x * math.sin(axis) + y * math.cos(axis)
        north = x * math.cos(axis) - y * math.sin(axis)
        return math.degrees(math.atan2(north, math.hypot(1, east))), math.degrees(math.atan2(east, 1))

    half_width = fixture['width_m'] / 2
    cells = {}
    for item in fixture['cells']:
        left, right = item['edges_m']
        corners = tuple(corner(x, y) for x, y in (
            (left, -half_width), (right, -half_width), (right, half_width), (left, half_width),
        ))
        cell = Cell(item['id'], corners, tuple(Layer(*layer) for layer in item['layers']))
        cells[cell.cell_id] = cell
    return fixture, cells


class RayGeometryTest(TestCase):
    def setUp(self):
        self.fixture, self.cells = fixture_grid()

    def trace(self, ray, **changes):
        azimuth_deg, elevation_deg = self.fixture['rays'][ray] if isinstance(ray, str) else ray
        params = dict(
            lat_deg=0, lon_deg=0, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg,
            observer_height_m=self.fixture['observer_height_m'], ceiling_m=self.fixture['ceiling_m'],
            cells=self.cells.values(), radius_m=self.fixture['radius_m'],
        )
        return trace_ray(**(params | changes))

    def test_crossed_cells_tile_the_path_and_only_low_ray_hits_bank(self):
        for ray, expected_hit in [('low', True), ('high', False)]:
            with self.subTest(ray=ray):
                segments = self.trace(ray)
                self.assertTrue(all(segment.known and segment.length_m > 0 for segment in segments))
                self.assertEqual(segments[0].entry_m, 0)
                self.assertEqual([segment.cell_id for segment in segments],
                                 ['overhead', 'approach', 'bank', 'far'])
                for previous, later in zip(segments, segments[1:]):
                    self.assertEqual(previous.exit_m, later.entry_m)
                bank = segments[2]
                self.assertEqual(bank.cloud_layers, ('low',) if expected_hit else ())
                observer_radius = self.fixture['radius_m'] + self.fixture['observer_height_m']
                ground_edges = [
                    self.fixture['radius_m'] * math.atan2(
                        distance * math.cos(math.radians(self.fixture['rays'][ray][1])),
                        observer_radius + distance * math.sin(math.radians(self.fixture['rays'][ray][1])),
                    )
                    for distance in (bank.entry_m, bank.exit_m)
                ]
                for actual, expected in zip(ground_edges, (10000, 11000)):
                    self.assertAlmostEqual(actual, expected, places=6)
                elevation = math.radians(self.fixture['rays'][ray][1])
                end = segments[-1].exit_m
                self.assertAlmostEqual(math.hypot(end * math.cos(elevation),
                                                  observer_radius + end * math.sin(elevation)),
                                       self.fixture['radius_m'] + self.fixture['ceiling_m'], places=6)

    def test_zenith_matches_native_overhead_column_for_every_bearing(self):
        baseline = self.trace((0, 90))
        for bearing in (78.7, 95.1, 180, 359):
            self.assertEqual(self.trace((bearing, 90)), baseline)
        self.assertEqual({segment.cell_id for segment in baseline}, {'overhead'})
        self.assertTrue(all(segment.known for segment in baseline))
        observed = [(segment.cloud_layers[0], segment.entry_m, segment.exit_m)
                    for segment in baseline if segment.cloud_layers]
        height = self.fixture['observer_height_m']
        column = [(layer.name, layer.base_m - height, layer.top_m - height)
                  for layer in self.cells['overhead'].layers]
        self.assertEqual(observed, column)

    def test_height_cases_change_interception_and_top_only_has_no_resolved_cloud(self):
        expected = {
            'baseline': (1011.347, 0),
            'raised_base': (0, 0),
            'lowered_top': (0, 0),
            'shorter_intersection': (507.819, 0),
            'top_only': (0, 1011.347),
        }
        for case, (base, top) in self.fixture['bank_height_cases_m'].items():
            with self.subTest(case=case):
                self.cells['bank'] = replace(self.cells['bank'], layers=(Layer('low', base, top),))
                bank = [segment for segment in self.trace('low') if segment.cell_id == 'bank']
                occupied_m = sum(segment.length_m for segment in bank if segment.cloud_layers)
                unknown_m = sum(segment.length_m for segment in bank if segment.unknown_layers)
                self.assertEqual((round(occupied_m, 3), round(unknown_m, 3)), expected[case])

    def test_crop_preserves_unknown_interval_at_the_missing_cell(self):
        expected_bank = self.trace('low')[2]
        del self.cells['bank']
        segments = self.trace('low')
        self.assertEqual(len(segments), 4)
        gap = segments[2]
        self.assertFalse(gap.known)
        self.assertIsNone(gap.cell_id)
        self.assertEqual(gap.grid_gap, 'outside_grid')
        self.assertEqual((gap.entry_m, gap.exit_m), (expected_bank.entry_m, expected_bank.exit_m))
        self.assertFalse(gap.cloud_layers)

    def test_horizon_intersects_a_spherical_ceiling(self):
        ceiling = self.fixture['observer_height_m'] + 2
        segments = self.trace((0, 0), ceiling_m=ceiling)
        radius = self.fixture['radius_m'] + self.fixture['observer_height_m']
        self.assertAlmostEqual(segments[-1].exit_m, math.sqrt(2 * (2 * radius + 2)))

    def test_ray_coincident_with_cell_edge_has_unknown_ownership(self):
        cell = Cell('edge', ((0, -1), (0, 1), (1, 1), (1, -1)), ())
        trace = self.trace((90, 45), cells=(cell,))
        self.assertEqual(len(trace), 1)
        self.assertEqual(trace[0].grid_gap, 'cell_boundary')
        self.assertFalse(trace[0].known)

    def test_overlapping_cells_raise_when_crossed(self):
        self.cells['duplicate'] = replace(self.cells['overhead'], cell_id='duplicate')
        with self.assertRaisesRegex(ValueError, 'overlap'):
            self.trace('low')
