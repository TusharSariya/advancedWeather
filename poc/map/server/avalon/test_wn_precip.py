import unittest
from copy import deepcopy
from poc.map.server.avalon.wn_precip import convert, FIELD
class Precipitation(unittest.TestCase):
    def setUp(self):
        self.r=dict(field=FIELD,units='m',statistic='mean',valid='2026-12-23T01:00:00Z',intervalStart='2026-12-23T00:00:00Z',initialization='2026-12-22T00:00:00Z',receipt='2026-12-22T12:00:00Z',sites={'stjohns':0,'whitbourne':1},cells=[dict(index=i,lon=-53,lat=47,value=v) for i,v in enumerate([.0015,0,None,-1,float('nan')])])
    def test_hourly_amount_and_mask(self):
        r=convert(self.r,self.r['valid'])
        self.assertEqual([c['value'] for c in r['cells']],[1.5,0,None,None,None])
        self.assertEqual(r['units'],'mm')
        self.assertEqual(r['statistic'],'provider ensemble mean')
    def test_wrong_product_interval_and_geometry(self):
        for key,value in [('field','imerg_tp_1hr_mean'),('units','mm'),('intervalStart','2026-12-22T00:00:00Z'),('sites',{'stjohns':99})]:
            r=deepcopy(self.r);r[key]=value
            with self.assertRaises(ValueError):convert(r,r['valid'])
if __name__=='__main__':unittest.main()
