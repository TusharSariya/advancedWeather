"""Synthetic route projection and optional read-only retained replay checks."""
import os
import time
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient
from poc.map.server.app import create_app

from . import range_cache


class MemberReplay(TestCase):
    endpoint = '/avalon/members/profile'
    field = 'total_cloud_cover'

    def setUp(self):
        self.client = TestClient(create_app())
        self.selection = dict(cache='expanded', run=range_cache.MEMBER_RUN, revision='a' * 64,
                              cutoff=range_cache.MEMBER_RUN, cellIds=list(range_cache.MEMBER_CELLS),
                              field=self.field, member=63, statistic='member',
                              start=range_cache.MEMBER_START, end=range_cache.MEMBER_START)

    def test_member_mask_mean_and_expiry(self):
        values = [[[[m / 64, .25]]] for m in range(64)]
        gaps = [[[[None, None]]] for _ in range(64)]
        values[63][0][0][1] = None
        gaps[63][0][0][1] = 'native_mask'
        fixture = dict(valid=[self.selection['start']], values=values, gap_reasons=gaps,
                       units={self.field: '1'}, expires=time.time() + 60, parents=['PRIVATE'])
        with patch.object(range_cache, 'query_member_paths', return_value=fixture) as query:
            response = self.client.post(self.endpoint, json=self.selection)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            self.assertNotIn('PRIVATE', response.text)
            self.assertEqual(response.json()['units'], '1')
            first, second = response.json()['frames'][0]['samples']
            self.assertEqual(first['value'], 63 / 64)
            self.assertIsNone(second['value'])
            self.assertEqual(second['reason'], 'native_mask')
            self.assertEqual(query.call_args.kwargs['revision'], self.selection['revision'])
            self.assertEqual(query.call_args.kwargs['cutoff'], self.selection['cutoff'])

            mean = self.client.post(self.endpoint, json=self.selection | {'statistic': 'mean'}).json()
            first, second = mean['frames'][0]['samples']
            self.assertEqual(first['value'], 31.5 / 64)
            self.assertEqual(second['reason'], 'incomplete_ensemble')

            fixture['expires'] = time.time() - 1
            expired = self.client.post(self.endpoint, json=self.selection).json()['frames'][0]['samples']
            self.assertTrue(all(s['value'] is None and s['reason'] == 'expired_parent' for s in expired))

    def test_no_nonlocal_or_coordinate_requests(self):
        with patch.object(range_cache, 'query_member_paths') as reader:
            for extra in ({'latitude': 0}, {'cellIds': [0]}, {'member': True}, {'revision': 'latest'},
                          {'cutoff': '2037-12-22T00:00:00Z'}, {'field': 'humidity'}):
                self.assertEqual(self.client.post(self.endpoint, json=self.selection | extra).status_code, 400)
            self.assertEqual(self.client.post(self.endpoint+'?lat=0', json=self.selection).status_code, 400)
            self.assertEqual(self.client.post(self.endpoint, json=self.selection,
                                              headers={'Origin': 'https://other.example'}).status_code, 403)
            other = TestClient(create_app(), client=('192.0.2.1', 1234))
            self.assertEqual(other.post(self.endpoint, json=self.selection).status_code, 403)
            self.assertEqual(other.get('/avalon/members/coverage').status_code, 403)
            self.assertEqual(self.client.post(self.endpoint, json={'extra': 'x' * 512}).status_code, 413)
            reader.assert_not_called()

    @skipUnless(os.environ.get('AVALON_RETAINED_MEMBER_CHECK') == '1', 'requires owner-local retained caches')
    def test_retained_paths_match_decoded_native_reader(self):
        from m4.wn3 import FIELDS, summary
        from m4.wn3.expanded import ExpandedIndex
        from m4.wn3.native import extract_native
        from m4.aurora import Reader

        reader = Reader(range_cache.CAMPAIGN_CACHE)
        with patch.object(summary, 'campaign_cache', return_value=reader):
            result = summary.view(range_cache.REPLAY_START, self.field, 'mean')
        self.assertTrue(result['status'] == 'available')
        coverage = self.client.get('/avalon/members/coverage').json()['snapshots']
        original, = (s for s in coverage if s['cache'] == 'original')
        expanded, = (s for s in coverage if s['cache'] == 'expanded' and len(s['leads']) == 360)
        native = extract_native(cache=reader)
        with ExpandedIndex() as index:
            for field in FIELDS:
                for snapshot in (original, expanded):
                    selection = self.selection | {k:snapshot[k] for k in ('cache','run','revision','cutoff')}
                    selection |= dict(field=field, start=range_cache.REPLAY_START, end=range_cache.MEMBER_END)
                    result = self.client.post(self.endpoint, json=selection)
                    self.assertEqual(result.status_code, 200)
                    profile = result.json()
                    self.assertEqual(len(profile['frames']), 4)
                    if snapshot is expanded:
                        expected = index.query(run=selection['run'], revision=selection['revision'],
                                               cutoff=selection['cutoff'], fields=[field],
                                               cell_ids=selection['cellIds'], start=selection['start'],
                                               end=selection['end'])
                    else:
                        self.assertTrue(all(s['reason']=='block_not_indexed' for s in profile['frames'][0]['samples']))
                    for i, frame in enumerate(profile['frames'][1:], 1):
                        for j, sample in enumerate(frame['samples']):
                            if snapshot is expanded:
                                value = expected['values'][63][i][0][j]
                            else:
                                y, x = native['sites'][('st-johns', 'whitbourne')[j]]
                                value = float(native['arrays'][field][63, i-1, y, x])
                            self.assertTrue(not sample['masked'] and sample['value'] == value,
                                            'Member profile disagrees with decoded value')
