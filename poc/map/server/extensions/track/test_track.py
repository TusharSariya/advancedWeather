import copy
import json
import unittest
from . import ROOT, SITES, lookup, parse_track


class TrackTests(unittest.TestCase):
    def test_frozen(self):
        expected = {'st-johns': [(79.3,9), (95.8,24.1), (108.1,34.1), (131.4,47.3)],
                    'whitbourne': [(78.7,8.4), (95.1,23.6), (107.3,33.6), (130.3,46.9)]}
        for site, angles in expected.items():
            for time, pair in zip(['00:00','01:30','02:30','04:00'], angles):
                record = lookup(site, f'2027-01-10T{time}:00Z')['record']
                for actual, want in zip([record['azimuthDeg'], record['altitudeDeg']], pair):
                    self.assertLessEqual(abs(actual-want), .050000001)

    def test_missing(self):
        for site, time in [('st-johns','00:15'), ('unknown','01:30')]:
            self.assertIsNone(lookup(site, f'2027-01-10T{time}:00Z')['record'])
        self.assertIsNone(lookup('st-johns', '2027-01-10T01:30:00Z', 'mars')['record'])
        self.assertEqual(lookup('st-johns', '2027-01-09T22:00:00-03:30')['record']['validUTC'], '2027-01-10T01:30:00Z')

    def test_invalid(self):
        doc = json.loads((ROOT / 'stjohns.json').read_text())
        for site, document in [('whitbourne', doc), ('st-johns', json.loads((ROOT / 'reversed.json').read_text()))]:
            with self.assertRaises(ValueError):
                parse_track(site, document)
        duplicate = copy.deepcopy(doc)
        text = duplicate['response']['result']
        row = text.split('$$SOE')[1].split('$$EOE')[0].strip().splitlines()[0]
        duplicate['response']['result'] = text.replace('$$EOE', row + '\n$$EOE')
        with self.assertRaises(ValueError):
            parse_track('st-johns', duplicate)
        for site, (filename, _) in SITES.items():
            self.assertEqual(len(parse_track(site, json.loads((ROOT / (filename+'.json')).read_text()))), 11)
