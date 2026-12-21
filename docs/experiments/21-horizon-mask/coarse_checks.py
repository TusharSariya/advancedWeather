"""Independent negative cases for coarse profile joins and bearings."""
import copy
import json
import unittest
from coarse import ROOT, compare, normalized, run

class Checks(unittest.TestCase):
    def setUp(self):
        self.profiles = json.loads((ROOT/'coarse-profiles.json').read_text())
        self.track = run()['rows'][0]
    def test_exact_site_and_missing_rejected(self):
        p = self.profiles['stjohns']
        for mutate in [lambda x: x.update(site='whitbourne'),
                       lambda x: x['response']['inputs']['location'].update(longitude=-53.9),
                       lambda x: x['response']['outputs']['horizon_profile'].pop(4),
                       lambda x: x['response']['outputs']['horizon_profile'][4].update(H_hor=None)]:
            bad=copy.deepcopy(p); mutate(bad)
            with self.assertRaises(ValueError): normalized(bad,'stjohns')
    def test_north_bracket(self):
        p=self.profiles['stjohns']; n=normalized(p,'stjohns')
        self.assertEqual(n[0],p['response']['outputs']['horizon_profile'][0]['H_hor'])
        t=dict(self.track,azimuth_deg=359)
        r=compare(p,t)
        self.assertEqual((r['bracket_left_deg'],r['bracket_right_deg']),(352.5,0))
        self.assertAlmostEqual(r['interpolated_terrain_deg'],n[352.5]+6.5/7.5*(n[0]-n[352.5]))
    def test_rows_and_unknown(self):
        a=run();self.assertEqual(a,run());self.assertEqual(len(a['rows']),22)
        self.assertEqual({r['site'] for r in a['rows']},{'stjohns','whitbourne'})
        self.assertTrue(all(r['actual_clearance']=='unknown' for r in a['rows']))
    def test_bad_convention(self):
        with self.assertRaises(ValueError): compare(self.profiles['stjohns'],dict(self.track,convention='apparent'))

if __name__=='__main__':unittest.main()
