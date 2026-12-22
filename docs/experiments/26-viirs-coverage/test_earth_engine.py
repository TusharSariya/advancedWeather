import unittest
from earth_engine import PRODUCTS, SITES, bearing, in_sector, inspect


class Checks(unittest.TestCase):
    def test_north_seam(self):
        self.assertTrue(in_sector(359, 0))
        self.assertTrue(in_sector(1, 0))
        self.assertFalse(in_sector(180, 0))
        lat, lon = SITES['st-johns']
        self.assertAlmostEqual(bearing('st-johns', lat+0.01, lon), 0)
        self.assertAlmostEqual(bearing('st-johns', lat-0.01, lon), 180)
        self.assertIsNone(bearing('st-johns', lat, lon))

    def test_terrain_wrap(self):
        from retained import _coarse, _profile_path
        import json
        profiles=json.loads((_profile_path.parent/'coarse-profiles.json').read_text())
        for site in ('stjohns','whitbourne'):
            p=_coarse.normalized(profiles[site],site)
            self.assertEqual(len(p),48)
            def height(az):
                left=(az//7.5)*7.5
                return p[left]+(az-left)/7.5*(p[(left+7.5)%360]-p[left])
            self.assertAlmostEqual(height(359.999999),height(0),places=5)
            self.assertTrue(in_sector(359,0))

    def test_distance_area_and_age(self):
        from retained import distance_km, cell_area, age_valid
        import numpy as np
        self.assertAlmostEqual(distance_km(0,0,0,1),111.195080,places=5)
        self.assertAlmostEqual(cell_area(60,.01,.01)/cell_area(0,.01,.01),.5,places=7)
        self.assertEqual(age_valid(np.array([0,17,254,255,-1,1.5,np.nan]),np.ones(7)).tolist(),[True,True,True,False,False,False,False])
        self.assertFalse(age_valid(np.array([17]),np.array([0]))[0])

    def test_age_preserved(self):
        bands = PRODUCTS['daily'][1]
        values = dict.fromkeys(bands, 0)
        masks = dict.fromkeys(bands, True)
        values['Latest_High_Quality_Retrieval'] = 17
        values['Snow_Flag'] = 1
        row = inspect('daily', values, masks)
        self.assertEqual(row['age_days'], 17)
        self.assertEqual(row['values']['Snow_Flag'], 1)
        self.assertFalse(row['usable'])
        masks['Latest_High_Quality_Retrieval'] = False
        self.assertIsNone(inspect('daily', values, masks)['age_days'])
        masks['Latest_High_Quality_Retrieval'] = True
        values['Latest_High_Quality_Retrieval'] = 255
        self.assertIsNone(inspect('daily', values, masks)['age_days'])

    def test_count_and_mask(self):
        values = {'avg_rad': 0, 'cf_cvg': 0}
        masks = dict.fromkeys(values, True)
        self.assertFalse(inspect('monthly', values, masks)['usable'])
        values['cf_cvg'] = 5
        self.assertTrue(inspect('monthly', values, masks)['usable'])
        self.assertIsNone(inspect('monthly', values, masks)['age_days'])
        masks['avg_rad'] = False
        self.assertFalse(inspect('monthly', values, masks)['usable'])
        with self.assertRaises(ValueError):
            inspect('monthly', {}, {})
        with self.assertRaises(ValueError):
            bearing('st-johns', float('nan'), 0)


if __name__ == '__main__':
    unittest.main()
