import copy
import json
from pathlib import Path
import unittest
from m3.motion import measure, sample_coordinates

FIXTURE = Path(__file__).resolve().parents[5] / 'docs/experiments/m3/motion/fixture.json'

class MotionTest(unittest.TestCase):
    def setUp(self):
        self.a, self.b = json.loads(FIXTURE.read_text())
        self.cutoff = '2026-12-22T22:12:00Z'

    def test_shift_stationary_and_reverse_sign(self):
        r = measure(self.a, self.b, self.cutoff)
        self.assertEqual((r['dx_cells'], r['dy_cells'], r['elapsed_seconds'], r['support_pixels']), (2, 0, 600, 16))
        self.b['mask'] = copy.deepcopy(self.a['mask'])
        self.assertEqual(measure(self.a, self.b, self.cutoff)['dx_cells'], 0)
        self.a['mask'] = json.loads(FIXTURE.read_text())[1]['mask']
        self.assertEqual(measure(self.a, self.b, self.cutoff)['dx_cells'], -2)

    def test_withholds(self):
        cases = [('projection', 'other', 'incompatible_projection'),
                 ('received_at', None, 'missing_receipt'),
                 ('received_at', '2026-12-22T22:13:00Z', 'not_yet_available'),
                 ('valid_at', '2026-12-22T22:05:00Z', 'scan_gap'),
                 ('quality', [[1]*8 for _ in range(8)], 'insufficient_valid_pixels')]
        for key, value, reason in cases:
            b = copy.deepcopy(self.b); b[key] = value
            self.assertEqual(measure(self.a, b, self.cutoff)['reason'], reason)
        self.assertEqual(measure(self.a, None, self.cutoff)['reason'], 'missing_scan')
        self.a['mask'] = self.b['mask'] = [[0]*8 for _ in range(8)]
        self.assertEqual(measure(self.a, self.b, self.cutoff)['reason'], 'ambiguous_match')

    def test_sightline_height(self):
        r = measure(self.a, self.b, self.cutoff)
        overhead = sample_coordinates(r, 2, 90)
        low = sample_coordinates(r, 1, 10)
        high = sample_coordinates(r, 2, 10)
        self.assertEqual(overhead['second_scan_xy'], [2, 3])
        self.assertEqual(overhead['first_scan_xy'], [0, 3])
        self.assertAlmostEqual(high['east_range_km'], 11.342563639235419)
        self.assertAlmostEqual(high['east_range_km'], 2*low['east_range_km'])
        self.assertAlmostEqual(high['second_scan_xy'][0]-high['first_scan_xy'][0], 2)
        self.assertIsNone(sample_coordinates({'status':'withheld'}, 2, 10))

if __name__ == '__main__': unittest.main()
