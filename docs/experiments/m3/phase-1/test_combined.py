"""Synthetic #355 combined trace; real local package, cutoff and API implementations."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from poc.map.server.app import create_app
from poc.map.server.m3.packages import PackageStore
from poc.map.server.m3.cutoff import CutoffStore
from poc.map.server.m3.budget import Budget, BudgetError, Route, FakeTransport

RUN = '2027-01-09T23:00:00Z'
MIDNIGHT = '2027-01-10T00:00:00Z'
LATER = '2027-01-10T00:15:00Z'
VALID = '2027-01-10T01:00:00Z'
BASE = '/api/extensions/v1/m3_packages'


class Combined(unittest.TestCase):
    def test_freeze_api_and_offline_reopen(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, M3_STORE=root):
            store = PackageStore(root)
            selector = dict(provider='synthetic', run=RUN, leads=[2], field='cloud_total', level='surface', member='deterministic', grid='fixture')
            def put(revision, receipt, value):
                cells = [dict(index=i, lat=lat, lon=lon, corners=[[lon-.05,lat-.05],[lon+.05,lat-.05],[lon+.05,lat+.05],[lon-.05,lat+.05]], value=v) for i,lat,lon,v in [(1,47.56,-52.71,value),(2,47.42,-53.55,None)]]
                cells.append(dict(cells[1], index=3, missingReason='missing_value'))
                manifest = dict(schemaVersion=1, source='synthetic', synthetic=True, units='%', rights={'retention_permitted':True}, expires_at=None, issueUtc=RUN, releaseUtc=None, fullReceiptUtc=receipt, frames=[dict(validUtc=VALID,file='002.json',sha256='a'*64,sites={'stjohns':1,'whitbourne':2})])
                return store.put(dict(selector,revision=revision),manifest,{'002.json':json.dumps(cells).encode()})['id']
            a = put('A','2027-01-09T23:55:00Z',25)
            frozen = CutoffStore(store).freeze(MIDNIGHT,'original',selector)
            b = put('B','2027-01-10T00:10:00Z',75)
            checked = CutoffStore(store).freeze(MIDNIGHT,'audit',selector)
            self.assertEqual(frozen['selected']['packageId'],a)
            self.assertEqual(checked['selected']['packageId'],a)
            self.assertEqual(checked['excluded'],[{'packageId':b,'reason':'received after cutoff'}])
            later = CutoffStore(store).freeze(LATER,'original',selector)
            self.assertEqual(later['selected']['packageId'],b)
            # In-process ASGI requests do not open a listening server.
            with TestClient(create_app(api_only=True),client=('127.0.0.1',123)) as client:
                with patch('socket.socket.connect',side_effect=AssertionError('external network forbidden')):
                    def point(pid,cutoff,lat=47.56,lon=-52.71):
                        return client.get(f'{BASE}/{pid}/point',params=dict(run=RUN,validUtc=VALID,cutoffUtc=cutoff,generation=1,lat=lat,lon=lon))
                    self.assertEqual(point(b,MIDNIGHT).status_code,404)
                    for pid,cutoff,value in [(a,MIDNIGHT,25),(b,LATER,75)]:
                        response=point(pid,cutoff)
                        self.assertEqual(response.status_code,200)
                        body=response.json()
                        p=PackageStore(root).get(pid)
                        self.assertEqual(body['cells'][0]['value'],value)
                        self.assertEqual(body['provenance']['source'],p['identity']['provider'])
                        self.assertEqual(body['provenance']['units'],p['manifest']['units'])
                        self.assertEqual(body['provenance']['validUtc'],VALID)
                        self.assertEqual(body['sites'],{'stjohns':1,'whitbourne':2})
                        missing=point(pid,cutoff,47.42,-53.55).json()
                        self.assertIsNone(missing['cells'][0]['value'])
                        self.assertEqual(missing['coverage']['missingCount'],1)
                        self.assertEqual(missing['cells'][0]['missingReason'],'masked_cell')
                        self.assertIsNone(body['cells'][0]['missingReason'])
                        area=client.get(f'{BASE}/{pid}/area',params=dict(run=RUN,validUtc=VALID,cutoffUtc=cutoff,generation=1,west=-54,east=-52,south=47,north=48)).json()
                        self.assertEqual(area['cells'][2]['missingReason'],'missing_value')
                    reopened=CutoffStore(PackageStore(root)).reopen(MIDNIGHT,'original')
                    self.assertEqual(reopened,frozen)
                    self.assertEqual(point(a,MIDNIGHT).json()['cells'][0]['value'],25)
            print('TRACE: A 23:55Z -> midnight A; B 00:10Z excluded; 00:15Z B; restart midnight A; API 25/75/25')

    def test_unknown_policy_zero_requests(self):
        for permission,price in [(True,'unknown'),(None,'free')]:
            budget=Budget([Route('synthetic.invalid','/',permission,price,'synthetic evidence')])
            transport=FakeTransport([])
            with self.assertRaises(BudgetError):
                budget.fetch('https://synthetic.invalid/data',transport)
            self.assertEqual((budget.reserved,transport.calls,budget.bytes),(0,0,0))


if __name__ == '__main__':
    unittest.main()
