import copy
import json
from pathlib import Path
import unittest
from m3.scans import select

ROWS = json.loads((Path(__file__).resolve().parents[5] / 'docs/experiments/m3/scans/scans.json').read_text())


class ScanTests(unittest.TestCase):
    def run_scan(self, rows=None, time='22:00', age=900, site=(47.56, -52.71)):
        return select(ROWS if rows is None else rows, f'2026-12-22T{time}:00Z', 'C13', site, age)

    def test_receipt_and_age(self):
        for site in [(47.56,-52.71), (47.42,-53.55)]:
            result = self.run_scan(site=site)
            self.assertEqual(result['scan']['id'], 'synthetic-1')
            self.assertEqual(result['age_seconds'], 600)
            self.assertEqual(result['cutoff_local'], '2026-12-22T18:30:00-03:30')
        self.assertEqual(self.run_scan(time='22:02')['scan']['id'], 'synthetic-1')
        self.assertEqual(self.run_scan(time='22:03')['scan']['id'], 'synthetic-2')
        self.assertEqual(self.run_scan(time='22:06')['scan']['id'], 'synthetic-3')

    def test_named_gaps(self):
        for change, reason in [({'received_at':None}, 'missing_receipt'),
                               ({'end':ROWS[0]['start']}, 'empty_interval'),
                               ({'quality_mask':{}}, 'bad_pixel'),
                               ({'evidence':'real'}, 'real_navigation_unverified')]:
            with self.subTest(reason=reason):
                row = dict(ROWS[0], **change)
                self.assertEqual(self.run_scan([row])['reason'], reason)
        self.assertEqual(self.run_scan([ROWS[0]], age=599)['reason'], 'excessive_age')
        self.assertEqual(self.run_scan([ROWS[0]], age=600)['status'], 'available')
        self.assertEqual(self.run_scan([ROWS[1]])['reason'], 'not_yet_available')
        self.assertEqual(self.run_scan(site=(0,0))['reason'], 'outside_footprint')

    def test_revision_and_no_quality_fallback(self):
        row = copy.deepcopy(ROWS[0])
        row.update(revision=2, received_at='2026-12-22T22:01:00Z', quality_mask={})
        self.assertEqual(self.run_scan([row, ROWS[0]])['scan']['revision'], 1)
        result = self.run_scan([ROWS[0],row], time='22:01')
        self.assertEqual(result['reason'], 'bad_pixel')
        self.assertEqual(result['scan']['revision'], 2)
        self.assertEqual(self.run_scan([ROWS[0],ROWS[0]])['reason'], 'ambiguous_revision')

    def test_invalid_inputs(self):
        for age in [-1,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):
                self.run_scan(age=age)
        with self.assertRaises(ValueError):
            select(ROWS, '2026-12-22T22:00:00', 'C13', (47.56,-52.71), 900)
