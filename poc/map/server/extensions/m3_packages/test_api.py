"""Synthetic create_app endpoint evidence and reusable fixture builder."""
import copy
import json
import os
from pathlib import Path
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
    def test_missing_reason_projection(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, M3_STORE=root):
            store = PackageStore(root)
            base = store.get(build_fixture(root))
            client = TestClient(create_app(api_only=True), client=('127.0.0.1', 123))
            cases = [(25, '/private/hidden', None), (None, 'masked_cell', 'masked_cell'),
                     (None, 'missing_value', 'missing_value'), (None, 'outside_coverage', 'outside_coverage'),
                     (None, None, 'masked_cell'), (None, '/private/hidden', 'masked_cell'),
                     (None, {'private': 'hidden'}, 'masked_cell')]
            for ordinal, (value, reason, expected) in enumerate(cases, 2):
                cells = json.loads(base['files']['1.json'])
                cells[0].update(value=value)
                if reason is not None:
                    cells[0]['missingReason'] = reason
                payload = json.dumps(cells).encode()
                package_id = store.put({**base['identity'], 'revision': str(ordinal)}, base['manifest'], {'1.json': payload, '2.json': payload})['id']
                query = dict(run=RUN, validUtc='2030-01-01T01:00:00Z', cutoffUtc=RUN, generation=1)
                for route, spatial in [('point', {'lat':47.56,'lon':-52.71}), ('area', {'west':-53,'east':-52,'south':47,'north':48})]:
                    response = client.get(f'{BASE}/{package_id}/{route}', params={**query, **spatial})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()['cells'][0]['missingReason'], expected)
                    self.assertNotIn('private', response.text)
                    self.assertEqual(response.json()['coverage']['missingCount'], int(value is None))

    def test_identity_and_chronology(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, M3_STORE=root):
            store = PackageStore(root)
            base = store.get(build_fixture(root))
            client = TestClient(create_app(api_only=True), client=('127.0.0.1', 123))
            def publish(change, ordinal):
                identity = copy.deepcopy(base['identity'])
                manifest = copy.deepcopy(base['manifest'])
                identity['revision'] = str(ordinal)
                change(identity, manifest)
                return store.put(identity, manifest, base['files'])['id']
            mutations = [
                lambda i,m: m['frames'][0].update(validUtc='2031-01-01T01:00:00Z'),
                lambda i,m: m['frames'][1].update(file='1.json'),
                lambda i,m: m['frames'][0].update(file='absent.json'),
                lambda i,m: m.update(issueUtc='2029-01-01T00:00:00Z'),
                lambda i,m: m.update(issueUtc=None, fullReceiptUtc='2029-01-01T00:00:00Z'),
                lambda i,m: m.update(issueUtc='2030-01-01T00:30:00Z'),
                lambda i,m: m.update(releaseUtc='2029-01-01T00:00:00Z'),
                lambda i,m: m['frames'][0].update(run='2031-01-01T00:00:00Z'),
                lambda i,m: m['frames'][0].update(revision='wrong'),
            ]
            for ordinal, mutate in enumerate(mutations, 2):
                package_id = publish(mutate, ordinal)
                self.assertEqual(client.get(f'{BASE}/{package_id}/times').status_code, 404)
            def sparse(i,m):
                i['leads'] = [1,3]
                m['frames'][1]['validUtc'] = '2030-01-01T03:00:00Z'
                m.update(issueUtc='2030-01-01T00:10:00Z', releaseUtc='2030-01-01T00:20:00Z', fullReceiptUtc='2030-01-01T00:30:00Z')
            valid = publish(sparse, 20)
            self.assertEqual(client.get(f'{BASE}/{valid}/times').status_code, 200)
            null_issue = publish(lambda i,m: m.update(issueUtc=None), 21)
            self.assertEqual(client.get(f'{BASE}/{null_issue}/times').status_code, 200)
            q = dict(run=RUN, revision='wrong', validUtc='2030-01-01T01:00:00Z', cutoffUtc=RUN, generation=1, lat=47.56, lon=-52.71)
            self.assertEqual(client.get(f'{BASE}/{base["id"]}/point', params=q).status_code,404)

    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, M3_STORE=root):
            first = build_fixture(root)
            second = build_fixture(root, '2')
            build_fixture(root, '3', 99)
            client = TestClient(create_app(scene_dir=Path(root) / 'absent-scene', api_only=True), client=('127.0.0.1', 123))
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
            remote = TestClient(create_app(scene_dir=Path(root) / 'absent-scene', api_only=True),client=('192.0.2.1',123))
            self.assertEqual(remote.get(BASE+'/catalogue').status_code,403)
            self.assertEqual(client.get('/api/v1/scenes/newfoundland-evening').status_code,503)

if __name__ == '__main__':
    unittest.main()
