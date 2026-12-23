import unittest
from unittest.mock import patch
from poc.map.server.avalon import range_cache
class Range(unittest.TestCase):
 def setUp(self):
  range_cache.frame_candidates.cache_clear()
  self.addCleanup(range_cache.frame_candidates.cache_clear)
 def test_invalid(self):
  self.assertIn('why',range_cache.grid_at('hr','wind','2026-12-23T01:00:00'))
 def test_native_precedence(self):
  with patch('poc.map.server.avalon.wn_precip.grid_at',return_value={'source':'current'}) as read:
   self.assertEqual(range_cache.grid_at('wn','precipitation','2026-12-23T01:00:00Z'),{'source':'current'})
 def test_outside(self):
  self.assertIn('why',range_cache.grid_at('wn','cloud','2050-01-01T00:00:00Z'))
 def test_cache_failure(self):
  from m4.cache import CacheError
  with patch('poc.map.server.avalon.range_cache.metadata',side_effect=CacheError('integrity')):
   self.assertIn('why',range_cache.grid_at('wn','cloud','2026-12-23T01:00:00Z'))
 def test_catalogue_cutoff(self):
  from poc.map.server.avalon.test_timeline_index import record
  with patch('poc.map.server.avalon.range_cache.catalogue_records',return_value=[record()]):
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',cutoff='2026-12-22T07:00:00Z',now='2026-12-22T12:00:00Z')
   self.assertEqual(d['records'],[])
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',now='2027-02-01T00:00:00Z')
   self.assertEqual(d['records'],[])
 def test_private_keys_removed(self):
  from datetime import datetime,timezone
  from unittest.mock import MagicMock
  key=dict(source='x',initialization='2026-12-22T00:00:00Z',valid='2026-12-23T01:00:00Z',revision='r',member='wn',field='cloud',level='surface',geometry='grid',region='avalon',release=None)
  parent=dict(key=dict(key,field='zarr/predictions.zarr/res_0p1/total_cloud_cover_mean/c/1/2'),receipt='2026-12-22T08:00:00Z',expires=1800000000,digest='parent')
  import json
  payload=dict(cells=[],parentKeys=[key],receipt=parent['receipt'],valid=key['valid'],initialization=key['initialization'],expires=1800000001)
  reader=MagicMock();reader.get.side_effect=[dict(payload=json.dumps(payload),key=key,expires=1800000001,digest='projection',receipt=parent['receipt']),parent]
  with patch('poc.map.server.avalon.range_cache.Reader',return_value=reader),patch('poc.map.server.avalon.range_cache.metadata',return_value=[dict(key=key)]):
   result=range_cache.grid_at('wn','cloud',key['valid'])
   self.assertNotIn('parentKeys',result)
   self.assertEqual(result['parentReceipts'][0]['field'],'total_cloud_cover_mean')
  self.assertEqual(result['expires'],parent['expires'])

 def test_non_native_hour_skips_member_decode(self):
  with patch('poc.map.server.avalon.wn_humidity.grid_at') as native,patch('poc.map.server.avalon.range_cache.metadata',return_value=[]):
   self.assertIn('why',range_cache.grid_at('wn','humidity','2026-12-24T00:00:00Z'))
   native.assert_not_called()
