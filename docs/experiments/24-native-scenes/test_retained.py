import json
from pathlib import Path
import unittest
from comparison import build, shift

class Retained(unittest.TestCase):
    def test_native_metadata_and_reproduction(self):
        p=Path(__file__).parent
        objects=json.loads((p/'native-evidence.json').read_text())['objects']
        self.assertEqual(len(objects),9)
        for o in objects:
            self.assertEqual(o['metadata']['platform_ID'],'G19')
            self.assertEqual(len(o['grid_5x5']),5)
            self.assertEqual(o['site']['dqf'],0)
            self.assertLess(o['metadata']['time_coverage_start'],o['metadata']['time_coverage_end'])
            self.assertIn('?generation=',o['source'])
        self.assertEqual(build(objects),json.loads((p/'comparisons.json').read_text()))
        m=objects[0]['projection']
        self.assertLess(shift(47.56,-52.71,0,m)['local_horizontal_km'],1e-8)
        self.assertLess(shift(0,m['longitude_of_projection_origin'],2000,m)['local_horizontal_km'],1e-8)
        self.assertGreater(shift(47.56,-52.71,10000,m)['local_horizontal_km'],shift(47.56,-52.71,2000,m)['local_horizontal_km'])

    def test_invalid_height_and_joins_fail_closed(self):
        import copy
        p=Path(__file__).parent
        original=json.loads((p/'native-evidence.json').read_text())['objects']
        for field,value in [('value',None),('value',float('nan')),('value',-1),('dqf',None),('dqf',1)]:
            objects=copy.deepcopy(original)
            next(o for o in objects if o['field']=='HT')['site'][field]=value
            with self.assertRaises(ValueError):build(objects)
        for mutation in ('units','platform','projection','start','duplicate','missing','acm_quality','acm_flags','ht_quality'):
            objects=copy.deepcopy(original)
            ht=next(o for o in objects if o['field']=='HT')
            acm=next(o for o in objects if o['field']=='ACM')
            if mutation=='units':ht['units']='km'
            elif mutation=='platform':ht['metadata']['platform_ID']='G18'
            elif mutation=='projection':ht['projection']['semi_major_axis']+=1
            elif mutation=='start':ht['metadata']['time_coverage_start']='2026-12-20T00:00:00Z'
            elif mutation=='duplicate':objects[0]=copy.deepcopy(objects[1])
            elif mutation=='missing':objects.pop()
            elif mutation=='acm_quality':acm['quality']['flag_meanings']='bad'
            elif mutation=='acm_flags':acm['flags']['flag_values']=[3,2,1,0]
            elif mutation=='ht_quality':ht['quality']['flag_meanings']='bad'
            with self.assertRaises(ValueError,msg=mutation):build(objects)
