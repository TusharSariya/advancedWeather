"""Synthetic create_app endpoint evidence and reusable fixture builder."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from poc.map.server.app import create_app
from poc.map.server.m3.packages import PackageStore

BASE = '/api/extensions/v1/m3_packages'
RUN = '2030-01-01T00:00:00Z'


def build_fixture(root, revision='1', version=1):
    identity = dict(provider='synthetic', run=RUN, leads=[1, 2], field='cloud_total', level='surface', member='deterministic', grid='fixture', revision=revision)
    cells = [dict(index=1, lat=47.56, lon=-52.71, corners=[[-52.8,47.5],[-52.6,47.5],[-52.6,47.6],[-52.8,47.6]], value=25)]
    manifest = dict(schemaVersion=version, rights={'retention_permitted': True}, expires_at=None, source='synthetic', synthetic=True, units='%', issueUtc=RUN, releaseUtc=None, fullReceiptUtc=RUN, attribution='Synthetic', licenseUrl='https://example.invalid', privatePath='/private/hidden', frames=[dict(validUtc=f'2030-01-01T0{i}:00:00Z', file=f'{i}.json', sha256='a'*64, sites={'stjohns':1}) for i in (1,2)])
    return PackageStore(root).put(identity, manifest, {f'{i}.json':json.dumps(cells).encode() for i in (1,2)})['id']


class ApiTests(unittest.TestCase):
    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, M3_STORE=root):
            first = build_fixture(root)
            second = build_fixture(root, '2')
            build_fixture(root, '3', 99)
            client = TestClient(create_app(api_only=True), client=('127.0.0.1', 123))
            self.assertIn({'id':'m3_packages','version':1}, client.get('/api/extensions/v1').json()['features'])
            catalogue = client.get(BASE+'/catalogue')
            self.assertEqual(len(catalogue.json()['packages']),2)
            self.assertNotIn('private', catalogue.text)
            self.assertEqual(len(client.get(f'{BASE}/{first}/times').json()['coverage']['nativeTimes']),2)
            q = dict(run=RUN, validUtc='2030-01-01T01:00:00Z', cutoffUtc=RUN, generation=1)
            point = client.get(f'{BASE}/{first}/point', params={**q,'lat':47.56,'lon':-52.71}).json()
            area = client.get(f'{BASE}/{first}/area', params={**q,'west':-53,'east':-52,'south':47,'north':48}).json()
            self.assertEqual(point['cells'],area['cells'])
            self.assertEqual(point['provenance']['units'],'%')
            latest = client.get(f'{BASE}/{second}/point',params={**q,'generation':2,'validUtc':'2030-01-01T02:00:00Z','lat':47.56,'lon':-52.71}).json()
            committed = [r for r in [latest,point] if r['generation']==2]
            self.assertEqual(committed,[latest])
            for changes in ({'run':'2031-01-01T00:00:00Z'}, {'validUtc':'2030-01-01T03:00:00Z'}, {'cutoffUtc':'2029-01-01T00:00:00Z'}):
                r = client.get(f'{BASE}/{first}/point',params={**q,**changes,'lat':47.56,'lon':-52.71})
                self.assertEqual(r.status_code,404)
                self.assertNotIn(root,r.text)
            self.assertEqual(client.get(BASE+'/private-path/times').status_code,404)
            remote = TestClient(create_app(api_only=True),client=('192.0.2.1',123))
            self.assertEqual(remote.get(BASE+'/catalogue').status_code,403)
            self.assertEqual(client.get('/api/v1/scenes/newfoundland-evening').status_code,503)

if __name__ == '__main__':
    unittest.main()
