import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from poc.map.server.app import create_app
class TimelineHTTP(unittest.TestCase):
 def test_authoritative_gap(self):
  c=TestClient(create_app())
  with patch('poc.map.server.avalon.range_cache.grid_at',return_value={'why':'expired','authoritative':True}),patch('poc.map.server.avalon.legacy.grid_at') as fallback:
   self.assertEqual(c.get('/frame?model=hr&field=wind&valid=2026-12-23T01:00:00Z').json()['why'],'expired')
   fallback.assert_not_called()
