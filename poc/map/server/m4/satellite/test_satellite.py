import unittest
from m4.satellite import evidence
class RetainedTests(unittest.TestCase):
    def test_actual_retained_values(self):
        data=evidence()
        self.assertEqual(data['sourceRequests'],0)
        self.assertEqual(len(data['objects']),9)
        self.assertEqual({o['field'] for o in data['objects']},{'CMI','ACM','HT'})
        self.assertAlmostEqual(data['objects'][0]['site']['value'],241.40970335900784)
        for obj in data['objects']:
            self.assertEqual(len(obj['grid_5x5']),5)
            self.assertTrue(obj['receipt'])
    def test_expired_cache(self):
        from unittest.mock import patch
        with patch('time.time', return_value=99999999999), self.assertRaises(ValueError):
            evidence()

    def test_pixel_footprints(self):
        data=evidence()
        for obj in data['objects']:
            for row in obj['grid_5x5']:
                for cell in row:
                    corners=cell['corners']
                    self.assertEqual(corners[0],corners[-1])
                    lat,lon=cell['lat_lon']
                    self.assertLess(min(c[0] for c in corners),lon)
                    self.assertGreater(max(c[0] for c in corners),lon)
                    self.assertLess(min(c[1] for c in corners),lat)
                    self.assertGreater(max(c[1] for c in corners),lat)
    def test_import_isolation_and_concurrency(self):
        import sys
        from concurrent.futures import ThreadPoolExecutor
        paths = sys.path[:]
        modules = {name: sys.modules.get(name) for name in ('decode','comparison','navigation')}
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: evidence(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(sys.path, paths)
        self.assertEqual({name: sys.modules.get(name) for name in modules}, modules)
