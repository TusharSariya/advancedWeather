import copy
import math
import time
import unittest
from unittest.mock import patch
from poc.map.server.avalon import wn_humidity as w

def fixture():
    return dict(members=list(range(64)),leads=[25,26,27],expires=time.time()+60,initialization='2026-12-22T00:00:00Z',receipt='2026-12-22T10:00:00Z',cells=[dict(index=i,lat=48.5-i//26*.1,lon=-54.5+i%26*.1) for i in range(546)],fields={k:[[[v]*546 for h in range(3)] for m in range(64)] for k,v in [('temperature_2m',293.15),('dewpoint_temperature_2m',283.15)]})

class Humidity(unittest.TestCase):
    def test_formula(self):
        for t in [238.15,273.15,308.15]: self.assertAlmostEqual(w.rh(t,t),100)
        self.assertAlmostEqual(w.rh(293.15,283.15),52.51165450423614)
        for t,d in [(273.15,274.15),(200,190),(float('nan'),270),(True,270),(270,None)]: self.assertIsNone(w.rh(t,d))
    def test_member_first(self):
        p=fixture()
        for m in range(32):p['fields']['dewpoint_temperature_2m'][m][0][0]=273.15
        r=w.project(p,'humidity','2026-12-23T01:00:00Z')
        expected=(w.rh(293.15,273.15)+w.rh(293.15,283.15))/2
        self.assertAlmostEqual(r['cells'][0]['value'],expected)
        self.assertNotAlmostEqual(expected,w.rh(293.15,278.15))
        self.assertEqual(len(r['cells']),546)
        self.assertEqual(w.project(p,'temperature','2026-12-23T01:00:00Z')['cells'][0]['value'],293.15)
    def test_masks_and_invalid_structure(self):
        p=fixture();p['fields']['dewpoint_temperature_2m'][0][0][0]=None
        self.assertIsNone(w.project(p,'humidity','2026-12-23T01:00:00Z')['cells'][0]['value'])
        for mutate in [lambda p:p.update(expires=0),lambda p:p['members'].reverse(),lambda p:p['cells'][0].update(lat=1),lambda p:p['fields']['temperature_2m'].pop()]:
            q=fixture();mutate(q)
            with self.assertRaises(ValueError):w.project(q,'humidity','2026-12-23T01:00:00Z')
        with self.assertRaises(ValueError):w.project(fixture(),'humidity','2026-12-23T00:00:00Z')
    def test_missing_store(self):
        with patch.object(w,'Reader',side_effect=OSError):self.assertIn('why',w.grid('humidity',1))
        self.assertIn('why',w.grid('humidity',True))
