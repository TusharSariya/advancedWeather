"""Offline synthetic checks for directional cloud extinction."""

from datetime import datetime
from itertools import pairwise
import json
import math
from pathlib import Path
import unittest

from .path_extinction import PathIdentity, integrate_path
from .ray_geometry import Cell, Layer, Segment, trace_ray


FIXTURE = (
    Path(__file__).resolve().parents[4]
    / 'docs/experiments/directional-visibility/extinction/synthetic-paths.json'
)
INPUTS = json.loads(FIXTURE.read_text(encoding='utf-8'))
TIMES = tuple(map(datetime.fromisoformat, INPUTS['valid_times_utc']))
IDENTITY = PathIdentity('synthetic-site', TIMES[0], 'synthetic-field')


def strip_segments(endpoints, *, masked=False):
    """Clip the local slab path at the edges of its central clear strip."""
    fixture = INPUTS['strips']
    (start_x, start_y), (end_x, end_y) = endpoints
    gap_left, gap_right = fixture['gap_bounds_x_km']
    length_m = 1000 * math.hypot(
        end_x - start_x, end_y - start_y, fixture['slab_thickness_km'],
    )
    boundaries = [0.0, 1.0]
    if start_x != end_x:
        for edge in (gap_left, gap_right):
            fraction = (edge - start_x) / (end_x - start_x)
            if 0 < fraction < 1:
                boundaries.append(fraction)
    for start, stop in pairwise(sorted(boundaries)):
        x = start_x + (end_x - start_x) * (start + stop) / 2
        if gap_left < x < gap_right:
            yield Segment('gap', start * length_m, stop * length_m)
        else:
            yield Segment(
                'strip', start * length_m, stop * length_m,
                () if masked else ('low',), ('low',) if masked else (),
            )


class PathExtinctionTest(unittest.TestCase):
    def test_segment_subdivision_preserves_transmission(self):
        inputs = INPUTS['uniform']
        coefficient = {('slab', 'low'): inputs['extinction_per_km']}
        layouts = [(0, inputs['slant_length_km']), inputs['subdivision_km']]
        for distances in layouts:
            with self.subTest(distances=distances):
                segments = tuple(
                    Segment('slab', 1000 * entry, 1000 * exit, ('low',))
                    for entry, exit in pairwise(distances)
                )
                result = integrate_path(IDENTITY, segments, coefficient)
                self.assertEqual(result.identity, IDENTITY)
                self.assertEqual(result.known_optical_depth, 1.0)
                self.assertEqual(result.transmission, math.exp(-1))
                self.assertEqual(result.transmission_bounds, (math.exp(-1),) * 2)
                self.assertEqual(tuple(item.segment for item in result.support), segments)

    def test_zenith_preserves_aligned_overhead_cover(self):
        fixture = INPUTS['zenith']
        layers = tuple(
            Layer(f'slab-{index}', lower, upper)
            for index, (lower, upper) in enumerate(fixture['layer_bounds_m'])
        )
        corners = ((-1, -1), (-1, 1), (1, 1), (1, -1))
        coefficients = {('overhead', layer.name): 0.5 for layer in layers}
        for valid_time in TIMES:
            results = []
            for column in range(fixture['equal_area_columns']):
                identity = PathIdentity(f'column-{column}', valid_time, IDENTITY.scenario_id)
                occupied = column < fixture['cloudy_columns']
                segments = trace_ray(
                    lat_deg=0, lon_deg=0, observer_height_m=0,
                    azimuth_deg=73, elevation_deg=90, ceiling_m=2000,
                    cells=(Cell('overhead', corners, layers if occupied else ()),),
                )
                result = integrate_path(
                    identity, segments, coefficients,
                    provider_cover_fraction=fixture['provider_cover_fraction'],
                )
                self.assertEqual(result.identity, identity)
                self.assertEqual(result.provider_cover_fraction, 0.9)
                self.assertEqual(result.transmission, math.exp(-1) if occupied else 1.0)
                results.append(result.intersects_cloud)
            self.assertEqual(sum(results) / len(results), 0.9)

    def test_same_midpoint_has_different_strip_intersections(self):
        fixture = INPUTS['strips']
        parallel_path = fixture['parallel_xy_km']
        crossing_path = fixture['crossing_xy_km']
        midpoint = tuple((a + b) / 2 for a, b in zip(*parallel_path))
        self.assertEqual(midpoint, tuple((a + b) / 2 for a, b in zip(*crossing_path)))
        left, right = fixture['gap_bounds_x_km']
        self.assertEqual(right - left, fixture['strip_width_km'])
        # The centroid experiment sees one shared clear point.
        self.assertTrue(left < midpoint[0] < right)

        coefficients = {('strip', 'low'): fixture['extinction_per_km']}
        parallel = integrate_path(IDENTITY, strip_segments(parallel_path), coefficients)
        crossing = integrate_path(
            PathIdentity('crossing-site', TIMES[0], IDENTITY.scenario_id),
            strip_segments(crossing_path), coefficients,
        )
        self.assertIs(parallel.intersects_cloud, False)
        self.assertEqual(parallel.transmission, 1.0)
        self.assertIs(crossing.intersects_cloud, True)
        self.assertAlmostEqual(crossing.support[-1].segment.length_m / 1000, 1 / math.sqrt(3))
        self.assertAlmostEqual(crossing.transmission, math.exp(-0.5 / math.sqrt(3)))

        masked = integrate_path(crossing.identity, strip_segments(crossing_path, masked=True), coefficients)
        self.assertIsNone(masked.intersects_cloud)
        self.assertIsNone(masked.transmission)
        self.assertEqual(masked.transmission_bounds, (0.0, 1.0))
        self.assertEqual(masked.support[-1].segment.unknown_layers, ('low',))

    def test_stacked_clouds_reverse_ranking_at_same_cover(self):
        fixture = INPUTS['stacked_clouds']
        layer_names = ('low', 'middle', 'high')
        coefficients = {('column', layer): fixture['unit_optical_depth'] for layer in layer_names}
        patterns = fixture['equal_area_columns']
        for layout, expected_fraction in (('a', 1 / 4), ('b', 5 / 8)):
            whitbourne = patterns[f'whitbourne-{layout}']
            control = patterns['st-johns-control']
            self.assertEqual(sum(bool(column) for column in whitbourne) / len(whitbourne), 3 / 4)
            for layer in layer_names:
                self.assertEqual(sum(layer in column for column in whitbourne) / len(whitbourne), 1 / 2)
            passes = {'whitbourne': 0, 'st-johns': 0}
            for index, (whitbourne_layers, control_layers) in enumerate(zip(whitbourne, control, strict=True)):
                scenario_id = f'{layout}-{index}'
                for site, occupied in (('whitbourne', whitbourne_layers), ('st-johns', control_layers)):
                    transmissions = []
                    for valid_time in TIMES:
                        identity = PathIdentity(site, valid_time, scenario_id)
                        segments = tuple(
                            Segment('column', 1000 * i, 1000 * (i + 1), (layer,) if layer in occupied else ())
                            for i, layer in enumerate(layer_names)
                        )
                        result = integrate_path(identity, segments, coefficients)
                        self.assertEqual(result.identity, identity)
                        self.assertEqual(result.known_optical_depth, 0.5 * len(occupied))
                        transmissions.append(result.transmission)
                    passes[site] += all(value >= fixture['transmission_threshold'] for value in transmissions)
            self.assertEqual(passes['whitbourne'] / len(whitbourne), expected_fraction)
            self.assertEqual(passes['st-johns'] / len(control), 1 / 2)

    def test_partial_support_bounds_unknown_extinction(self):
        segments = (
            Segment('slab', 0, 1000, ('low', 'middle')),
            Segment(None, 1000, 1500, grid_gap='outside_grid'),
        )
        result = integrate_path(IDENTITY, segments, {('slab', 'low'): 0.5})
        self.assertIs(result.intersects_cloud, True)
        self.assertIsNone(result.transmission)
        self.assertEqual(result.transmission_bounds, (0.0, math.exp(-0.5)))
        self.assertEqual(result.support[0].missing_extinction_layers, ('middle',))
        self.assertEqual(result.support[1].segment.grid_gap, 'outside_grid')

    def test_rejects_duplicate_layers_and_noncontiguous_support(self):
        invalid = (
            (Segment('slab', 0, 1000, ('low', 'low')),),
            (Segment('slab', 0, 1000, ('low',), ('low',)),),
            (Segment('slab', 0, 1000), Segment('slab', 1050, 2000)),
            (Segment('slab', 0, 1000), Segment('slab', 950, 2000)),
        )
        for segments in invalid:
            with self.subTest(segments=segments), self.assertRaises(ValueError):
                integrate_path(IDENTITY, segments, {('slab', 'low'): 0.5})
