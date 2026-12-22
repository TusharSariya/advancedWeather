import unittest
from unittest.mock import patch
import range_cache
class Range(unittest.TestCase):
 def test_invalid(self):
  self.assertIn('why',range_cache.grid_at('hr','wind','2026-12-23T01:00:00'))
 def test_native_precedence(self):
  with patch('wn_precip.grid_at',return_value={'source':'current'}) as read:
   self.assertEqual(range_cache.grid_at('wn','precipitation','2026-12-23T01:00:00Z'),{'source':'current'})
 def test_outside(self):
  self.assertIn('why',range_cache.grid_at('wn','cloud','2050-01-01T00:00:00Z'))
 def test_cache_failure(self):
  from m4.cache import CacheError
  with patch('range_cache.metadata',side_effect=CacheError('integrity')):
   self.assertIn('why',range_cache.grid_at('wn','cloud','2026-12-23T01:00:00Z'))
 def test_catalogue_cutoff(self):
  from test_timeline_index import record
  with patch('range_cache.catalogue_records',return_value=[record()]):
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',cutoff='2026-12-22T07:00:00Z',now='2026-12-22T12:00:00Z')
   self.assertEqual(d['records'],[])
   d=range_cache.catalogue(anchor='2026-12-22T12:00:00Z',now='2027-02-01T00:00:00Z')
   self.assertEqual(d['records'],[])
