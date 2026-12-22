import copy
import json
from pathlib import Path
import unittest
from . import evaluate_access

ROOT = Path(__file__).resolve().parents[5]


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / 'docs/experiments/m3/permission/synthetic.json').read_text())

    def run_case(self):
        return evaluate_access(self.data['trip'], self.data['records'], self.data['cutoffUtc'])

    def test_acceptance(self):
        self.assertEqual(self.run_case()['status'], 'accepted')
        self.data['trip']['legs'][-1]['endUtc'] = '2027-01-10T02:40:00Z'
        self.assertEqual(self.run_case()['status'], 'blocked')

    def test_crossing_midnight(self):
        for r in self.data['records']:
            r['openingUtc'][0][1] = '2027-01-10T04:00:00Z'
        self.data['trip']['legs'][-1]['endUtc'] = '2027-01-10T03:40:00Z'
        result = self.run_case()
        self.assertEqual(result['status'], 'accepted')
        self.assertTrue(result['legs'][-1]['endLocal'].startswith('2027-01-10T00:10'))

    def test_missing_stale_conflict_closure(self):
        original = copy.deepcopy(self.data)
        self.data['records'] = self.data['records'][1:]
        self.assertEqual(self.run_case()['permission'], 'unresolved')
        self.data = copy.deepcopy(original)
        self.data['records'][0]['expiresUtc'] = '2027-01-10T01:00:00Z'
        self.assertEqual(self.run_case()['status'], 'unresolved')
        self.data = copy.deepcopy(original)
        closed = dict(self.data['records'][0], id='closure', status='closed')
        self.data['records'].append(closed)
        self.assertEqual(self.run_case()['status'], 'unresolved')
        self.data['records'] = [closed, original['records'][1]]
        self.assertEqual(self.run_case()['status'], 'blocked')

    def test_late_information_and_return(self):
        original = self.run_case()
        self.data['records'].append(dict(self.data['records'][0], id='late', status='closed',
                                         completeReceiptUtc='2027-01-10T00:00:00Z'))
        self.assertEqual(self.run_case(), original)
        self.data['trip']['returnDeadlineUtc'] = '2027-01-10T02:00:00Z'
        result = self.run_case()
        self.assertEqual(result['permission'], 'accepted')
        self.assertEqual(result['returnConstraint'], 'blocked')

    def test_gap_and_setup(self):
        self.data['records'][0]['openingUtc'] = [
            ['2027-01-10T00:30:00Z', '2027-01-10T00:45:00Z'],
            ['2027-01-10T01:00:00Z', '2027-01-10T02:30:00Z']]
        self.assertEqual(self.run_case()['status'], 'blocked')
        self.data['trip']['legs'][0]['endUtc'] = self.data['trip']['legs'][0]['startUtc']
        with self.assertRaises(ValueError):
            self.run_case()

    def test_unknown_receipt_and_no_pin_permission(self):
        self.data['records'][0]['completeReceiptUtc'] = None
        self.assertEqual(self.run_case()['status'], 'unresolved')
        self.data['records'] = []
        self.data['trip']['townAnchor'] = [47.56, -52.71]
        self.assertEqual(self.run_case()['status'], 'unresolved')
