import unittest
from m4.aurora.guidance import guidance,bulletins
class Guidance(unittest.TestCase):
    def test_missing_and_future(self):
        g=guidance(None,'2026-12-22T17:28:00Z','2026-12-22T18:00:00Z',now=1798000000)
        self.assertEqual(g['pairs'],[])
        self.assertTrue(all(p['status']=='unavailable' for p in g['products'].values()))
        with self.assertRaises(ValueError):guidance(None,'2099-01-01T00:00:00Z','2099-01-01T01:00:00Z')
    def test_bad_bulletins(self):
        for kind in ('outlook','threeDay'):
            with self.assertRaises((ValueError,TypeError)):bulletins(':Issued: 2026 Dec 22 1230 UTC\n',kind)
    def test_pair_identity_duplicates_and_null(self):
        import json
        class Cache:
            def versions(self,source,**kwargs):
                if 'mag-' not in source and 'wind-' not in source:return []
                rows=[dict(time_tag='2026-12-22T17:00:00',source='SOLAR1',active=True,bt=None,proton_speed=300)]
                if self.duplicate and 'wind-' in source:rows.append(rows[0])
                return [dict(payload=json.dumps(rows).encode(),receipt='2026-12-22T17:01:00Z',digest='fixture',expires=1800000000)]
            duplicate=False
        c=Cache()
        g=guidance(c,'2026-12-22T17:28:00Z','2026-12-22T18:00:00Z',now=1798000000)
        self.assertEqual(g['pairCount'],1)
        self.assertIsNone(g['pairs'][0]['mag']['values']['bt'])
        c.duplicate=True
        g=guidance(c,'2026-12-22T17:28:00Z','2026-12-22T18:00:00Z',now=1798000000)
        self.assertEqual(g['pairCount'],0)
        self.assertEqual(g['products']['wind']['duplicateKeysExcluded'],1)
