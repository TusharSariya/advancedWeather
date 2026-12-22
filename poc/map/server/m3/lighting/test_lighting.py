import copy
import json
from pathlib import Path
import unittest
from poc.map.server.m3.lighting import evaluate, sector_contains

FIXTURE = json.loads((Path(__file__).resolve().parents[5] / 'docs/experiments/m3/lighting/fixture.json').read_text())

class LightingTests(unittest.TestCase):
    def run_case(self, site, heading=5):
        return evaluate(site, heading, 12, FIXTURE['decision_utc'], FIXTURE['target_utc'])

    def test_two_headings(self):
        for site in FIXTURE['sites']:
            north, south = self.run_case(site), self.run_case(site, 180)
            self.assertTrue(north['lamp_sector_exposure'])
            self.assertFalse(south['lamp_sector_exposure'])
            self.assertEqual(north['regional_value'], south['regional_value'])
            self.assertEqual(north['regional_value'], 2)
            self.assertTrue(north['target_masked'])
            self.assertIsNone(south['target_masked'])
            self.assertEqual(north['actual_glare'], 'unknown')
            self.assertEqual(north['target_local'], '2026-12-21T22:30:00-03:30')

    def test_unknown_and_dark_pixel(self):
        site = copy.deepcopy(FIXTURE['sites'][0])
        site['regional']['quality'] = 'masked'
        site['lamp'] = None
        result = self.run_case(site)
        self.assertIsNone(result['regional_value'])
        self.assertIsNone(result['lamp_sector_exposure'])
        site['regional'].update(quality='valid', value=0)
        result = self.run_case(site)
        self.assertEqual(result['regional_value'], 0)
        self.assertIsNone(result['lamp_sector_exposure'])
        self.assertEqual(result['directional_sky_brightness'], 'unknown')
        self.assertEqual(result['safe_parking'], 'unknown')

    def test_late_missing_expired_evidence(self):
        for key, value in [('received_utc', None), ('received_utc','2026-12-22T00:01:00Z'),
                           ('valid_end_utc','2026-12-22T02:00:00Z')]:
            site = copy.deepcopy(FIXTURE['sites'][0])
            for kind in ('regional','lamp','horizon'):
                site[kind][key] = value
            result = self.run_case(site)
            for field in ('regional_value','lamp_sector_exposure','target_masked'):
                self.assertIsNone(result[field])

    def test_boundaries(self):
        self.assertTrue(sector_contains(350,350,10))
        self.assertTrue(sector_contains(365,350,10))
        self.assertFalse(sector_contains(10,350,10))
        with self.assertRaises(ValueError):
            sector_contains(float('nan'),350,10)
        with self.assertRaises(ValueError):
            evaluate(FIXTURE['sites'][0],5,12,'2026-12-22T00:00:00',FIXTURE['target_utc'])
