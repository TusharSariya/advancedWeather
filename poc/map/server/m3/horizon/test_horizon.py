from unittest.mock import patch
import poc.map.server.m3.horizon as horizon
import unittest
from poc.map.server.m3.horizon import site_evidence, clearance_interval, compare_trajectory

class HorizonTests(unittest.TestCase):
    def test_interval(self):
        self.assertEqual(clearance_interval(12, 8, 10), {'result':'clear','clearance_interval_deg':[2,4]})
        self.assertEqual(clearance_interval(9,8,10)['result'], 'uncertain')
        for kwargs in ({'supported':False}, {'datum_compatible':False}):
            self.assertEqual(clearance_interval(12,8,10,**kwargs)['result'],'unknown')
        for value in (None, float('nan'), True):
            self.assertEqual(clearance_interval(value,8,10)['result'],'unknown')

    def test_cells(self):
        east = site_evidence('stjohns',47.56,-52.71)
        self.assertEqual(east['terrain_cell']['height_datum'],'CGVD2013')
        self.assertEqual(east['terrain_cell']['horizontal_reference'],'EPSG:3979')
        self.assertEqual(east['terrain_cell']['footprint_projected'][0], [2970508.0,864984.0])
        self.assertIsNone(site_evidence('whitbourne',47.42,-53.55)['terrain_cell'])
        nearby = site_evidence('stjohns',47.56001,-52.71)
        self.assertIsNone(nearby['profile'])
        self.assertEqual(nearby['actual_clearance'],'unknown')

    def test_missing_sector(self):
        original = horizon._read
        def missing(path):
            data = original(path)
            if path.endswith('coarse-profiles.json'):
                data['stjohns']['response']['outputs']['horizon_profile'].pop(1)
            return data
        track = dict(site='stjohns', utc='2027-01-10T00:00:00Z', azimuth_deg=359,
                     elevation_deg=12, convention='deg;true-north-clockwise;topocentric;AIRLESS;UTC')
        with patch.object(horizon, '_read', side_effect=missing):
            row = compare_trajectory('stjohns',47.56,-52.71,[track])['rows'][0]
        self.assertEqual(row['actual_clearance'], 'unknown')
        self.assertIn('missing bearings', row['reason'])

    def test_trajectory_and_seam(self):
        tracks = [dict(site='stjohns',utc='2027-01-10T00:00:00Z',azimuth_deg=a,
                       elevation_deg=12,convention='deg;true-north-clockwise;topocentric;AIRLESS;UTC') for a in (359,0)]
        result = compare_trajectory('stjohns',47.56,-52.71,tracks)
        self.assertEqual(result['rows'][0]['bracket_right_deg'],0)
        self.assertEqual(result['rows'][1]['bracket_left_deg'],0)
        for row in result['rows']:
            self.assertEqual(row['actual_clearance'],'unknown')
            self.assertIsNone(row['clearance_interval_deg'])
            self.assertTrue(row['local_time'].endswith('-03:30'))
        tracks[0]['utc']='2020-01-01T00:00:00Z'
        self.assertIn('after',compare_trajectory('stjohns',47.56,-52.71,tracks)['rows'][0]['reason'])
        tracks[0]['utc']='2027-01-10T00:00:00'
        self.assertIn('UTC',compare_trajectory('stjohns',47.56,-52.71,tracks)['rows'][0]['reason'])

if __name__ == '__main__':
    unittest.main()
