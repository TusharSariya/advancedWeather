import copy
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from . import router, raster, validate, point, values
from poc.map.scene.generate import frame

class FieldsTests(unittest.TestCase):
    def test_v1(self):
        for i in range(19):
            raw = frame(i)
            for r in range(256):
                for c in range(256):
                    v = values('A',i,c,r)
                    for name, offset in [('cloud_total',0),('fog',65536)]:
                        expected = raw[offset+r*256+c]
                        self.assertEqual(v[name], None if expected == 255 else expected)
    def test_probes(self):
        p = point('A',6,234,198)['values']
        self.assertEqual([p[k] for k in ['cloud_low','cloud_middle','cloud_high','cloud_total','wind_east','wind_north']], [60,50,10,80,4,0])
        self.assertEqual(point('B',6,234,198)['values']['cloud_total'],30)
        self.assertIsNone(point('A',6,234,198,500)['values']['cloud_middle'])
    def test_determinism_validation(self):
        for scenario in ['A','B']:
            a,b = raster(scenario,6,'cloud_middle')
            raster.cache_clear()
            self.assertEqual((a,b),raster(scenario,6,'cloud_middle'))
            for key,value in [('unit','bad'),('range',[-1,200]),('grid',dict(a['grid'], order='column-major'))]:
                bad = copy.deepcopy(a); bad[key] = value
                with self.assertRaises(ValueError): validate(bad,b)
            with self.assertRaises(ValueError): validate(a,b[:-1])
    def test_routes(self):
        app = FastAPI(); app.include_router(router)
        client = TestClient(app)
        self.assertEqual(len(client.get('/series/A?c=234&r=198').json()),19)
        self.assertEqual(len(client.get('/profile/A/6?c=234&r=198').json()),3)
        for path in ['/point/C/6?c=0&r=0','/point/A/19?c=0&r=0','/point/A/6?c=256&r=0','/slice/A/6/invalid','/point/A/6?c=0&r=0&level=42']:
            self.assertEqual(client.get(path).status_code,422)
