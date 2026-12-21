import csv
import math
import unittest
from prototype import angle, sea, mask, circular, intersect, distances, ROOT

class Checks(unittest.TestCase):
    def test_ridge(self):
        self.assertAlmostEqual(angle(10,100),5.7105931375)
        self.assertEqual(intersect(mask(0),5),'hidden')
        self.assertEqual(intersect(mask(0),7),'clear')
    def test_wrap(self):
        self.assertEqual(mask(359)['elevation_deg'],mask(1)['elevation_deg'])
        self.assertEqual(mask(-1),mask(359))
        self.assertAlmostEqual(circular([mask(359),mask(1)],0)['elevation_deg'],angle(10,100))
        self.assertEqual(circular([mask(359,missing=True),mask(1)],0)['coverage'],'unknown')
    def test_sea(self):
        self.assertAlmostEqual(sea(2),-.0453993,places=6)
        self.assertAlmostEqual(sea(10),-.1015158,places=6)
        self.assertLess(sea(10),sea(2))
        self.assertEqual(sea(0),0)
        with self.assertRaises(ValueError): sea(-1)
    def test_unknown_not_water(self):
        self.assertEqual(intersect(mask(90,missing=True),80),'unknown')
        self.assertEqual(intersect({'coverage':'water','low_deg':sea(2),'high_deg':sea(2)},0),'clear')
    def test_move_and_leaf(self):
        self.assertEqual(intersect(mask(45),5),'hidden')
        self.assertEqual(intersect(mask(45,observer=(3,0)),5),'clear')
        self.assertLess(mask(45,leaf=False)['elevation_deg'],mask(45)['elevation_deg'])
    def test_datum_and_units(self):
        with self.assertRaises(ValueError): mask(0,datum='ellipsoid')
        for absent in (None, '', 'unknown'):
            with self.subTest(datum=absent):
                with self.assertRaises(ValueError):
                    mask(0, datum=absent, ground_datum=absent)
        with self.assertRaises(ValueError): angle(10,0)
        with self.assertRaises(ValueError): intersect(mask(0),5,-1)
    def test_uncertainty_disk_curvature(self):
        row=mask(0)
        self.assertLess(row['low_deg'],row['elevation_deg'])
        self.assertGreater(row['high_deg'],row['elevation_deg'])
        self.assertEqual(intersect(row,5.71,.27),'partial-or-uncertain')
        self.assertLess(angle(10,100,True),angle(10,100))
    def test_sampling(self):
        self.assertIn(100,distances())
        self.assertEqual(distances()[-1],10000)
        with (ROOT/'mask.csv').open() as f: rows=list(csv.DictReader(f))
        self.assertTrue(set(range(360)) <= {float(r['bearing_deg']) for r in rows})
        self.assertGreater(len(rows),360)
    def test_tracks(self):
        with (ROOT/'intersections.csv').open() as f: rows=list(csv.DictReader(f))
        self.assertEqual([r['result'] for r in rows],['hidden','clear','clear','clear','partial-or-uncertain','unknown'])
        self.assertEqual(len({r['site'] for r in rows}),2)
        self.assertEqual(len({r['utc'] for r in rows}),3)

if __name__=='__main__': unittest.main()
