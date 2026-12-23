"""Synthetic profile fixtures and bounded loopback request checks."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from poc.map.server.app import create_app
from . import cell_profile as api, geometry
from .test_geometry import WN_GRID, wn_frame
from .timeline_index import stamp, utc


class Profiles(TestCase):
    def setUp(self):
        api._layer_cache.clear()
        api._profile_cache.clear()
        api.cell_columns.cache_clear()
        self.addCleanup(api.cell_columns.cache_clear)
        registry = patch.dict(geometry._payloads, clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        frame = wn_frame()
        geometry.frame_grid_version('wn', 'cloud', frame)
        self.start = stamp('2026-12-22T00:00:00Z')
        self.now = self.start.timestamp() + 60
        self.steps = [utc(self.start + timedelta(hours=n)) for n in range(363)]
        self.expiry = self.now + 365 * 3600
        self.fixture = dict(frame, initialization=self.steps[0], receipt=self.steps[0],
                            source='WeatherNext 3', statistic='provider mean',
                            expires=self.expiry, units='%')
        self.fingerprint = self.enterContext(patch.object(api, 'fingerprint', return_value=(1,)))
        self.clock = self.enterContext(patch.object(api.time, 'time', return_value=self.now))
        self.enterContext(patch.object(api, 'catalogue', return_value={
            'steps': self.steps, 'records': [{'expires': utc(self.start + timedelta(days=22))}],
        }))

    def read(self, model, field, valid, **kwargs):
        if valid == self.steps[1]:
            return self.fixture | {'valid': valid}
        return {'why': 'No retained frame'}

    def test_coalescing_reselection_and_363_exact_slots(self):
        with patch.object(api, 'grid_at', side_effect=self.read) as read, \
                ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(lambda cell: api.cell_profile('wn', 'cloud', WN_GRID, cell),
                                       [298, 297, 298, 0]))
        self.assertEqual([f['valid'] for f in results[0]['frames']], self.steps)
        self.assertEqual(results[0]['frames'][1]['value'], 0)
        self.assertEqual(results[2]['frames'][1]['status'], 'available')
        self.assertEqual(results[3]['frames'][1]['status'], 'masked_cell')
        self.assertEqual(results[3]['frames'][1]['receipt'], self.steps[0])
        self.assertEqual(results[3]['frames'][2]['status'], 'missing_frame')
        self.assertEqual(read.call_count, 363)
        self.assertNotIn('cells', results[0]['frames'][1])

    def test_fingerprint_and_expiry_replace_stale_values(self):
        self.steps[:] = self.steps[:2]
        with patch.object(api, 'grid_at', side_effect=self.read) as read:
            first = api.cell_profile('wn', 'cloud', WN_GRID, 298)
            self.fingerprint.return_value = (2,)
            second = api.cell_profile('wn', 'cloud', WN_GRID, 298)
            self.clock.return_value = self.expiry
            third = api.cell_profile('wn', 'cloud', WN_GRID, 298)
        self.assertEqual(first['frames'], second['frames'])
        self.assertEqual(third['frames'][1]['status'], 'expired')
        self.assertIsNone(third['frames'][1]['value'])
        self.assertEqual(read.call_count, 6)

    def test_windows_and_version_switch(self):
        frame = dict(self.fixture, valid=self.steps[1], intervalStart=self.steps[0],
                     intervalEnd=self.steps[1], units='mm')
        self.assertEqual(api._qualification(frame, self.steps[1], 'precipitation', self.now), 'available')
        self.assertEqual(api._qualification(dict(frame, intervalStart=self.steps[1]),
                                           self.steps[1], 'precipitation', self.now), 'invalid_interval')
        self.assertEqual(api._qualification(dict(frame, parentReceipts=[self.steps[5]]),
                                           self.steps[1], 'precipitation', self.now), 'after_cutoff')
        layer = api.Layer(self.expiry, [(dict(valid=self.steps[1], gridVersion='prior-grid'), [0.])])
        self.assertEqual(api._project(layer, WN_GRID, 0, 'cloud')[0]['status'], 'identity_mismatch')

    def test_invalid_client_input_does_not_read_profile(self):
        client = TestClient(create_app())
        body = dict(model='wn', field='cloud', gridVersion=WN_GRID, cellId=298)
        with patch.object(api, '_build_layer') as build:
            for update in ({'gridVersion': '../../private'}, {'cellId': 999999},
                           {'cellId': True}, {'model': 'hr'}, {'coordinates': [0, 0]}):
                self.assertEqual(client.post('/profile', json=body | update).status_code, 400)
            self.assertEqual(client.post('/profile', json=body, headers={'Origin': 'https://other.example'}).status_code, 403)
            self.assertEqual(TestClient(create_app(), client=('192.0.2.1', 1234))
                             .post('/profile', json=body).status_code, 403)
            self.assertEqual(client.post('/profile', json=body, headers={'sec-fetch-site': 'cross-site'}).status_code, 403)
            self.assertEqual(client.post('/profile?x=0', json=body).status_code, 400)
            self.assertEqual(client.post('/profile', json={'oversize': 'a' * 512}).status_code, 413)
            self.assertEqual(client.post('/profile', headers={'Content-Type': 'application/json'},
                                         content=iter([b' ' * 200, b' ' * 200])).status_code, 413)
            build.assert_not_called()

    def test_post_valid_profile_and_get_remains_compatible(self):
        client = TestClient(create_app())
        body = dict(model='wn', field='cloud', gridVersion=WN_GRID, cellId=298)
        with patch.object(api, 'grid_at', side_effect=self.read):
            response = client.post('/profile', json=body, headers={'Origin': 'http://testserver'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(response.json()['frames'][1]['value'], 0)
        town_response = dict(model='wn', field='cloud', frames=[dict(values=[0, None])])
        with patch('poc.map.server.avalon.point_profile.profile', return_value=town_response):
            self.assertEqual(client.get('/profile?model=wn&field=cloud').json(), town_response)
