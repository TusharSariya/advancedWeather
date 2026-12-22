import unittest
from m4.aurora import evidence
class Aurora(unittest.TestCase):
    def test_past_and_methods(self):
        for method in ('visual','camera','telescope'):
            r=evidence(None,'2026-12-23T01:30:00Z','2026-12-23T02:40:00Z','2026-12-23T00:00:00Z',method,now=1798080000)
            self.assertEqual(len(r['rows']),9)
            self.assertIn('past',r['rows'][0]['reason'])
            self.assertEqual(r['sourceRequests'],0)
    def test_missing(self):
        r=evidence(None,'2026-12-23T01:30:00Z','2026-12-23T01:00:00Z','2026-12-23T00:00:00Z','camera',now=1798080000)
        self.assertTrue(all(x['status']=='unavailable' for x in r['rows']))
    def test_malformed(self):
        class Fake:
            def versions(self,**kwargs): return [{'payload':b'{}'}]
        r=evidence(Fake(),'2026-12-23T01:30:00Z','2026-12-23T01:00:00Z','2026-12-23T00:00:00Z','visual',now=1798080000)
        self.assertIn('Malformed',r['rows'][0]['reason'])
    def test_future_cutoff(self):
        with self.assertRaises(ValueError):
            evidence(None,'2026-12-22T16:25:00Z','2026-12-22T15:10:00Z','2099-01-01T00:00:00Z','visual')
    def test_actual_now_expiry_and_late_receipt(self):
        import tempfile, time
        from pathlib import Path
        from m4.cache import Cache,Key
        from m4.aurora import Reader
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'cache.sqlite'
            writer=Cache(path)
            now=time.time()
            key=Key('swpc-ovation','2026-12-22T15:03:00Z','2026-12-22T16:25:00Z','fixture','deterministic','aurora','ionosphere','global-grid','global')
            writer.acquire(key,rights={'store':True,'free':True},expires=now+60,fetch=lambda:b'{}')
            reader=Reader(path)
            before=path.read_bytes()
            r=evidence(reader,key.valid,'2026-12-22T15:10:00Z','2026-12-22T15:09:00Z','visual',now=now+120)
            self.assertEqual(r['rows'][0]['status'],'unavailable')
            self.assertEqual(before,path.read_bytes())
            r=evidence(reader,key.valid,'2026-12-22T15:10:00Z','2026-12-22T15:09:00Z','visual',now=now)
            self.assertEqual(r['rows'][0]['status'],'unavailable')
    def test_setup_before_cutoff(self):
        with self.assertRaises(ValueError):
            evidence(None,'2026-12-22T16:25:00Z','2026-12-22T15:00:00Z','2026-12-22T15:10:00Z','visual')

    def test_grid_integrity_and_points(self):
        import json
        data={'Observation Time':'2026-12-22T15:03:00Z','Forecast Time':'2026-12-22T16:25:00Z',
              'coordinates':[[lon,lat,0] for lon in range(360) for lat in range(-90,91)]}
        class Fixture:
            def versions(self,**kwargs):
                return [dict(payload=json.dumps(data).encode(),rights={'source_receipt':'2026-12-22T15:09:42Z'},expires=1798100000,receipt='2026-12-22T15:09:51Z',key={'initialization':'2026-12-22T15:03:00Z','release':None},digest='synthetic')]
        def read():
            return evidence(Fixture(),data['Forecast Time'],'2026-12-22T15:10:00Z','2026-12-22T15:10:00Z','camera')['rows'][0]
        self.assertEqual([(a['longitude'],a['latitude']) for a in read()['anchors']],[(307,48),(306,47)])
        grid=read()['regional']
        self.assertEqual(len(grid),272)
        self.assertEqual(grid[0],dict(longitude=-60,latitude=42,nativeIntensity=0))
        self.assertEqual(grid[-1],dict(longitude=-45,latitude=58,nativeIntensity=0))
        data['coordinates'].pop()
        self.assertIn('Malformed',read()['reason'])
        data['coordinates'].append(data['coordinates'][0])
        self.assertIn('Malformed',read()['reason'])
        data['coordinates'][-1]=[359,90.5,0]
        self.assertIn('Malformed',read()['reason'])
        data['coordinates'][-1]=None
        self.assertIn('Malformed',read()['reason'])
