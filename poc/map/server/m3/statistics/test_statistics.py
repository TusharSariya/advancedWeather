import json
from copy import deepcopy
from pathlib import Path
import unittest
from . import normalize

ROOT = Path(__file__).resolve().parents[5]
RUN = '2027-01-09T12:00:00Z'
CUTOFF = '2027-01-10T00:00:00Z'


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / 'docs/experiments/m3/statistics/synthetic.json').read_text())

    def test_reversed_coordinates_and_order(self):
        expected = normalize(self.rows, RUN, CUTOFF)
        reverse = deepcopy(self.rows[::-1])
        for row in reverse:
            row['coordinates'].reverse()
            row['coordinateOrder'] = 'lon_lat'
        self.assertEqual(expected, normalize(reverse, RUN, CUTOFF))
        self.assertEqual(expected['coverage'], 'summary-only')
        self.assertFalse(expected['fullMemberCapability'])
        self.assertEqual(len(expected['records']), 8)
        self.assertEqual([r['value'] for r in expected['records']], [40, 10, 40, 20, 60, 10, 60, 20])
        self.assertTrue(all(r['localDate'] == '2027-01-09' for r in expected['records']))
        self.assertNotIn('member', json.dumps(expected))
        self.assertNotIn('odds', json.dumps(expected))

    def test_rejections(self):
        for patch in ({'runUtc': '2027-01-09T13:00:00Z'}, {'level': {'type': 'pressure', 'value': 500, 'units': 'hPa'}}, {'units': 'unknown'}, {'member': '0'}, {'kind': 'member'}, {'fullReceiptUtc': None}, {'fullReceiptUtc': '2027-01-10T01:00:00Z'}, {'leadHours': 99}, {'coordinateOrder': 'unknown'}, {'statistic': 'spread'}, {'value': float('nan')}):
            with self.subTest(patch=patch):
                rows = deepcopy(self.rows)
                rows[0].update(patch)
                with self.assertRaises(ValueError):
                    normalize(rows, RUN, CUTOFF)

    def test_null_and_zero(self):
        self.rows[0].update(value=None, missingReason='synthetic missing cell')
        self.rows[1]['value'] = 0
        records = normalize(self.rows, RUN, CUTOFF)['records']
        self.assertIsNone(records[0]['value'])
        self.assertEqual(records[1]['value'], 0)

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            normalize(self.rows + self.rows[:1], RUN, CUTOFF)
