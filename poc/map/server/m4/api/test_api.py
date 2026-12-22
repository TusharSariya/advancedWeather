import unittest
import tempfile
import time
import json
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from m4.cache import Cache, Key
from m4.api import read, ReadOnlyCache
from extensions.m4_api import router

class Tests(unittest.TestCase):
    def test_cache_revision_cutoff_and_redaction(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'cache.sqlite'
            cache = Cache(path)
            key = Key('hrdps','2026-01-01T00:00:00Z','2026-01-02T00:00:00Z','r1','control','TCDC','surface','native','nl')
            rights = dict(store=True,free=True,display_schema='m4-weather-v1')
            payload = json.dumps(dict(units='%',cells=[dict(index=0,lat=47.56,lon=-52.71,value=50,private='secret')],sites=dict(stjohns=0),private='secret')).encode()
            first = cache.acquire(key,rights=rights,expires=time.time()+3600,fetch=lambda:payload)
            later = replace(key,revision='r2')
            cache.acquire(later,rights=rights,expires=time.time()+3600,fetch=lambda:payload)
            before = path.read_bytes()
            result = read(key,first['receipt'],ReadOnlyCache(path))
            self.assertEqual(result['cells'][0]['value'],50)
            self.assertNotIn('secret',json.dumps(result))
            with self.assertRaises(ValueError): read(later,first['receipt'],ReadOnlyCache(path))
            with self.assertRaises(ValueError): read(key,first['receipt'],ReadOnlyCache(path),now=time.time()+7200)
            self.assertEqual(before,path.read_bytes())
    def test_concurrent_invalid_http(self):
        from concurrent.futures import ThreadPoolExecutor
        app=FastAPI(); app.include_router(router)
        client=TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',1234))
        with ThreadPoolExecutor(max_workers=4) as pool:
            codes=list(pool.map(lambda n: client.get('/point',params=dict(packageId='invalid',run='2026-01-01T00:00:00Z',revision=str(n),validUtc='2026-01-02T00:00:00Z',cutoffUtc='2026-01-01T00:00:00Z',generation=n,site='stjohns')).status_code,range(12)))
        self.assertEqual(codes,[404]*12)

    def test_selected_point_types(self):
        from extensions.m4_api import selected, town
        fixture={'provenance':{'revision':'r1'},'cells':[{'index':1,'value':None}], 'sites':{'stjohns':1},'generation':4}
        with patch('extensions.m4_api.slice_read',return_value=fixture):
            result=selected('id','run','r1','valid','cutoff',4)
            self.assertIsInstance(result,dict)
            self.assertEqual(result['selection']['generation'],4)
            point=town(result,'stjohns')
            self.assertIsInstance(point['cells'],list)
            self.assertEqual(point['coverage']['missingCount'],1)
        with patch('extensions.m4_api.slice_read',return_value={'provenance':{'revision':'r2'}}):
            with self.assertRaises(ValueError): selected('id','run','r1','valid','cutoff',4)

    def test_http(self):
        app=FastAPI(); app.include_router(router)
        client=TestClient(app,base_url='http://127.0.0.1',client=('127.0.0.1',1234))
        self.assertEqual(client.get('/layers').status_code,200)
        self.assertIn(client.get('/budget').json()['status'], ('available','unknown'))
        self.assertEqual(client.get('/budget',headers={'origin':'https://evil.example'}).status_code,403)
        self.assertEqual(client.get('/coverage',params={'packageId':'../../private'}).status_code,404)
        self.assertEqual(client.post('/preflight').status_code,405)

if __name__=='__main__': unittest.main()
