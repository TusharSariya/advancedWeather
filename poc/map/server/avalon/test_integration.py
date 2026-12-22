import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from poc.map.server.app import create_app
class Integration(unittest.TestCase):
    def setUp(self):self.client=TestClient(create_app())
    def test_navigation(self):
        self.assertEqual(self.client.get('/',follow_redirects=False).headers['location'],'/avalon')
        page=self.client.get('/avalon').text
        self.assertIn('/walkthrough',page)
        self.assertIn('/explorer?offline=1',page)
        self.assertNotIn('id="profile-hours"',self.client.get('/profile_ui.js').text)
        self.assertIn('Jupiter',self.client.get('/walkthrough').text)
        self.assertEqual(self.client.get('/sharing-example').status_code,200)
    def test_missing_cache(self):
        with patch('poc.map.server.avalon.range_cache.catalogue',side_effect=OSError('missing')):
            r=self.client.get('/timeline');self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()['records'],[]);self.assertIn('why',r.json())
    def test_offline_assets_and_bad_input(self):
        with patch.dict('os.environ',{'WEATHER_BASEMAP_DIR':'/nonexistent-weather-test-assets'}):self.assertEqual(self.client.get('/map.json').status_code,404)
        self.assertIn('why',self.client.get('/frame?model=invalid').json())
        self.assertEqual(self.client.get('/avalon',headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
