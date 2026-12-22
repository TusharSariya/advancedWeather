import json
from copy import deepcopy
from pathlib import Path
import unittest
from . import normalize, partition

ROOT = Path(__file__).resolve().parents[5]

class StationsTest(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'docs/experiments/m3/stations/synthetic.json').read_text())
        self.row = deepcopy(self.fixture['rows'][0])

    def norm(self, row=None):
        return normalize(row or self.row, (47.56, -52.71))

    def test_states_roundtrip(self):
        self.assertEqual(self.norm()['fields']['visibility']['state'], 'valid')
        self.assertEqual(self.norm()['fields']['visibility']['value'], 0)
        self.row['fields']['visibility']['value'] = None
        self.assertEqual(self.norm()['fields']['visibility']['state'], 'missing_field')
        self.row['reportPresent'] = False
        self.assertEqual(self.norm()['fields']['visibility']['state'], 'no_report')
        capped = self.norm(self.fixture['rows'][1])
        self.assertEqual(capped['fields']['visibility']['state'], 'capped')
        self.assertEqual(capped['fields']['visibility']['value'], 24)
        self.row['reportPresent'] = True
        self.row['fields']['visibility'].update(value=4, qualityFlag='suspect')
        result = self.norm()
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual(result['fields']['visibility']['state'], 'quarantined')
        self.assertEqual(result['stationId'], 'synthetic-airport')
        self.assertEqual(result['fields']['visibility']['qualityFlag'], 'suspect')

    def test_late_and_unknown_cannot_change_departure(self):
        rows = [self.norm(r) for r in self.fixture['rows']]
        initial = partition(rows[:1], self.fixture['cutoffUtc'])
        result = partition(rows, self.fixture['cutoffUtc'])
        self.assertEqual(initial['departureInputs'], result['departureInputs'])
        result['laterOrUnknownStationEvidence'][0]['fields']['visibility']['value'] = 0
        self.assertEqual(initial['departureInputs'], result['departureInputs'])
        rows[0]['fullReceiptUtc'] = None
        self.assertEqual(partition(rows, self.fixture['cutoffUtc'])['departureInputs'], [])
        self.assertNotIn('tripLabel', json.dumps(result))

    def test_spatial_date_and_rejections(self):
        r = self.norm()
        self.assertEqual(r['localDate'], '2026-10-31')
        self.assertGreater(r['stationDistanceKm'], 6)
        self.assertGreater(normalize(self.row, (47.42, -53.55))['stationDistanceKm'], r['stationDistanceKm'])
        self.row['fullReceiptUtc'] = '2026-11-01T00:59:00Z'
        with self.assertRaisesRegex(ValueError, 'receipt precedes'):
            self.norm()

    def test_retained_audit_not_operational_receipt(self):
        text = (ROOT / 'docs/experiments/17-visibility-audit/README.md').read_text()
        self.assertIn('received` is explicitly unknown', text)
        self.row['fullReceiptUtc'] = None
        self.assertEqual(partition([self.norm()], self.fixture['cutoffUtc'])['departureInputs'], [])

if __name__ == '__main__':
    unittest.main()
