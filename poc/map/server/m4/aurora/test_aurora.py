import unittest
from m4.aurora import evidence
class Aurora(unittest.TestCase):
    def test_past_and_methods(self):
        for method in ('visual','camera','telescope'):
            r=evidence(None,'2026-12-23T01:30:00Z','2026-12-23T02:40:00Z','2026-12-23T00:00:00Z',method)
            self.assertEqual(len(r['rows']),9)
            self.assertIn('past',r['rows'][0]['reason'])
            self.assertEqual(r['sourceRequests'],0)
    def test_missing(self):
        r=evidence(None,'2026-12-23T01:30:00Z','2026-12-23T01:00:00Z','2026-12-23T00:00:00Z','camera')
        self.assertTrue(all(x['status']=='unavailable' for x in r['rows']))
    def test_malformed(self):
        class Fake:
            def versions(self,**kwargs): return [{'payload':b'{}'}]
        r=evidence(Fake(),'2026-12-23T01:30:00Z','2026-12-23T01:00:00Z','2026-12-23T00:00:00Z','visual')
        self.assertIn('Malformed',r['rows'][0]['reason'])
