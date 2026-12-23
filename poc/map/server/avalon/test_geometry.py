"""Offline registry and HTTP checks using synthetic values on the WN3 grid."""

from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from . import geometry


WN_GRID = 'avalon-wn3-res-0p1-v1'
FRAME_PATH = '/frame?model=wn&field=cloud&valid=' + geometry.PROBE_VALID


def wn_frame():
    cells = []
    for i in range(546):
        lon = -54.5 + (i % 26) * .1
        lat = 48.5 - (i // 26) * .1
        corners = [[lon - .05, lat - .05], [lon + .05, lat - .05],
                   [lon + .05, lat + .05], [lon - .05, lat + .05]]
        cells.append(dict(index=i, lon=lon, lat=lat, corners=corners, value=None if i == 0 else 0))
    return dict(cells=cells)


class GeometryTest(TestCase):
    def setUp(self):
        registry = patch.dict(geometry._payloads, clear=True)
        registry.start()
        self.addCleanup(registry.stop)

    def test_native_geometry_is_independent_of_mask_and_input_order(self):
        frame = wn_frame()
        self.assertEqual(geometry.frame_grid_version('wn', 'cloud', frame), WN_GRID)
        frame['cells'].reverse()
        for cell in frame['cells']:
            cell['value'] = None
            cell['lon'] += 360
            for corner in cell['corners']:
                corner[0] += 360
        self.assertEqual(geometry.frame_grid_version('wn', 'precipitation', frame), WN_GRID)
        self.assertIsNone(geometry.frame_grid_version('hr', 'precipitation', frame))

    def test_wrong_or_incomplete_footprint_is_unversioned(self):
        for replacement in ({'corners': None}, {'index': 1}, {'lat': float('nan')}, {'lat': 48.51}):
            with self.subTest(replacement=replacement):
                frame = wn_frame()
                frame['cells'][0].update(replacement)
                self.assertIsNone(geometry.frame_grid_version('wn', 'cloud', frame))
        frame = wn_frame()
        frame['cells'].pop()
        self.assertIsNone(geometry.frame_grid_version('wn', 'cloud', frame))

    def test_cold_route_uses_fixed_probe_and_omits_frame_values(self):
        client = TestClient(create_app())
        with patch('poc.map.server.avalon.range_cache.grid_at', return_value=wn_frame()) as read:
            self.assertEqual(client.get('/geometry/unknown').status_code, 404)
            self.assertEqual(client.get('/geometry/' + WN_GRID + '?point=0').status_code, 404)
            self.assertEqual(client.get('/geometry/' + WN_GRID, headers={'sec-fetch-site': 'cross-site'}).status_code, 403)
            read.assert_not_called()
            response = client.get('/geometry/' + WN_GRID)
            self.assertEqual(response.status_code, 200)
            read.assert_called_once_with('wn', 'cloud', geometry.PROBE_VALID)
            document = response.json()
            self.assertEqual(document['gridVersion'], WN_GRID)
            self.assertEqual(document['nativeGrid'], 'res_0p1')
            self.assertEqual(document['spacingDegrees'], .1)
            self.assertEqual(len(document['cells']), 546)
            self.assertEqual(set(document['cells'][0]), {'index', 'lon', 'lat', 'corners'})
            self.assertEqual(client.get(FRAME_PATH).json()['gridVersion'], WN_GRID)
        module = client.get('/point_selection.mjs')
        self.assertEqual(module.status_code, 200)
        self.assertIn('text/javascript', module.headers['content-type'])

    def test_unavailable_geometry_and_town_only_frame_are_unversioned(self):
        client = TestClient(create_app())
        with patch('poc.map.server.avalon.range_cache.grid_at', return_value={'why': 'missing'}), \
                patch('poc.map.server.avalon.legacy.grid_at', return_value={'cells': [{'index': 252, 'value': 0}]}):
            self.assertEqual(client.get('/geometry/' + WN_GRID).status_code, 404)
            self.assertIsNone(client.get(FRAME_PATH).json()['gridVersion'])
