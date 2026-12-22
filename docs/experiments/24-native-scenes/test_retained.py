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
