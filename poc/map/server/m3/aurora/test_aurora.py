import json
from pathlib import Path
import unittest
from . import evaluate

ROOT = Path(__file__).resolve().parents[5]
FIXTURE = ROOT / 'docs/experiments/m3/aurora/synthetic.json'


class AuroraTests(unittest.TestCase):
    def test_cases(self):
        data = json.loads(FIXTURE.read_text())
        for case in data['cases']:
            with self.subTest(case=case['name']):
                result = evaluate(case['record'], data['decisionUtc'], case['option'])
                for key, expected in case['expected'].items():
                    self.assertEqual(result[key], expected)
                self.assertEqual(result['localVisibility'], 'unknown')

    def test_malformed_and_unknown(self):
        data = json.loads(FIXTURE.read_text())
        case = data['cases'][0]
        for key in ('issued', 'received', 'observed', 'target', 'valid_end'):
            for value in ('bad', '2027-01-10T21:00:00', 3):
                self.assertFalse(evaluate(dict(case['record'], **{key: value}), data['decisionUtc'], case['option'])['arrivalSupport'])
        for patch in ({'quality': 'bad'}, {'mode': 'other'}, {'issued': '2027-01-10T23:00:00Z'}):
            self.assertFalse(evaluate(dict(case['record'], **patch), data['decisionUtc'], case['option'])['arrivalSupport'])

    def test_immutable_and_dates(self):
        data = json.loads(FIXTURE.read_text())
        original = json.dumps(data)
        case = data['cases'][0]
        evaluate(case['record'], data['decisionUtc'], case['option'])
        self.assertEqual(json.dumps(data), original)
        r = evaluate({}, '2027-01-10T00:00:00Z', {'id': 'home', 'setupCompleteUtc': '2027-01-10T01:30:00Z'})
        self.assertEqual(r['localDate'], '2027-01-09')
        with self.assertRaises(ValueError):
            evaluate({}, data['decisionUtc'], {'id': 'bad', 'setupCompleteUtc': '2027-01-10T20:00:00Z'})
